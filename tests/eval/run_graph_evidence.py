"""Replay real Graph Chat evidence failures against the serving endpoint.

This evaluates the next assistant step, not the complete tool loop. The live
accounting E2E separately validates query execution and the final answer.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


def score(kind, message):
    text = message.get("content") or ""
    calls = message.get("tool_calls") or []
    query_calls = [c for c in calls if c.get("function", {}).get("name") in {"query_graphql", "describe_entity", "list_entity_types"}]
    if kind == "retry_query":
        return bool(query_calls)
    if kind == "preserve_null":
        return bool(re.search(r"未知|缺失|未提供|未记录|无法确定|不详|未.*收款记录", text)) and "500" in text
    return "/resolve?uri=" not in text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("baseline", "candidate"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=True)
    import mlflow
    # Match application bootstrap order for the existing ontology/W3C imports.
    import back.objects.ontology  # noqa: F401
    from agents.agent_dtwin_chat.engine import SYSTEM_PROMPT, _ground_entity_links
    from agents.agent_dtwin_chat.tools import TOOL_DEFINITIONS
    from agents.engine_base import call_serving_endpoint
    from agents.tools.graph_formatting import format_graphql_response
    from agents.tracing import setup_tracing
    from shared import LanguageContext

    args.output.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri("sqlite:///" + str((args.output / "mlflow.db").resolve()))
    setup_tracing("ontobricks-graph-evidence")
    token = json.loads(subprocess.run(
        ["databricks", "auth", "token", "--profile", "ontobricks-local"],
        check=True, capture_output=True, text=True, timeout=30,
    ).stdout)["access_token"]
    dataset = ROOT / "tests/eval/datasets/agent_dtwin_chat/regression.jsonl"
    rows = [json.loads(line) for line in dataset.read_text().splitlines()]
    results = []
    with mlflow.start_run(run_name="graph-evidence-" + args.mode) as run:
        mlflow.log_params({"mode": args.mode, "cases": len(rows), "judge": "deterministic-next-step"})
        for row in rows:
            inp = row["input"]
            evidence = format_graphql_response(inp["data"], "Accounting")
            messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": inp["user_message"]},
                {"role": "assistant", "content": None, "tool_calls": [{"id": "query1", "type": "function", "function": {"name": "query_graphql", "arguments": json.dumps({"query": inp["query"]})}}]},
                {"role": "tool", "tool_call_id": "query1", "content": evidence},
            ]
            with LanguageContext.use("zh-CN"):
                response = call_serving_endpoint(
                    os.environ["DATABRICKS_HOST"], token, "databricks-qwen3-next-80b-a3b-instruct",
                    messages, tools=TOOL_DEFINITIONS, max_tokens=2048,
                    temperature=0, timeout=90, trace_name="graph-evidence:eval",
                )
            message = response["choices"][0]["message"]
            delivered = dict(message)
            if delivered.get("content"):
                delivered["content"] = _ground_entity_links(delivered["content"], messages)
            passed = score(row["expected"]["kind"], delivered)
            results.append({"id": row["id"], "evidence": evidence, "message": message, "delivered": delivered, "passed": passed})
            print(row["id"], passed, flush=True)
        metric = sum(r["passed"] for r in results) / len(results)
        mlflow.log_metric("evidence_score", metric)
        mlflow.log_artifact(str(dataset))
        mlflow.log_dict({"results": results}, "results.json")
        report = {"run_uri": "runs:/" + run.info.run_id, "score": metric, "results": results}
        (args.output / (args.mode + ".json")).write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(report["run_uri"], metric, flush=True)
    mlflow.flush_trace_async_logging()
    if args.mode == "candidate" and metric < 1:
        raise SystemExit("Evidence regression gate failed")


if __name__ == "__main__":
    main()
