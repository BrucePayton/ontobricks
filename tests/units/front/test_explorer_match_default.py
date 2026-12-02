"""Contracts for Explorer Search match-type defaults."""

from tests.units.front._source_helpers import read_ui_source

from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]
SIGMA_HTML = REPO_ROOT / "src/front/templates/partials/dtwin/_query_sigmagraph.html"
SIGMA_JS = REPO_ROOT / "src/front/static/query/js/query-sigmagraph.js"
REASONING_JS = REPO_ROOT / "src/front/static/query/js/query-reasoning.js"


def test_html_defaults_match_to_starts_with() -> None:
    html = read_ui_source(SIGMA_HTML)
    assert 'id="sgFilterMatchType"' in html
    assert '<option value="starts" selected>Starts with</option>' in html
    assert '<option value="contains">Contains</option>' in html


def test_search_fallback_is_starts() -> None:
    js = read_ui_source(SIGMA_JS)
    assert "?.value || 'starts'" in js
    assert "?.value || 'contains'" not in js


def test_programmatic_local_name_search_keeps_contains() -> None:
    sigma = read_ui_source(SIGMA_JS)
    assert "match_type: 'contains'" in sigma
    reasoning = read_ui_source(REASONING_JS)
    assert "matchSel.value = 'contains'" in reasoning
