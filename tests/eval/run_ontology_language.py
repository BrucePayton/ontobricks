"""Evaluate localized ontology labels against the actual staged prompts."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("baseline", "candidate"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=True)
    import mlflow
    from agents.engine_base import call_serving_endpoint, extract_message_content
    from agents.tracing import setup_tracing
    from agents.agent_owl_generator import prompts, schemas
    from shared import LanguageContext

    args.output.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri("sqlite:///" + str((args.output / "mlflow.db").resolve()))
    setup_tracing("ontobricks-ontology-language")
    token = json.loads(subprocess.run(
        ["databricks", "auth", "token", "--profile", "ontobricks-local"],
        check=True, capture_output=True, text=True, timeout=30,
    ).stdout)["access_token"]
    dataset = ROOT / "tests/eval/datasets/ontology_language/baseline.jsonl"
    rows = [json.loads(line) for line in dataset.read_text().splitlines()]
    ids = {"Company", "SalesTransaction"}
    results = []
    with mlflow.start_run(run_name="ontology-language-" + args.mode) as run:
        mlflow.log_params({"mode": args.mode, "cases": len(rows), "judge": "deterministic"})
        for row in rows:
            kind = row["kind"]
            system = getattr(prompts, "build_" + kind + "_system_prompt")()
            schema = schemas.DETECTION_RESPONSE_FORMAT if kind == "detection" else getattr(schemas, "build_" + kind + "_response_format")(ids)
            user = row["context"] + ("" if kind == "detection" else "\nClosed entity set: id: Company; id: SalesTransaction.") + " Return only the requested structured output using this supplied evidence; no tools are available."
            with LanguageContext.use(row["locale"]):
                response = call_serving_endpoint(
                    os.environ["DATABRICKS_HOST"], token, "databricks-qwen3-next-80b-a3b-instruct",
                    [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    response_format=schema, max_tokens=2048, temperature=0, timeout=90,
                    trace_name="ontology-language:eval",
                )
            content = extract_message_content(response)
            try:
                output = json.loads(content)
                key = "candidate_entities" if kind == "detection" else kind
                items = output[key]
                valid = bool(items) and all(isinstance(x, dict) for x in items)
                labels = [x["canonical_label" if kind == "detection" else "label"] for x in items]
                localized = valid and all(bool(re.search(r"[\u4e00-\u9fff]", label)) == (row["locale"] == "zh-CN") for label in labels)
                identity = valid and all(x.get("domain", "Company") in ids and x.get("range", "Company") in ids for x in items)
                if args.mode == "candidate":
                    identity = identity and all(bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", x.get("local_name", ""))) for x in items)
            except (ValueError, KeyError, TypeError):
                output, valid, localized, identity = content, False, False, False
            scores = {"schema": float(valid), "language": float(localized), "identity": float(identity)}
            results.append({"id": row["id"], "output": output, "scores": scores})
            print(row["id"], scores, flush=True)
        metrics = {k: sum(r["scores"][k] for r in results) / len(results) for k in ("schema", "language", "identity")}
        mlflow.log_metrics(metrics)
        mlflow.log_artifact(str(dataset))
        mlflow.log_dict({"results": results}, "results.json")
        report = {"run_uri": "runs:/" + run.info.run_id, "metrics": metrics, "results": results}
        (args.output / (args.mode + ".json")).write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(report["run_uri"], metrics, flush=True)
    if hasattr(mlflow, "flush_trace_async_logging"):
        mlflow.flush_trace_async_logging()
    if args.mode == "candidate" and min(metrics.values()) < 1.0:
        raise SystemExit("Candidate failed the declared evaluation gate")


if __name__ == "__main__":
    main()
