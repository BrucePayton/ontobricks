"""Slow control-plane operations must not stall unrelated ASGI requests."""
import asyncio
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from starlette.requests import Request
from starlette.responses import Response

from shared.fastapi.main import PermissionMiddleware
from shared.fastapi.ui_branding import UIBrandingMiddleware

pytestmark = pytest.mark.unit


def _request(path="/", accept="application/json"):
    return Request({"type": "http", "method": "GET", "path": path,
                    "headers": [(b"accept", accept.encode())], "query_string": b""})


async def _next(request):
    return Response("ready")


async def _probe_while_waiting(invoke, value):
    """A local probe must run while the simulated cloud call is still blocked."""
    started, release, finished = threading.Event(), threading.Event(), threading.Event()

    def cloud_call(*args, **kwargs):
        started.set()
        release.wait(0.75)
        finished.set()
        return value

    task = asyncio.create_task(invoke(cloud_call))
    try:
        for _ in range(200):
            if started.is_set():
                break
            await asyncio.sleep(0.005)
        assert started.is_set()
        probe_ran_before_cloud_finished = not finished.is_set()
    finally:
        release.set()
        await task
    assert probe_ran_before_cloud_finished, "Cloud I/O blocked the ASGI event loop"


@pytest.mark.asyncio
async def test_branding_lookup_keeps_event_loop_responsive():
    middleware = UIBrandingMiddleware(MagicMock(), settings=SimpleNamespace())

    async def invoke(cloud_call):
        with patch("shared.fastapi.ui_branding.resolve_request_ui_branding", side_effect=cloud_call):
            await middleware.dispatch(_request(accept="text/html"), _next)

    await _probe_while_waiting(invoke, {"app_title": "Example"})


@pytest.mark.asyncio
@pytest.mark.parametrize("app_mode", [False, True])
async def test_identity_and_role_lookup_keep_event_loop_responsive(app_mode):
    middleware = PermissionMiddleware(MagicMock())
    target = ("shared.fastapi.main.PermissionMiddleware._resolve_roles" if app_mode
              else "back.core.databricks.get_local_user_email")
    value = ("admin", "admin") if app_mode else "tester@example.invalid"

    async def invoke(cloud_call):
        with (patch("back.core.databricks.is_databricks_app", return_value=app_mode),
              patch(target, side_effect=cloud_call)):
            response = await middleware.dispatch(_request(), _next)
            assert response.status_code == 200

    await _probe_while_waiting(invoke, value)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/health", "/static/global/js/utils.js"])
async def test_local_liveness_and_assets_do_not_require_cloud_identity(path):
    with (patch("back.core.databricks.is_databricks_app", return_value=False),
          patch("back.core.databricks.get_local_user_email") as identity):
        response = await PermissionMiddleware(MagicMock()).dispatch(_request(path), _next)
    assert response.status_code == 200
    identity.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("handler_name,service_name", [
    ("get_edit_lock", "status"), ("acquire_edit_lock", "acquire"),
    ("release_edit_lock", "release"), ("renew_edit_lock", "renew"),
])
async def test_edit_lock_io_keeps_event_loop_responsive(handler_name, service_name):
    from api.routers.internal import domain
    from back.objects.registry.collab import EditLockService
    request = MagicMock()
    request.json = AsyncMock(return_value={})

    async def invoke(cloud_call):
        with patch.object(EditLockService, service_name, side_effect=cloud_call):
            await getattr(domain, handler_name)(request, session_mgr=MagicMock(), settings=MagicMock())

    await _probe_while_waiting(invoke, {"success": True})


@pytest.mark.asyncio
async def test_domain_load_keeps_event_loop_responsive():
    from api.routers.internal import domain
    from back.objects.registry.collab import EditLockService
    request = MagicMock()
    request.json = AsyncMock(return_value={"domain": "example", "version": "2"})
    current = SimpleNamespace(domain_folder="", current_version="")
    domain_ops = MagicMock()

    async def invoke(cloud_call):
        domain_ops.load_domain_from_uc.side_effect = cloud_call
        with (patch.object(domain, "get_domain", return_value=current),
              patch.object(domain, "Domain", return_value=domain_ops),
              patch.object(EditLockService, "release_prev_on_switch", return_value=False),
              patch.object(EditLockService, "on_domain_loaded", return_value={"mode": "view"})):
            result = await domain.load_domain_from_uc(request, session_mgr=MagicMock(), settings=MagicMock())
            assert result["success"]

    await _probe_while_waiting(invoke, {"success": True})


