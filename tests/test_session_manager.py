import json
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from threading import Event, Lock, Thread

import numpy as np
import pytest

from lofi_focus_tui import composition
from lofi_focus_tui.audio.output import OutputManager
from lofi_focus_tui.backend.session_manager import SessionManager
from lofi_focus_tui.domain import BackendState, EnergyLevel, SessionRequest
from lofi_focus_tui.generation.base import GenerationCancelledError, GenerationResult
from lofi_focus_tui.generation.mock import MockModelAdapter
from lofi_focus_tui.generation.settings import GenerationSettings
from lofi_focus_tui.history import HistoryStore, SessionRecord
from lofi_focus_tui.options import PRESET_OPTIONS


def make_request(generation=None):
    return SessionRequest(
        focus="deep_work",
        preset="classic_lofi",
        duration_minutes=30,
        energy=EnergyLevel.STEADY,
        style_tags=["lofi"],
        avoid_tags=["vocals"],
        generation=generation,
    )


class BlockingRecordingModel:
    name = "blocking-recording"

    def __init__(self) -> None:
        self.started = Event()
        self.release = Event()
        self.settings = None
        self.duration_seconds = None

    def generate(self, blueprint, duration_seconds, settings=None):
        self.started.set()
        self.release.wait(timeout=1.0)
        self.settings = settings
        self.duration_seconds = duration_seconds
        return GenerationResult(
            audio=np.zeros(duration_seconds * 44100, dtype=np.float32),
            sample_rate=44100,
            duration_seconds=duration_seconds,
            metadata={
                "session_id": blueprint.session_id,
                "backend": self.name,
                "output_path": f"{blueprint.session_id}.wav",
            },
        )


class CooperativeShutdownModel:
    name = "cooperative-shutdown"

    def __init__(self) -> None:
        self.started = Event()
        self.cancel_seen = Event()
        self.closed = Event()
        self.close_calls = 0

    def generate(self, blueprint, duration_seconds, settings=None, cancel_event=None):
        self.started.set()
        assert cancel_event is not None
        cancel_event.wait(timeout=2.5)
        self.cancel_seen.set()
        raise GenerationCancelledError("generation cancelled")

    def close(self) -> None:
        self.close_calls += 1
        self.closed.set()


class DelayedShutdownModel:
    name = "delayed-shutdown"

    def __init__(self) -> None:
        self.started = Event()
        self.release = Event()
        self.closed = Event()

    def generate(self, blueprint, duration_seconds, settings=None):
        self.started.set()
        self.release.wait()
        return GenerationResult(
            audio=np.zeros(duration_seconds * 44100, dtype=np.float32),
            sample_rate=44100,
            duration_seconds=duration_seconds,
            metadata={"session_id": blueprint.session_id, "backend": self.name},
        )

    def close(self) -> None:
        self.closed.set()


def test_start_session_returns_generating_before_generation_finishes():
    model = BlockingRecordingModel()
    manager = SessionManager(model=model)
    status = manager.start_session(
        make_request(),
    )

    assert status.state == BackendState.GENERATING
    assert status.active_session_id is not None
    assert status.active_task_id is not None
    assert status.progress == 0.0
    assert status.backend == "blocking-recording"

    model.release.set()
    final_status = manager.wait_for_active_task()

    assert final_status.state == BackendState.PLAYING
    assert final_status.progress == 1.0
    assert final_status.active_task_id == status.active_task_id
    assert final_status.output_path is not None
    assert final_status.output_path.endswith(".wav")


def test_generating_status_shows_elapsed_and_moving_progress():
    class IndefiniteBlockingModel:
        name = "indefinite-blocking"

        def __init__(self) -> None:
            self.started = Event()
            self.release = Event()

        def generate(self, blueprint, duration_seconds, settings=None):
            self.started.set()
            self.release.wait()
            return GenerationResult(
                audio=np.zeros(duration_seconds * 44100, dtype=np.float32),
                sample_rate=44100,
                duration_seconds=duration_seconds,
                metadata={
                    "session_id": blueprint.session_id,
                    "backend": self.name,
                    "output_path": f"{blueprint.session_id}.wav",
                },
            )

    model = IndefiniteBlockingModel()
    manager = SessionManager(model=model)
    manager.start_session(make_request())
    first = None
    try:
        assert model.started.wait(timeout=2.0)
        # Freshly published status messages are held for a few seconds before
        # the elapsed ticker takes the message line back.
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            first = manager.health()
            if "elapsed" in first.message:
                break
            time.sleep(0.2)
        time.sleep(0.3)
        second = manager.health()
    finally:
        model.release.set()
    final_status = manager.wait_for_active_task()

    assert first is not None
    assert first.state == BackendState.GENERATING
    assert "elapsed" in first.message
    assert 0.0 < first.progress < 0.95
    assert "elapsed" in second.message
    assert second.progress > first.progress
    assert second.progress < 0.95
    assert final_status.state == BackendState.PLAYING
    assert final_status.progress == 1.0
    assert "elapsed" not in final_status.message


def test_generated_sessions_are_persisted_in_stereo(tmp_path):
    import wave

    output_manager = OutputManager(tmp_path / "outputs")
    manager = SessionManager(
        model=MockModelAdapter(),  # returns mono audio
        output_manager=output_manager,
        render_seconds_limit=1,
    )

    manager.start_session(make_request())
    final_status = manager.wait_for_active_task()

    assert final_status.state == BackendState.PLAYING
    with wave.open(str(final_status.output_path), "rb") as wav:
        assert wav.getnchannels() == 2


class FadingEdgeModel:
    """Mimics the observed backend behavior: every chunk closes like a song.

    Chunk audio is loud music with a multi-second fade-out tail and a fade-in
    head, exactly what produced the near-silence dips at internal seams in the
    2026-10-15 UAT. Each chunk uses a different pitch, like the real backend's
    independent takes.
    """

    name = "fading-edge"
    sample_rate = 1000

    def __init__(self) -> None:
        self._call_index = 0

    def generate(self, blueprint, duration_seconds, settings=None):
        sr = self.sample_rate
        total = duration_seconds * sr
        t = np.arange(total, dtype=np.float64) / sr
        frequency = 55.0 + 7.0 * self._call_index
        self._call_index += 1
        music = 0.3 * np.sin(2 * np.pi * frequency * t)
        fades = np.ones(total)
        fade_seconds = min(3.0, duration_seconds / 3)
        fade_in = int(fade_seconds * sr)
        fades[:fade_in] = np.linspace(0.0, 1.0, fade_in)
        fades[-fade_in:] = np.linspace(1.0, 0.0, fade_in)
        audio = (music * fades).astype(np.float32)
        return GenerationResult(
            audio=audio,
            sample_rate=sr,
            duration_seconds=duration_seconds,
            metadata={"session_id": blueprint.session_id, "backend": self.name},
        )


class FlakyChunkModel:
    """Fails one chunk generation once, then succeeds — like a backend that
    intermittently returns NaN latents."""

    name = "flaky-chunk"
    sample_rate = 1000

    def __init__(self, fail_on_call: int = 1) -> None:
        self.fail_on_call = fail_on_call
        self.calls = 0

    def generate(self, blueprint, duration_seconds, settings=None):
        self.calls += 1
        if self.calls == self.fail_on_call:
            raise RuntimeError("Music generation failed: NaN latents")
        audio = np.full(duration_seconds * self.sample_rate, 0.2, dtype=np.float32)
        return GenerationResult(
            audio=audio,
            sample_rate=self.sample_rate,
            duration_seconds=duration_seconds,
            metadata={"session_id": blueprint.session_id, "backend": self.name},
        )


class AlwaysFailingModel:
    name = "always-failing"

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, blueprint, duration_seconds, settings=None):
        self.calls += 1
        raise RuntimeError("Music generation failed: NaN latents")


def test_chunk_generation_retries_transient_backend_failure():
    model = FlakyChunkModel(fail_on_call=2)
    playback = RecordingPlayback()
    manager = SessionManager(
        model=model,
        playback=playback,
        chunk_seconds=10,
        render_seconds_limit=20,  # two 10s chunks
    )

    manager.start_session(make_request().model_copy(update={"duration_minutes": 5}))
    final_status = manager.wait_for_active_task()

    assert final_status.state == BackendState.PLAYING
    assert model.calls == 3  # chunk 1 + chunk 2 failed once + chunk 2 retry


def test_chunk_generation_fails_after_exhausted_retries():
    model = AlwaysFailingModel()
    manager = SessionManager(
        model=model,
        playback=RecordingPlayback(),
        chunk_seconds=10,
        render_seconds_limit=20,
    )

    manager.start_session(make_request().model_copy(update={"duration_minutes": 5}))
    final_status = manager.wait_for_active_task()

    assert final_status.state == BackendState.ERROR
    assert model.calls == 3  # max_chunk_attempts default
    assert "failed after 3 attempts" in (final_status.error or "")


