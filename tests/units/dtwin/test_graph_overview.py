"""Overview must preserve all types and disclose every truncation."""
from back.objects.digitaltwin.explorer.GraphFilter import GraphFilter


class Store:
    def find_preview_seeds(self, name, **kwargs):
        assert kwargs['entity_type'] == kwargs['value'] == ''
        return [{'uri': 'urn:a', 'type': 'urn:Company', 'label': '公司'},
                {'uri': 'urn:b', 'type': 'urn:Receipt', 'label': '收款'}]

    def expand_and_fetch_subgraph(self, name, seeds, depth, limit, triples):
        assert set(seeds) == {'urn:a', 'urn:b'}
        assert depth == 0
        return {'results': [{'subject': 'urn:a', 'predicate': 'urn:p', 'object': 'urn:b'}],
                'count': 1, 'expanded_count': 2, 'capped': False}


def test_overview_spans_types_without_recursive_expansion():
    result = GraphFilter.overview(Store(), 'g', max_entities=500)
    assert result['phase'] == 'overview'
    assert result['entity_count'] == 2
    assert result['complete'] is True


def test_overview_never_calls_truncated_triples_complete():
    class Capped(Store):
        def expand_and_fetch_subgraph(self, *args):
            return {**super().expand_and_fetch_subgraph(*args), 'capped': True}
    assert GraphFilter.overview(Capped(), 'g')['complete'] is False


def test_empty_overview_does_not_expand():
    class Empty(Store):
        def find_preview_seeds(self, *args, **kwargs):
            return []
    result = GraphFilter.overview(Empty(), 'g')
    assert result['complete'] and result['results'] == []


def test_seed_probe_discloses_entity_limit():
    class Many(Store):
        def find_preview_seeds(self, name, **kwargs):
            assert kwargs['limit'] == 101
            return [{'uri': f'urn:{i}', 'type': 'urn:Company', 'label': str(i)} for i in range(101)]

        def expand_and_fetch_subgraph(self, name, seeds, depth, limit, triples):
            assert len(seeds) == limit == 100
            return {'results': [], 'count': 0, 'capped': False}
    result = GraphFilter.overview(Many(), 'g', max_entities=100)
    assert result['entity_count'] == 100 and result['capped'] and not result['complete']
