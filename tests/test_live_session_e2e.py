"""Live end-to-end session test: the TUI-facing runtime + SessionManager path
against a real ACE-Step-1.5 HTTP service.

This test drives the app's own construction path (``AppConfig`` →
``runtime.build_session_manager``) rather than instantiating the adapter
directly, so regressions in real config plumbing (backend selection,
chunk/timing resolution, status transitions, output/history persistence)
fail here even though the mock-backed suite passes.

The test is marked ``live`` and skips cleanly when
``LOFI_UAT_ACE_STEP_BASE_URL`` is unset (via the shared ``live_ace_step_config``
fixture), so the default suite stays fully hermetic.

Environment variables (see ``docs/user-acceptance-testing.md`` and
``tests/conftest.py``):

- ``LOFI_UAT_ACE_STEP_BASE_URL`` — required; the live service base URL.
- ``LOFI_UAT_ACE_STEP_API_KEY`` — optional; the service API key.
- ``LOFI_UAT_ACE_STEP_SECONDS`` — seconds to render (default 10).
- ``LOFI_UAT_ACE_STEP_TIMEOUT_SECONDS`` — generation timeout in seconds (default 1800).
- ``LOFI_UAT_ACE_STEP_POLL_SECONDS`` — poll interval (default 5).
- ``LOFI_UAT_ACE_STEP_INFERENCE_STEPS`` — inference steps (default 8).
- ``LOFI_UAT_ACE_STEP_SEED`` — deterministic seed (default 12345).
- ``LOFI_UAT_OUTPUT_DIR`` — artifact root for this run (default ``.uat/ace-step-http``).

Documented tolerances for real audio:

- Wall-clock wait bound: ``LOFI_UAT_ACE_STEP_TIMEOUT_SECONDS + 120`` seconds
  (the adapter timeout plus a grace window for format/enrichment calls and
  audio download).
- Duration tolerance: rendered audio length must land within ``+50% / -15%``
  of the requested duration. The lower bound absorbs edge-silence trimming
  and crossfade stitching; the upper bound absorbs chunk-boundary overshoot.
- Silence: RMS must exceed the ``is_silent`` threshold (1e-4).
- Clipping: peak must stay below the ``is_clipped`` threshold (0.99).
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from lofi_focus_tui.audio.normalization import is_clipped, is_silent, peak, rms
from lofi_focus_tui.audio.wav import read_wav_file
from lofi_focus_tui.config import AppConfig
from lofi_focus_tui.domain import BackendState, EnergyLevel, SessionRequest
from lofi_focus_tui.runtime import build_session_manager

# Wall-clock grace on top of the configured generation timeout, for the
# optional /format_input enrichment call, chunk stitching, and audio download.
WAIT_GRACE_SECONDS = 120.0
# Poll the health state at 0.2 s resolution while the generation runs.
POLL_SECONDS = 0.2
# Documented duration tolerance against the requested render length.
DURATION_TOLERANCE_LOW = 0.85
DURATION_TOLERANCE_HIGH = 1.5


def _make_request(seconds: int, seed: int) -> SessionRequest:
    # ``duration_minutes`` has a 5-minute floor (the TUI only offers real
    # focus durations); ``render_seconds_limit`` bounds the actual render.
    return SessionRequest(
        focus="deep_work",
        preset="classic_lofi",
        duration_minutes=5,
        energy=EnergyLevel.STEADY,
        style_tags=["lofi", "instrumental", "warm tape"],
        avoid_tags=["vocals", "speech", "harsh clipping"],
        seed=seed,
    )


def _wait_for_terminal(manager, timeout: float) -> dict:
    """Poll ``manager.health()`` until the session leaves GENERATING.

    Returns the last status as a dict. Raises ``AssertionError`` if the
    session is still generating after ``timeout`` seconds (a hang).
    """
    deadline = time.monotonic() + timeout
    last: dict | None = None
    while time.monotonic() < deadline:
        status = manager.health()
        last = status.model_dump()
        if status.state != BackendState.GENERATING:
            return last
        time.sleep(POLL_SECONDS)
    raise AssertionError(
        f"generation did not reach a terminal state within {timeout:g}s; last status: {last}"
    )


def _wait_for_playing(manager, timeout: float) -> dict:
    """Poll until the completed session reaches a ready/playing state.

    With playback disabled (the default under UAT) a completed generation
    lands in PLAYING with a "generated; playback disabled" message; READY is
    also accepted. Raises ``AssertionError`` if neither is reached in time.
    """
    deadline = time.monotonic() + timeout
    last: dict | None = None
    while time.monotonic() < deadline:
        status = manager.health()
        last = status.model_dump()
        if status.state in (BackendState.PLAYING, BackendState.READY):
            return last
        if status.state in (BackendState.ERROR, BackendState.IDLE):
            raise AssertionError(f"session never reached playing/ready; last status: {last}")
        time.sleep(POLL_SECONDS)
    raise AssertionError(
        f"session did not reach playing/ready within {timeout:g}s; last status: {last}"
    )


@pytest.mark.live
def test_live_session_e2e_runtime_and_session_manager(tmp_path, live_ace_step_config):
    """End-to-end: AppConfig → runtime.build_session_manager → real generation.

    Asserts the observable contract the TUI relies on: the real lifecycle
    transitions (idle → generating → playing/ready), real audio properties
    (sample_rate > 0, non-silent, not clipped, duration within tolerance),
    persistence (audio.wav + metadata.json + history), and a clean
    stop_session()/shutdown().
    """
    cfg = live_ace_step_config
    # Keep the run hermetic: no audio device, outputs and history confined to
    # an isolated UAT dir; never touch the user's real cache.
    os.environ["LOFI_PLAYBACK"] = "none"
    output_root = cfg.output_dir / "e2e-runtime"
    config = AppConfig.model_validate(
        {
            "generation": {
                "backend": "ace-step-http",
                "inference_steps": cfg.inference_steps,
                "batch_size": 1,
            },
            "ace_step_http": {
                "base_url": cfg.base_url,
                "api_key": cfg.api_key,
                "timeout_seconds": cfg.timeout_seconds,
            },
            "quality": {"backend": "none", "auto_refine": False},
        }
    )

    manager = build_session_manager(config)
    # The runtime builder points output/history at the user cache; the live
    # gate must not, so redirect both before any task runs.
    from lofi_focus_tui.audio.output import OutputManager
    from lofi_focus_tui.history import HistoryStore

    manager.output_manager = OutputManager(output_root)
    manager.history_store = HistoryStore(output_root / "history.jsonl")
    manager.refinement_path = output_root / "refinement.json"

    request = _make_request(cfg.seconds, cfg.seed)
    # Bound the render: the config path above does not expose the UAT
    # short-duration override, so set it directly on the manager.
    manager.render_seconds_limit = cfg.seconds

    try:
        assert manager.health().state == BackendState.IDLE, (
            f"a fresh manager should start idle, got {manager.health().model_dump()}"
        )

        started = manager.start_session(request)
        assert started.state == BackendState.GENERATING, (
            f"a started session should be generating, got {started.model_dump()}"
        )
        session_id = started.active_session_id
        assert session_id, "started session must carry an active_session_id"

        final = _wait_for_terminal(manager, timeout=cfg.timeout_seconds + WAIT_GRACE_SECONDS)
        assert final["state"] in (BackendState.PLAYING, BackendState.READY), (
            f"completed session should be playing/ready, got {final}"
        )
        playing = _wait_for_playing(manager, timeout=cfg.timeout_seconds + WAIT_GRACE_SECONDS)
        assert playing.get("output_path"), "completed session must expose an output_path"

        # --- Persistence: audio.wav + metadata.json ---
        audio_path = manager.history_store.find(session_id)
        assert audio_path is not None, f"session {session_id} missing from history"
        assert Path(audio_path.audio_path).is_file(), (
            f"saved audio.wav missing: {audio_path.audio_path}"
        )
        assert Path(audio_path.metadata_path).is_file(), (
            f"saved metadata.json missing: {audio_path.metadata_path}"
        )
        metadata = json.loads(Path(audio_path.metadata_path).read_text(encoding="utf-8"))
        assert metadata.get("seed") == cfg.seed, (
            f"metadata should record the requested seed, got {metadata.get('seed')!r}"
        )
        assert metadata.get("duration_seconds") == cfg.seconds, (
            "metadata should record the requested duration, got "
            f"{metadata.get('duration_seconds')!r}"
        )
        assert metadata.get("generation"), (
            "metadata should carry ACE-Step generation metadata"
        )
        backend = (metadata.get("generation") or {}).get("backend") or metadata.get("device")
        assert backend, f"metadata should record the generation backend, got {metadata!r}"

        # --- Audio contract on the saved WAV ---
        audio, sample_rate = read_wav_file(Path(audio_path.audio_path))
        assert sample_rate > 0, f"saved audio must have a positive sample rate, got {sample_rate}"
        assert not is_silent(audio), "saved audio must be non-silent"
        assert not is_clipped(audio), "saved audio must not be clipped"
        assert rms(audio) > 0.0 and peak(audio) > 0.0, "saved audio must carry real signal"

        rendered_seconds = len(audio) / sample_rate
        requested_seconds = cfg.seconds
        ratio = rendered_seconds / requested_seconds
        assert DURATION_TOLERANCE_LOW <= ratio <= DURATION_TOLERANCE_HIGH, (
            f"rendered {rendered_seconds:.1f}s is outside the documented tolerance "
            f"[{DURATION_TOLERANCE_LOW}, {DURATION_TOLERANCE_HIGH}] of the requested "
            f"{requested_seconds}s (ratio {ratio:.2f})"
        )

        stopped = manager.stop_session()
        assert stopped.state == BackendState.IDLE, (
            f"stop_session should leave the session idle, got {stopped.state}"
        )
    finally:
        manager.shutdown()
