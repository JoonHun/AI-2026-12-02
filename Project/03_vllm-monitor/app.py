"""vLLM-monitor — LAN status dashboard for vLLM containers on AI TOP Atom.

Design (adapted from llama-monitor, services/llama-monitor):
  * A background sampler thread samples system metrics (nvidia-smi / /proc)
    every N seconds and keeps a ring buffer for the trend chart, so API
    calls never block on slow subprocesses and the UI shows last-known
    values with a "stale" flag instead of silently freezing.
  * A second scanner thread polls each vLLM container:
      - Every x seconds (5s): docker inspect + /metrics
      - Every 2x seconds (10s): + /health + /v1/models
    Live t/s is the delta of token counters between metrics polls (5s window).
  * **Multi-server**: config.yaml `servers[]` lists each vLLM container.
    1 port = 1 model, so the UI renders ONE card per server.
  * **Profile info**: a third thread watches Hermes profile configs
    (~/.hermes/config.yaml + ~/.hermes/profiles/*/config.yaml) and shows
    which model/server each profile maps to.

NOTE: Model wake (auto-load on chat start) is handled by a separate
service: vllm-wake-proxy (port 8000/8001/8002 → 8100/8101/8102).
This service is read-only for container state and provides manual
Load/Unload buttons.

Endpoints (llama-monitor contract preserved + additions marked NEW):
  GET  /                       → dashboard HTML
  GET  /api/servers            → list of per-server samples (1 entry per card)
  GET  /api/status             → latest system sample (CPU/GPU/RAM/Storage)
  GET  /api/history            → ring buffer for the trend chart
  GET  /api/health             → liveness probe
  POST /api/unload             → docker stop <container>
  POST /api/start              → docker start <container>            (NEW)
  POST /api/speed-test         → REAL inference test (chat completions, wall-clock tps)
  GET/POST /api/external-fan   → ESP32 fan report / dashboard read
  GET  /api/external-fan/temp  → temperature source for the ESP32 fan controller
  GET  /api/profiles           → hermes profiles + server mapping    (NEW)
"""

import logging
import logging.handlers
import os
import re
import threading
import time
import datetime
import subprocess
from collections import deque

import requests
import yaml
from flask import Flask, jsonify, render_template, request
from waitress import serve

APP_DIR = os.path.dirname(os.path.abspath(__file__))
# Wake-proxy state (fix 7: /api/start clears the dead-model backoff marker).
WAKE_PROXY_STATE_DIR = os.path.join(os.path.dirname(APP_DIR),
                                    "02_vllm-wake-proxy", "state")

# Auto-load suppression: one file per port (state/suppress_<port>), written by
# /api/unload. Contains the manual-unload epoch. The profiles loop skips
# auto-starting a suppressed server until the referencing profile config's
# mtime becomes newer than the suppress time, or /api/start clears it.
# File-based so the intent survives monitor restarts.

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

