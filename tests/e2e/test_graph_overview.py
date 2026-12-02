"""Opt-in browser coverage for a materialized accounting graph overview."""
import json
import os
from pathlib import Path

import pytest
from tests.e2e.test_localization import language_browser, language_context, _base, _load_workbench_session, _screenshot

pytestmark = pytest.mark.e2e


@pytest.mark.parametrize('width', [1440, 390])
def test_all_type_overview_is_visible_and_localized(language_context, width):
    from playwright.sync_api import expect
    if not os.environ.get('ONTOBRICKS_OVERVIEW_EXPECTED_COUNT'):
        pytest.skip('Set the expected count for the isolated accounting graph')
    _load_workbench_session(language_context)
    page = language_context.new_page()
    page.set_viewport_size({'width': width, 'height': 1000 if width > 400 else 844})
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(_base() + '/dtwin/?section=sigmagraph', wait_until='domcontentloaded')
    button = page.locator('#sgBrowseGraphBtn')
    expect(button).to_contain_text('浏览全图')
    expect(button).to_be_visible()
    button.focus()
    expect(button).to_be_focused()
    with page.expect_response(lambda response: response.url.endswith('/dtwin/sync/filter') and response.request.method == 'POST', timeout=90000) as response:
        button.press('Enter')
    payload = response.value.json()
    assert payload['success'] and payload['phase'] == 'overview'
    assert payload['complete']
    count = int(os.environ['ONTOBRICKS_OVERVIEW_EXPECTED_COUNT'])
    assert payload['entity_count'] == count
    expect(page.locator('#sgOverviewStatus')).to_contain_text(f'共 {count} 个实体', timeout=30000)
    page.wait_for_function('(expected) => typeof d3NodesData !== "undefined" && d3NodesData.length === expected', arg=count, timeout=30000)
    types = page.evaluate('() => [...new Set(d3NodesData.map(n => n.type))]')
    assert set(types) == {'Company', 'SalesTransaction', 'CashReceipt', 'InventoryLot', 'FinancialFact'}
    options = page.locator('#sgFilterEntityType').inner_text()
    for label in ['公司', '销售交易', '现金收款', '库存批次', '财务事实']:
        assert label in options
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    expect(page.locator('#sgNodeCount')).to_have_text(f'{count} 个实体')
    if width < 400:
        assert page.locator('.sidebar-nav.collapsed').bounding_box()['height'] < 100
    assert not errors
    _screenshot(page, f'overview-{width}.png')
