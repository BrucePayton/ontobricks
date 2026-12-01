"""Language selection must be request scoped and leave domain data untouched."""

import json
import ast
import re
import subprocess
from pathlib import Path

import pytest
from starlette.requests import Request

from front.fastapi.dependencies import templates

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]


def _request(cookie="", language="", role="admin"):
    request = Request({
        "type": "http", "method": "GET", "path": "/settings", "query_string": b"",
        "headers": [(b"cookie", cookie.encode()), (b"accept-language", language.encode())],
    })
    request.state.user_role = role
    request.state.user_domain_role = role
    return request


def _render(request):
    return templates.TemplateResponse(request=request, name="settings.html").body.decode()


def test_chinese_cookie_translates_first_response_and_page_title():
    html = _render(_request("ob_locale=zh-CN"))
    assert '<html lang="zh-CN"' in html
    assert "<title>设置 - OntoBricks</title>" in html
    assert "国际化" in html and "界面语言" in html
    assert "知识图谱" in html and "本体" in html
    assert "global/js/i18n.js?v=" in html


def test_locale_is_not_shared_between_requests():
    _render(_request("ob_locale=zh-CN"))
    html = _render(_request("ob_locale=en", "zh-CN"))
    assert '<html lang="en"' in html
    assert "<title>Settings - OntoBricks</title>" in html
    assert "Interface language" in html


@pytest.mark.parametrize("language, expected", [
    ("zh-CN, en;q=0.8", "zh-CN"), ("en;q=0.9, zh-CN;q=0.5", "en"),
    ("fr, zh-Hans;q=0.8", "zh-CN"), ("zh-CN;q=0, en;q=1", "en"),
    ("zh-CN;q=bogus", "en"), ("fr", "en"), ("zh-TW, en;q=0.5", "en"),
])
def test_browser_language_negotiation(language, expected):
    assert f'<html lang="{expected}"' in _render(_request(language=language))


def test_untrusted_locale_cannot_load_files_or_inject_markup():
    html = _render(_request('ob_locale=../../unsafe', 'bad<script>'))
    assert '<html lang="en"' in html
    assert "bad<script>" not in html


def test_translation_is_explicit_and_keeps_business_values_escaped():
    from front.fastapi.dependencies import _localization_context

    context = _localization_context(_request("ob_locale=zh-CN"))
    render = templates.env.from_string("{{ _('Save') }}|{{ value }}|{{ _('Untranslated text') }}")
    assert render.render(**context, value="Save <script>") == "保存|Save &lt;script&gt;|Untranslated text"


def test_language_preference_is_available_to_viewers():
    html = _render(_request("ob_locale=zh-CN", role="viewer"))
    assert 'id="languagePreferenceForm"' in html
    assert 'for="interfaceLocale"' in html
    menu = json.loads((ROOT / "src/front/config/menu_config.json").read_text())
    settings = next(item for item in menu["menus"] if item["id"] == "settings")
    language = next(item for group in settings["groups"] for item in group["items"] if item["id"] == "language")
    assert not language.get("admin_only")


def test_translation_catalog_contains_nonempty_text_and_stable_menu_ids():
    catalog = json.loads((ROOT / "src/front/static/global/locales/zh-CN.json").read_text())
    assert all(isinstance(k, str) and isinstance(v, str) and k and v for k, v in catalog.items())
    menu = json.loads((ROOT / "src/front/config/menu_config.json").read_text())
    for item in menu["menus"]:
        assert item["label"] in catalog
        for group in item.get("groups", []):
            if group.get("title"):
                assert group["title"] in catalog
            for entry in group.get("items", []):
                assert entry["label"] in catalog


