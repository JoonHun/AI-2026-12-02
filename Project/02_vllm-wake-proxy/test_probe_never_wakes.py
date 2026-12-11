"""Fix 9 tests — GET probes must never wake a stopped model (2026-12-06).

The fix-8 wake log proved the ~10-min relaunch loop was Hermes/Desktop
sending GET probes (`/version`, `/api/tags`, `/v1/props`, `/v1/models`) to
front ports whose containers were stopped. The proxy wakes on any first
bytes; these tests pin the new rule: read-only requests while the backend
is down are answered 503 and never start a container.
"""
import os
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
_VENV = os.path.join(_HERE, "..", "03_vllm-monitor", ".venv", "lib")
for _d in (os.listdir(_VENV) if os.path.isdir(_VENV) else []):
    _sp = os.path.join(_VENV, _d, "site-packages")
    if os.path.isdir(_sp):
        sys.path.insert(0, _sp)

import importlib.util  # noqa: E402

_SPEC_PATH = os.path.join(_HERE, "wake_proxy.py")
_spec = importlib.util.spec_from_file_location("wake_proxy_probe_test", _SPEC_PATH)
wp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wp)


# ---------------------------------------------------------------- _is_probe

def test_get_is_probe():
    assert wp.WakeProxy._is_probe(b"GET /v1/models HTTP/1.1\r\nHost: x\r\n\r\n")


def test_head_is_probe():
    assert wp.WakeProxy._is_probe(b"HEAD /health HTTP/1.1\r\n\r\n")


def test_post_is_not_probe():
    assert not wp.WakeProxy._is_probe(
        b'POST /v1/chat/completions HTTP/1.1\r\nContent-Type: application/json\r\n'
        b'\r\n{"model":"x","messages":[]}')


def test_get_with_pipelined_write_is_not_probe():
    # a pipelined/100-continue write stays wake-capable
    assert not wp.WakeProxy._is_probe(
        b"GET /x HTTP/1.1\r\nHost: y\r\n\r\nPOST /y HTTP/1.1\r\n\r\n{}")


def test_garbage_bytes_is_not_probe():
    assert not wp.WakeProxy._is_probe(b"\x16\x03\x01\x00\x10")


# ------------------------------------------- _is_ollama_native_probe (fix 9)

def test_ollama_show_post_is_native_probe():
    # Desktop capability probe — must NOT wake (2026-12-06 wake.log proof)
    assert wp.WakeProxy._is_ollama_native_probe(
        b'POST /api/show HTTP/1.1\r\nHost: 192.168.219.115:8000\r\n'
        b'Content-Type: application/json\r\n\r\n{"name":"nvidia/Qwen3.8-27B-NVFP4"}')


def test_ollama_tags_post_is_native_probe():
    assert wp.WakeProxy._is_ollama_native_probe(
        b"POST /api/tags HTTP/1.1\r\n\r\n{}")


def test_ollama_generate_without_prompt_is_native_probe():
    # /api/generate or /api/chat with no "prompt" field is metadata chatter
    assert wp.WakeProxy._is_ollama_native_probe(
        b'POST /api/generate HTTP/1.1\r\n\r\n{"model":"x"}')


def test_ollama_generate_with_prompt_is_NOT_probe():
    # a real Ollama generation call must stay wake-capable
    assert not wp.WakeProxy._is_ollama_native_probe(
        b'POST /api/generate HTTP/1.1\r\n\r\n{"model":"x","prompt":"hello"}')


def test_openai_chat_post_is_NOT_native_probe():
    assert not wp.WakeProxy._is_ollama_native_probe(
        b'POST /v1/chat/completions HTTP/1.1\r\nContent-Type: application/json\r\n'
        b'\r\n{"model":"x","messages":[]}')


def test_openai_chat_post_with_the_word_prompt_in_body_is_NOT_native_probe():
    # even if the body contains "prompt", the path is OpenAI-compat, not Ollama
    assert not wp.WakeProxy._is_ollama_native_probe(
        b'POST /v1/chat/completions HTTP/1.1\r\n\r\n'
        b'{"model":"x","messages":[{"content":"prompt me"}]}')


# ------------------------------------------------------- _handle (no wake)

class _Sock:
    def __init__(self, first: bytes):
        self.first = first
        self.sent = b""
        self.closed = False
        self.timeout = None

    def settimeout(self, t):
        self.timeout = t

    def recv(self, n):
        data, self.first = self.first, b""
        return data

    def sendall(self, data):
        self.sent += data

    def close(self):
        self.closed = True

    def shutdown(self, *a):
        pass


def _proxy(monkeypatch, ready: bool):
    p = wp.WakeProxy.__new__(wp.WakeProxy)
    p.srv = {"port": 8000, "backend_port": 8100, "container": "ghost"}
    p.public_port = 8000
    p.backend = "127.0.0.1:8100"
    import threading
    p.wake_lock = threading.Lock()
    monkeypatch.setattr(p, "_backend_ready", lambda: ready)
    started = []
    monkeypatch.setattr(wp, "ensure_container",
                        lambda srv: started.append(srv) or (0, "ok"))
    monkeypatch.setattr(wp.BACKOFF, "blocked", lambda c: None)
    return p, started


def test_get_on_stopped_never_starts_container(monkeypatch):
    p, started = _proxy(monkeypatch, ready=False)
    s = _Sock(b"GET /version HTTP/1.1\r\nHost: 127.0.0.1:8000\r\n\r\n")
    p._handle(s, ("127.0.0.1", 55555))
    assert started == []                      # no container start
    assert s.sent.startswith(b"HTTP/1.1 503")  # fast, explicit refusal
    assert s.closed


def test_head_on_stopped_never_starts_container(monkeypatch):
    p, started = _proxy(monkeypatch, ready=False)
    s = _Sock(b"HEAD /health HTTP/1.1\r\n\r\n")
    p._handle(s, ("127.0.0.1", 55555))
    assert started == []
    assert s.sent.startswith(b"HTTP/1.1 503")


def test_post_on_stopped_still_wakes(monkeypatch):
    p, started = _proxy(monkeypatch, ready=False)
    # after ensure_container "succeeds" the readiness poll must see ready,
    # otherwise the loop waits the whole wake timeout — force ready on poll.
    calls = {"n": 0}

    def ready():
        calls["n"] += 1
        return calls["n"] > 1        # first check (top of _handle) is False
    monkeypatch.setattr(p, "_backend_ready", ready)
    body = (b'POST /v1/chat/completions HTTP/1.1\r\nContent-Type: application/json'
            b'\r\n\r\n{"model":"x"}')
    s = _Sock(body)
    p._handle(s, ("192.168.219.108", 55555))
    assert len(started) == 1                    # real traffic still wakes


def test_get_on_running_pipes_to_backend(monkeypatch):
    p, started = _proxy(monkeypatch, ready=True)
    sent = []

    class _B(_Sock):
        def sendall(self, data):
            sent.append(data)

    b = _B(b"")
    monkeypatch.setattr(p, "_connect_backend", lambda: b)
    s = _Sock(b"GET /v1/models HTTP/1.1\r\n\r\n")
    p._pipe = lambda c, bk, f: sent.append(("piped", f))
    p._handle(s, ("127.0.0.1", 55555))
    assert ("piped", b"GET /v1/models HTTP/1.1\r\n\r\n") in sent  # up = normal path
