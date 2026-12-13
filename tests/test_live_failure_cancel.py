"""Live failure, auth-error, cancel, and timeout UX tests against ACE-Step HTTP.

These exercise the real ``AceStepHttpAdapter`` and ``SessionManager`` error and
cancellation paths against a live ACE-Step-1.5 HTTP service. They are the
automated counterpart to the manual Gate 5 "Error UX" checklist in
``docs/user-acceptance-testing.md``.

Every test is marked ``live`` and skips cleanly when ``LOFI_UAT_ACE_STEP_BASE_URL``
is unset, so the default test suite stays fully hermetic (no network calls).

Environment variables (see ``docs/user-acceptance-testing.md``):

- ``LOFI_UAT_ACE_STEP_BASE_URL`` — required; the live service base URL.
- ``LOFI_UAT_ACE_STEP_API_KEY`` — optional; the service API key. When set, the
  auth-error scenario (scenario 2) runs; otherwise it skips.
- ``LOFI_UAT_ACE_STEP_SECONDS`` — seconds per generated session (default 10).
- ``LOFI_UAT_ACE_STEP_TIMEOUT_SECONDS`` — generation timeout in seconds (default 1800).
- ``LOFI_UAT_ACE_STEP_POLL_SECONDS`` — poll interval (default 5).
- ``LOFI_UAT_ACE_STEP_INFERENCE_STEPS`` — inference steps (default 8).
- ``LOFI_UAT_OUTPUT_DIR`` — output root for UAT artifacts (default ``.uat/ace-step-http``).

The unreachable-endpoint scenario (scenario 1) opens its own short-lived socket
to discover a free loopback port rather than hardcoding one.
"""

import os
import socket
import time
from pathlib import Path

import pytest

from lofi_focus_tui.audio.output import OutputManager
from lofi_focus_tui.backend.session_manager import SessionManager
from lofi_focus_tui.domain import BackendState, EnergyLevel, SessionRequest
from lofi_focus_tui.generation.http_ace_step import AceStepHttpAdapter
from lofi_focus_tui.generation.settings import GenerationSettings


def _base_url() -> str:
    base_url = os.environ.get("LOFI_UAT_ACE_STEP_BASE_URL", "").strip()
    if not base_url:
        pytest.skip("set LOFI_UAT_ACE_STEP_BASE_URL to run the live failure/cancel gate")
    return base_url


def _api_key() -> str:
    return os.environ.get("LOFI_UAT_ACE_STEP_API_KEY", "").strip()


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    return float(raw) if raw else default


def _make_request(duration_seconds: int, seed: int) -> SessionRequest:
    return SessionRequest(
        focus="deep_work",
        preset="classic_lofi",
        duration_minutes=max(5, round(duration_seconds / 60)),
        energy=EnergyLevel.STEADY,
        style_tags=["lofi", "instrumental", "warm tape"],
        avoid_tags=["vocals", "speech", "harsh clipping"],
        seed=seed,
    )


def _make_manager(
    tmp_path: Path,
    *,
    base_url: str,
    api_key: str = "",
    render_seconds_limit: int = 10,
    timeout_seconds: float = 1800.0,
    poll_interval_seconds: float = 5.0,
    connect_timeout_seconds: float = 10.0,
    inference_steps: int = 8,
) -> SessionManager:
    """Build a SessionManager wired to the real HTTP adapter.

    Playback is disabled (``LOFI_PLAYBACK=none`` honoured via the NullPlayer
    fallback) so the live tests never require an audio device. Output and
    refinement state are confined to ``tmp_path`` so the runs stay hermetic
    and do not touch the user's cache.
    """
    os.environ["LOFI_PLAYBACK"] = "none"
    adapter = AceStepHttpAdapter(
        base_url=base_url,
        api_key=api_key,
        timeout_seconds=timeout_seconds,
        connect_timeout_seconds=connect_timeout_seconds,
        poll_interval_seconds=poll_interval_seconds,
    )
    return SessionManager(
        model=adapter,
        generation_defaults=GenerationSettings(inference_steps=inference_steps, seed=-1),
        render_seconds_limit=render_seconds_limit,
        playback=_null_playback(),
        output_manager=OutputManager(tmp_path / "outputs"),
        refinement_path=tmp_path / "refinement.json",
    )