def test_chunk_seams_do_not_dip_to_silence_when_model_fades_edges():
    model = FadingEdgeModel()
    playback = RecordingPlayback()
    manager = SessionManager(
        model=model,
        playback=playback,
        chunk_seconds=10,
        render_seconds_limit=20,  # two 10s chunks, keeps the test fast
    )
    manager.start_session(
        make_request().model_copy(update={"duration_minutes": 5}),
    )
    manager.wait_for_active_task()
    stitched = playback.loaded.audio.mean(axis=1)  # stereo -> mono for metering
    sr = model.sample_rate

    # Meter the central half only: the session's own intro/outro fades are
    # kept by design, but the internal seam must sit in loud music.
    window = int(0.2 * sr)
    start = len(stitched) // 4
    end = (3 * len(stitched)) // 4
    window_rms = [
        float(np.sqrt(np.mean(np.square(stitched[i : i + window]))))
        for i in range(start, end - window, window)
    ]

    # Before the fix the seam region measured ~0.0007; loud passages sit near
    # 0.2. Every seam-side window must stay comfortably above silence.
    assert min(window_rms) > 0.05


def test_start_session_eventually_reports_playing_status():
    manager = SessionManager(model=MockModelAdapter())
    status = manager.start_session(make_request())
    final_status = manager.wait_for_active_task()

    assert status.state == "generating"
    assert final_status.state == "playing"
    assert final_status.active_session_id is not None
    assert final_status.backend == "mock"


class RecordingModel:
    name = "recording"

    def __init__(self):
        self.settings = None
        self.duration_seconds = None

    def generate(self, blueprint, duration_seconds, settings=None):
        self.settings = settings
        self.duration_seconds = duration_seconds
        return GenerationResult(
            audio=np.zeros(duration_seconds * 44100, dtype=np.float32),
            sample_rate=44100,
            duration_seconds=duration_seconds,
            metadata={"session_id": blueprint.session_id, "backend": self.name},
        )


class RecordingPlayback:
    def __init__(self) -> None:
        self.loaded = None
        self.paused = False
        self.resumed = False
        self.stopped = False

    def load(self, result):
        self.loaded = result

    def pause(self) -> bool:
        self.paused = True
        return True

    def resume(self) -> bool:
        self.resumed = True
        return True

    def stop(self) -> None:
        self.stopped = True


class SequencedBlockingModel:
    name = "sequenced-blocking"

    def __init__(self) -> None:
        self._lock = Lock()
        self.started = [Event(), Event()]
        self.release = [Event(), Event()]
        self.call_count = 0

    def generate(self, blueprint, duration_seconds, settings=None):
        with self._lock:
            call_index = self.call_count
            self.call_count += 1
        self.started[call_index].set()
        self.release[call_index].wait(timeout=1.0)
        return GenerationResult(
            audio=np.zeros(duration_seconds * 44100, dtype=np.float32),
            sample_rate=44100,
            duration_seconds=duration_seconds,
            metadata={"session_id": blueprint.session_id, "backend": self.name},
        )


class FirstQuickSecondBlockingModel:
    name = "first-quick-second-blocking"

    def __init__(self) -> None:
        self._lock = Lock()
        self.call_count = 0
        self.second_started = Event()
        self.release_second = Event()

    def generate(self, blueprint, duration_seconds, settings=None):
        with self._lock:
            self.call_count += 1
            call_count = self.call_count
        if call_count == 2:
            self.second_started.set()
            self.release_second.wait(timeout=1.0)
        return GenerationResult(
            audio=np.zeros(duration_seconds * 44100, dtype=np.float32),
            sample_rate=44100,
            duration_seconds=duration_seconds,
            metadata={"session_id": blueprint.session_id, "backend": self.name},
        )


class ChunkRecordingModel:
    name = "chunk-recording"

    def __init__(self) -> None:
        self.calls = []

    def generate(self, blueprint, duration_seconds, settings=None):
        self.calls.append((blueprint, duration_seconds, settings))
        value = 0.05 + (len(self.calls) * 0.001)
        return GenerationResult(
            audio=np.full(duration_seconds * 10, value, dtype=np.float32),
            sample_rate=10,
            duration_seconds=duration_seconds,
            metadata={
                "session_id": blueprint.session_id,
                "backend": self.name,
                "chunk": str(len(self.calls)),
            },
        )


class CancelAwareChunkModel:
    name = "cancel-aware-chunk"

    def __init__(self) -> None:
        self.calls = 0
        self.started_second = Event()
        self.release_second = Event()

    def generate(self, blueprint, duration_seconds, settings=None, cancel_event=None):
        self.calls += 1
        if self.calls == 2:
            self.started_second.set()
            self.release_second.wait(timeout=1.0)
        return GenerationResult(
            audio=np.full(duration_seconds * 10, 0.05, dtype=np.float32),
            sample_rate=10,
            duration_seconds=duration_seconds,
            metadata={"session_id": blueprint.session_id, "backend": self.name},
        )


class CancelAwareSequentialModel:
    name = "cancel-aware-sequential"

    def __init__(self) -> None:
        self._lock = Lock()
        self.started = [Event(), Event()]
        self.release = [Event(), Event()]
        self.cancel_seen = []
        self.call_count = 0

    def generate(self, blueprint, duration_seconds, settings=None, cancel_event=None):
        with self._lock:
            call_index = self.call_count
            self.call_count += 1
        self.started[call_index].set()
        self.release[call_index].wait(timeout=1.0)
        cancelled = cancel_event is not None and cancel_event.is_set()
        self.cancel_seen.append(cancelled)
        if cancelled:
            raise GenerationCancelledError("generation cancelled")
        return GenerationResult(
            audio=np.zeros(duration_seconds * 44100, dtype=np.float32),
            sample_rate=44100,
            duration_seconds=duration_seconds,
            metadata={"session_id": blueprint.session_id, "backend": self.name},
        )


class BoundaryRetryModel:
    name = "boundary-retry"

    def __init__(self) -> None:
        self.blueprints = []
        self.values = [0.05, 0.9, 0.052]

    def generate(self, blueprint, duration_seconds, settings=None):
        self.blueprints.append(blueprint)
        value = self.values[len(self.blueprints) - 1]
        return GenerationResult(
            audio=np.full(duration_seconds * 10, value, dtype=np.float32),
            sample_rate=10,
            duration_seconds=duration_seconds,
            metadata={"session_id": blueprint.session_id, "backend": self.name},
        )


class OrdinaryWarningModel:
    name = "ordinary-warning"

    def __init__(self) -> None:
        self.blueprints = []
        self.values = [0.05, 0.30, 0.30]

    def generate(self, blueprint, duration_seconds, settings=None):
        self.blueprints.append(blueprint)
        value = self.values[len(self.blueprints) - 1]
        return GenerationResult(
            audio=np.full(duration_seconds * 10, value, dtype=np.float32),
            sample_rate=10,
            duration_seconds=duration_seconds,
            metadata={"session_id": blueprint.session_id, "backend": self.name},
        )


class AlwaysBadBoundaryModel:
    name = "always-bad-boundary"

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, blueprint, duration_seconds, settings=None):
        self.calls += 1
        value = 0.05 if self.calls == 1 else 0.90
        return GenerationResult(
            audio=np.full(duration_seconds * 10, value, dtype=np.float32),
            sample_rate=10,
            duration_seconds=duration_seconds,
            metadata={"session_id": blueprint.session_id, "backend": self.name},
        )


def test_start_session_passes_generation_settings_to_model():
    model = RecordingModel()
    manager = SessionManager(model=model)
    settings = GenerationSettings(inference_steps=12, seed=99)

    manager.start_session(make_request(generation=settings))
    manager.wait_for_active_task()

    assert model.settings == settings


def test_session_manager_uses_injected_playback_manager():
    playback = RecordingPlayback()
    manager = SessionManager(model=MockModelAdapter(), playback=playback)

    manager.start_session(make_request())
    final_status = manager.wait_for_active_task()
    manager.pause_session()
    manager.resume_session()
    manager.stop_session()

    assert final_status.state == BackendState.PLAYING
    assert playback.loaded is not None
    assert playback.paused is True
    assert playback.resumed is True
    assert playback.stopped is True


def test_stop_session_keeps_stopped_status_after_generation_finishes():
    model = BlockingRecordingModel()
    manager = SessionManager(model=model)

    manager.start_session(make_request())
    assert model.started.wait(timeout=1.0)
    stopped_status = manager.stop_session()
    model.release.set()
    final_status = manager.wait_for_active_task()

    assert stopped_status.state == BackendState.IDLE
    assert final_status.state == BackendState.IDLE
    assert final_status.message == "stopped"
    assert manager.playback.current is None


def test_stop_session_clears_loaded_playback():
    manager = SessionManager(model=MockModelAdapter())

    manager.start_session(make_request())
    manager.wait_for_active_task()
    assert manager.playback.current is not None

    status = manager.stop_session()

    assert status.state == BackendState.IDLE
    assert manager.playback.current is None
    assert manager.playback.paused is False


def test_starting_new_session_stops_existing_playback():
    model = FirstQuickSecondBlockingModel()
    manager = SessionManager(model=model)

    manager.start_session(make_request())
    first_status = manager.wait_for_active_task()
    assert first_status.state == BackendState.PLAYING
    assert manager.playback.current is not None

    second_status = manager.start_session(make_request(), keep_playing=False)

    assert second_status.state == BackendState.GENERATING
    assert manager.playback.current is None

    model.release_second.set()
    final_status = manager.wait_for_active_task()
    assert final_status.state == BackendState.PLAYING


def test_resume_without_loaded_audio_does_not_report_playing():
    manager = SessionManager(model=MockModelAdapter())

    status = manager.resume_session()

    assert status.state == BackendState.IDLE
    assert status.message == "ready"


