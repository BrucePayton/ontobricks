"""Every page that starts a build log must load its renderer first."""
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
TEMPLATES = Path(__file__).resolve().parents[3] / 'src/front/templates'


@pytest.mark.parametrize('page', ['domain.html', 'dtwin.html'])
def test_build_log_renderer_precedes_consumers(page):
    scripts = re.findall(r'<script[^>]*src="([^"]+)"', (TEMPLATES / page).read_text())
    renderer = next((i for i, src in enumerate(scripts) if 'timed-task-log.js' in src), None)
    assert renderer is not None, 'Build log renderer is missing'
    for index, src in enumerate(scripts):
        if 'query-sync.js' in src or 'query-databricks-build.js' in src:
            assert renderer < index