@pytest.mark.parametrize("kind", ["registry", "graph"])
def test_lakebase_control_plane_uses_short_network_budgets(kind):
    from back.core.databricks.lakebase import BranchLakebaseAuth, LakebaseAuth
    auth = LakebaseAuth() if kind == "registry" else BranchLakebaseAuth("projects/example/branches/main")
    with (patch("databricks.sdk.WorkspaceClient", autospec=True) as client,
          patch("databricks.sdk.config.Config", autospec=True) as config):
        auth._ensure_workspace()
    client.assert_called_once_with(config=config.return_value)
    kwargs = config.call_args.kwargs
    assert 0 < kwargs.get("http_timeout_seconds", 60) <= 10
    assert 0 < kwargs.get("retry_timeout_seconds", 300) <= 20


@pytest.mark.asyncio
async def test_graphql_execution_keeps_event_loop_responsive():
    from api.routers.internal import dtwin
    request = MagicMock()
    request.json = AsyncMock(return_value={"query": "{ companies { id } }"})
    current = SimpleNamespace(ontology={})

    async def invoke(cloud_call):
        from back.core.databricks.request_identity import get_request_identity
        def execute(*args, **kwargs):
            assert get_request_identity().email == "reader@example.invalid"
            return cloud_call(*args, **kwargs)
        schema = SimpleNamespace(execute_sync=execute)
        with (patch.object(dtwin, "get_domain", return_value=current),
              patch.object(dtwin, "assert_domain_graph_read"),
              patch.object(dtwin, "_chat_resolve_domain_name", return_value="Example"),
              patch.object(dtwin, "_require_graph_store", return_value=MagicMock()),
              patch.object(dtwin, "_graph_query_table", return_value="example_graph"),
              patch("back.core.graphql.build_schema_for_domain", return_value=(schema, {}))):
            result = await dtwin.dtwin_graphql_execute(request, session_mgr=MagicMock(), settings=MagicMock())
            assert result["success"]

    from back.core.databricks.request_identity import RequestIdentity, set_request_identity, reset_request_identity
    token = set_request_identity(RequestIdentity(email="reader@example.invalid"))
    try:
        await _probe_while_waiting(invoke, SimpleNamespace(data={"companies": []}, errors=None))
    finally:
        reset_request_identity(token)


@pytest.mark.asyncio
@pytest.mark.parametrize("handler,kwargs", [
    ("dtwin_triples_find", {"search": "Example"}),
    ("dtwin_neighbors", {"uri": "https://example.invalid/Company/1"}),
    ("filter_triplestore", {"request": None}),
    ("triplestore_stats", {}),
])
async def test_graph_connection_setup_keeps_event_loop_responsive(handler, kwargs):
    from api.routers.internal import dtwin
    from back.core.errors import ValidationError
    if "request" in kwargs:
        kwargs = {"request": MagicMock(json=AsyncMock(return_value={}))}

    async def invoke(cloud_call):
        def connection(*args, **options):
            cloud_call()
            raise ValidationError("Probe finished before query execution")
        with (patch.object(dtwin, "get_domain", return_value=MagicMock()),
              patch.object(dtwin, "assert_domain_graph_read"),
              patch.object(dtwin, "_require_graph_store", side_effect=connection)):
            with pytest.raises(ValidationError):
                await getattr(dtwin, handler)(session_mgr=MagicMock(), settings=MagicMock(), **kwargs)

    await _probe_while_waiting(invoke, None)


@pytest.mark.asyncio
async def test_current_settings_lookup_keeps_event_loop_responsive():
    from api.routers.internal import settings

    async def invoke(cloud_call):
        with patch.object(settings.config_service, "build_current_config", side_effect=cloud_call):
            await settings.get_current_config(session_mgr=MagicMock(), settings=MagicMock())

    await _probe_while_waiting(invoke, {"success": True})


@pytest.mark.asyncio
async def test_html_liveness_does_not_load_cloud_branding():
    middleware = UIBrandingMiddleware(MagicMock(), settings=SimpleNamespace())
    with patch("shared.fastapi.ui_branding.resolve_request_ui_branding") as resolve:
        response = await middleware.dispatch(_request("/health", "text/html"), _next)
    assert response.status_code == 200
    resolve.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize('operation', ['version', 'identity', 'documents'])