def test_new_session_ignores_previous_task_completion():
    model = SequencedBlockingModel()
    manager = SessionManager(model=model)

    first_status = manager.start_session(make_request())
    assert model.started[0].wait(timeout=1.0)
    second_status = manager.start_session(make_request())

    model.release[0].set()
    assert model.started[1].wait(timeout=1.0)

    current_status = manager.health()
    assert current_status.active_task_id == second_status.active_task_id
    assert current_status.active_task_id != first_status.active_task_id
    assert current_status.state == BackendState.GENERATING

    model.release[1].set()
    final_status = manager.wait_for_active_task()

    assert final_status.state == BackendState.PLAYING
    assert final_status.active_task_id == second_status.active_task_id


def test_generation_status_uses_legacy_path_metadata_as_output_path():
    class PathMetadataModel:
        name = "path-metadata"

        def generate(self, blueprint, duration_seconds, settings=None):
            return GenerationResult(
                audio=np.zeros(duration_seconds * 44100, dtype=np.float32),
                sample_rate=44100,
                duration_seconds=duration_seconds,
                metadata={
                    "session_id": blueprint.session_id,
                    "backend": self.name,
                    "path": "rendered.wav",
                },
            )

    manager = SessionManager(model=PathMetadataModel())

    manager.start_session(make_request())
    final_status = manager.wait_for_active_task()

    assert final_status.output_path == "rendered.wav"


def test_successful_generation_persists_output_and_history(tmp_path):
    output_manager = OutputManager(tmp_path / "outputs")
    history_store = HistoryStore(tmp_path / "history.jsonl")
    manager = SessionManager(
        model=MockModelAdapter(),
        output_manager=output_manager,
        history_store=history_store,
        render_seconds_limit=1,
    )

    request = make_request().model_copy(update={"focus": "coding", "preset": "ambient_tape"})
    manager.start_session(request)
    final_status = manager.wait_for_active_task()

    assert final_status.state == BackendState.PLAYING
    assert final_status.output_path is not None
    audio_path = Path(final_status.output_path)
    assert audio_path.exists()
    record = history_store.list(limit=1)[0]
    assert record.audio_path == str(audio_path)
    assert record.focus == "coding"
    assert record.preset == "ambient_tape"
    assert final_status.recent_sessions == [f"{record.session_id[:8]} ambient_tape"]
    metadata = json.loads(Path(record.metadata_path).read_text(encoding="utf-8"))
    assert metadata["request"]["focus"] == record.focus == "coding"
    assert metadata["request"]["preset"] == record.preset == "ambient_tape"
    assert metadata["plan"]["focus"] == record.focus
    assert metadata["plan"]["preset"] == record.preset
    assert metadata["blueprint"]["session_id"] == record.session_id
    assert metadata["seed"] == record.seed


def test_start_session_uses_generation_defaults_when_request_omits_settings():
    model = RecordingModel()
    defaults = GenerationSettings(inference_steps=18, seed=77)
    manager = SessionManager(model=model, generation_defaults=defaults)

    manager.start_session(make_request())
    manager.wait_for_active_task()

    assert model.settings == defaults


def test_start_session_request_generation_overrides_defaults():
    model = RecordingModel()
    defaults = GenerationSettings(inference_steps=18, seed=77)
    request_settings = GenerationSettings(inference_steps=12, seed=99)
    manager = SessionManager(model=model, generation_defaults=defaults)

    manager.start_session(make_request(generation=request_settings))
    manager.wait_for_active_task()

    assert model.settings == request_settings


def test_start_session_uses_configured_render_seconds_limit():
    model = RecordingModel()
    manager = SessionManager(model=model, render_seconds_limit=12)

    manager.start_session(make_request())
    manager.wait_for_active_task()

    assert model.duration_seconds == 12


def test_chunked_generation_splits_long_session_and_reports_progress():
    model = ChunkRecordingModel()
    playback = RecordingPlayback()
    manager = SessionManager(model=model, playback=playback, chunk_seconds=60)

    status = manager.start_session(make_request().model_copy(update={"duration_minutes": 5}))
    final_status = manager.wait_for_active_task()

    assert status.chunk_count == 5
    assert status.chunk_index == 0
    assert final_status.state == BackendState.PLAYING
    assert final_status.chunk_count == 5
    assert final_status.chunk_index == 5
    assert [duration for _blueprint, duration, _settings in model.calls] == [60, 60, 60, 60, 60]
    assert model.calls[0][0].section == "warmup"
    assert model.calls[-1][0].section == "cooldown"
    # 5 chunks of 60s at 10 Hz with a 2s crossfade at each of the 4 seams:
    # 3000 - 4*20 = 2920 samples, upmixed to two channels.
    assert playback.loaded.duration_seconds == 292.0
    assert playback.loaded.audio.shape == (2920, 2)


def test_chunked_generation_records_numeric_durations_in_metadata():
    model = ChunkRecordingModel()
    playback = RecordingPlayback()
    manager = SessionManager(model=model, playback=playback, chunk_seconds=60)

    manager.start_session(make_request().model_copy(update={"duration_minutes": 5}))
    manager.wait_for_active_task()

    metadata = playback.loaded.metadata
    assert metadata["chunk_count"] == 5
    assert metadata["requested_duration_seconds"] == 300
    assert isinstance(metadata["requested_duration_seconds"], int)
    assert isinstance(metadata["actual_duration_seconds"], float)


def test_chunked_generation_reuses_one_prompt_blueprint_lineage(monkeypatch):
    base_calls = []
    base_blueprints = []
    chunk_calls = []

    def record_base(plan):
        base_calls.append((plan,))
        blueprint = composition.create_blueprint(plan)
        base_blueprints.append(blueprint)
        return blueprint

    def record_chunk(plan, chunk_index, chunk_count, **kwargs):
        chunk_calls.append((plan, chunk_index, chunk_count, kwargs))
        return composition.create_chunk_blueprint(plan, chunk_index, chunk_count, **kwargs)

    monkeypatch.setattr(
        "lofi_focus_tui.backend.session_manager.create_blueprint", record_base
    )
    monkeypatch.setattr(
        "lofi_focus_tui.backend.session_manager.create_chunk_blueprint", record_chunk
    )

    model = OrdinaryWarningModel()
    manager = SessionManager(model=model, playback=RecordingPlayback(), chunk_seconds=100)
    request = make_request().model_copy(
        update={
            "duration_minutes": 5,
            "energy": EnergyLevel.HIGH,
            "prompt": "late-night rainy room",
            "vocal_mode": "vocals",
        }
    )

    manager.start_session(request)
    manager.wait_for_active_task()

    plan = base_calls[0][0]
    blueprint = base_blueprints[0]
    assert len(base_calls) == 1
    assert len(chunk_calls) == 3
    assert base_calls[0][0] is chunk_calls[0][0]
    assert all(call[0] is base_calls[0][0] for call in chunk_calls)
    assert all(call[3]["base_blueprint"] is blueprint for call in chunk_calls)
    assert chunk_calls == [
        (plan, 0, 3, {"continuation_constraints": [], "base_blueprint": blueprint}),
        (
            plan,
            1,
            3,
            {"continuation_constraints": [], "base_blueprint": blueprint},
        ),
        (
            plan,
            2,
            3,
            {
                "continuation_constraints": [
                    "match the previous chunk's loudness at the transition"
                ],
                "base_blueprint": blueprint,
            },
        ),
    ]
    assert all(chunk.prompt == "late-night rainy room" for chunk in model.blueprints)
    assert all(chunk.energy == EnergyLevel.HIGH for chunk in model.blueprints)
    assert all(chunk.vocal_mode == "vocals" for chunk in model.blueprints)
    assert model.blueprints[2].continuation_constraints == [
        "match the previous chunk's loudness at the transition",
        "begins mid-groove at full energy, continuing the established texture",
    ]


def test_five_minute_session_uses_one_five_minute_chunk():
    model = ChunkRecordingModel()
    manager = SessionManager(model=model, playback=RecordingPlayback(), chunk_seconds=600)

    manager.start_session(make_request().model_copy(update={"duration_minutes": 5}))
    manager.wait_for_active_task()

    assert [duration for _blueprint, duration, _settings in model.calls] == [300]


def test_longer_session_uses_ten_minute_chunks_and_final_remainder():
    model = ChunkRecordingModel()
    manager = SessionManager(model=model, playback=RecordingPlayback(), chunk_seconds=600)

    manager.start_session(make_request().model_copy(update={"duration_minutes": 11}))
    manager.wait_for_active_task()

    assert [duration for _blueprint, duration, _settings in model.calls] == [600, 60]


def test_chunked_generation_retries_failed_boundary_once():
    model = BoundaryRetryModel()
    manager = SessionManager(model=model, playback=RecordingPlayback(), chunk_seconds=150)

    manager.start_session(make_request().model_copy(update={"duration_minutes": 5}))
    final_status = manager.wait_for_active_task()

    assert final_status.state == BackendState.PLAYING
    assert final_status.chunk_count == 2
    assert final_status.chunk_index == 2
    assert len(model.blueprints) == 3
    assert model.blueprints[1].seed == model.blueprints[0].seed
    assert model.blueprints[2].seed == model.blueprints[0].seed + 2
    assert "avoid a sharp transient at the transition" in (
        model.blueprints[2].continuation_constraints
    )


