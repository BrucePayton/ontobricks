"""Workbench chrome is localized without rewriting domain values or identifiers."""
import json
import ast
import re
from pathlib import Path
import pytest
from front.fastapi.dependencies import templates

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize('partial,english,chinese', [
    ('partials/domain/_domain_documents.html', 'Knowledge Store', '知识文档库'),
    ('partials/ontology/_pitfalls.html', 'Run Analysis', '运行分析'),
    ('partials/mapping/_mapping_design.html', 'Mapping Studio', '映射工作台'),
    ('partials/dtwin/_query_chat.html', 'Graph Chat', '图谱问答'),
])
def test_each_workbench_translates_its_static_controls(partial, english, chinese):
    catalog=json.loads((ROOT/'src/front/static/global/locales/zh-CN.json').read_text())
    source=(ROOT/'src/front/templates'/partial).read_text()
    assert catalog.get(english)==chinese
    from jinja2 import nodes
    calls=[call.args[0].value for call in templates.env.parse(source).find_all(nodes.Call)
           if isinstance(call.node,nodes.Name) and call.node.name=='_' and call.args and isinstance(call.args[0],nodes.Const)]
    assert english in calls


def test_pitfall_taxonomy_is_translated_at_display_boundary():
    source=(ROOT/'src/front/static/ontology/js/ontology-pitfalls.js').read_text()
    assert 'window.OB.i18n.t(e.title)' in source
    assert 'window.OB.i18n.t(e.description)' in source
    assert "pitfall_id: 'P1.1'" in source


def test_language_module_does_not_walk_or_observe_business_dom():
    source=(ROOT/'src/front/static/global/js/i18n.js').read_text()
    assert 'MutationObserver' not in source
    assert 'createTreeWalker' not in source


def test_all_pitfall_categories_titles_and_explanations_have_chinese_copy():
    source = (ROOT / 'src/front/static/ontology/js/ontology-pitfalls.js').read_text()
    taxonomy = source.split('const STATIC_TAXONOMY = [', 1)[1].split('];', 1)[0]
    catalog = json.loads((ROOT / 'src/front/static/global/locales/zh-CN.json').read_text())
    messages = re.findall(r"(?:category|title|description):\s*('(?:\\.|[^'\\])*')", taxonomy)
    assert len(messages) == 19 * 3
    for literal in messages:
        message = ast.literal_eval(literal)
        assert re.search(r'[\u4e00-\u9fff]', catalog[message]), message


def test_constraint_controls_use_chinese_without_changing_option_values():
    from tests.units.front.test_localization import _browser_messages

    markup = _browser_messages('window.DataQualityModule.CONSTRAINT_FIELDS.uniqueness', modules=(
        'src/front/static/global/js/utils.js',
        'src/front/static/ontology/js/ontology-dataquality.js',
    ))
    assert '唯一' in markup
    assert 'value="functional"' in markup
    assert 'value="inverseFunctional"' in markup
