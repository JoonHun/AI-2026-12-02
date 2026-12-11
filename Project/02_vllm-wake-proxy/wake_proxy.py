"""vLLM wake-proxy — transparent TCP proxy that auto-loads vLLM containers
on first client bytes.

Design:
  * One WakeProxy thread per configured server, binding the PUBLIC port
    (8000/8001/8002) and forwarding to the vLLM BACKEND port (8100/8101/8102).
  * Client bytes arrive while the backend is down → trigger ensure_container():
    - container exists  → docker start
    - container missing → launch script (bash ~/scripts/sync-*.sh)
    Hold the connection until /health returns 200, then pipe the request
    through.
  * Backend up → immediate raw pipe (SSE streams pass untouched).
  * No suppression: a model that is down gets woken on the next request.

This service is the ONLY component that wakes models. The dashboard
(vllm-monitor, port 5002) is read-only for container state and provides
manual Load/Unload buttons.
"""

import logging
import logging.handlers
import os
import re
import socket
import subprocess
import threading
import time
from typing import Optional

import yaml

from dead_model_backoff import DeadModelBackoff

APP_DIR = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

DEFAULTS = {
    "wake_timeout_sec": 600,
    "docker_timeout_sec": 30,
    "http_timeout_sec": 6,
    "dead_model_fail_threshold": 3,   # fix 7: N consecutive engine-death wakes...
    "dead_model_cooldown_sec": 600,   # ...then refuse auto-wake for K seconds
    "log_level": "INFO",
    "log_max_bytes": 1_048_576,
    "log_backup_count": 3,
    "servers": [
        {"port": 8000, "backend_port": 8100, "label": "qwen3.8-27b",
         "container": "vllm-spark-128gb-qwen38-27b",
         "launch": os.path.expanduser("~/scripts/sync-vllm-spark-128gb-qwen38-27b.sh")},
        {"port": 8001, "backend_port": 8102, "label": "qwen3.8-27b-fp8",
         "container": "vllm-spark-128gb-qwen38-fp8",
         "launch": os.path.expanduser("~/scripts/sync-vllm-spark-128gb-qwen38-fp8.sh")},
        {"port": 8002, "backend_port": 8101, "label": "gemma4-e4b",
         "container": "vllm-spark-128gb-gemma4-e4b",
         "launch": os.path.expanduser("~/scripts/sync-vllm-spark-128gb-gemma4-e4b.sh")},
    ],
}


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    path = os.path.join(APP_DIR, "config.yaml")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            user_cfg = yaml.safe_load(f) or {}
        cfg = _deep_merge(DEFAULTS, user_cfg)
    else:
        print(f"WARNING: {path} not found — using built-in defaults")
    if isinstance(user_cfg.get("servers"), list):
        cfg["servers"] = user_cfg["servers"]
    return cfg


CFG = load_config()
DOCKER_TO = int(CFG["docker_timeout_sec"])
HTTP_TO = float(CFG["http_timeout_sec"])

# ---------------------------------------------------------------------------
# Exclusive load (one model at a time)
# ---------------------------------------------------------------------------
# GB10 unified memory fits a single large model: two vLLM engines loading at
# once both die at engine init (observed 2026-12-05 17:13 — 8000/8001/8002 all
# loading→down). One process-wide gate serializes wakes. Waiters poll every 5s
# and re-check the gate AND their own backend every round, so:
#   * a user's manual Unload (vllm-monitor /api/unload → docker stop) frees the
#     gate and the waiter starts its own load within one poll round;
#   * a waiter's own model coming up by any other path (monitor Load button,
#     NVIDIA Sync) is adopted immediately without ever taking the gate.
# A waiter that waits longer than its wake_timeout gets a 503 naming the
# loading model (client-side watchdogs are covered by the SSE keep-alives the
# wake path already sends).

LOAD_LOCK = threading.Lock()          # guards _LOAD_HOLDER
_LOAD_HOLDER = None                   # {"port", "container", "since"} while a load is in flight


def try_begin_load(port: int, container: str) -> Optional[dict]:
    """Claim the load gate for (port, container). Returns None when free
    (caller MUST call release_load() when its load attempt ends), else the
    current holder's info."""
    global _LOAD_HOLDER
    with LOAD_LOCK:
        if _LOAD_HOLDER is not None:
            return dict(_LOAD_HOLDER)
        _LOAD_HOLDER = {"port": port, "container": container, "since": time.time()}
        return None