def test_ordinary_boundary_warning_updates_next_prompt_without_retrying():
    model = OrdinaryWarningModel()
    manager = SessionManager(model=model, playback=RecordingPlayback(), chunk_seconds=100)

    manager.start_session(make_request().model_copy(update={"duration_minutes": 5}))
    final_status = manager.wait_for_active_task()

    assert final_status.state == BackendState.PLAYING
    assert len(model.blueprints) == 3
    assert model.blueprints[2].continuation_constraints == [
        "match the previous chunk's loudness at the transition",
        "begins mid-groove at full energy, continuing the established texture",
    ]


def test_chunk_metadata_records_profiles_boundaries_and_handoffs():
    model = OrdinaryWarningModel()
    playback = RecordingPlayback()
    manager = SessionManager(model=model, playback=playback, chunk_seconds=100)

    manager.start_session(make_request().model_copy(update={"duration_minutes": 5}))
    manager.wait_for_active_task()

    chunks = playback.loaded.metadata["chunks"]
    assert len(chunks) == 3
    assert chunks[0]["profile"]["sample_rate"] == 10
    assert chunks[1]["boundary"]["warnings"] == ["loudness jump"]
    assert chunks[1]["handoff"] == [
        "match the previous chunk's loudness at the transition"
    ]
    assert chunks[1]["retry_count"] == 0


def test_failed_severe_retry_reports_continuity_error():
    model = AlwaysBadBoundaryModel()
    manager = SessionManager(model=model, playback=RecordingPlayback(), chunk_seconds=150)

    manager.start_session(make_request().model_copy(update={"duration_minutes": 5}))
    final_status = manager.wait_for_active_task()

    assert final_status.state == BackendState.ERROR
    assert "chunk continuity failed" in final_status.error
    assert model.calls == 3


class FailingModel:
    name = "failing"

    def generate(self, blueprint, duration_seconds, settings=None):
        raise RuntimeError("generation exploded")


def test_generation_error_updates_backend_status():
    manager = SessionManager(model=FailingModel())

    status = manager.start_session(make_request())
    final_status = manager.wait_for_active_task()

    assert status.state == BackendState.GENERATING
    assert final_status.state == BackendState.ERROR
    assert "failed after 3 attempts" in final_status.error
    assert "generation exploded" in final_status.error
    assert final_status.message == "generation failed"


def test_stop_session_cancels_chunked_generation_before_later_chunks_complete():
    model = CancelAwareChunkModel()
    manager = SessionManager(model=model, chunk_seconds=60)

    manager.start_session(make_request().model_copy(update={"duration_minutes": 3}))
    assert model.started_second.wait(timeout=1.0)
    stopped_status = manager.stop_session()
    model.release_second.set()
    final_status = manager.wait_for_active_task()

    assert stopped_status.state == BackendState.IDLE
    assert final_status.state == BackendState.IDLE
    assert model.calls == 2


def test_starting_new_session_cancels_previous_cancellable_task():
    model = CancelAwareSequentialModel()
    manager = SessionManager(model=model)

    manager.start_session(make_request())
    assert model.started[0].wait(timeout=1.0)
    second_status = manager.start_session(make_request())
    model.release[0].set()
    assert model.started[1].wait(timeout=1.0)
    model.release[1].set()
    final_status = manager.wait_for_active_task()

    assert model.cancel_seen[0] is True
    assert second_status.active_task_id == final_status.active_task_id
    assert final_status.state == BackendState.PLAYING


def test_session_status_reports_disabled_playback_mode():
    manager = SessionManager(model=MockModelAdapter())

    manager.start_session(make_request())
    final_status = manager.wait_for_active_task()

    assert final_status.playback == "disabled"
    assert final_status.message == "generated; playback disabled"


def test_shutdown_cancels_active_task_stops_playback_and_waits_at_most_two_seconds():
    model = DelayedShutdownModel()
    playback = RecordingPlayback()
    manager = SessionManager(model=model, playback=playback)

    status = manager.start_session(make_request())
    assert model.started.wait(timeout=1.0)

    started_at = time.monotonic()
    manager.shutdown()
    elapsed = time.monotonic() - started_at

    assert elapsed < 2.2
    assert manager._tasks[status.active_task_id].cancel_event.is_set()
    assert model.closed.is_set() is False
    assert playback.stopped is True

    model.release.set()
    manager.wait_for_active_task(timeout=1.0)
    assert model.closed.is_set()


def test_repeated_shutdown_calls_are_noops():
    model = CooperativeShutdownModel()
    manager = SessionManager(model=model)

    manager.start_session(make_request())
    assert model.started.wait(timeout=1.0)
    manager.shutdown()
    manager.shutdown()

    assert model.close_calls == 1


def test_new_sessions_controls_and_export_raise_after_shutdown(tmp_path):
    manager = SessionManager(model=RecordingModel())
    manager.shutdown()

    operations = (
        lambda: manager.start_session(make_request()),
        manager.pause_session,
        manager.resume_session,
        lambda: manager.adjust_volume(0.1),
        lambda: manager.seek_playback(1.0),
        manager.restart_playback,
        manager.stop_session,
        lambda: manager.export_current(str(tmp_path)),
    )
    for operation in operations:
        with pytest.raises(RuntimeError, match="^session manager is closed$"):
            operation()


def test_export_releases_manager_locks_before_copy(tmp_path):
    class BlockingOutputManager(OutputManager):
        def __init__(self, base_dir):
            super().__init__(base_dir)
            self.export_started = Event()
            self.release_export = Event()

        def export_session(self, audio_path, directory):
            self.export_started.set()
            self.release_export.wait(timeout=2.0)
            return super().export_session(audio_path, directory)

    class ProbingPlayback(RecordingPlayback):
        def __init__(self):
            super().__init__()
            self.pause_called = Event()

        def pause(self):
            self.pause_called.set()
            return super().pause()

    output_manager = BlockingOutputManager(tmp_path / "outputs")
    playback = ProbingPlayback()
    manager = SessionManager(
        model=RecordingModel(),
        playback=playback,
        output_manager=output_manager,
        render_seconds_limit=1,
    )
    export_errors = []
    playback_errors = []

    def run_export():
        try:
            manager.export_current(str(tmp_path / "exports"))
        except BaseException as exc:
            export_errors.append(exc)

    def run_pause():
        try:
            manager.pause_session()
        except BaseException as exc:
            playback_errors.append(exc)

    export_thread = None
    pause_thread = None
    try:
        manager.start_session(make_request())
        assert manager.wait_for_active_task(timeout=1.0).output_path is not None

        export_thread = Thread(target=run_export)
        export_thread.start()
        assert output_manager.export_started.wait(timeout=1.0)

        pause_thread = Thread(target=run_pause)
        pause_thread.start()
        assert playback.pause_called.wait(timeout=1.0)
    finally:
        output_manager.release_export.set()
        if export_thread is not None and export_thread.ident is not None:
            export_thread.join(timeout=1.0)
        if pause_thread is not None and pause_thread.ident is not None:
            pause_thread.join(timeout=1.0)
        manager.shutdown()

    if export_thread is not None:
        assert not export_thread.is_alive()
    if pause_thread is not None:
        assert not pause_thread.is_alive()
    assert export_errors == []
    assert playback_errors == []


def test_status_paths_do_not_read_history_while_state_lock_is_held(tmp_path):
    class LockProbeHistoryStore(HistoryStore):
        def __init__(self, path):
            super().__init__(path)
            self.manager = None
            self.lock_free = []

        def list(self, limit=20):
            if self.manager is not None:
                acquired = self.manager._lock.acquire(blocking=False)
                self.lock_free.append(acquired)
                if acquired:
                    self.manager._lock.release()
            return super().list(limit=limit)

    history_store = LockProbeHistoryStore(tmp_path / "history.jsonl")
    manager = SessionManager(model=RecordingModel(), history_store=history_store)
    history_store.manager = manager

    manager.start_session(make_request())
    manager.wait_for_active_task(timeout=1.0)
    manager.stop_session()
    manager.shutdown()

    assert history_store.lock_free
    assert all(history_store.lock_free)


def test_commit_lock_is_released_before_history_and_playback_io(tmp_path):
    class ProbingHistoryStore(HistoryStore):
        def __init__(self, path):
            super().__init__(path)
            self.manager = None
            self.commit_lock_free = []
            self.history_lock_held = []

        def _probe_commit_lock(self):
            acquired = self.manager._commit_lock.acquire(blocking=False)
            self.commit_lock_free.append(acquired)
            if acquired:
                self.manager._commit_lock.release()

        def _probe_history_lock(self):
            acquired = self.manager._history_lock.acquire(blocking=False)
            self.history_lock_held.append(not acquired)
            if acquired:
                self.manager._history_lock.release()

        def append(self, record):
            self._probe_commit_lock()
            self._probe_history_lock()
            super().append(record)

        def list(self, limit=20):
            if self.manager is not None:
                self._probe_commit_lock()
                self._probe_history_lock()
            return super().list(limit=limit)

    class ProbingPlayback(RecordingPlayback):
        def __init__(self):
            super().__init__()
            self.manager = None
            self.commit_lock_free = None

        def load(self, result):
            acquired = self.manager._commit_lock.acquire(blocking=False)
            self.commit_lock_free = acquired
            if acquired:
                self.manager._commit_lock.release()
            super().load(result)

    history_store = ProbingHistoryStore(tmp_path / "history.jsonl")
    playback = ProbingPlayback()
    manager = SessionManager(
        model=RecordingModel(),
        playback=playback,
        output_manager=OutputManager(tmp_path / "outputs"),
        history_store=history_store,
        render_seconds_limit=1,
    )
    history_store.manager = manager
    playback.manager = manager

    manager.start_session(make_request())
    try:
        status = manager.wait_for_active_task(timeout=1.0)
        assert status.state == BackendState.PLAYING
        assert history_store.commit_lock_free
        assert all(history_store.commit_lock_free)
        assert history_store.history_lock_held
        assert all(history_store.history_lock_held)
        assert playback.commit_lock_free is True
    finally:
        manager.shutdown()


