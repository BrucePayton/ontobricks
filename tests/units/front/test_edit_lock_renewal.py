"""An active tab must not pile up lease heartbeats during a slow response."""
import json
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]


def test_renewal_is_single_flight_and_recovers_after_success_and_failure():
    script = r"""
const fs = require('fs'), vm = require('vm');
const listeners = {}, pending = [];
const document = {
  readyState: 'loading', hidden: false,
  addEventListener: (name, fn) => { listeners[name] = fn; },
  removeEventListener: () => {}, getElementById: () => null
};
let renewCalls = 0;
const sandbox = {
  document, window: {}, Date, console,
  setInterval: () => 1, clearInterval: () => {},
  fetch: async (path) => {
    if (path === '/domain/edit-lock') return {json: async () => ({success: true, mode: 'edit', lease_ttl_s: 900})};
    if (path === '/domain/edit-lock/renew') {
      renewCalls++;
      return new Promise((resolve, reject) => pending.push({resolve, reject}));
    }
    throw new Error('Unexpected request: '+path);
  }
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('src/front/static/global/js/edit-lock.js', 'utf8'), sandbox);
(async () => {
  await listeners.DOMContentLoaded();
  listeners.visibilitychange(); listeners.visibilitychange();
  const duringSlowRequest = renewCalls;
  pending[0].resolve({json: async () => ({success: true, renewed: true})});
  await new Promise(setImmediate);
  listeners.visibilitychange();
  const afterSuccess = renewCalls;
  pending[pending.length-1].reject(new Error('simulated network error'));
  await new Promise(setImmediate);
  listeners.visibilitychange();
  process.stdout.write(JSON.stringify({duringSlowRequest, afterSuccess, afterFailure: renewCalls}));
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
    result = subprocess.run(["node", "-e", script], cwd=ROOT, text=True, capture_output=True,
                            check=True, timeout=10)
    assert json.loads(result.stdout) == {"duringSlowRequest": 1, "afterSuccess": 2, "afterFailure": 3}
