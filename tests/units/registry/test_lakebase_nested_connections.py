"""Registry helpers must not reserve a second slot inside an active query."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import importlib
import threading

import pytest

from back.core.databricks.lakebase import LakebaseConnectionPool

pytestmark = pytest.mark.unit
store_module = importlib.import_module('back.objects.registry.store.lakebase.store')


class FakeConnection:
    closed = False

    def close(self):
        self.closed = True


def _setup(monkeypatch, size):
    pool = LakebaseConnectionPool(auth=SimpleNamespace(), schema='test',
                                 application_name='test', max_size=size)
    monkeypatch.setattr(pool, '_open_one', FakeConnection)
    acquire = pool._acquire
    monkeypatch.setattr(pool, '_acquire', lambda: acquire(timeout=0.2))
    monkeypatch.setattr(store_module, '_get_pool', lambda *args: pool)
    monkeypatch.setattr(store_module, 'get_lakebase_auth', lambda: SimpleNamespace())
    store = store_module.LakebaseRegistryStore(registry_cfg=SimpleNamespace())
    return store, pool


def test_nested_queries_finish_when_every_pool_slot_is_occupied(monkeypatch):
    store, pool = _setup(monkeypatch, 4)
    barrier = threading.Barrier(4)

    def query():
        with store._connect() as outer:
            barrier.wait(timeout=2)
            with store._connect() as inner:
                assert inner is outer
                return id(inner)

    with ThreadPoolExecutor(max_workers=4) as workers:
        connections = list(workers.map(lambda _: query(), range(4)))
    assert len(set(connections)) == 4, 'Connections must remain isolated between threads'
    assert pool.stats() == {'size': 4, 'idle': 4, 'max_size': 4}


def test_nested_failure_releases_scope_and_discards_connection(monkeypatch):
    store, pool = _setup(monkeypatch, 1)
    with pytest.raises(ValueError, match='query failed'):
        with store._connect() as outer:
            with store._connect():
                raise ValueError('query failed')
    assert outer.closed
    assert pool.stats()['size'] == 0
    with store._connect() as fresh:
        assert fresh is not outer
    assert pool.stats()['idle'] == 1