def test_queued_future_cancellation_returns_and_discards_future():
    script = textwrap.dedent(
        """
        import numpy as np
        from threading import Event

        from lofi_focus_tui.backend.session_manager import SessionManager
        from lofi_focus_tui.domain import EnergyLevel, SessionRequest
        from lofi_focus_tui.generation.base import GenerationResult

        class BlockingModel:
            name = "blocking"

            def __init__(self):
                self.started = Event()
                self.release = Event()

            def generate(self, blueprint, duration_seconds, settings=None):
                self.started.set()
                self.release.wait(timeout=5.0)
                return GenerationResult(
                    audio=np.zeros(duration_seconds * 44100, dtype=np.float32),
                    sample_rate=44100,
                    duration_seconds=duration_seconds,
                    metadata={"session_id": blueprint.session_id, "backend": self.name},
                )

        request = SessionRequest(
            preset="classic_lofi",
            duration_minutes=5,
            energy=EnergyLevel.STEADY,
        )
        model = BlockingModel()
        manager = SessionManager(model=model, render_seconds_limit=1)
        manager.start_session(request)
        assert model.started.wait(timeout=1.0)
        manager.start_session(request)
        queued = manager._active_future
        assert queued is not None
        assert not queued.running()
        manager.stop_session()
        assert queued.cancelled()
        assert queued not in manager._futures
        model.release.set()
        manager.shutdown()
        """
    )
    try:
        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=Path.cwd(),
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            timeout=5.0,
        )
    except subprocess.TimeoutExpired as exc:
        pytest.fail(f"queued future cancellation hung: {exc}")
    assert result.returncode == 0, result.stderr


def test_stop_session_rejects_closed_before_blocked_history_read(tmp_path):
    class BlockingHistoryStore(HistoryStore):
        def __init__(self, path):
            super().__init__(path)
            self.block_list = False
            self.release_list = Event()

        def list(self, limit=20):
            if self.block_list:
                self.release_list.wait(timeout=5.0)
            return super().list(limit=limit)

    history_store = BlockingHistoryStore(tmp_path / "history.jsonl")
    manager = SessionManager(model=RecordingModel(), history_store=history_store)
    manager.shutdown()
    history_store.block_list = True
    stop_errors = []

    def run_stop():
        try:
            manager.stop_session()
        except BaseException as exc:
            stop_errors.append(exc)

    stop_thread = Thread(target=run_stop, daemon=True)
    started_at = time.monotonic()
    stop_thread.start()
    try:
        stop_thread.join(timeout=0.5)
        elapsed = time.monotonic() - started_at
        assert not stop_thread.is_alive()
        assert elapsed < 0.5
    finally:
        history_store.release_list.set()
        stop_thread.join(timeout=1.0)

    assert len(stop_errors) == 1
    assert str(stop_errors[0]) == "session manager is closed"


@pytest.mark.parametrize("failure", ["wav", "metadata"])
def test_active_output_write_failure_cleans_partial_artifacts(tmp_path, failure):
    output_manager = OutputManager(tmp_path / "outputs")
    if failure == "wav":
        def failing_save_wav(result, directory, filename="audio.wav"):
            (directory / filename).write_bytes(b"partial audio")
            raise OSError("save wav failed")

        output_manager.save_wav = failing_save_wav
    else:
        def failing_save_metadata(metadata, directory):
            (directory / "metadata.json").write_text("partial metadata", encoding="utf-8")
            raise OSError("save metadata failed")

        output_manager.save_metadata = failing_save_metadata

    manager = SessionManager(
        model=RecordingModel(),
        output_manager=output_manager,
        render_seconds_limit=1,
    )
    manager.start_session(make_request())
    try:
        status = manager.wait_for_active_task(timeout=1.0)
        assert status.state == BackendState.ERROR
        assert not list((tmp_path / "outputs").rglob("audio.wav"))
        assert not list((tmp_path / "outputs").rglob("metadata.json"))
        assert list((tmp_path / "outputs").iterdir()) == []
    finally:
        manager.shutdown()


def test_history_append_failure_cleans_record_and_artifacts(tmp_path):
    class FailingHistoryStore(HistoryStore):
        def append(self, record):
            super().append(record)
            raise OSError("history append failed")

    history_store = FailingHistoryStore(tmp_path / "history.jsonl")
    manager = SessionManager(
        model=RecordingModel(),
        output_manager=OutputManager(tmp_path / "outputs"),
        history_store=history_store,
        render_seconds_limit=1,
    )
    manager.start_session(make_request())
    try:
        status = manager.wait_for_active_task(timeout=1.0)
        assert status.state == BackendState.ERROR
        assert history_store.list(limit=5) == []
        assert not list((tmp_path / "outputs").rglob("audio.wav"))
        assert not list((tmp_path / "outputs").rglob("metadata.json"))
        assert list((tmp_path / "outputs").iterdir()) == []
    finally:
        manager.shutdown()


def test_playback_failure_rolls_back_record_and_artifacts(tmp_path):
    class FailingPlayback(RecordingPlayback):
        def load(self, result):
            raise OSError("playback load failed")

    history_store = HistoryStore(tmp_path / "history.jsonl")
    manager = SessionManager(
        model=RecordingModel(),
        playback=FailingPlayback(),
        output_manager=OutputManager(tmp_path / "outputs"),
        history_store=history_store,
        render_seconds_limit=1,
    )
    manager.start_session(make_request())
    try:
        status = manager.wait_for_active_task(timeout=1.0)
        assert status.state == BackendState.ERROR
        assert history_store.list(limit=5) == []
        assert not list((tmp_path / "outputs").rglob("audio.wav"))
        assert not list((tmp_path / "outputs").rglob("metadata.json"))
        assert list((tmp_path / "outputs").iterdir()) == []
    finally:
        manager.shutdown()


def test_shutdown_does_not_wait_for_blocked_history_snapshot(tmp_path):
    class BlockingHistoryStore(HistoryStore):
        def __init__(self, path):
            super().__init__(path)
            self.block_list = False
            self.release_list = Event()

        def list(self, limit=20):
            if self.block_list:
                self.release_list.wait(timeout=5.0)
            return super().list(limit=limit)

    history_store = BlockingHistoryStore(tmp_path / "history.jsonl")
    manager = SessionManager(model=RecordingModel(), history_store=history_store)
    history_store.block_list = True
    shutdown_errors = []

    def run_shutdown():
        try:
            manager.shutdown()
        except BaseException as exc:
            shutdown_errors.append(exc)

    shutdown_thread = Thread(target=run_shutdown, daemon=True)
    started_at = time.monotonic()
    shutdown_thread.start()
    try:
        shutdown_thread.join(timeout=2.3)
        elapsed = time.monotonic() - started_at
        assert not shutdown_thread.is_alive()
        assert elapsed < 2.2
        assert shutdown_errors == []
        assert manager.health().message == "closed"
    finally:
        history_store.release_list.set()
        shutdown_thread.join(timeout=1.0)


def test_shutdown_does_not_wait_for_blocked_output_commit(tmp_path):
    model = DelayedShutdownModel()
    playback = RecordingPlayback()
    output_manager = OutputManager(tmp_path / "outputs")
    history_store = HistoryStore(tmp_path / "history.jsonl")
    save_started = Event()
    release_save = Event()
    original_save_wav = output_manager.save_wav

    def blocked_save_wav(result, directory, filename="audio.wav"):
        save_started.set()
        release_save.wait()
        return original_save_wav(result, directory, filename)

    output_manager.save_wav = blocked_save_wav
    manager = SessionManager(
        model=model,
        playback=playback,
        output_manager=output_manager,
        history_store=history_store,
        render_seconds_limit=1,
    )

    manager.start_session(make_request())
    assert model.started.wait(timeout=1.0)
    model.release.set()
    assert save_started.wait(timeout=1.0)

    shutdown_errors = []

    def run_shutdown():
        try:
            manager.shutdown()
        except BaseException as exc:
            shutdown_errors.append(exc)

    shutdown_thread = Thread(
        target=run_shutdown,
        daemon=True,
    )
    started_at = time.monotonic()
    shutdown_thread.start()
    try:
        shutdown_thread.join(timeout=2.3)
        elapsed = time.monotonic() - started_at
        assert not shutdown_thread.is_alive()
        assert elapsed < 2.2
        assert shutdown_errors == []
        assert manager.health().message == "closed"
        assert history_store.list(limit=5) == []
    finally:
        release_save.set()
        shutdown_thread.join(timeout=1.0)

    manager.wait_for_active_task(timeout=1.0)
    assert model.closed.is_set()
    assert history_store.list(limit=5) == []
    assert playback.loaded is None
    assert manager.health().message == "closed"
    assert not list((tmp_path / "outputs").rglob("audio.wav"))
    assert not list((tmp_path / "outputs").rglob("metadata.json"))


