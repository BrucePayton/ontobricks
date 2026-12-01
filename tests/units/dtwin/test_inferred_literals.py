"""Business decision outputs are literals and must survive materialization."""
from back.objects.digitaltwin.build.TwinInferredMaterialize import TwinInferredMaterialize


def test_materialization_keeps_chinese_numeric_and_empty_literals():
    triples = [{'subject': 'https://example.org/s', 'predicate': 'https://example.org/p', 'object': value}
               for value in ['主要责任人', '0', '', 'https://example.org/o']]
    assert TwinInferredMaterialize.uri_triples(triples) == triples
    assert TwinInferredMaterialize.uri_triples([
        {'subject': '(batch)', 'predicate': 'https://example.org/p', 'object': 'x'},
        {'subject': 'https://example.org/s', 'predicate': 'https://example.org/p', 'object': None},
    ]) == []
