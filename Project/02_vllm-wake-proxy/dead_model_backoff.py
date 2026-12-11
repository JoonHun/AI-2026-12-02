"""Dead-model wake backoff (fix 7).

Problem (observed 2026-12-05): a client keeps sending real bytes to a port
whose container dies on startup (OOM → Exit(1)). The wake proxy faithfully
re-launched it every ~10 minutes; the engine OOMs again; loop forever.

Policy (user-approved):
  * Count CONSECUTIVE failed launches per container. A launch is "failed"
    when ensure_container() accepted it (code 0) but the backend never
    reached /health within the wake timeout. Exit code 0 (graceful, e.g.
    vLLM arg parse usage exit) is NOT engine death — not counted.
  * After ``fail_threshold`` consecutive failures, refuse wakes for that
    container for ``cooldown_sec`` seconds (503 with guidance).
  * A backend that reaches /health resets the counter.
  * The monitor's manual Start (03_vllm-monitor writes state/suppress_<port>
    semantics aside) clears the backoff: any docker stop/start made outside
    this process flips the observed State — instead of guessing, we expose
    clear_backoff() and the monitor's /api/start deletes our marker file
    (state/backoff_<container>). Simpler and auditable: the backoff lives in
    a JSON marker file under state/, deleted by /api/start.
"""

import json
import os
import threading
import time
from typing import Callable, Optional

STATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state")


class DeadModelBackoff:
    """Per-container consecutive-failure backoff with a persistent marker.

    ``is_exited_with_error(container)`` is injected so tests need no docker.
    """

    def __init__(self, fail_threshold: int = 3, cooldown_sec: float = 600.0,
                 is_exited_with_error: Optional[Callable[[str], bool]] = None,
                 state_dir: str = STATE_DIR):
        self.fail_threshold = int(fail_threshold)
        self.cooldown_sec = float(cooldown_sec)
        self._is_dead = is_exited_with_error or (lambda c: False)
        self._state_dir = state_dir
        self._lock = threading.Lock()
        self._fails: dict[str, int] = {}
        self._until: dict[str, float] = {}

    # -- marker -------------------------------------------------------------
    def _marker(self, container: str) -> str:
        safe = "".join(ch if (ch.isalnum() or ch in "-_.") else "_" for ch in container)
        return os.path.join(self._state_dir, f"backoff_{safe}.json")

    def _load_marker(self, container: str) -> None:
        """Load a persisted cooldown written by a previous process lifetime."""
        path = self._marker(container)
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            until = float(data.get("until", 0))
            fails = int(data.get("fails", 0))
        except (OSError, ValueError, TypeError):
            return
        if until > time.time():
            self._until[container] = until
            self._fails[container] = max(fails, self.fail_threshold)
        else:
            self._clear_marker(container)

    def _write_marker(self, container: str) -> None:
        try:
            os.makedirs(self._state_dir, exist_ok=True)
            tmp = self._marker(container) + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"container": container, "fails": self._fails.get(container, 0),
                           "until": self._until.get(container, 0.0)}, f)
            os.replace(tmp, self._marker(container))
        except OSError:
            pass  # best-effort: the in-memory map is authoritative while alive

    def _clear_marker(self, container: str) -> None:
        try:
            os.remove(self._marker(container))
        except OSError:
            pass

    # -- public -------------------------------------------------------------
    def blocked(self, container: str) -> Optional[float]:
        """Remaining cooldown seconds, or None when waking is allowed.

        Expiry clears the state — but if the container is *still* sitting in
        Exit(1) the first failed wake re-arms immediately (see note_failure).
        """
        with self._lock:
            if container not in self._until:
                self._load_marker(container)
            until = self._until.get(container, 0.0)
            now = time.time()
            if until > now:
                return until - now
            if until:
                self._until.pop(container, None)
                self._clear_marker(container)
            return None

    def note_failure(self, container: str) -> int:
        """One more accepted-then-dead launch. Returns the consecutive count.

        Exit(0)/missing containers do not qualify (``is_exited_with_error``):
        they are not engine death, so a wake that "timed out" on a container
        that exited gracefully (or was unloaded meanwhile) must not stack
        toward a cooldown.
        """
        if not self._is_dead(container):
            return self._fails.get(container, 0)
        with self._lock:
            n = self._fails.get(container, 0) + 1
            self._fails[container] = n
            if n >= self.fail_threshold:
                self._until[container] = time.time() + self.cooldown_sec
                self._write_marker(container)
            return n

    def note_loaded(self, container: str) -> None:
        """Backend reached /health — the model works; reset the counter."""
        with self._lock:
            self._fails.pop(container, None)
            self._until.pop(container, None)
        self._clear_marker(container)

    def clear(self, container: str) -> None:
        """Manual Start escape hatch: forget all failure state now."""
        with self._lock:
            self._fails.pop(container, None)
            self._until.pop(container, None)
        self._clear_marker(container)