def test_shutdown_rolls_back_history_append_after_close(tmp_path):
    class BlockingHistoryStore(HistoryStore):
        def __init__(self, path):
            super().__init__(path)
            self.append_started = Event()
            self.append_written = Event()
            self.release_append = Event()
            self.release_append_return = Event()

        def append(self, record):
            self.append_started.set()
            self.release_append.wait(timeout=5.0)
            super().append(record)
            self.append_written.set()
            self.release_append_return.wait(timeout=5.0)

        def list(self, limit=20):
            if self.append_started.is_set() and not self.append_written.is_set():
                self.append_written.wait(timeout=1.0)
            return super().list(limit=limit)

    model = RecordingModel()
    playback = RecordingPlayback()
    output_manager = OutputManager(tmp_path / "outputs")
    history_store = BlockingHistoryStore(tmp_path / "history.jsonl")
    manager = SessionManager(
        model=model,
        playback=playback,
        output_manager=output_manager,
        history_store=history_store,
        render_seconds_limit=1,
    )

    manager.start_session(make_request())
    assert history_store.append_started.wait(timeout=1.0)
    with manager._lock:
        session_id = manager._status.active_session_id
        manager._status = manager._status.model_copy(
            update={"recent_sessions": [f"{session_id[:8]} classic_lofi"]}
        )

    shutdown_errors = []

    def run_shutdown():
        try:
            manager.shutdown()
        except BaseException as exc:
            shutdown_errors.append(exc)

    shutdown_thread = Thread(target=run_shutdown, daemon=True)
    shutdown_thread.start()
    history_store.release_append.set()
    assert history_store.append_written.wait(timeout=1.0)
    try:
        shutdown_thread.join(timeout=2.3)
        assert not shutdown_thread.is_alive()
        assert shutdown_errors == []
        assert manager.health().message == "closed"
    finally:
        history_store.release_append_return.set()
        shutdown_thread.join(timeout=1.0)

    manager.wait_for_active_task(timeout=1.0)
    assert history_store.list(limit=5) == []
    assert playback.loaded is None
    assert manager.health().recent_sessions == []
    assert not list((tmp_path / "outputs").rglob("audio.wav"))
    assert not list((tmp_path / "outputs").rglob("metadata.json"))


def test_health_reports_idle_closed_after_shutdown():
    manager = SessionManager(model=RecordingModel())

    manager.shutdown()

    status = manager.health()
    assert status.state == BackendState.IDLE
    assert status.message == "closed"
    assert status.active_task_id is None


def test_blocked_worker_late_result_does_not_commit_or_restart_playback(tmp_path):
    model = DelayedShutdownModel()
    playback = RecordingPlayback()
    output_manager = OutputManager(tmp_path / "outputs")
    history_store = HistoryStore(tmp_path / "history.jsonl")
    manager = SessionManager(
        model=model,
        playback=playback,
        output_manager=output_manager,
        history_store=history_store,
        render_seconds_limit=1,
    )

    status = manager.start_session(make_request())
    assert model.started.wait(timeout=1.0)
    manager.shutdown()
    assert model.closed.is_set() is False

    model.release.set()
    manager.wait_for_active_task()

    task = manager._tasks[status.active_task_id]
    assert not list((tmp_path / "outputs").rglob("audio.wav"))
    assert not list((tmp_path / "outputs").rglob("metadata.json"))
    assert history_store.list(limit=5) == []
    assert task.output_path is None
    assert playback.loaded is None
    assert manager.health().message == "closed"
    assert model.closed.is_set()


def test_cleanup_happens_after_cooperative_worker_stops():
    model = CooperativeShutdownModel()
    manager = SessionManager(model=model)

    manager.start_session(make_request())
    assert model.started.wait(timeout=1.0)
    manager.shutdown()

    assert model.closed.is_set()


def test_delayed_cleanup_waits_for_worker_to_stop():
    model = DelayedShutdownModel()
    manager = SessionManager(model=model)

    manager.start_session(make_request())
    assert model.started.wait(timeout=1.0)
    manager.shutdown()

    assert model.closed.is_set() is False
    model.release.set()
    manager.wait_for_active_task()

    assert model.closed.is_set()


def make_rerun_record(
    store: HistoryStore,
    tmp_path,
    metadata=None,
    write_metadata=True,
    session_id="abc12345-def",
    tags=None,
):
    metadata_path = tmp_path / f"{session_id}-metadata.json"
    if write_metadata:
        payload = json.dumps(metadata if metadata is not None else {})
        metadata_path.write_text(payload, encoding="utf-8")
    record = SessionRecord(
        session_id=session_id,
        preset="classic_lofi",
        focus="coding",
        created_at="2026-10-24T20:00:00+00:00",
        duration_seconds=300,
        audio_path=str(tmp_path / "audio.wav"),
        metadata_path=str(metadata_path),
        seed=7,
        tags=tags if tags is not None else ["lofi", "neo_soul"],
    )
    store.append(record)
    return record


def test_build_rerun_request_reuses_saved_request_with_new_duration(tmp_path):
    store = HistoryStore(tmp_path / "history.jsonl")
    make_rerun_record(
        store,
        tmp_path,
        metadata={
            "request": {
                "focus": "reading",
                "preset": "classic_lofi",
                "duration_minutes": 5,
                "energy": "high",
                "style_tags": ["rainy", "mellow"],
                "prompt": "rainy window light",
                "vocal_mode": "vocals",
                "vibe": "rainy_melancholy",
                "texture": "vinyl_crackle",
                "keys_choice": PRESET_OPTIONS["classic_lofi"].variants[0].motif,
                "drums_choice": PRESET_OPTIONS["classic_lofi"].variants[0].drum_feel,
                "bass_choice": PRESET_OPTIONS["classic_lofi"].variants[0].bass_behavior,
            }
        },
    )
    manager = SessionManager(model=MockModelAdapter(), history_store=store)

    request = manager.build_rerun_request("abc12345-def", 25)

    assert request.focus == "reading"
    assert request.preset == "classic_lofi"
    assert request.duration_minutes == 25
    assert str(request.energy) in ("high", "EnergyLevel.HIGH")
    assert request.style_tags == ["rainy", "mellow"]
    assert request.prompt == "rainy window light"
    assert request.vocal_mode == "vocals"
    assert request.avoid_tags == []
    assert request.vibe == "rainy_melancholy"
    assert request.texture == "vinyl_crackle"
    assert request.keys_choice == PRESET_OPTIONS["classic_lofi"].variants[0].motif
    assert request.drums_choice == PRESET_OPTIONS["classic_lofi"].variants[0].drum_feel
    assert request.bass_choice == PRESET_OPTIONS["classic_lofi"].variants[0].bass_behavior
    assert request.seed is None


def test_build_rerun_request_falls_back_when_metadata_unreadable(tmp_path):
    store = HistoryStore(tmp_path / "history.jsonl")
    make_rerun_record(
        store,
        tmp_path,
        write_metadata=False,
        tags=["lofi", "neo_soul", "legacy_preset:reading"],
    )
    manager = SessionManager(model=MockModelAdapter(), history_store=store)

    request = manager.build_rerun_request("abc12345-def", 45)

    assert request.focus == "coding"
    assert request.duration_minutes == 45
    assert request.style_tags == ["lofi", "neo_soul"]
    assert str(request.energy) in ("steady", "EnergyLevel.STEADY")
    assert request.prompt == ""
    assert request.vocal_mode == "instrumental"
    assert request.avoid_tags == ["vocals"]
    assert request.vibe == "auto"


@pytest.mark.parametrize("saved_vibe", [None, "", "removed_vibe"])
def test_build_rerun_request_defaults_vibe_when_missing_or_stale(tmp_path, saved_vibe):
    store = HistoryStore(tmp_path / "history.jsonl")
    saved_request = {
        "focus": "deep_work",
        "preset": "classic_lofi",
        "duration_minutes": 5,
        "energy": "steady",
        "style_tags": ["lofi", "neo_soul"],
    }
    if saved_vibe is not None:
        saved_request["vibe"] = saved_vibe
    make_rerun_record(store, tmp_path, metadata={"request": saved_request})
    manager = SessionManager(model=MockModelAdapter(), history_store=store)

    request = manager.build_rerun_request("abc12345-def", 25)

    assert request.vibe == "auto"


def test_build_rerun_request_defaults_texture_and_pins_when_missing(tmp_path):
    store = HistoryStore(tmp_path / "history.jsonl")
    make_rerun_record(
        store,
        tmp_path,
        metadata={"request": {"focus": "deep_work", "preset": "classic_lofi"}},
    )
    manager = SessionManager(model=MockModelAdapter(), history_store=store)

    request = manager.build_rerun_request("abc12345-def", 25)

    assert request.texture is None
    assert request.keys_choice is None
    assert request.drums_choice is None
    assert request.bass_choice is None


@pytest.mark.parametrize(
    "saved_value",
    ["not_a_texture", "", None, 42],
)
def test_build_rerun_request_defaults_texture_when_missing_or_stale(tmp_path, saved_value):
    store = HistoryStore(tmp_path / "history.jsonl")
    saved_request = {
        "focus": "deep_work",
        "preset": "classic_lofi",
        "duration_minutes": 5,
        "energy": "steady",
        "style_tags": ["lofi", "neo_soul"],
    }
    if saved_value is not None:
        saved_request["texture"] = saved_value
    make_rerun_record(store, tmp_path, metadata={"request": saved_request})
    manager = SessionManager(model=MockModelAdapter(), history_store=store)

    request = manager.build_rerun_request("abc12345-def", 25)

    assert request.texture is None