def _browser_messages(expression, locale="zh-CN", modules=()):
    """Execute the actual shared module without browser or cloud dependencies."""
    script = """
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const messages = input.locale === 'zh-CN'
    ? JSON.parse(fs.readFileSync('src/front/static/global/locales/zh-CN.json', 'utf8')) : {};
const document = {
    getElementById: () => ({textContent: JSON.stringify({locale: input.locale, messages})}),
    documentElement: {dataset: {maxNotifications: '10'}},
    addEventListener: () => {}, cookie: ''
};
const sandbox = {document, window: {location: {protocol: 'https:'}}, Intl, Date};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('src/front/static/global/js/i18n.js', 'utf8'), sandbox);
for (const module of input.modules) vm.runInContext(fs.readFileSync(module, 'utf8'), sandbox);
process.stdout.write(JSON.stringify(vm.runInContext(input.expression, sandbox)));
"""
    result = subprocess.run(
        ["node", "-e", script], cwd=ROOT, text=True, capture_output=True, check=True,
        input=json.dumps({"expression": expression, "locale": locale, "modules": modules}), timeout=10,
    )
    return json.loads(result.stdout)


def test_parameterized_messages_preserve_values_and_unknown_placeholders():
    assert _browser_messages("window.OB.i18n.t('Opening {name}…', {name: 'Save <img>'})") == "正在打开 Save <img>…"
    assert _browser_messages("window.OB.i18n.t('Opening {name}…', {name: 'Sales'})", "en") == "Opening Sales…"
    assert _browser_messages("window.OB.i18n.t('Missing {value}')") == "Missing {value}"
    assert _browser_messages("window.OB.i18n.t('{toString}', {})") == "{toString}"
    assert _browser_messages("window.OB.i18n.t('{value}', {value: '$&{other}'})") == "$&{other}"


def test_numbers_and_dates_follow_selected_locale_without_parsing_business_strings():
    assert _browser_messages("window.OB.i18n.number(12345.5)") == "12,345.5"
    assert _browser_messages("window.OB.i18n.number('00123')") == "00123"
    options = "{timeZone: 'UTC', year: 'numeric', month: '2-digit', day: '2-digit'}"
    expression = "window.OB.i18n.dateTime('2026-01-02T03:04:05Z', " + options + ")"
    assert _browser_messages(expression) == "2026/01/02"
    assert _browser_messages(expression, "en") == "01/02/2026"
    assert _browser_messages("window.OB.i18n.dateTime('not a date')") == "not a date"


def test_home_dynamic_controls_translate_without_altering_domain_names():
    html = _browser_messages("domainCard('Save <img src=x>', true)", modules=(
        "src/front/static/global/js/utils.js", "src/front/static/home/js/home.js"))
    assert "当前" in html and "最新版本" in html and "打开此业务域" in html
    assert 'Save &lt;img src=x&gt;' in html
    assert '<img src=x>' not in html


def test_catalog_covers_explicit_template_and_javascript_calls():
    from jinja2 import nodes
    catalog = json.loads((ROOT / "src/front/static/global/locales/zh-CN.json").read_text())
    missing = []
    for path in (ROOT / "src/front/templates").rglob("*.html"):
        for call in templates.env.parse(path.read_text()).find_all(nodes.Call):
            if isinstance(call.node, nodes.Name) and call.node.name == "_" and call.args:
                if isinstance(call.args[0], nodes.Const) and call.args[0].value not in catalog:
                    missing.append((str(path.relative_to(ROOT)), call.args[0].value))
    pattern = re.compile(r'''window\.OB\.i18n\.t\(\s*("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')''')
    for path in (ROOT / "src/front/static").rglob("*.js"):
        for match in pattern.finditer(path.read_text()):
            message = ast.literal_eval(match[1])
            if message not in catalog:
                missing.append((str(path.relative_to(ROOT)), message))
    assert not missing, f"Missing translations: {missing}"
    placeholders = re.compile(r"\{([a-zA-Z]\w*)\}")
    for message, translated in catalog.items():
        assert set(placeholders.findall(message)) == set(placeholders.findall(translated)), message