def release_load(container: str) -> None:
    global _LOAD_HOLDER
    with LOAD_LOCK:
        if _LOAD_HOLDER is not None and _LOAD_HOLDER["container"] == container:
            _LOAD_HOLDER = None


def holder_health_answers(holder: dict) -> bool:
    """True when the holder's backend /health answers 2xx — the model is LOADED.
    The gate must not be held by an already-loaded (idle) model: it releases
    so the next request forwards / another port may load."""
    docker = sample_docker(holder["container"])
    if not docker["running"]:
        return False
    try:
        code, _ = sub(["curl", "-fsS", "-m", "3",
                       f"http://127.0.0.1:{holder['backend_port']}/health"], timeout=6)
        return code == 0
    except Exception:  # noqa: BLE001 — a failed check must not wedge the gate
        return False


def holder_is_loading(holder: dict) -> bool:
    """True while the holder is mid-load: running but /health has not opened
    (vLLM keeps the container running through model load). A crashed, stopped,
    unloaded, or ALREADY-LOADED holder is not loading — the latter releases the
    gate so a finished load never blocks a queued port forever. (sample_docker's
    'missing' is a normal stopped state — launch scripts docker rm on exit.)"""
    docker = sample_docker(holder["container"])
    if not docker["running"]:
        return False
    try:
        code, _ = sub(["curl", "-fsS", "-m", "3",
                       f"http://127.0.0.1:{holder['backend_port']}/health"], timeout=6)
        # exit 22 = answered but non-2xx: engine still initializing.
        return code in (7, 22, 28)
    except Exception:  # noqa: BLE001 — a failed check must not wedge the gate
        return False

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

_log = logging.getLogger("vllm-wake-proxy")
_log.setLevel(getattr(logging, str(CFG["log_level"]).upper(), logging.INFO))
_handler = logging.handlers.RotatingFileHandler(
    os.path.join(APP_DIR, "wake.log"),
    maxBytes=CFG["log_max_bytes"],
    backupCount=CFG["log_backup_count"],
    encoding="utf-8",
)
_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s: %(message)s"))
_log.addHandler(_handler)


def _dead_model_is_exited_with_error(container: str) -> bool:
    """docker inspect says the container's last run ended Exit(1..) — engine death.

    Exit(0) is a graceful stop (vLLM usage/arg errors, or the NVIDIA Sync
    script cleanup) and 'missing' is the usual post-unload state; neither is
    OOM-style engine death, so neither counts toward the dead-model cooldown.
    """
    d = sample_docker(container)
    return bool(d.get("exited") and d.get("exit_code"))


# One backoff shared by all WakeProxy threads (containers are per-server
# anyway). Threshold/cooldown are config-tunable (fix 7: a client pinging a
# port whose model OOMs on startup re-launched it every ~10 minutes all
# evening; N consecutive engine deaths now open a cooldown instead).
BACKOFF = DeadModelBackoff(
    fail_threshold=int(CFG.get("dead_model_fail_threshold", 3)),
    cooldown_sec=float(CFG.get("dead_model_cooldown_sec", 600)),
    is_exited_with_error=_dead_model_is_exited_with_error,
)