def test_build_rerun_request_drops_pins_not_in_preset_pool(tmp_path):
    store = HistoryStore(tmp_path / "history.jsonl")
    saved_request = {
        "focus": "deep_work",
        "preset": "classic_lofi",
        "duration_minutes": 5,
        "energy": "steady",
        "style_tags": ["lofi", "neo_soul"],
        "keys_choice": "a pin from another preset",
        "drums_choice": PRESET_OPTIONS["classic_lofi"].variants[0].drum_feel,
        "bass_choice": "also not in the pool",
    }
    make_rerun_record(store, tmp_path, metadata={"request": saved_request})
    manager = SessionManager(model=MockModelAdapter(), history_store=store)

    request = manager.build_rerun_request("abc12345-def", 25)

    assert request.keys_choice is None
    assert request.drums_choice == PRESET_OPTIONS["classic_lofi"].variants[0].drum_feel
    assert request.bass_choice is None


def test_build_rerun_request_rejects_unknown_session(tmp_path):
    store = HistoryStore(tmp_path / "history.jsonl")
    manager = SessionManager(model=MockModelAdapter(), history_store=store)

    with pytest.raises(ValueError, match="Unknown session"):
        manager.build_rerun_request("missing", 25)


def test_recent_records_returns_newest_first(tmp_path):
    store = HistoryStore(tmp_path / "history.jsonl")
    make_rerun_record(store, tmp_path, session_id="older-1")
    make_rerun_record(store, tmp_path, session_id="newer-2")
    manager = SessionManager(model=MockModelAdapter(), history_store=store)

    records = manager.recent_records()

    assert [record.session_id for record in records] == ["newer-2", "older-1"]


def test_health_transitions_finished_playback_to_ready(tmp_path):
    manager = SessionManager(
        model=MockModelAdapter(),
        render_seconds_limit=1,
    )
    try:
        manager.start_session(make_request())
        status = manager.wait_for_active_task(timeout=2.0)
        assert status.state == BackendState.PLAYING

        manager.playback.player.seek(100.0)
        manager.playback.player.stop()
        finished = manager.health()
        assert finished.state == BackendState.READY
        assert finished.message == "finished"

        restarted = manager.restart_playback()
        assert restarted.state == BackendState.PLAYING
    finally:
        manager.shutdown()


def test_toggle_loop_updates_status():
    manager = SessionManager(model=MockModelAdapter())
    try:
        assert manager.health().loop is False
        assert manager.toggle_loop().loop is True
        assert manager.toggle_loop().loop is False
    finally:
        manager.shutdown()


def test_toggle_favorite_marks_active_session_and_refreshes_recent_labels(tmp_path):
    store = HistoryStore(tmp_path / "history.jsonl")
    output = OutputManager(tmp_path / "outputs")
    manager = SessionManager(
        model=MockModelAdapter(),
        output_manager=output,
        history_store=store,
        render_seconds_limit=1,
    )
    try:
        manager.start_session(make_request())
        status = manager.wait_for_active_task(timeout=2.0)
        assert status.active_session_id is not None

        fav, updated = manager.toggle_favorite()
        assert fav is True
        assert any(label.endswith(" *") for label in updated.recent_sessions)
        assert store.find(status.active_session_id).favorite is True

        fav2, updated2 = manager.toggle_favorite()
        assert fav2 is False
        assert all(not label.endswith(" *") for label in updated2.recent_sessions)
    finally:
        manager.shutdown()


def test_play_history_loads_saved_audio_from_disk(tmp_path):
    store = HistoryStore(tmp_path / "history.jsonl")
    output = OutputManager(tmp_path / "outputs")
    manager = SessionManager(
        model=MockModelAdapter(),
        output_manager=output,
        history_store=store,
        render_seconds_limit=1,
    )
    try:
        manager.start_session(make_request())
        first = manager.wait_for_active_task(timeout=2.0)
        session_id = first.active_session_id
        assert session_id is not None
        manager.stop_session()
        assert manager.health().state == BackendState.IDLE

        replayed = manager.play_history(session_id)
        assert replayed.state == BackendState.PLAYING
        assert replayed.active_session_id == session_id
        assert replayed.output_path == first.output_path
        assert replayed.duration_seconds > 0.0
    finally:
        manager.shutdown()


def test_quality_report_preserves_paused_state(tmp_path):
    from lofi_focus_tui.presets import expand_preset
    from lofi_focus_tui.quality import QualityReport, QualityScores

    manager = SessionManager(model=MockModelAdapter(), render_seconds_limit=1)
    try:
        manager.start_session(make_request())
        manager.wait_for_active_task(timeout=2.0)
        paused = manager.pause_session()
        assert paused.state == BackendState.PAUSED

        active_task = manager._tasks[paused.active_task_id]
        plan = expand_preset(make_request())
        report = QualityReport(scores=QualityScores(pq=8.4))
        manager._record_quality_report(active_task, plan, manager.playback.current, report, "cpu")
        after = manager.health()
        assert after.state == BackendState.PAUSED
        assert "paused · quality PQ 8.4" == after.message
    finally:
        manager.shutdown()


def test_live_generation_fields_clamps_finalizing_and_preserves_stage(monkeypatch):
    import lofi_focus_tui.backend.session_manager as sm_mod
    from lofi_focus_tui.domain import BackendStatus

    now_value = 1483.0
    monkeypatch.setattr(sm_mod, "monotonic", lambda: now_value)

    manager = SessionManager(model=MockModelAdapter())
    try:
        manager._generation_started = 1000.0
        manager._chunk_started = 1450.0
        manager._chunk_seconds = 600.0
        manager._status_message_at = 1470.0  # >4s old so live message refreshes

        done_chunk_status = BackendStatus(
            state=BackendState.GENERATING,
            message="generated chunk 3/3",
            progress=0.95,
            chunk_index=3,
            chunk_count=3,
        )
        fields = manager._live_generation_fields_locked(done_chunk_status)
        assert fields["progress"] == 0.95
        assert fields["message"] == "finalizing audio, 483s elapsed"
        assert "4/3" not in fields["message"]

        scoring_status = done_chunk_status.model_copy(
            update={"message": "scoring audio quality", "progress": 0.96}
        )
        scoring_fields = manager._live_generation_fields_locked(scoring_status)
        assert scoring_fields["progress"] == 0.96
        assert scoring_fields["message"] == "scoring audio quality, 483s elapsed"

        mastering_status = done_chunk_status.model_copy(
            update={"message": "mastering & saving audio", "progress": 0.97}
        )
        mastering_fields = manager._live_generation_fields_locked(mastering_status)
        assert mastering_fields["progress"] == 0.97
        assert mastering_fields["message"] == "mastering & saving audio, 483s elapsed"

        active_chunk_status = done_chunk_status.model_copy(
            update={"message": "generating", "chunk_index": 2, "chunk_count": 3}
        )
        active_fields = manager._live_generation_fields_locked(active_chunk_status)
        assert active_fields["message"] == "generating chunk 3/3, 483s elapsed"
    finally:
        manager.shutdown()


def test_start_session_while_playing_keeps_current_audio_and_queues_next(tmp_path):
    model = FirstQuickSecondBlockingModel()
    store = HistoryStore(tmp_path / "history.jsonl")
    output = OutputManager(tmp_path / "outputs")
    manager = SessionManager(
        model=model,
        output_manager=output,
        history_store=store,
        render_seconds_limit=1,
    )
    try:
        manager.start_session(make_request())
        first_status = manager.wait_for_active_task(timeout=2.0)
        assert first_status.state == BackendState.PLAYING
        first_audio = manager.playback.current

        bg_status = manager.start_session(make_request().model_copy(update={"preset": "neo_soul"}))
        assert bg_status.state == BackendState.PLAYING
        assert bg_status.active_session_id == first_status.active_session_id
        assert bg_status.generating is True
        assert manager.playback.current is first_audio

        model.release_second.set()
        queued_status = manager.wait_for_active_task(timeout=2.0)
        assert queued_status.state == BackendState.PLAYING
        assert queued_status.active_session_id == first_status.active_session_id
        assert queued_status.generating is False
        assert queued_status.queued_session_id is not None
        assert queued_status.queued_session_id != first_status.active_session_id
        assert queued_status.queued_preset == "neo_soul"
        assert manager.playback.current is first_audio
        assert len(store.list(limit=5)) == 2

        next_status = manager.play_next()
        assert next_status.state == BackendState.PLAYING
        assert next_status.active_session_id == queued_status.queued_session_id
        assert next_status.queued_session_id is None
        assert manager.playback.current is not first_audio
    finally:
        manager.shutdown()


def test_queued_session_auto_advances_when_current_track_finishes():
    from lofi_focus_tui.audio.playback import PlaybackManager
    from lofi_focus_tui.audio.player import NullPlayer

    model = FirstQuickSecondBlockingModel()
    playback = PlaybackManager(player=NullPlayer())
    manager = SessionManager(model=model, playback=playback, render_seconds_limit=1)
    try:
        manager.start_session(make_request())
        first_status = manager.wait_for_active_task(timeout=2.0)
        manager.start_session(make_request().model_copy(update={"preset": "jazz_vinyl"}))
        model.release_second.set()
        queued_status = manager.wait_for_active_task(timeout=2.0)
        assert queued_status.queued_session_id is not None

        playback.player.seek(100.0)
        playback.player.stop()
        advanced = manager.health()
        assert advanced.state == BackendState.PLAYING
        assert advanced.active_session_id == queued_status.queued_session_id
        assert advanced.active_session_id != first_status.active_session_id
        assert advanced.queued_session_id is None
    finally:
        manager.shutdown()


