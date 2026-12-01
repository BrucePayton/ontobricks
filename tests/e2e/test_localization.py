"""Opt-in language checks against a running app; no cloud data is mutated.

Set ONTOBRICKS_UI_BASE_URL and optionally ONTOBRICKS_UI_COOKIE_FILE for a
saved domain session. ONTOBRICKS_BROWSER_CHANNEL=chrome uses installed Chrome.
"""

import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

import pytest

pytestmark = pytest.mark.e2e


@pytest.fixture(scope="module")
def language_browser():
    from playwright.sync_api import sync_playwright

    if not os.environ.get("ONTOBRICKS_UI_BASE_URL"):
        pytest.skip("Set ONTOBRICKS_UI_BASE_URL to test a running app")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, channel=os.environ.get("ONTOBRICKS_BROWSER_CHANNEL") or None,
        )
        yield browser
        browser.close()


@pytest.fixture
def language_context(language_browser):
    context = language_browser.new_context(locale="en-US", viewport={"width": 1440, "height": 1000})
    yield context
    context.close()


def _base():
    return os.environ["ONTOBRICKS_UI_BASE_URL"].rstrip("/")


def _screenshot(page, name):
    directory = os.environ.get("ONTOBRICKS_UI_ARTIFACTS")
    if directory:
        path = Path(directory)
        path.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(path / name), full_page=True, animations="disabled")


def _load_workbench_session(context):
    cookie_file = os.environ.get("ONTOBRICKS_UI_COOKIE_FILE")
    if not cookie_file:
        pytest.skip("Set ONTOBRICKS_UI_COOKIE_FILE to check an existing domain")
    cookies = json.loads(Path(cookie_file).read_text())
    context.add_cookies([
        {"name": key, "value": value, "url": _base()} for key, value in cookies.items()
    ] + [{"name": "ob_locale", "value": "zh-CN", "url": _base()}])


@pytest.mark.parametrize("width", [1440, 390])
@pytest.mark.parametrize("path,title", [
    ("/domain/?section=documents", "知识文档库"),
    ("/ontology/?section=pitfalls", "缺陷检测"),
    ("/mapping/?section=design", "映射工作台"),
    ("/dtwin/?section=chat", "图谱问答"),
])
def test_workbench_stage_copy_and_keyboard(language_context, width, path, title):
    from playwright.sync_api import expect

    _load_workbench_session(language_context)
    page = language_context.new_page()
    page.set_viewport_size({"width": width, "height": 1000 if width > 400 else 844})
    errors, failed_assets = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("requestfailed", lambda request: failed_assets.append(request.url)
            if request.resource_type in ("script", "stylesheet") else None)
    response = page.goto(_base() + path, wait_until="domcontentloaded")
    assert response.status == 200
    expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
    heading = page.get_by_role("heading", name=re.compile(title)).first
    heading.scroll_into_view_if_needed()
    expect(heading).to_be_visible()
    if path.startswith('/mapping/'):
        expect(page.locator('#mappingDesignerLoading')).to_be_hidden(timeout=20000)
        node = page.locator('g.mapping-map-node').first
        expect(node).to_be_visible()
        title_style = page.locator('#panelTitle').evaluate(
            '(el) => ({transform: getComputedStyle(el).transform, orientation: getComputedStyle(el).textOrientation})')
        assert title_style == {'transform': 'none', 'orientation': 'mixed'}
        # D3 nodes move during the force simulation; exercise the selection handler directly.
        node.dispatch_event('click')
        expect(page.locator('#panelItemName')).not_to_have_text('选择项目')
        expect(page.locator('#panelBody')).to_contain_text('已定义')
    expect(page.locator('.ob-subnav-save-btn .ob-subnav-label')).to_have_text("保存")
    link = page.locator('.sidebar-nav [data-section]').first
    link.focus()
    expect(link).to_be_focused()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
    assert 'window.OB.i18n.t(' not in page.locator('body').inner_text()
    _screenshot(page, f"workbench-{path.split('/')[1]}-{width}-zh.png")
    assert not errors
    assert not failed_assets


