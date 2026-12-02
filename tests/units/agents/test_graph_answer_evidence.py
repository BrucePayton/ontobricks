"""Preserve missing values and query coverage in Graph Chat evidence."""
from agents.tools.graph_formatting import format_graphql_response


def test_selected_null_is_explicit_and_distinct_from_zero():
    text = format_graphql_response({"data": {"salesTransactions": [
        {"id": "SIM_CREDIT", "cashReceived": None, "recognizedRevenue": "500.00"},
        {"id": "SIM_ADVANCE", "cashReceived": "300.00", "recognizedRevenue": "0.00"},
    ]}}, "Accounting")
    assert "cashReceived: null (unknown; not zero)" in text
    assert "recognizedRevenue: 0.00" in text


def test_empty_result_does_not_assert_graph_wide_absence():
    text = format_graphql_response({"data": {"financialFacts": []}}, "Accounting")
    assert "0 results" in text
    assert "does not prove absence from the graph" in text


def test_empty_relationship_is_explicit():
    text = format_graphql_response({"data": {"salesTransactions": [
        {"id": "SIM_CREDIT", "generatesCashReceipt": []},
    ]}}, "Accounting")
    assert "generatesCashReceipt: [] (no returned relationships)" in text