def test_cancel_generation_stops_background_task_without_stopping_playback():
    model = FirstQuickSecondBlockingModel()
    manager = SessionManager(model=model, render_seconds_limit=1)
    try:
        manager.start_session(make_request())
        first = manager.wait_for_active_task(timeout=2.0)
        first_audio = manager.playback.current

        bg = manager.start_session(make_request().model_copy(update={"preset": "neo_soul"}))
        assert bg.generating is True

        cancelled = manager.cancel_generation()
        model.release_second.set()
        assert cancelled.state == BackendState.PLAYING
        assert cancelled.active_session_id == first.active_session_id
        assert cancelled.generating is False
        assert cancelled.queued_session_id is None
        assert manager.playback.current is first_audio
    finally:
        manager.shutdown()


def test_play_history_preserves_inflight_background_generation(tmp_path):
    model = FirstQuickSecondBlockingModel()
    store = HistoryStore(tmp_path / "history.jsonl")
    output = OutputManager(tmp_path / "outputs")
    manager = SessionManager(
        model=model,
        output_manager=output,
        history_store=store,
        render_seconds_limit=1,
    )
    try:
        manager.start_session(make_request())
        first = manager.wait_for_active_task(timeout=2.0)

        bg = manager.start_session(make_request().model_copy(update={"preset": "neo_soul"}))
        assert bg.generating is True

        replayed = manager.play_history(first.active_session_id)
        assert replayed.state == BackendState.PLAYING
        assert replayed.generating is True
        assert replayed.active_task_id == bg.active_task_id

        model.release_second.set()
        done = manager.wait_for_active_task(timeout=2.0)
        assert done.generating is False
        assert done.queued_preset == "neo_soul"
    finally:
        manager.shutdown()


def test_background_generation_error_does_not_interrupt_playback():
    class FailOnSecondModel(MockModelAdapter):
        def __init__(self) -> None:
            super().__init__()
            self.calls = 0

        def generate(self, blueprint, duration_seconds, settings=None):
            self.calls += 1
            if self.calls >= 2:
                raise RuntimeError("boom on next")
            return super().generate(blueprint, duration_seconds, settings=settings)

    manager = SessionManager(model=FailOnSecondModel(), render_seconds_limit=1)
    try:
        manager.start_session(make_request())
        first = manager.wait_for_active_task(timeout=2.0)
        first_audio = manager.playback.current

        manager.start_session(make_request().model_copy(update={"preset": "neo_soul"}))
        after = manager.wait_for_active_task(timeout=2.0)
        assert after.state == BackendState.PLAYING
        assert after.active_session_id == first.active_session_id
        assert after.generating is False
        assert "boom on next" in (after.generation_error or "")
        assert manager.playback.current is first_audio
    finally:
        manager.shutdown()


def test_extend_session_keeps_original_prefix_and_queues_continuation(tmp_path):
    from lofi_focus_tui.audio.playback import PlaybackManager
    from lofi_focus_tui.audio.player import NullPlayer
    from lofi_focus_tui.audio.wav import read_wav_file

    sample_rate = 22050
    recorded_calls: list[tuple[object, int, object]] = []

    class SpyExtendModel:
        name = "spy-extend"

        def generate(self, blueprint, duration_seconds, settings=None):
            recorded_calls.append((blueprint, duration_seconds, settings))
            frames = duration_seconds * sample_rate
            if blueprint.reference_audio_path is None:
                # Marker ramp in [-0.2, 0.2] on initial 4s clip to verify no double mastering.
                mono = np.linspace(-0.2, 0.2, frames, dtype=np.float32)
                stereo = np.column_stack([mono, -mono]).astype(np.float32)
            else:
                t = np.arange(frames, dtype=np.float32) / sample_rate
                wave_l = 0.25 * np.sin(2.0 * np.pi * 220.0 * t)
                stereo = np.column_stack([wave_l, wave_l]).astype(np.float32)
            return GenerationResult(
                audio=stereo,
                sample_rate=sample_rate,
                duration_seconds=duration_seconds,
                metadata={
                    "session_id": blueprint.session_id,
                    "backend": self.name,
                    "output_path": f"{blueprint.session_id}.wav",
                },
            )

    manager = SessionManager(
        model=SpyExtendModel(),
        render_seconds_limit=4,
        playback=PlaybackManager(player=NullPlayer()),
        output_manager=OutputManager(tmp_path / "outputs"),
        history_store=HistoryStore(tmp_path / "history.jsonl"),
        generation_defaults=GenerationSettings(seed=4242),
    )
    try:
        req = make_request(generation=GenerationSettings(seed=4242)).model_copy(
            update={"seed": 4242}
        )
        manager.start_session(req)
        first = manager.wait_for_active_task(timeout=5.0)
        assert first.state == BackendState.PLAYING
        first_id = first.active_session_id
        assert first_id is not None
        original_record = manager.history_store.find(first_id)
        assert original_record is not None
        original_wav, orig_sr = read_wav_file(Path(original_record.audio_path))
        assert orig_sr == sample_rate

        # Expanding render limit to simulate extending 4s clip to 12s (and >1 chunk if large,
        # tested cleanly here for prefix preservation, lock fields, and queue behavior).
        manager.render_seconds_limit = 12
        status_before, echoed = manager.extend_session(first_id, 10)
        assert echoed.duration_minutes == 10
        assert status_before.active_session_id == first_id
        assert status_before.state == BackendState.PLAYING

        after = manager.wait_for_active_task(timeout=5.0)
        assert after.state == BackendState.PLAYING
        assert after.active_session_id == first_id
        assert after.queued_session_id is not None
        assert after.queued_session_id != first_id

        extended_record = manager.history_store.find(after.queued_session_id)
        assert extended_record is not None
        meta = json.loads(Path(extended_record.metadata_path).read_text(encoding="utf-8"))
        gen_meta = meta.get("generation", {})
        assert gen_meta.get("extended_from") == first_id
        assert gen_meta.get("original_duration_seconds") == pytest.approx(
            original_wav.shape[0] / orig_sr, abs=0.01
        )
        extended_wav, ext_sr = read_wav_file(Path(extended_record.audio_path))
        assert ext_sr == sample_rate
        assert extended_wav.shape[0] > original_wav.shape[0]

        # Opening 1.0s of the original WAV must remain intact (not double-mastered),
        # well before the 2.0s crossfade tail.
        check_frames = sample_rate
        assert np.max(np.abs(extended_wav[:check_frames] - original_wav[:check_frames])) < 1e-3

        assert len(recorded_calls) >= 2
        initial_bp, _, _ = recorded_calls[0]
        ext_bp, ext_secs, ext_settings = recorded_calls[1]
        assert ext_secs == 8
        assert ext_bp.reference_audio_path == original_record.audio_path
        assert ext_bp.tempo_bpm == initial_bp.tempo_bpm
        assert ext_bp.key_center == initial_bp.key_center
        assert ext_bp.motif == initial_bp.motif
        assert ext_bp.section == "steady_work"
        assert ext_bp.seed != initial_bp.seed
        assert ext_settings is not None and ext_settings.seed == ext_bp.seed

        manager.render_seconds_limit = 9
        with pytest.raises(ValueError, match="longer"):
            manager.extend_session(after.queued_session_id, 5)
    finally:
        manager.shutdown()


def test_extend_session_assigns_distinct_seeds_across_multiple_chunks(tmp_path):
    from lofi_focus_tui.audio.playback import PlaybackManager
    from lofi_focus_tui.audio.player import NullPlayer

    sample_rate = 8000
    seen_blueprints = []

    class MultiChunkSpyModel:
        name = "multi-chunk-spy"

        def generate(self, blueprint, duration_seconds, settings=None):
            seen_blueprints.append((blueprint, duration_seconds, settings))
            t = np.arange(duration_seconds * sample_rate, dtype=np.float32) / sample_rate
            tone = 0.15 * np.sin(2.0 * np.pi * 220.0 * t)
            audio = np.column_stack([tone, tone]).astype(np.float32)
            return GenerationResult(
                audio=audio,
                sample_rate=sample_rate,
                duration_seconds=duration_seconds,
                metadata={"session_id": blueprint.session_id, "backend": self.name},
            )

    manager = SessionManager(
        model=MultiChunkSpyModel(),
        render_seconds_limit=4,
        playback=PlaybackManager(player=NullPlayer()),
        output_manager=OutputManager(tmp_path / "outputs"),
        history_store=HistoryStore(tmp_path / "history.jsonl"),
    )
    try:
        manager.start_session(make_request().model_copy(update={"seed": 100}))
        first = manager.wait_for_active_task(timeout=5.0)
        assert first.active_session_id is not None

        # 600s requires multiple chunks when render_seconds_limit allows it.
        manager.render_seconds_limit = 604
        manager.extend_session(first.active_session_id, 15)
        after = manager.wait_for_active_task(timeout=10.0)
        assert after.queued_session_id is not None

        ext_calls = [item for item in seen_blueprints if item[0].reference_audio_path is not None]
        assert len(ext_calls) >= 2
        ext_seeds = [bp.seed for bp, _, _ in ext_calls]
        assert len(set(ext_seeds)) == len(ext_calls)
        assert seen_blueprints[0][0].seed not in ext_seeds
    finally:
        manager.shutdown()
