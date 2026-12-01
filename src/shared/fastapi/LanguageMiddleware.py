"""Resolve the web request language before dispatching UI or agent operations."""
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from shared import LanguageContext


class LanguageMiddleware(BaseHTTPMiddleware):
    """Keep UI and LLM language preferences isolated to the originating request."""

    async def dispatch(self, request: Request, call_next) -> Response:
        """Resolve trusted locale metadata, then reset the context on every exit."""
        locale = LanguageContext.resolve(
            request.cookies.get(LanguageContext.cookie_name),
            request.headers.get("accept-language", ""),
        )
        with LanguageContext.use(locale):
            return await call_next(request)
