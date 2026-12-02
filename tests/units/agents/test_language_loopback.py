"""Tools retain a header-only language preference across the HTTP boundary."""
from agents.tools.context import ToolContext
from agents.tools.loopback_http import loopback_client
from shared import LanguageContext


def test_loopback_propagates_active_locale():
    with LanguageContext.use('zh-CN'):
        with loopback_client(ToolContext(host="https://example.invalid", token="test")) as client:
            assert client.headers['Accept-Language'] == 'zh-CN'
