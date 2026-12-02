"""All-type entry and accessible coverage status remain discoverable."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_overview_entry_and_empty_search():
    html = (ROOT / 'src/front/templates/partials/dtwin/_query_sigmagraph.html').read_text()
    js = (ROOT / 'src/front/static/query/js/query-sigmagraph.js').read_text()
    assert 'data-sg-action="browseGraph"' in html
    assert 'id="sgOverviewStatus"' in html and 'role="status"' in html
    assert 'if (!searchValue && !entityType) return _browseGraph();' in js
    assert "phase: opts.overview ? 'overview' : 'expand'" in js


def test_type_selector_keeps_all_ontology_types_and_labels():
    js = (ROOT / 'src/front/static/query/js/query-sigmagraph.js').read_text()
    assert '_entityDisplayLabels[c.uri] = c.label || c.name' in js
    assert '_esc(_entityDisplayLabels[uri] || shortName)' in js
    assert 'if (_graphFilterActive) {' not in js[js.index('async function _populateFilterEntityTypes'):js.index('async function _ontologyEntityTypes')]
