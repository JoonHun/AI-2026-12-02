"""Tests for cold-endpoint probe suppression (local wake-proxy guard).

A stopped vLLM behind a wake proxy must NOT be poked by context-length probes:
a bare first byte wakes the container. The local context probe memo therefore
caches DOWN verdicts (connect refused/timeout) so the "startup race" retry
window does not re-fire on every turn / picker call.

An endpoint that answered-but-unknown (HTTP error, not a connect failure) stays
retryable so a misconfigured server recovers without waiting out the TTL.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture(autouse=True)
def _clear_probe_cache():
    from agent import model_metadata
    model_metadata._LOCAL_CTX_PROBE_CACHE.clear()
    model_metadata._endpoint_probe_path_cache.clear()
    yield
    model_metadata._LOCAL_CTX_PROBE_CACHE.clear()
    model_metadata._endpoint_probe_path_cache.clear()


class TestColdEndpointProbeSuppression:

    def test_connect_refused_is_memoized_negatively(self):
        """A down local endpoint is probed once; the memo short-circuits retries
        instead of sending fresh bytes that wake the container every call."""
        import httpx
        from agent import model_metadata
        from agent.model_metadata import _query_local_context_length

        call = {"n": 0}

        def explode(**kwargs):
            call["n"] += 1
            raise httpx.ConnectError("[Errno 111] Connection refused")

        with patch("httpx.Client", side_effect=explode), \
                patch.object(model_metadata, "detect_local_server_type", return_value=None), \
                patch("socket.create_connection", side_effect=ConnectionRefusedError(111, "refused")):
            assert _query_local_context_length("m", "http://127.0.0.1:18999/v1") is None
            assert call["n"] == 1
            assert _query_local_context_length("m", "http://127.0.0.1:18999/v1") is None
        # Second call reused the down memo: no new HTTP client was built.
        assert call["n"] == 1
        entry = model_metadata._LOCAL_CTX_PROBE_CACHE[("m", "http://127.0.0.1:18999/v1")]
        assert entry[0] is None and entry[2] is True

    def test_down_verdict_expires_so_a_restarted_container_is_adopted(self):
        """The down memo must expire so a manually restarted model is probed again."""
        import httpx
        from agent import model_metadata
        from agent.model_metadata import _query_local_context_length

        call = {"n": 0}

        def explode(**kwargs):
            call["n"] += 1
            raise httpx.ConnectError("[Errno 111] Connection refused")

        with patch("httpx.Client", side_effect=explode), \
                patch.object(model_metadata, "detect_local_server_type", return_value=None), \
                patch("socket.create_connection", side_effect=ConnectionRefusedError(111, "refused")):
            _query_local_context_length("m", "http://127.0.0.1:18995/v1")
            _query_local_context_length("m", "http://127.0.0.1:18995/v1")
            assert call["n"] == 1
            # Force-expire the down memo and confirm the probe fires again.
            key = ("m", "http://127.0.0.1:18995/v1")
            value, ts, is_down = model_metadata._LOCAL_CTX_PROBE_CACHE[key]
            model_metadata._LOCAL_CTX_PROBE_CACHE[key] = (
                value, ts - model_metadata._LOCAL_CTX_PROBE_DOWN_TTL_SECONDS - 1, is_down)
            _query_local_context_length("m", "http://127.0.0.1:18995/v1")
            assert call["n"] == 2

    def test_answered_but_unknown_endpoint_stays_retryable(self):
        """Something IS listening (connect succeeds) but no context data answered:
        the miss must NOT be pinned — the startup-race retry behaviour is preserved."""
        from agent.model_metadata import _memo_local_probe

        calls = {"n": 0}

        def probe():
            calls["n"] += 1
            return None

        with patch("socket.create_connection"):  # connect succeeds -> not down
            assert _memo_local_probe(
                ("plain", "http://127.0.0.1:18997/v1"), probe,
                down=lambda: model_metadata_down_false()) is None
            assert _memo_local_probe(
                ("plain", "http://127.0.0.1:18997/v1"), probe,
                down=lambda: model_metadata_down_false()) is None
        assert calls["n"] == 2

    def test_positive_result_memoizes(self):
        from agent import model_metadata
        from agent.model_metadata import _memo_local_probe

        calls = {"n": 0}

        def probe():
            calls["n"] += 1
            return 131072

        assert _memo_local_probe(("pos", "http://127.0.0.1:18994/v1"), probe,
                                 down=lambda: False) == 131072
        assert _memo_local_probe(("pos", "http://127.0.0.1:18994/v1"), probe,
                                 down=lambda: False) == 131072
        assert calls["n"] == 1
        entry = model_metadata._LOCAL_CTX_PROBE_CACHE[("pos", "http://127.0.0.1:18994/v1")]
        assert entry[0] == 131072 and entry[2] is False


def model_metadata_down_false() -> bool:
    return False