def test_pitfall_results_translate_chrome_and_preserve_business_labels(language_context):
    from playwright.sync_api import expect

    _load_workbench_session(language_context)
    submitted = []
    def analyze(route):
        submitted.append(route.request.post_data_json)
        route.fulfill(json={"success": True, "task_id": "localization-fixture"})
    issue = {"count": 1, "items": [{"class_label": "Save <img src=x>"}]}
    result = {
        "metadata": {"classes": 1, "object_properties": 0, "datatype_properties": 0},
        "selected_pitfalls": ["P4.7"], "precision_score": 95,
        "results": {"P4.7": issue},
        "grouped_results": {"Semantic Issues": {"P4.7": {"title": "Missing labels", "result": issue}}},
    }
    language_context.route("**/ontology/pitfalls/analyze", analyze)
    language_context.route("**/ontology/pitfalls/results/localization-fixture",
                           lambda route: route.fulfill(json={"status": "completed", "result": result}))
    page = language_context.new_page()
    page.goto(_base() + "/ontology/?section=pitfalls", wait_until="domcontentloaded")
    expect(page.locator('#pitfallsSelectedCount')).to_have_text('已选择 19 项')
    page.locator('#pitfallsRunBtn').click()
    expect(page.locator('#pitfallsSummaryTitle')).to_have_text('发现 1 条警告')
    expect(page.locator('#pitfallsAccordion')).to_contain_text('语义问题')
    expect(page.locator('#pitfallsAccordion')).to_contain_text('Save <img src=x>')
    assert page.locator('#pitfallsAccordion img').count() == 0
    assert len(submitted[0]['patterns']) == 19
    assert 'P4.7' in submitted[0]['patterns']
    language_context.add_cookies([{"name": "ob_locale", "value": "en", "url": _base()}])
    page.reload(wait_until="domcontentloaded")
    expect(page.locator('#pitfallsRunBtn')).to_contain_text('Run Analysis')
    expect(page.locator('#pitfallsSelectedCount')).to_have_text('19 selected')


def test_language_switch_persists_and_supports_keyboard_and_mobile(language_context):
    from playwright.sync_api import expect

    page = language_context.new_page()
    errors, failed_assets = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("requestfailed", lambda request: failed_assets.append(request.url)
            if request.resource_type in ("script", "stylesheet") else None)
    page.goto(_base() + "/settings?section=language", wait_until="domcontentloaded")
    select = page.locator("#interfaceLocale")
    expect(select).to_be_visible()
    expect(page.locator("html")).to_have_attribute("lang", "en")
    select.select_option("zh-CN")
    select.focus()
    expect(select).to_be_focused()
    with page.expect_navigation(wait_until="domcontentloaded"):
        page.locator("#languagePreferenceForm button[type=submit]").press("Enter")
    expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
    expect(page.locator("#language-section h4")).to_have_text("国际化")
    expect(page.locator("#languagePreferenceForm button")).to_have_text("应用语言")
    page.reload(wait_until="domcontentloaded")
    expect(select).to_be_visible()
    expect(select).to_have_value("zh-CN")
    expect(page.locator('.sidebar-nav [data-section="language"]')).to_have_class(re.compile("active"))
    if page.locator(".sidebar-nav.collapsed").count():
        page.locator(".sidebar-toggle").click()
    expect(page.locator('.sidebar-nav [data-section="language"] .nav-label')).to_be_visible()
    _screenshot(page, "language-desktop-zh.png")

    second = language_context.new_page()
    second.goto(_base() + "/settings?section=language", wait_until="domcontentloaded")
    expect(second.locator("html")).to_have_attribute("lang", "zh-CN")
    second.close()

    page.locator(".sidebar-toggle").click()
    page.set_viewport_size({"width": 390, "height": 844})
    page.locator("#language-section").scroll_into_view_if_needed()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    expect(select).to_be_enabled()
    _screenshot(page, "language-mobile-zh.png")
    # Personal preferences remain usable even when design editing is forbidden.
    page.evaluate("document.body.classList.add('role-viewer', 'read-only-version')")
    select.select_option("en")
    with page.expect_navigation(wait_until="domcontentloaded"):
        page.locator("#languagePreferenceForm button[type=submit]").click()
    expect(page.locator("html")).to_have_attribute("lang", "en")
    expect(select).to_have_value("en")
    assert not errors
    assert not failed_assets