def sub(cmd: list, timeout: float = DOCKER_TO) -> tuple[int, str]:
    """Run a command, never raise; return (exit_code, stdout)."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip()
    except Exception as e:  # noqa: BLE001
        return 1, f"error: {e}"


# ---------------------------------------------------------------------------
# Docker state
# ---------------------------------------------------------------------------

def sample_docker(container: str) -> dict:
    """Return {"exists": bool, "running": bool, "exited": bool, "exit_code": int|None}."""
    out = {"exists": False, "running": False, "exited": False, "exit_code": None}
    code, body = sub(["docker", "inspect", container], timeout=5)
    if code != 0:
        out["error"] = "not found" if "No such object" in body else (body[:120] or "inspect failed")
        return out
    out["exists"] = True
    try:
        import json
        info = json.loads(body)[0]
        st = info.get("State", {})
        out["running"] = st.get("Running", False)
        out["exited"] = st.get("ExitCode") is not None and not st.get("Running", False)
        out["exit_code"] = st.get("ExitCode")
    except Exception as e:  # noqa: BLE001
        out["error"] = str(e)[:120]
    return out


def ensure_container(srv: dict) -> tuple[int, str]:
    """Ensure the container for this server is running.

    - running        → (0, "already running")
    - exists         → docker start
    - missing + launch script → Popen(bash script)
    """
    docker = sample_docker(srv["container"])
    if docker["running"]:
        return 0, "already running"
    if docker["exists"]:
        return sub(["docker", "start", srv["container"]], timeout=DOCKER_TO)
    launch = srv.get("launch", "")
    if not launch:
        return 1, "container missing and no launch script configured"
    script = os.path.expanduser(launch)
    if not os.path.exists(script):
        return 1, f"launch script not found: {script}"
    # Guard: another instance of the same script already creating the
    # container (e.g. the NVIDIA Sync app or a previous start) → don't race.
    code, _ = sub(["pgrep", "-f", script], timeout=5)
    if code == 0:
        return 1, "launch script already running (container being created)"
    try:
        subprocess.Popen(["bash", script], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:  # noqa: BLE001
        return 1, str(e)
    return 0, "launch script started (model loading in background)"


# ---------------------------------------------------------------------------
# Wake proxy
# ---------------------------------------------------------------------------

class WakeProxy(threading.Thread):
    """Transparent TCP wake-proxy: public port → vLLM backend port.

    Client bytes arrive while the backend is down → trigger the launch
    script (ensure_container, one wake per port at a time), hold the
    connection until /health is OK, then pipe the request through.
    Backend up → immediate raw pipe (SSE streams pass untouched).
    """

    def __init__(self, srv: dict, name: str):
        super().__init__(daemon=True, name=name)
        self.srv = srv
        self.public_port = srv["port"]
        self.backend = f"127.0.0.1:{srv.get('backend_port', srv['port'])}"
        self.wake_lock = threading.Lock()

    def _log_wake_source(self, first: bytes, addr) -> None:
        """One INFO line per real wake: source IP + method + path (fix 7 follow-up).

        The 2026-12-05/06 mystery — a stopped vLLM woken every ~10 minutes and
        at every Desktop open — left no trace anywhere because the proxy only
        logged on success. Bodies are never logged; only the request line and
        the caller's Host header are, which is what pinpoints the caller.
        """
        head = first[:1024].split(b"\r\n", 1)[0][:160].decode("latin-1", "replace")
        host = b""
        for line in first.split(b"\r\n")[1:12]:
            if line.lower().startswith(b"host:"):
                host = line[:120]
                break
        _log.info("proxy %s: WAKE request from %s: %s%s",
                  self.public_port, addr[0], head,
                  f" [{host.decode('latin-1', 'replace')}]" if host else "")

    def _backend_ready(self) -> bool:
        import requests
        try:
            r = requests.get(f"http://{self.backend}/health", timeout=3)
            return r.status_code == 200
        except Exception:
            return False

    def _connect_backend(self):
        host, port = self.backend.rsplit(":", 1)
        last = None
        for _ in range(10):
            try:
                s = socket.create_connection((host, int(port)), timeout=5)
                s.settimeout(None)
                return s
            except OSError as e:
                last = e
                time.sleep(0.5)
        _log.warning("proxy %s: backend connect failed: %s", self.public_port, last)
        return None

    @staticmethod
    def _pump(src, dst):
        try:
            while True:
                data = src.recv(65536)
                if not data:
                    break
                dst.sendall(data)
        except OSError:
            pass
        finally:
            for s in (src, dst):
                try:
                    s.shutdown(socket.SHUT_RD)
                except OSError:
                    pass

    def _pipe(self, client, backend, first):
        try:
            backend.sendall(first)
        except OSError:
            pass
        t = threading.Thread(target=self._pump, args=(backend, client),
                             daemon=True, name=f"proxy{self.public_port}-up")
        t.start()
        self._pump(client, backend)
        t.join()
        for s in (client, backend):
            try:
                s.close()
            except OSError:
                pass

    @staticmethod
    def _send_503(client, msg):
        body = f"model not available: {msg}".encode()
        try:
            client.sendall(
                b"HTTP/1.1 503 Service Unavailable\r\n"
                b"Content-Type: text/plain\r\nConnection: close\r\n"
                + f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
            client.close()
        except OSError:
            pass

    @staticmethod
    def _is_ollama_native_probe(first: bytes) -> bool:
        """True if the first chunk is an Ollama-native metadata POST.

        2026-12-06 lesson (fix 9): Hermes Desktop's model-catalog resolver
        (hermes_cli/models_local.py::ollama_model_supports_thinking and
        agent/model_metadata.py::_ollama_show) probes every configured local
        provider with ``POST /api/show {"name": ...}`` to resolve thinking/
        context capabilities. Those POSTs carry no inference traffic but
        slip past the GET-only probe rule above, so every 300s re-probe of a
        stopped provider woke its container (monitor launch → OOM → 10-min
        wake loop). vLLM cannot answer Ollama-native paths anyway, so they
        must never wake — same contract as GET probes.
        """
        head = first.split(b"\r\n\r\n", 1)[0].lower()
        if not head.startswith(b"post "):
            return False
        path = head.split(b" ", 2)[1] if b" " in head else b""
        return path in (b"/api/show", b"/api/tags", b"/api/version",
                        b"/api/generate", b"/api/chat") and b"prompt" not in first.lower()

    @staticmethod
    def _is_probe(first: bytes) -> bool:
        """True if the first chunk is a *read-only* probe (GET/HEAD only).

        2026-12-06 lesson: Hermes (gateway resolver and Desktop) probes model
        endpoints with GETs (`/version`, `/api/tags`, `/v1/props`,
        `/v1/models`, ...) — the same sequence llama-monitor's probe uses —
        and byteful GETs woke stopped models behind this proxy. Probes carry
        no inference traffic, so they must never trigger a container start.
        The header block can arrive split from the body, so only the header
        section (up to the blank line) is inspected.
        """
        head = first.split(b"\r\n\r\n", 1)[0].lower()
        if head.startswith(b"post ") or head.startswith(b"put ") \
                or head.startswith(b"patch "):
            return False
        if not (head.startswith(b"get ") or head.startswith(b"head ")):
            return False
        # A pipelined write behind this GET is still real traffic — keep it
        # wake-capable (a plain POST body always rides in the very first recv).
        # Scan the WHOLE first chunk, not just the header block: the pipelined
        # request line usually sits past the first blank line.
        return not any(m in first.lower() for m in
                       (b"\npost ", b"\nput ", b"\npatch ", b"\ndelete "))

    def _handle(self, client, addr):
        # read the first chunk: wake only on REAL traffic, not bare connects
        client.settimeout(10)
        try:
            first = client.recv(65536)
        except (socket.timeout, OSError):
            first = b""
        if not first:
            try:
                client.close()
            except OSError:
                pass
            return
        client.settimeout(None)

        if self._backend_ready():
            backend = self._connect_backend()
            if backend is None:
                self._send_503(client, "backend connect failed")
            else:
                self._pipe(client, backend, first)
            return

        # Probe (GET/HEAD, or an Ollama-native metadata POST) while the
        # backend is DOWN → never wake. Probes are how Hermes/Desktop resolve
        # models they did not select (fix-8 log proved `GET /version /api/tags
        # /v1/props /v1/models` relaunched the wrong model behind the user's
        # back; fix 9 added POST /api/show — Desktop's Ollama-native
        # capability probe for a stopped provider); the client treats a fast
        # 503 as "model not available", exactly like llama-monitor's GET-safe
        # rule.
        if self._is_probe(first) or self._is_ollama_native_probe(first):
            _log.info("proxy %s: probe DROPPED from %s — read-only probe "
                      "while stopped, no wake: %s", self.public_port, addr[0],
                      first[:1024].split(b"\r\n", 1)[0][:120]
                      .decode("latin-1", "replace"))
            self._send_503(client, "model not loaded; GET probes never wake — "
                                   "press Start on the monitor (5002)")
            return

        # backend down → wake (one at a time per port; others queue here)
        t_wake = time.time()
        timeout = float(CFG.get("wake_timeout_sec", 600))
        is_sse = b"data:" in first or b"stream" in first.lower()
        self._log_wake_source(first, addr)

        # Dead-model backoff (fix 7): after N consecutive engine-death loads,
        # stop re-launching for a cooldown instead of looping OOM wakes every
        # time a client pings this port. Manual monitor Start clears it.
        remaining = BACKOFF.blocked(self.srv["container"])
        if remaining is not None:
            _log.info("proxy %s: wake REFUSED for %s — dead-model cooldown "
                      "%.0fs left (%d consecutive engine deaths)",
                      self.public_port, self.srv["container"], remaining,
                      BACKOFF._fails.get(self.srv["container"], 0))
            self._send_503(
                client, f"{self.srv['container']} keeps dying on startup; "
                        f"auto-wake paused for {remaining:.0f}s — press Start "
                        f"on the monitor (5002) to try again now")
            return

        with self.wake_lock:
            # Exclusive load (GB10 fits one model): while ANOTHER container is
            # mid-load, queue here instead of launching a second engine that
            # would OOM both. Adopt immediately if our own backend comes up by
            # any other path; re-check every round so a manual Unload of the
            # holder releases us within one poll. Bounded by the same wake
            # timeout the load itself gets.
            waited = 0.0
            while waited < timeout:
                holder = try_begin_load(self.public_port, self.srv["container"])
                if holder is None:
                    break
                if self._backend_ready():          # someone else started us
                    release_load(self.srv["container"])
                    holder = None
                    break
                if not holder_is_loading(holder):  # crashed/stopped/unloaded/loaded holder
                    release_load(holder["container"])
                    continue
                _log.info("proxy %s: waiting for %s (port %s) to finish loading "
                          "before waking %s", self.public_port, holder["container"],
                          holder["port"], self.srv["container"])
                for _ in range(10):                # ~5s, keep-alives meanwhile
                    if is_sse:
                        try:
                            client.sendall(b": keep-alive - another model loading\r\n\r\n")
                        except OSError:
                            release_load(holder["container"])
                            return
                    time.sleep(0.5)
                waited += 5.0
            else:
                self._send_503(
                    client, f"another model is loading "
                            f"({holder['container']} on port {holder['port']}); "
                            f"unload it on the monitor (5002) to load this one")
                return

            try:
                # Re-check under the lock: a parallel wake may have opened a
                # cooldown while we were queued behind the load gate.
                remaining = BACKOFF.blocked(self.srv["container"])
                if remaining is not None:
                    self._send_503(
                        client, f"{self.srv['container']} keeps dying on startup; "
                                f"auto-wake paused for {remaining:.0f}s — press Start "
                                f"on the monitor (5002) to try again now")
                    return
                code, msg = ensure_container(self.srv)
                if code != 0:
                    self._send_503(client, msg)
                    return
                deadline = time.time() + timeout
                ready = False
                # Send SSE keep-alive comments so the upstream client's
                # stream-stale watchdog doesn't fire while the model loads.
                while time.time() < deadline:
                    if self._backend_ready():
                        ready = True
                        break
                    if is_sse:
                        try:
                            client.sendall(b": keep-alive - model loading\r\n\r\n")
                        except OSError:
                            return
                    time.sleep(2)
                if not ready:
                    n = BACKOFF.note_failure(self.srv["container"])
                    _log.warning("proxy %s: wake FAILED for %s — engine never "
                                 "reached /health (%d consecutive engine deaths)",
                                 self.public_port, self.srv["container"], n)
                    self._send_503(client, f"model load timed out ({timeout:.0f}s)")
                    return
                BACKOFF.note_loaded(self.srv["container"])
                _log.info("proxy %s: wake from %s OK (%.1fs) → forwarding",
                          self.public_port, addr[0], time.time() - t_wake)
            finally:
                release_load(self.srv["container"])
        backend = self._connect_backend()
        if backend is None:
            self._send_503(client, "backend connect failed after wake")
        else:
            self._pipe(client, backend, first)

    def run(self):
        if int(self.srv.get("backend_port") or 0) == self.public_port:
            _log.warning("proxy %s: no separate backend_port — passive "
                         "(backend owns the public port)", self.public_port)
            return
        # retry the bind: a legacy container may still own the port;
        # once it is released (migration), the proxy takes over.
        while True:
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind(("0.0.0.0", self.public_port))
                sock.listen(64)
                break
            except OSError as e:
                _log.warning("proxy %s: bind failed (%s) — passive, retrying in 30s",
                             self.public_port, e)
                time.sleep(30)
        _log.info("wake proxy: :%s → %s (wakes container on first bytes)",
                  self.public_port, self.backend)
        while True:
            try:
                client, addr = sock.accept()
            except OSError:
                break
            threading.Thread(target=self._handle, args=(client, addr),
                             daemon=True,
                             name=f"proxy{self.public_port}-{addr[0]}").start()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    import requests  # noqa: F401 — ensure requests is available early
    _log.info("starting vllm-wake-proxy (%d servers: %s)",
              len(CFG["servers"]),
              [s["port"] for s in CFG["servers"]])
    for srv in CFG["servers"]:
        WakeProxy(srv, f" wakeproxy-{srv['port']}").start()
    # keep the main thread alive
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        _log.info("vllm-wake-proxy: shutting down")


if __name__ == "__main__":
    main()