async def test_domain_page_background_reads_keep_event_loop_responsive(operation):
    from api.routers.internal import domain
    ops = MagicMock()

    async def invoke(cloud_call):
        with (patch.object(domain, 'get_domain', return_value=MagicMock()),
              patch.object(domain, 'Domain', return_value=ops),
              patch.object(domain, 'get_databricks_client', return_value=ops),
              patch.object(domain, 'is_databricks_app', return_value=False),
              patch.object(domain, '_resolve_document_scope', return_value=('example', '1')),
              patch.object(domain, '_make_document_parse_service', return_value=ops)):
            if operation == 'version':
                ops.get_version_status.side_effect = cloud_call
                await domain.get_version_status(MagicMock(), MagicMock())
            elif operation == 'identity':
                ops.get_current_user_email.side_effect = cloud_call
                await domain.get_current_user(MagicMock(), MagicMock(), MagicMock())
            else:
                ops.list_documents.side_effect = cloud_call
                await domain.list_documents(MagicMock(), MagicMock())

    await _probe_while_waiting(invoke, [] if operation == 'documents' else {})


@pytest.mark.asyncio
@pytest.mark.parametrize('operation', ['warehouse', 'domain_info', 'branding', 'base_uri'])
async def test_shared_navigation_cloud_reads_keep_event_loop_responsive(operation):
    from api.routers.internal import home, settings
    from back.objects.domain import HomeService, Domain
    from back.objects.session import global_config_service

    async def invoke(cloud_call):
        if operation == 'warehouse':
            with (patch.object(home, 'get_domain', return_value=MagicMock()),
                  patch.object(home, 'resolve_warehouse_id', side_effect=cloud_call),
                  patch.object(HomeService, 'get_navbar_state', new=AsyncMock(return_value={}))):
                await home.navbar_state(MagicMock(), MagicMock())
        elif operation == 'base_uri':
            with (patch.object(settings, 'get_domain', return_value=MagicMock()),
                  patch.object(settings, 'resolve_default_base_uri', side_effect=cloud_call)):
                await settings.get_base_uri(MagicMock(), MagicMock())
        else:
            with (patch.object(Domain, 'get_domain_info', side_effect=cloud_call if operation == 'domain_info' else None, return_value={}),
                  patch('back.core.helpers.resolve_app_registry_context', return_value=('', '', {})),
                  patch.object(global_config_service, 'get_ui_branding', side_effect=cloud_call if operation == 'branding' else None, return_value={})):
                await HomeService.get_navbar_state(MagicMock(), MagicMock())

    await _probe_while_waiting(invoke, {})


@pytest.mark.asyncio
@pytest.mark.parametrize('operation', ['review_tasks', 'registry_domains', 'delta_warehouse', 'graph_config', 'warehouse_client'])
async def test_page_bootstrap_io_keeps_event_loop_responsive(operation):
    from api.routers.internal import review, settings
    from back.objects.domain.settings import WarehouseSettings

    async def invoke(cloud_call):
        if operation == 'review_tasks':
            with patch.object(review.ReviewService, 'my_tasks', side_effect=cloud_call):
                await review.my_tasks(MagicMock(), MagicMock(), MagicMock())
        elif operation == 'warehouse_client':
            from back.core.errors import ValidationError
            with patch('back.objects.domain.settings.SettingsService.get_databricks_client', side_effect=cloud_call):
                with pytest.raises(ValidationError):
                    await WarehouseSettings.fetch_warehouses(MagicMock(), MagicMock())
        else:
            handlers = {'registry_domains': ('list_registry_domains', 'list_registry_domains_result'),
                        'delta_warehouse': ('get_delta_warehouse', 'get_delta_warehouse_result'),
                        'graph_config': ('get_graph_engine_config', 'get_graph_engine_config_result')}
            handler, method = handlers[operation]
            with (patch.object(settings.config_service, method, side_effect=cloud_call),
                  patch.object(settings, 'filter_visible_domains', return_value=[])):
                kwargs = {'request': MagicMock()} if operation == 'registry_domains' else {}
                await getattr(settings, handler)(session_mgr=MagicMock(), settings=MagicMock(), **kwargs)

    await _probe_while_waiting(invoke, None if operation == 'warehouse_client' else {'domains': []})


@pytest.mark.asyncio
@pytest.mark.parametrize("handler", [
    "get_default_emoji", "get_registry_cache_ttl", "get_edit_lock_ttl",
    "get_graph_limits", "get_data_assets_import_limit", "get_analytics_job_enabled", "list_schedules",
])
async def test_settings_bootstrap_defaults_keep_event_loop_responsive(handler):
    from api.routers.internal import settings

    async def invoke(cloud_call):
        target = settings if handler == "get_default_emoji" else settings.config_service
        method = "resolve_default_emoji" if handler == "get_default_emoji" else handler + "_result"
        with patch.object(target, method, side_effect=cloud_call):
            await getattr(settings, handler)(MagicMock(), MagicMock())

    await _probe_while_waiting(invoke, {})
