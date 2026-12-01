"""Localized presentation must survive persistence without changing identity."""
import json

from agents.agent_owl_generator import prompts, schemas
from back.objects.ontology.generate.GenerateDraft import GenerateDraft, GenerateEntity


def test_local_name_round_trip_and_display_label():
    parsed = schemas.parse_detection_payload(json.dumps({'candidate_entities': [{
        'canonical_label': '销售交易', 'local_name': 'SalesTransaction',
        'description': '客户取得控制权的交易', 'evidence': [], 'alternate_labels': [],
    }]}))
    entity = GenerateEntity.from_dict(parsed[0].to_dict())
    assert entity.canonical_label == '销售交易'
    assert entity.local_name == 'SalesTransaction'


def test_completion_keeps_reviewed_evidence_and_guidelines():
    draft = GenerateDraft.new(source_fingerprint='test')
    draft.generation_context = {'guidelines': 'Never equate receipts with revenue.',
                                'metadata': {'columns': ['unit_multiplier']}}
    draft.candidate_entities = [GenerateEntity.new_candidate('交易', evidence=[{
        'source': 'standard.pdf', 'excerpt': 'Control must transfer.'}])]
    restored = GenerateDraft.from_dict(draft.to_dict())
    for build in (prompts.build_relations_user_prompt, prompts.build_attributes_user_prompt, prompts.build_axioms_user_prompt):
        prompt = build(restored)
        assert 'Never equate receipts with revenue.' in prompt
        assert 'unit_multiplier' in prompt
        assert 'Control must transfer.' in prompt


def test_schema_separates_local_name_and_label():
    for schema, key in [(schemas.DETECTION_RESPONSE_FORMAT, 'candidate_entities'),
                        (schemas.build_relations_response_format({'A'}), 'relations'),
                        (schemas.build_attributes_response_format({'A'}), 'attributes')]:
        item = schema['json_schema']['schema']['properties'][key]['items']
        assert 'local_name' in item['required']


def test_chinese_relation_labels_do_not_collapse_distinct_facts():
    from agents.agent_owl_generator.RelationDeduplicator import RelationDeduplicator
    rows = [{'label': '报告主体', 'domain': 'Sale', 'range': 'Company'},
            {'label': '客户', 'domain': 'Sale', 'range': 'Company'}]
    assert RelationDeduplicator.dedupe(rows) == rows