def _null_playback():
    """Return a PlaybackManager backed by the null player (no audio device)."""
    from lofi_focus_tui.audio.playback import PlaybackManager
    from lofi_focus_tui.audio.player import NullPlayer

    return PlaybackManager(player=NullPlayer(), volume=0.0, fade_seconds=0.0)


def _free_loopback_port() -> int:
    """Bind a socket to find an unused loopback port, then release it."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_for_terminal(manager: SessionManager, timeout: float) -> dict:
    """Poll ``manager.health()`` until the active task leaves the generating state.

    Returns the last status as a dict. Raises ``AssertionError`` if the manager
    is still generating after ``timeout`` seconds (a hang).
    """
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        status = manager.health()
        last = status.model_dump()
        if status.state != BackendState.GENERATING:
            return last
        time.sleep(0.2)
    raise AssertionError(
        f"generation did not reach a terminal state within {timeout:g}s; last status: {last}"
    )


@pytest.mark.live
def test_live_unreachable_endpoint_errors_then_recovers(tmp_path):
    """Scenario 1: unreachable endpoint -> error state -> live session recovers.

    Points the adapter at a closed loopback port, asserts the health check
    fails and a started session enters ``BackendState.ERROR`` with a readable
    message, then confirms a valid live session against the real service
    completes in the same process (no restart).
    """
    base_url = _base_url()
    duration_seconds = _env_int("LOFI_UAT_ACE_STEP_SECONDS", 10)
    timeout_seconds = _env_float("LOFI_UAT_ACE_STEP_TIMEOUT_SECONDS", 1800.0)
    poll_interval = _env_float("LOFI_UAT_ACE_STEP_POLL_SECONDS", 5.0)
    inference_steps = _env_int("LOFI_UAT_ACE_STEP_INFERENCE_STEPS", 8)
    seed = _env_int("LOFI_UAT_ACE_STEP_SEED", 12345)

    # The live service must be healthy for the recovery half of the scenario.
    live_adapter = AceStepHttpAdapter(
        base_url=base_url,
        api_key=_api_key(),
        timeout_seconds=timeout_seconds,
        poll_interval_seconds=poll_interval,
    )
    assert live_adapter.health(), f"ACE-Step-1.5 HTTP service is not healthy at {base_url}"
    live_adapter.close()

    # Point at a definitely-closed port on loopback.
    closed_port = _free_loopback_port()
    bad_url = f"http://127.0.0.1:{closed_port}"
    manager = _make_manager(
        tmp_path,
        base_url=bad_url,
        render_seconds_limit=duration_seconds,
        timeout_seconds=timeout_seconds,
        poll_interval_seconds=poll_interval,
        connect_timeout_seconds=5.0,
        inference_steps=inference_steps,
    )
    try:
        bad_adapter = manager.model
        assert not bad_adapter.health(), "health check should fail for a closed port"

        manager.start_session(_make_request(duration_seconds, seed))
        outcome = _wait_for_terminal(manager, timeout=60.0)

        assert outcome["state"] == BackendState.ERROR, (
            f"expected ERROR state for unreachable endpoint, got {outcome}"
        )
        error_text = outcome.get("error") or ""
        assert error_text.strip(), "error state must carry a readable, non-empty message"
    finally:
        manager.shutdown()

    # Recovery: a fresh manager against the real service must complete a session.
    recovery_manager = _make_manager(
        tmp_path,
        base_url=base_url,
        api_key=_api_key(),
        render_seconds_limit=duration_seconds,
        timeout_seconds=timeout_seconds,
        poll_interval_seconds=poll_interval,
        inference_steps=inference_steps,
    )
    try:
        recovery_manager.start_session(_make_request(duration_seconds, seed))
        final = _wait_for_terminal(
            recovery_manager, timeout=timeout_seconds + 120.0
        )
        assert final["state"] in (BackendState.PLAYING, BackendState.READY), (
            f"expected a completed live session after recovery, got {final}"
        )
        assert final.get("output_path"), "completed session should report an output path"
    finally:
        recovery_manager.shutdown()


@pytest.mark.live
def test_live_wrong_api_key_errors_without_hanging(tmp_path):
    """Scenario 2: wrong API key -> error state carrying HTTP status/detail.

    Requires a service started with ``ACESTEP_API_KEY`` set. When
    ``LOFI_UAT_ACE_STEP_API_KEY`` is unset the test skips: we cannot prove the
    service enforces auth, so a wrong-key request would be indistinguishable
    from a successful one.

    Setup: start the service with a non-empty ``ACESTEP_API_KEY`` and export
    ``LOFI_UAT_ACE_STEP_API_KEY`` set to a deliberately wrong value.
    """
    _base_url()
    if not _api_key():
        pytest.skip(
            "set LOFI_UAT_ACE_STEP_API_KEY to a WRONG value against a keyed service "
            "to run the auth-error gate (service must be started with ACESTEP_API_KEY set)"
        )

    duration_seconds = _env_int("LOFI_UAT_ACE_STEP_SECONDS", 10)
    timeout_seconds = _env_float("LOFI_UAT_ACE_STEP_TIMEOUT_SECONDS", 1800.0)
    poll_interval = _env_float("LOFI_UAT_ACE_STEP_POLL_SECONDS", 5.0)
    inference_steps = _env_int("LOFI_UAT_ACE_STEP_INFERENCE_STEPS", 8)
    seed = _env_int("LOFI_UAT_ACE_STEP_SEED", 12345)

    wrong_key = f"{_api_key()}-wrong"
    manager = _make_manager(
        tmp_path,
        base_url=_base_url(),
        api_key=wrong_key,
        render_seconds_limit=duration_seconds,
        timeout_seconds=timeout_seconds,
        poll_interval_seconds=poll_interval,
        connect_timeout_seconds=10.0,
        inference_steps=inference_steps,
    )
    try:
        manager.start_session(_make_request(duration_seconds, seed))
        # Bounded wait: a correct error path must not hang. If auth is enforced
        # the request fails fast; allow a generous ceiling but never unbounded.
        outcome = _wait_for_terminal(manager, timeout=timeout_seconds + 120.0)

        assert outcome["state"] == BackendState.ERROR, (
            f"expected ERROR state for wrong API key, got {outcome}"
        )
        error_text = (outcome.get("error") or "").lower()
        assert error_text.strip(), "auth error state must carry a non-empty message"
        # The message should reference the HTTP failure (status code or detail).
        status_hint = any(
            token in error_text
            for token in ("401", "403", "unauthorized", "forbidden", "http")
        )
        assert status_hint, (
            f"auth error should reference an HTTP status/detail, got: {outcome.get('error')!r}"
        )
    finally:
        manager.shutdown()


@pytest.mark.live
def test_live_cancel_mid_generation_then_recovers(tmp_path):
    """Scenario 3: cancel a real submission -> prompt stop -> new session starts.

    Starts a genuine generation, cancels it shortly after submission via
    ``stop_session()``, asserts the cancel returns promptly and leaves the
    session stopped/idle (not error), and that a subsequent session starts
    cleanly in the same process.
    """
    base_url = _base_url()
    duration_seconds = _env_int("LOFI_UAT_ACE_STEP_SECONDS", 10)
    timeout_seconds = _env_float("LOFI_UAT_ACE_STEP_TIMEOUT_SECONDS", 1800.0)
    poll_interval = _env_float("LOFI_UAT_ACE_STEP_POLL_SECONDS", 5.0)
    inference_steps = _env_int("LOFI_UAT_ACE_STEP_INFERENCE_STEPS", 8)
    seed = _env_int("LOFI_UAT_ACE_STEP_SEED", 12345)

    adapter = AceStepHttpAdapter(
        base_url=base_url,
        api_key=_api_key(),
        timeout_seconds=timeout_seconds,
        poll_interval_seconds=poll_interval,
    )
    assert adapter.health(), f"ACE-Step-1.5 HTTP service is not healthy at {base_url}"
    adapter.close()

    manager = _make_manager(
        tmp_path,
        base_url=base_url,
        api_key=_api_key(),
        render_seconds_limit=duration_seconds,
        timeout_seconds=timeout_seconds,
        poll_interval_seconds=poll_interval,
        inference_steps=inference_steps,
    )
    try:
        manager.start_session(_make_request(duration_seconds, seed))

        # Let the task get past submission and into the poll loop.
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            status = manager.health()
            if status.state == BackendState.GENERATING:
                break
            time.sleep(0.2)

        started = time.monotonic()
        stopped = manager.stop_session()
        elapsed = time.monotonic() - started

        assert stopped.state == BackendState.IDLE, (
            f"stop_session should leave the session idle/stopped, got {stopped.state}"
        )
        assert elapsed < 30.0, f"stop_session should return promptly, took {elapsed:.1f}s"

        # Confirm the cancelled task settles to idle, not error.
        final = _wait_for_terminal(manager, timeout=timeout_seconds + 60.0)
        assert final["state"] == BackendState.IDLE, (
            f"cancelled session should settle to IDLE, got {final}"
        )
    finally:
        manager.shutdown()

    # A subsequent session must start cleanly after the cancel.
    recovery_manager = _make_manager(
        tmp_path,
        base_url=base_url,
        api_key=_api_key(),
        render_seconds_limit=duration_seconds,
        timeout_seconds=timeout_seconds,
        poll_interval_seconds=poll_interval,
        inference_steps=inference_steps,
    )
    try:
        recovery_manager.start_session(_make_request(duration_seconds, seed))
        final = _wait_for_terminal(recovery_manager, timeout=timeout_seconds + 120.0)
        assert final["state"] in (BackendState.PLAYING, BackendState.READY), (
            f"expected a new session to start cleanly after cancel, got {final}"
        )
    finally:
        recovery_manager.shutdown()


@pytest.mark.live
def test_live_impossible_timeout_surfaces_within_bound(tmp_path):
    """Scenario 4: impossible short timeout -> timeout in error state, bounded.

    Configures a ``timeout_seconds`` far below any achievable generation time
    so the deadline cannot be met. Asserts the timeout surfaces as the error
    state within a documented bound rather than hanging.

    Documented bound: the error must appear within ``timeout_seconds`` plus a
    small grace window (one poll interval + connect slack), not the full
    generation timeout, because the adapter's poll loop checks the deadline
    each iteration.
    """
    _base_url()
    duration_seconds = _env_int("LOFI_UAT_ACE_STEP_SECONDS", 10)
    poll_interval = _env_float("LOFI_UAT_ACE_STEP_POLL_SECONDS", 5.0)
    inference_steps = _env_int("LOFI_UAT_ACE_STEP_INFERENCE_STEPS", 8)
    seed = _env_int("LOFI_UAT_ACE_STEP_SEED", 12345)

    # A deadline below the achievable generation time; deliberately tiny.
    impossible_timeout = 1.0
    grace = poll_interval + 30.0

    manager = _make_manager(
        tmp_path,
        base_url=_base_url(),
        api_key=_api_key(),
        render_seconds_limit=duration_seconds,
        timeout_seconds=impossible_timeout,
        poll_interval_seconds=poll_interval,
        connect_timeout_seconds=10.0,
        inference_steps=inference_steps,
    )
    try:
        started = time.monotonic()
        manager.start_session(_make_request(duration_seconds, seed))
        outcome = _wait_for_terminal(manager, timeout=impossible_timeout + grace)
        elapsed = time.monotonic() - started

        assert outcome["state"] == BackendState.ERROR, (
            f"expected ERROR state for impossible timeout, got {outcome}"
        )
        error_text = (outcome.get("error") or "").lower()
        assert "timed out" in error_text or "timeout" in error_text, (
            f"error should surface a timeout, got: {outcome.get('error')!r}"
        )
        assert elapsed <= impossible_timeout + grace + 60.0, (
            f"timeout surfaced too late: {elapsed:.1f}s vs bound "
            f"{impossible_timeout + grace + 60.0:.1f}s"
        )
    finally:
        manager.shutdown()
