"""Unit tests for the wake-proxy exclusive-load gate (vllm-wake-proxy).

GB10 unified memory fits one large vLLM at a time; the gate serializes wakes
so a second model cannot start loading while another is mid-load. The user's
manual Unload must release the gate (holder no longer running => not loading).
"""

import os
import sys
import types

import pytest

# wake_proxy.py imports yaml at module scope; use the app's venv if available.
_VENV = os.path.join(os.path.dirname(__file__), "..", "..",
                     "Project", "02_vllm-wake-proxy", ".venv", "lib")
if os.path.isdir(_VENV):
    for d in os.listdir(_VENV):
        sp = os.path.join(_VENV, d, "site-packages")
        if os.path.isdir(sp):
            sys.path.insert(0, sp)

import importlib.util  # noqa: E402

_SPEC_PATH = os.path.expanduser("~/Project/02_vllm-wake-proxy/wake_proxy.py")
_spec = importlib.util.spec_from_file_location("wake_proxy_under_test", _SPEC_PATH)
wp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wp)


@pytest.fixture(autouse=True)
def _fresh_gate():
    wp._LOAD_HOLDER = None
    yield
    wp._LOAD_HOLDER = None


def test_gate_is_exclusive():
    assert wp.try_begin_load(8000, "c-a") is None
    holder = wp.try_begin_load(8001, "c-b")
    assert holder is not None and holder["container"] == "c-a"
    # Re-claiming the SAME container is not blocked by the gate itself.
    wp.release_load("c-a")
    assert wp.try_begin_load(8001, "c-b") is None
    wp.release_load("c-b")
    assert wp._LOAD_HOLDER is None


def test_release_only_by_matching_container():
    assert wp.try_begin_load(8000, "c-a") is None
    wp.release_load("c-other")               # must not steal another's slot
    assert wp._LOAD_HOLDER is not None
    wp.release_load("c-a")
    assert wp._LOAD_HOLDER is None


def test_holder_not_loading_when_not_running(monkeypatch):
    monkeypatch.setattr(wp, "sample_docker",
                        lambda c: {"exists": True, "running": False, "exited": True, "exit_code": 1})
    assert wp.holder_is_loading({"port": 8000, "container": "c-a", "backend_port": 8100}) is False


def test_holder_not_loading_when_backend_answers(monkeypatch):
    """A running container whose /health answers 200 is LOADED, not loading:
    the gate must not be held by an idle running model forever."""
    monkeypatch.setattr(wp, "sample_docker",
                        lambda c: {"exists": True, "running": True, "exited": False, "exit_code": None})
    monkeypatch.setattr(wp, "sub", lambda *a, **k: (0, ""))  # curl /health 200
    assert wp.holder_health_answers({"port": 8000, "container": "c-a", "backend_port": 8100}) is True


def test_holder_loading_when_health_closed(monkeypatch):
    """Running but /health refuses (engine still initializing) = loading."""
    monkeypatch.setattr(wp, "sample_docker",
                        lambda c: {"exists": True, "running": True, "exited": False, "exit_code": None})
    monkeypatch.setattr(wp, "sub", lambda *a, **k: (7, ""))  # curl: failed to connect
    assert wp.holder_is_loading({"port": 8000, "container": "c-a", "backend_port": 8100}) is True
    assert wp.holder_health_answers({"port": 8000, "container": "c-a", "backend_port": 8100}) is False


def test_manual_unload_releases_the_gate(monkeypatch):
    """docker stop (monitor /api/unload) => holder sees 'not running' => gate
    frees on the next waiter round, so a manual Unload is enough to swap."""
    assert wp.try_begin_load(8000, "c-a") is None
    monkeypatch.setattr(wp, "sample_docker",
                        lambda c: {"exists": True, "running": False, "exited": True, "exit_code": 0})
    holder = wp.try_begin_load(8001, "c-b")
    assert holder is not None
    assert wp.holder_is_loading(holder) is False
    wp.release_load(holder["container"])
    assert wp.try_begin_load(8001, "c-b") is None  # waiter claims the freed gate
