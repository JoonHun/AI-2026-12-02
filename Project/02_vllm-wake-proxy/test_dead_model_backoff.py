"""Tests for fix 7 — dead-model wake backoff (DeadModelBackoff).

Repro of the 2026-12-05 loop: a client sends real bytes to a port whose
container OOMs on startup (Exit(1)); the proxy re-launched it every wake,
every ~10 minutes, forever. After N consecutive engine deaths the wake must
be refused for a cooldown instead; a loaded model resets; manual Start clears.
"""

import json
import os
import tempfile
import time
import unittest

from dead_model_backoff import DeadModelBackoff


class FakeDocker:
    def __init__(self):
        self.dead = set()

    def is_exited_with_error(self, container):
        return container in self.dead


class BackoffTest(unittest.TestCase):
    def setUp(self):
        self.docker = FakeDocker()
        self.dir = tempfile.TemporaryDirectory()
        self.b = DeadModelBackoff(fail_threshold=3, cooldown_sec=60.0,
                                  is_exited_with_error=self.docker.is_exited_with_error,
                                  state_dir=self.dir.name)
        self.c = "vllm-spark-128gb-qwen38-27b"

    def tearDown(self):
        self.dir.cleanup()

    def _arm(self):
        self.docker.dead.add(self.c)
        for _ in range(3):
            self.b.note_failure(self.c)

    def test_under_threshold_not_blocked(self):
        self.docker.dead.add(self.c)
        self.assertEqual(self.b.note_failure(self.c), 1)
        self.assertEqual(self.b.note_failure(self.c), 2)
        self.assertIsNone(self.b.blocked(self.c))

    def test_threshold_opens_cooldown(self):
        self._arm()
        rem = self.b.blocked(self.c)
        self.assertIsNotNone(rem)
        self.assertGreater(rem, 55.0)

    def test_exit0_never_counts(self):
        # ensure_container timed out but the container exited 0 (graceful) —
        # not engine death; must not stack toward a cooldown.
        for _ in range(10):
            self.assertEqual(self.b.note_failure(self.c), 0)
        self.assertIsNone(self.b.blocked(self.c))

    def test_loaded_resets(self):
        self._arm()
        self.assertIsNotNone(self.b.blocked(self.c))
        self.b.note_loaded(self.c)
        self.assertIsNone(self.b.blocked(self.c))

    def test_cooldown_expires_then_rearms_on_next_engine_death(self):
        self._arm()
        self.b._until[self.c] = time.time() - 1  # simulate expiry
        self.b._fails[self.c] = 2  # expired state cleared fails? verify semantics
        self.assertIsNone(self.b.blocked(self.c))
        self.assertEqual(self.b.blocked(self.c), None)
        self.docker.dead.add(self.c)
        self.b.note_failure(self.c)
        self.b.note_failure(self.c)
        self.b.note_failure(self.c)
        self.assertIsNotNone(self.b.blocked(self.c))

    def test_manual_clear(self):
        self._arm()
        self.assertIsNotNone(self.b.blocked(self.c))
        self.b.clear(self.c)
        self.assertIsNone(self.b.blocked(self.c))
        self.assertFalse(os.path.exists(os.path.join(self.dir.name, f"backoff_{self.c}.json")))

    def test_marker_persists_across_process(self):
        self._arm()
        path = os.path.join(self.dir.name, f"backoff_{self.c}.json")
        self.assertTrue(os.path.exists(path))
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertGreater(data["until"], time.time())
        # Fresh instance (new process) must see the cooldown.
        b2 = DeadModelBackoff(fail_threshold=3, cooldown_sec=60.0,
                              is_exited_with_error=self.docker.is_exited_with_error,
                              state_dir=self.dir.name)
        self.assertIsNotNone(b2.blocked(self.c))

    def test_marker_expired_is_ignored_and_removed(self):
        self._arm()
        path = os.path.join(self.dir.name, f"backoff_{self.c}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"container": self.c, "fails": 5, "until": time.time() - 1}, f)
        b2 = DeadModelBackoff(fail_threshold=3, cooldown_sec=60.0,
                              is_exited_with_error=self.docker.is_exited_with_error,
                              state_dir=self.dir.name)
        self.assertIsNone(b2.blocked(self.c))
        self.assertFalse(os.path.exists(path))


if __name__ == "__main__":
    unittest.main()