DEFAULTS = {
    "host": "0.0.0.0",
    "port": 5002,
    "sample_interval_sec": 2,
    "history_points": 1800,
    "http_timeout_sec": 6,
    "gpu_cmd_timeout_sec": 6,
    "docker_timeout_sec": 30,
    "log_level": "INFO",
    "log_max_bytes": 1_048_576,
    "log_backup_count": 3,
    "live_token_poll_sec": 5,
    "profile_poll_sec": 5,
    "hang_threshold_sec": 30,
    "stale_threshold_sec": 8,
    "auto_load": False,   # chat-start wake goes through the proxy, not mtime
    "hermes_home": os.path.expanduser("~/.hermes"),
    "speed_test": {
        "enabled": True,
        "max_tokens": 128,
        "timeout_sec": 180,
        "secret": "",
    },
    "servers": [
        {"port": 8000, "backend_port": 8100, "label": "qwen3.8-27b",
         "model": "nvidia/Qwen3.8-27B-NVFP4",
         "container": "vllm-spark-128gb-qwen38-27b",
         "launch": os.path.expanduser("~/scripts/sync-vllm-spark-128gb-qwen38-27b.sh")},
        {"port": 8001, "backend_port": 8101, "label": "gemma4-e4b",
         "model": "google/gemma-4-E4B-it",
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
    # servers is a list — deep-merge must not merge two lists element-wise.
    if isinstance(user_cfg.get("servers"), list):
        cfg["servers"] = user_cfg["servers"]
    return cfg


CFG = load_config()
HTTP_TO = CFG["http_timeout_sec"]
GPU_TO = CFG["gpu_cmd_timeout_sec"]
DOCKER_TO = int(CFG["docker_timeout_sec"])
STALE_S = int(CFG["stale_threshold_sec"])
HANG_S = int(CFG["hang_threshold_sec"])

# ---------------------------------------------------------------------------
# Logging (rotating)
# ---------------------------------------------------------------------------

_log = logging.getLogger("vllm-monitor")
_log.setLevel(getattr(logging, str(CFG["log_level"]).upper(), logging.INFO))
_handler = logging.handlers.RotatingFileHandler(
    os.path.join(APP_DIR, "app.log"),
    maxBytes=CFG["log_max_bytes"],
    backupCount=CFG["log_backup_count"],
    encoding="utf-8",
)
_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s: %(message)s"))
_log.addHandler(_handler)

app = Flask(__name__, template_folder=os.path.join(APP_DIR, "templates"))


def sub(cmd: list, timeout: float = GPU_TO) -> tuple[int, str]:
    """Run a command, never raise; return (exit_code, stdout)."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip()
    except Exception as e:  # noqa: BLE001 — sampler must survive anything
        return 1, f"error: {e}"


def _num(x):
    """'93' → 93.0; '[N/A]' / '' → None."""
    if x is None:
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", str(x).replace(",", ""))
    return float(m.group()) if m else None


# ---------------------------------------------------------------------------
# System collectors (GB10 / unified-memory aware) — reused from llama-monitor
# ---------------------------------------------------------------------------

def sample_gpu() -> dict:
    """GPU util/temp/power + per-process VRAM + unified RAM pool."""
    out = {
        "available": False, "name": None, "util_pct": None, "temp_c": None,
        "power_w": None, "processes": [], "vram_proc_mib": None,
        "ram": {"total_gb": None, "available_gb": None, "used_gb": None},
    }
    code, name = sub(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"])
    out["name"] = name.splitlines()[0].strip() if code == 0 and name else None
    code, csvline = sub([
        "nvidia-smi",
        "--query-gpu=utilization.gpu,temperature.gpu,power.draw",
        "--format=csv,noheader,nounits",
    ])
    if code == 0 and csvline:
        util_s, temp_s, power_s = [p.strip() for p in csvline.split(",")[:3]]
        out["available"] = True
        out["util_pct"] = _num(util_s)
        out["temp_c"] = _num(temp_s)
        out["power_w"] = _num(power_s)

    code, apps = sub([
        "nvidia-smi",
        "--query-compute-apps=pid,process_name,used_memory",
        "--format=csv,noheader",
    ])
    if code == 0 and apps:
        for line in apps.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 3:
                mem = _num(parts[2])
                out["processes"].append({
                    "pid": int(_num(parts[0]) or 0),
                    "name": parts[1].rsplit("/", 1)[-1],
                    "mem_mib": int(mem) if mem is not None else 0,
                })
        if out["processes"]:
            out["vram_proc_mib"] = sum(p["mem_mib"] for p in out["processes"])

    # Unified memory pool (the "real" VRAM ceiling on GB10)
    try:
        info = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                m = re.match(r"(MemTotal|MemAvailable):\s+(\d+) kB", line)
                if m:
                    info[m.group(1)] = int(m.group(2))
        if "MemTotal" in info and "MemAvailable" in info:
            # meminfo "kB" is really KiB (1024 B). Convert to decimal GB (1000^3):
            # bytes = kB * 1024 ; GB = bytes / 1000^3
            total = info["MemTotal"] * 1024 / 1000**3
            avail = info["MemAvailable"] * 1024 / 1000**3
            out["ram"] = {"total_gb": round(total, 2),
                          "available_gb": round(avail, 2),
                          "used_gb": round(total - avail, 2)}
    except Exception as e:  # noqa: BLE001
        _log.warning("meminfo read failed: %s", e)
    return out


_PREV_CPU = {"idle": None, "total": None, "ts": 0.0}


def _read_cpu_totals():
    with open("/proc/stat", "r", encoding="utf-8") as f:
        line = f.readline()
    parts = line.split()
    if not parts or parts[0] != "cpu":
        return None
    vals = [int(x) for x in parts[1:]]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    return idle, sum(vals)


def sample_cpu() -> dict:
    """CPU util % (delta of /proc/stat), hottest acpitz zone, core count."""
    out = {"util_pct": None, "temp_c": None, "power_w": None,
           "power_note": "N/A (power sensor not exposed)", "cores": os.cpu_count()}
    try:
        sample = _read_cpu_totals()
        if sample:
            idle, total = sample
            now = time.time()
            p = _PREV_CPU
            if p["total"] is not None and total > p["total"] and now > p["ts"]:
                d_idle, d_total = idle - p["idle"], total - p["total"]
                if d_total > 0:
                    out["util_pct"] = round(max(0.0, min(100.0, 100.0 * (1 - d_idle / d_total)), 1))
            p["idle"], p["total"], p["ts"] = idle, total, now
    except Exception as e:  # noqa: BLE001
        _log.warning("cpu util read failed: %s", e)
    try:
        import glob
        best = None
        for z in glob.glob("/sys/class/thermal/thermal_zone*"):
            try:
                with open(z + "/type", "r", encoding="utf-8") as f:
                    if "acpitz" not in f.read():
                        continue
                with open(z + "/temp", "r", encoding="utf-8") as f:
                    t = int(f.read().strip())
                if best is None or t > best:
                    best = t
            except Exception:  # noqa: BLE001
                continue
        if best is not None:
            out["temp_c"] = round(best / 1000.0, 1)
    except Exception as e:  # noqa: BLE001
        _log.warning("thermal zone read failed: %s", e)
    return out


def sample_storage() -> dict:
    """Disk usage for real filesystems (filters virtual/FUSE mounts)."""
    try:
        import shutil
        mounts = {}
        with open("/proc/mounts", "r", encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) < 2:
                    continue
                fs, dev = parts[1], parts[0]
                if fs.startswith("/proc") or fs.startswith("/sys") or fs.startswith("--"):
                    continue
                if "snap" in fs or "loop" in dev or "tmpfs" in dev:
                    continue
                if "efivar" in fs or "udev" in dev or "devpts" in dev or "hugetlb" in dev:
                    continue
                if "mqueue" in dev or "sunrpc" in dev or "rpc_pipe" in fs:
                    continue
                if "fuse" in dev or "fuse" in fs or "gvfs" in dev or "portal" in dev or "fusectl" in dev:
                    continue
                if dev not in mounts:
                    mounts[dev] = fs
        out = []
        for dev, fs in sorted(mounts.items()):
            try:
                usage = shutil.disk_usage(fs)   # per-mount tolerant: skip on error
            except Exception:  # noqa: BLE001
                continue
            out.append({"device": dev, "mount": fs,
                        "total_gb": round(usage.total / (1000 ** 3), 2),
                        "used_gb": round(usage.used / (1000 ** 3), 2),
                        "free_gb": round(usage.free / (1000 ** 3), 2)})
        return out
    except Exception as e:  # noqa: BLE001
        _log.warning("storage sampling failed: %s", e)
        return []


# ---------------------------------------------------------------------------
# vLLM /metrics parser (vLLM 0.31 — `vllm:` COLON prefix, verified live)
# ---------------------------------------------------------------------------

# Metric lines look like:
#   vllm:num_requests_running{engine="0",model_name="..."} 0.0
RE_METRIC = re.compile(r"^vllm:([a-z_]+)\{[^}]*\}\s+([0-9eE.+-]+)\s*$")

# Counters we track per poll (lifetime accumulators — deltas give live rates).
_METRIC_KEYS = {
    "num_requests_running": "running",
    "num_requests_waiting": "waiting",
    "kv_cache_usage_perc": "kv_pct",
    "generation_tokens_total": "gen",
    "prompt_tokens_total": "prompt",
    "spec_decode_num_accepted_tokens_total": "spec_acc",
    "spec_decode_num_draft_tokens_total": "spec_draft",
    "prefix_cache_hits_total": "pc_hits",
    "prefix_cache_queries_total": "pc_queries",
    "num_preemptions_total": "preemptions",
    "request_success_total": "success",
    "time_to_first_token_seconds_sum": "ttft_sum",
    "time_to_first_token_seconds_count": "ttft_cnt",
    "inter_token_latency_seconds_sum": "itl_sum",
    "inter_token_latency_seconds_count": "itl_cnt",
}


def parse_metrics(text: str) -> dict:
    """Parse Prometheus text → flat dict (None for missing families)."""
    out = {k: None for k in _METRIC_KEYS.values()}
    for line in text.splitlines():
        if not line.startswith("vllm:"):
            continue
        m = RE_METRIC.match(line)
        if not m:
            continue
        key = _METRIC_KEYS.get(m.group(1))
        if key is None:
            continue
        try:
            out[key] = float(m.group(2))
        except ValueError:
            continue
    return out


# ---------------------------------------------------------------------------
# Docker container state
# ---------------------------------------------------------------------------

def sample_docker(container: str) -> dict:
    """docker inspect → {exists, running, exited, exit_code}."""
    out = {"exists": False, "running": False, "exited": False,
           "exit_code": None, "error": None}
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


# ---------------------------------------------------------------------------
# KV cache total size (GiB) — vLLM only exposes usage as a fraction
# (vllm:kv_cache_usage_perc). The absolute total comes from the one-off
# startup log line "Available KV cache memory: 40.44 GiB", parsed once per
# container start (cached by State.StartedAt). Config `kv_cache_gib`
# overrides auto-detection.
# ---------------------------------------------------------------------------

_KV_GIB_RE = re.compile(r"Available KV cache memory:\s*([\d.]+)\s*GiB")
_KV_CACHE_TOTAL = {}   # container → (started_at, gib)


def _container_started_at(container: str) -> str:
    code, body = sub(["docker", "inspect", "--format",
                      "{{.State.StartedAt}}", container], timeout=5)
    return body if code == 0 else ""


def kv_cache_total_gib(srv: dict):
    """Total KV cache GiB for a server, or None when unknown."""
    c = srv["container"]
    override = srv.get("kv_cache_gib")
    if override:
        return float(override)
    started = _container_started_at(c)
    if not started:
        return None
    cached = _KV_CACHE_TOTAL.get(c)
    if cached and cached[0] == started:
        return cached[1]
    # One full `docker logs` per container start (model load takes minutes).
    # stderr is merged: vLLM emits its INFO lines on both streams.
    try:
        r = subprocess.run(["docker", "logs", c],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, timeout=DOCKER_TO)
        body = r.stdout or ""
    except Exception:  # noqa: BLE001 — logs unavailable (e.g. just removed)
        body = ""
    m = _KV_GIB_RE.search(body)
    gib = round(float(m.group(1)), 2) if m else None
    if gib is not None:
        _KV_CACHE_TOTAL[c] = (started, gib)
    return gib


def ensure_container(srv: dict) -> tuple[int, str]:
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
# Per-server sample: docker state + HTTP probe + metrics deltas
# ---------------------------------------------------------------------------

METRICS_STATE = {}   # port → {ts, **counters} of the last metrics snapshot
PROGRESS = {}        # port → {"gen": n, "stuck_since": epoch|None} (hang approx)




def probe_base(srv: dict) -> str:
    """URL base for probes: the loopback backend port."""
    return f"http://127.0.0.1:{srv.get('backend_port', srv['port'])}"


def sample_server_http(srv: dict, with_metrics: bool = True,
                       with_health: bool = True) -> dict:
    """Probe the vLLM backend directly, never the active proxy port —
    a probe through the proxy would wake the model (llama-monitor §9:
    'probe the front, not the backend').

    with_metrics=False → skip /metrics.
    with_health=False  → skip /health + /v1/models (2x cadence; metrics only)."""
    base = probe_base(srv)
    out = {"up": False, "model": None, "metrics": None, "error": None}
    if with_health:
        try:
            r = requests.get(base + "/health", timeout=HTTP_TO)
            if r.status_code == 200:
                out["up"] = True
        except Exception as e:  # noqa: BLE001
            out["error"] = f"health: {e.__class__.__name__}"
            return out
        if out["up"]:
            try:
                j = requests.get(base + "/v1/models", timeout=HTTP_TO).json()
                data = j.get("data", [])
                if data:
                    out["model"] = data[0].get("id")
            except Exception:  # noqa: BLE001
                pass
    # metrics: always fetched when with_metrics=True, regardless of with_health
    if with_metrics:
        try:
            r = requests.get(base + "/metrics", timeout=HTTP_TO)
            if r.status_code == 200:
                out["metrics"] = parse_metrics(r.text)
                # If health wasn't probed, infer 'up' from metrics availability
                if not out["up"]:
                    out["up"] = True
        except Exception as e:  # noqa: BLE001
            out["error"] = out.get("error") or f"metrics: {e.__class__.__name__}"
    return out


# Per-container loading-start tracker: {port: timestamp}
LOADING_STARTED: dict[int, float] = {}

# GPU memory utilization per server (from launch scripts) — for mem estimate
# when the model is unloaded (actual nvidia-smi reading not available).
# Total unified memory on GB10 = 128 GB.
GPU_MEM_UTIL: dict[int, float] = {
    8000: 0.47,   # NVFP4
    8001: 0.54,   # FP8
    8002: 0.20,   # gemma4
    8003: 0.80,   # flash-next
    8004: 0.80,   # qwen4 (12-06 튜닝: 0.70 → 0.80)
}
TOTAL_MEM_GB = 128.0

def build_server_sample(srv: dict, with_metrics: bool = True,
                        with_health: bool = True) -> dict:
    """One card = docker state + HTTP probe + metrics deltas + classification.

      docker exited(0)  → stopped   (manual unload — normal)
      docker exited(!0) → down      (crash)
      docker missing    → down
      docker running:
        /health fail    → loading   (model still loading, HTTP not open yet)
        /health ok:
          running>0     → busy
          running==0    → idle

    with_metrics=False → skip /metrics.
    with_health=False  → skip /health + /v1/models (2x cadence)."""
    port = srv["port"]
    docker = sample_docker(srv["container"])
    if docker["running"]:
        http = sample_server_http(srv, with_metrics=with_metrics,
                                  with_health=with_health)
    else:
        http = {"up": False, "model": None, "metrics": None, "error": None}

    # ---- classify ----------------------------------------------------------
    if not docker["running"]:
        if docker["exists"] and docker["exited"] and docker["exit_code"] != 0:
            status, stage = "down", "idle"      # crash
        else:
            # exited(0) OR missing: normal stop. The NVIDIA Sync launch script
            # `docker rm`s the container on cleanup, so "missing" is the usual
            # post-unload state — NOT a crash.
            status, stage = "stopped", "idle"
        # Clear loading tracker on stop
        LOADING_STARTED.pop(port, None)
    elif http["up"]:
        # Classify from this poll's metrics
        running = (http["metrics"] or {}).get("running") or 0
        if running > 0:
            status, stage = "busy", "busy"
        else:
            status, stage = "idle", "idle"
        # Clear loading tracker when healthy
        LOADING_STARTED.pop(port, None)
    else:
        status, stage = "loading", "loading"
        # Record loading start time (only once)
        if port not in LOADING_STARTED:
            LOADING_STARTED[port] = time.time()

    # ---- live deltas (5s window) -------------------------------------------
    m = http["metrics"]
    now = time.time()
    decode_tps = prefill_tps = spec_accept = None
    ttft_ms = itl_ms = None
    gen_now = None
    if m and m.get("gen") is not None:
        gen_now = m["gen"]
        prev = METRICS_STATE.get(port)
        if prev and m["gen"] >= prev.get("gen", 0):
            dt = max(now - prev["ts"], 0.1)
            decode_tps = round((m["gen"] - prev["gen"]) / dt, 1)
            if m.get("prompt") is not None and prev.get("prompt") is not None:
                prefill_tps = round((m["prompt"] - prev["prompt"]) / dt, 1)
            if (m.get("spec_draft") is not None and prev.get("spec_draft") is not None
                    and m["spec_draft"] > prev["spec_draft"]):
                d_acc = (m.get("spec_acc") or 0) - (prev.get("spec_acc") or 0)
                spec_accept = round(d_acc / (m["spec_draft"] - prev["spec_draft"]), 3)
            if (m.get("ttft_cnt") is not None and prev.get("ttft_cnt") is not None
                    and m["ttft_cnt"] > prev["ttft_cnt"]):
                ttft_ms = round((m["ttft_sum"] - prev["ttft_sum"])
                                / (m["ttft_cnt"] - prev["ttft_cnt"]) * 1000, 1)
            if (m.get("itl_cnt") is not None and prev.get("itl_cnt") is not None
                    and m["itl_cnt"] > prev["itl_cnt"]):
                itl_ms = round((m["itl_sum"] - prev["itl_sum"])
                               / (m["itl_cnt"] - prev["itl_cnt"]) * 1000, 1)
        METRICS_STATE[port] = {"ts": now, **m}

    # ---- hang approximation: busy but no token growth for HANG_S ------------
    # Suppress during prefill: if prompt tokens are still growing, the request
    # is in the prefill phase and gen tokens are expected to be flat.
    hang = False
    in_prefill = False
    if status == "busy" and gen_now is not None:
        prev_m = METRICS_STATE.get(port)
        if prev_m and m.get("prompt") is not None and prev_m.get("prompt") is not None:
            in_prefill = m["prompt"] > prev_m.get("prompt", 0)
        if not in_prefill:
            rec = PROGRESS.get(port)
            if rec is not None and gen_now > rec.get("gen", -1):
                PROGRESS[port] = {"gen": gen_now, "stuck_since": None}
            else:
                if rec is None:
                    PROGRESS[port] = {"gen": gen_now, "stuck_since": now}
                elif rec.get("stuck_since") is None:
                    rec["stuck_since"] = now
                else:
                    hang = (now - rec["stuck_since"]) > HANG_S
        else:
            # In prefill: reset stuck timer, don't accumulate hang
            PROGRESS[port] = {"gen": gen_now, "stuck_since": None}
    else:
        PROGRESS.pop(port, None)

    mm = m or {}
    kv_pct_val = mm.get("kv_pct")
    kv_total = kv_cache_total_gib(srv) if docker["running"] else None
    return {
        # llama-monitor contract keys (preserved)
        "port": port,
        "label": srv.get("label", str(port)),
        "status": status,              # busy | idle | loading | stopped | down
        "stage": stage,                # idle | loading | busy
        "up": http["up"],
        "model": http["model"] or srv.get("model"),
        "version": docker.get("error") and None or _vllm_version(srv),
        "active": status == "busy",
        "stale": False,
        "hang": hang,
        "error": None if status == "stopped" else (
            docker["error"] if not docker["running"] else http["error"]),
        # vLLM card fields
        "running": int(mm.get("running") or 0),
        "waiting": int(mm.get("waiting") or 0),
        "kv_cache_pct": round(mm["kv_pct"] * 100, 1) if mm.get("kv_pct") is not None else None,
        "kv_cache_gib": kv_total,
        "kv_cache_used_gib": (round(kv_total * kv_pct_val, 2)
                              if kv_total is not None and kv_pct_val is not None else None),
        "decode_tps": decode_tps,
        "prefill_tps": prefill_tps,
        "spec_accept": spec_accept,
        "ttft_ms": ttft_ms,
        "itl_ms": itl_ms,
        "preemptions": int(mm.get("preemptions") or 0),
        "pc_hit_pct": (round(mm["pc_hits"] / mm["pc_queries"] * 100, 1)
                       if mm.get("pc_queries") else None),
        "container": srv["container"],
        "container_state": "running" if docker["running"] else (
            "exited" if docker["exited"] else ("missing" if not docker["exists"] else "unknown")),
        "container_exit_code": docker.get("exit_code"),
        # Loading duration (seconds since loading started, or None)
        "loading_sec": (round(time.time() - LOADING_STARTED[port], 0)
                        if port in LOADING_STARTED else None),
        # Estimated memory footprint (GB)
        "mem_est_gb": round(GPU_MEM_UTIL.get(port, 0.0) * TOTAL_MEM_GB, 1)
                       if GPU_MEM_UTIL.get(port) else None,
    }


_vllm_ver_cache = {}


def _vllm_version(srv: dict) -> str:
    """Image tag as version proxy (cached per container)."""
    c = srv["container"]
    if c in _vllm_ver_cache:
        return _vllm_ver_cache[c]
    code, body = sub(["docker", "inspect", "--format",
                      "{{.Config.Image}}", c], timeout=5)
    v = body or "unknown"
    _vllm_ver_cache[c] = v
    return v


# ---------------------------------------------------------------------------
# Hermes profile watch + auto-load
# ---------------------------------------------------------------------------

PROFILES_STATE = {}   # name → {model, base_url, port, mtime, path}


def read_profiles() -> list[dict]:
    """Read every Hermes config: default + profiles/* (read-only, mtime-gated)."""
    hh = CFG["hermes_home"]
    out = []
    candidates = [
        ("default", os.path.join(hh, "config.yaml")),
    ]
    pdir = os.path.join(hh, "profiles")
    if os.path.isdir(pdir):
        for name in sorted(os.listdir(pdir)):
            p = os.path.join(pdir, name, "config.yaml")
            if os.path.isfile(p):
                out_path = (name, p)
                candidates.append(out_path)
    for name, path in candidates:
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            continue
        prev = PROFILES_STATE.get(name)
        if prev and prev["mtime"] == mtime:
            out.append(prev)
            continue
        entry = {"name": name, "path": path, "mtime": mtime,
                 "model": None, "base_url": None, "port": None, "ok": True}
        try:
            with open(path, "r", encoding="utf-8") as f:
                cfg = yaml.safe_load(f) or {}
            model = (cfg.get("model") or {})
            entry["model"] = model.get("default")
            entry["base_url"] = model.get("base_url")
            if entry["base_url"]:
                m = re.search(r":(\d{2,5})/?\s*$", entry["base_url"])
                entry["port"] = int(m.group(1)) if m else None
        except Exception as e:  # noqa: BLE001
            entry["ok"] = False
            entry["error"] = str(e)[:120]
        PROFILES_STATE[name] = entry
        out.append(entry)
    return out


def match_server(profile: dict):
    """Map a profile to a configured server (port first, then model name)."""
    servers = CFG["servers"]
    if profile.get("port"):
        s = next((s for s in servers if s["port"] == profile["port"]), None)
        if s:
            return s
    if profile.get("model"):
        s = next((s for s in servers
                  if s.get("model") and profile["model"] in s["model"]), None)
        if s:
            return s
    return None





# ---------------------------------------------------------------------------
# Sampler threads + ring buffer
# ---------------------------------------------------------------------------

def build_system_sample() -> dict:
    return {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "epoch": time.time(),
        "gpu": sample_gpu(),
        "cpu": sample_cpu(),
        "storage": sample_storage(),
    }


STATE = {"latest_system": None}
HISTORY = deque(maxlen=CFG["history_points"])
SERVER_STATE = {}   # port → latest server sample
# External fan (ESP32) — same contract as llama-monitor.
FAN_STATE = {"rpm": None, "led": None, "last_ts": None, "last_epoch": 0.0}
LOCK = threading.Lock()


def sampler_loop():
    """Collect system metrics every 2s: GPU util/temp/power, CPU util,
    RAM, Storage → STATE["latest_system"] + HISTORY ring buffer.
    Feeds the dashboard's 4 system cards + trend chart."""
    while True:
        sys_sample = build_system_sample()
        with LOCK:
            STATE["latest_system"] = sys_sample
            HISTORY.append(sys_sample)
        time.sleep(CFG["sample_interval_sec"])


def servers_loop():
    """Poll every vLLM container:
      - Every `live_token_poll_sec` (x=5s): metrics
      - Every 2× that (2x=10s): health + models
    Classify state (busy/idle/loading/stopped/down), compute live decode t/s,
    KV cache %, spec accept rate → SERVER_STATE. Feeds the server cards."""
    x = int(CFG.get("live_token_poll_sec", 5))
    tick = 0
    while True:
        # metrics: 매 tick (x=5초), health/models: 매 2 tick (2x=10초)
        with_metrics = True
        with_health = (tick % 2 == 0)  # 짝수 tick만 health/models
        for srv in CFG["servers"]:
            try:
                sample = build_server_sample(srv, with_metrics=with_metrics,
                                              with_health=with_health)
            except Exception as e:  # noqa: BLE001
                _log.warning("server %s sample failed: %s", srv["port"], e)
                sample = {"port": srv["port"], "label": srv.get("label"),
                          "status": "down", "stage": "idle", "up": False,
                          "error": str(e)}
            with LOCK:
                prev = SERVER_STATE.get(srv["port"])
                SERVER_STATE[srv["port"]] = sample
            if prev and prev.get("status") != sample.get("status"):
                # State transition log — catches container deaths during
                # loading that the launch-script cleanup would otherwise erase.
                _log.info("server %s (%s): %s → %s",
                          srv["port"], srv["container"],
                          prev.get("status"), sample.get("status"))
        tick += 1
        time.sleep(x)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    app_mtime = time.strftime("%Y-%m-%d %H:%M:%S",
                              time.localtime(os.path.getmtime(__file__)))
    return render_template("index.html", app_mtime=app_mtime)


@app.route("/api/health")
def health():
    with LOCK:
        latest = STATE["latest_system"]
        servers = list(SERVER_STATE.values())
    any_up = any(s.get("up") for s in servers)
    return jsonify({
        "status": "ok" if (latest and any_up) else "stale",
        "ts": latest["ts"] if latest else None,
        "gpu_available": (latest or {}).get("gpu", {}).get("available"),
        "servers_up": sum(1 for s in servers if s.get("up")),
        "servers_total": len(CFG["servers"]),
    }), 200


@app.route("/api/servers")
def api_servers():
    with LOCK:
        items = [dict(SERVER_STATE[s["port"]]) for s in CFG["servers"]
                 if s["port"] in SERVER_STATE]
        latest = STATE["latest_system"]
    return jsonify({"ts": latest["ts"] if latest else None, "servers": items})


@app.route("/api/status")
def api_status():
    with LOCK:
        latest = STATE["latest_system"]
    if latest is None:
        return jsonify({"error": "sampler not ready yet, retry in 2s"}), 503
    return jsonify(latest)


@app.route("/api/history")
def api_history():
    with LOCK:
        items = list(HISTORY)
    if len(items) > 240:
        step = len(items) // 240
        items = items[::step]
    return jsonify([
        {"t": s["epoch"],
         "cpu": (s.get("cpu") or {}).get("util_pct"),
         "util": s["gpu"]["util_pct"],
         "vram": (s["gpu"]["vram_proc_mib"] or 0) / 1024.0,
         "ram": (s["gpu"]["ram"]["used_gb"])}
        for s in items
    ])


# ---------------------------------------------------------------------------
# Container control (manual — no idle auto-unload)
# ---------------------------------------------------------------------------

@app.route("/api/unload", methods=["POST"])
def unload():
    """docker stop <container> for a given port. Sets manual-unload suppression."""
    payload = request.get_json(silent=True) or {}
    port = payload.get("port")
    srv = next((s for s in CFG["servers"] if s["port"] == port), None)
    if not srv:
        return jsonify({"error": f"port {port} not configured"}), 404
    code, out = sub(["docker", "stop", srv["container"]], timeout=DOCKER_TO)
    if code == 0:
        _log.info("manual unload: port %s → %s", port, srv["container"])
        return jsonify({"status": "ok", "port": port, "container": srv["container"],
                        "action": "stopped"})
    return jsonify({"error": out}), 500


@app.route("/api/start", methods=["POST"])
def start():
    """Bring the server up (docker start, or launch script if the container
    was removed by the NVIDIA Sync cleanup). Clears manual-unload suppression."""
    payload = request.get_json(silent=True) or {}
    port = payload.get("port")
    srv = next((s for s in CFG["servers"] if s["port"] == port), None)
    if not srv:
        return jsonify({"error": f"port {port} not configured"}), 404
    code, out = ensure_container(srv)
    if code == 0:
        # Clear the wake-proxy's dead-model backoff marker (fix 7): manual
        # Start is the explicit user override of the OOM-loop cooldown.
        safe = "".join(ch if (ch.isalnum() or ch in "-_.") else "_"
                       for ch in srv["container"])
        for marker in (os.path.join(WAKE_PROXY_STATE_DIR, f"backoff_{safe}.json"),):
            try:
                os.remove(marker)
            except OSError:
                pass
        _log.info("manual start: port %s → %s (%s)", port, srv["container"], out)
        return jsonify({"status": "ok", "port": port, "container": srv["container"],
                        "action": "started", "detail": out})
    return jsonify({"error": out}), 500


# ---------------------------------------------------------------------------
# Profiles / auto-load state
# ---------------------------------------------------------------------------

@app.route("/api/profiles")
def api_profiles():
    profiles = read_profiles()
    out = []
    for p in profiles:
        srv = match_server(p)
        entry = {
            "name": p["name"],
            "model": p.get("model"),
            "base_url": p.get("base_url"),
            "port": p.get("port"),
            "ok": p.get("ok", True),
        }
        if srv:
            with LOCK:
                state = SERVER_STATE.get(srv["port"])
            entry["server_label"] = srv.get("label")
            entry["server_status"] = state.get("status") if state else None
            entry["autolo"] = "armed"
        else:
            entry["autolo"] = "unmapped"
        out.append(entry)
    return jsonify({"profiles": out,
                    "auto_load_enabled": bool(CFG.get("auto_load", True))})


# ---------------------------------------------------------------------------
# Speed test (real inference, wall-clock tps)
# ---------------------------------------------------------------------------

@app.route("/api/speed-test", methods=["POST"])
def speed_test():
    st = CFG["speed_test"]
    if not st.get("enabled", True):
        return jsonify({"error": "speed test disabled in config.yaml"}), 403
    secret = st.get("secret", "")
    if secret and request.headers.get("X-Monitor-Secret", "") != secret:
        return jsonify({"error": "bad secret"}), 401

    payload = request.get_json(silent=True) or {}
    port = payload.get("port")
    srv = next((s for s in CFG["servers"] if s["port"] == port), None)
    if not srv:
        srv = CFG["servers"][0]
    base = probe_base(srv)
    max_tokens = int(st.get("max_tokens", 128))
    try:
        t0 = time.time()
        r = requests.post(
            base + "/v1/chat/completions",
            json={"model": srv.get("model"),
                  "messages": [{"role": "user",
                                "content": "Write a short, friendly greeting."}],
                  "max_tokens": max_tokens, "temperature": 0.5,
                  "stream": False},
            timeout=st.get("timeout_sec", 180),
        )
        total_ms = (time.time() - t0) * 1000
        r.raise_for_status()
        j = r.json()
    except Exception as e:  # noqa: BLE001
        _log.error("speed test failed: %s", e)
        return jsonify({"error": str(e)}), 502

    usage = j.get("usage", {})
    n = usage.get("completion_tokens") or 0
    pt = usage.get("prompt_tokens") or 0
    # vLLM does not return t/s — wall-clock (decode t/s approx, includes prefill+TTFT)
    tps = round(n / (total_ms / 1000.0), 1) if total_ms else None
    return jsonify({"status": "success", "port": srv["port"],
                    "model": srv.get("model"), "tokens": n,
                    "prompt_tokens": pt, "total_ms": round(total_ms),
                    "tps": tps,
                    "raw": {k: j.get(k) for k in ("usage", "created", "model")}})


# ---------------------------------------------------------------------------
# External fan (ESP32) — contract identical to llama-monitor
# ---------------------------------------------------------------------------

@app.route("/api/external-fan/temp")
def ext_fan_temp():
    """Temperature source for the ESP32 fan controller.
    Contract: value < 0 = unavailable → the controller enters safe mode."""
    with LOCK:
        s = STATE["latest_system"]
    stale = s is None or (s.get("epoch") or 0) < time.time() - 30
    if stale:
        return jsonify({"gpu_temp_c": -1.0, "cpu_temp_c": -1.0})
    return jsonify({
        "gpu_temp_c": (s.get("gpu") or {}).get("temp_c"),
        "cpu_temp_c": (s.get("cpu") or {}).get("temp_c"),
    })


@app.route("/api/external-fan", methods=["GET", "POST"])
def ext_fan():
    """POST = ESP32 reports {fan_rpm, led_r/g/b}; GET = dashboard reads it."""
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        rpm = payload.get("fan_rpm")
        led = [payload.get("led_r"), payload.get("led_g"), payload.get("led_b")]
        if any(x is None for x in led):
            led = None
        with LOCK:
            FAN_STATE["rpm"] = int(rpm) if isinstance(rpm, (int, float)) else None
            FAN_STATE["led"] = led
            FAN_STATE["last_ts"] = time.strftime("%Y-%m-%d %H:%M:%S")
            FAN_STATE["last_epoch"] = time.time()
        return jsonify({"status": "ok"})
    with LOCK:
        snap = dict(FAN_STATE)
    return jsonify({
        "fan_rpm": snap["rpm"],
        "led_rgb": snap["led"],
        "last_ts": snap["last_ts"],
        "last_epoch": snap["last_epoch"],
        "online": (time.time() - snap["last_epoch"]) < 30,
    })


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    _log.info("starting vllm-monitor on %s:%s (%d servers: %s)",
              CFG["host"], CFG["port"], len(CFG["servers"]),
              [s["port"] for s in CFG["servers"]])
    threading.Thread(
        target=sampler_loop,
        name="system_metrics",   # 2s: GPU/CPU/RAM/Storage → STATE + HISTORY (dashboard system cards + trend)
        daemon=True).start()
    threading.Thread(
        target=servers_loop,
        name="vllm_status",      # 5s: docker+metrics per container; 10s: +health+models → SERVER_STATE (dashboard server cards)
        daemon=True).start()
    serve(app, host=CFG["host"], port=CFG["port"], threads=4)