def test_locale_does_not_modify_saved_ontology_mapping_or_candidate_data(language_context):
    from playwright.sync_api import expect

    cookie_file = os.environ.get("ONTOBRICKS_UI_COOKIE_FILE")
    if not cookie_file:
        pytest.skip("Set ONTOBRICKS_UI_COOKIE_FILE to check an existing domain")
    cookies = json.loads(Path(cookie_file).read_text())
    language_context.add_cookies([
        {"name": key, "value": value, "domain": urlparse(_base()).hostname, "path": "/"}
        for key, value in cookies.items()
    ])
    endpoints = ("/ontology/load", "/mapping/load")
    before = {path: language_context.request.get(_base() + path).json() for path in endpoints}
    assert before["/ontology/load"].get("success"), "A saved ontology must be loaded"
    language_context.add_cookies([{"name": "ob_locale", "value": "zh-CN", "url": _base()}])
    page = language_context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    for path, title in (("/ontology/?section=wizard", "本体"),
                        ("/mapping/?section=autoassign", "映射"),
                        ("/dtwin/?section=sparql", "知识图谱")):
        response = page.goto(_base() + path, wait_until="domcontentloaded")
        assert response.status == 200
        expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
        expect(page).to_have_title(re.compile(title))

    page.goto(_base() + "/ontology/?section=wizard", wait_until="domcontentloaded")
    page.wait_for_function("Boolean(window.WizardReview && window.OB.i18n)")
    # Render a synthetic review row in the browser only. Never POST this draft.
    value = 'Save <script>window.badTranslation=true</script>'
    page.evaluate("""value => window.WizardReview.render({
        existing_anchors: [], stale: false, candidate_entities: [{
            id: 'language-test', canonical_label: value, description: '会计原文',
            included: true, evidence: [{source: 'Original SQL', excerpt: value}],
            alternate_labels: ['Asset'], origin: 'detected'
        }]
    })""", value)
    expect(page.locator('[data-field="canonical_label"]')).to_have_value(value)
    expect(page.locator('.wizard-evidence-excerpt')).to_have_value(value)
    expect(page.locator('[data-field="canonical_label"]')).to_have_attribute("aria-label", "规范标签")
    assert page.evaluate("window.badTranslation === undefined")
    after = {path: language_context.request.get(_base() + path).json() for path in endpoints}
    assert before == after
    assert not errors


@pytest.mark.parametrize("locale, open_label, status", [("zh-CN", "打开", "草稿"), ("en", "Open", "Draft")])
def test_home_versions_and_review_dialog_keep_business_values(language_context, locale, open_label, status):
    """Exercise dynamic UI with browser-local fixtures; never submit a review."""
    from playwright.sync_api import expect

    name = 'Save <img src=x onerror="window.localeXss=true">'
    language_context.add_cookies([{"name": "ob_locale", "value": locale, "url": _base()}])
    page = language_context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/domain/list-projects", lambda route: route.fulfill(json={"success": True, "domains": [name]}))
    page.route("**/domain/list-versions?*", lambda route: route.fulfill(json={
        "success": True, "versions": ["1", "2"], "version_status": {"1": "PUBLISHED", "2": "DRAFT"}}))
    page.goto(_base() + "/", wait_until="domcontentloaded")
    card = page.locator(".ob-domain-card")
    expect(card.locator(".ob-domain-card-name")).to_have_text(name)
    expect(card.locator(".ob-domain-card-open")).to_have_text(open_label)
    card.locator("select").focus()
    expect(card.locator('option[value="2"]')).to_have_text("v2 — " + status)
    assert page.evaluate("window.localeXss === undefined")
    if locale == "zh-CN":
        _screenshot(page, "home-desktop-zh.png")
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.evaluate("""void window.ReviewModals.promptComment({title: 'Approve version',
            confirmText: 'Approve', requireComment: true}).then(value => window.languageReviewResult = value)""")
        expect(page.locator('[data-rm-title]')).to_have_text("批准版本")
        expect(page.locator('[data-rm-confirm]')).to_have_text("批准")
        expect(page.locator('[data-rm-comment]')).to_have_attribute("placeholder", "添加供审计记录使用的备注…")
        page.locator('[data-rm-comment]').fill(name)
        _screenshot(page, "review-mobile-zh.png")
        page.locator('[data-rm-confirm]').click()
        page.wait_for_function("Boolean(window.languageReviewResult)")
        assert page.evaluate("window.languageReviewResult.comment") == name
    assert not errors
