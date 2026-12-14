import re
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor, TimeoutError
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from inspect import signature
from json import dumps, loads
from math import ceil, exp
from pathlib import Path
from threading import Lock
from time import monotonic
from uuid import uuid4

import numpy as np

from lofi_focus_tui.audio.continuity import (
    analyze_boundary,
    analyze_chunk,
    continuation_notes,
)
from lofi_focus_tui.audio.mastering import (
    VALID_MASTERING_PROFILES,
    master_session_audio,
    resolve_mastering_profile,
)
from lofi_focus_tui.audio.normalization import (
    apply_true_peak_limiter,
    crossfade,
    ensure_stereo,
    trim_edge_silence,
)
from lofi_focus_tui.audio.output import OutputManager
from lofi_focus_tui.audio.playback import PlaybackManager
from lofi_focus_tui.audio.player import inactive_meter
from lofi_focus_tui.audio.wav import read_wav_file
from lofi_focus_tui.backend.tasks import GenerationTask
from lofi_focus_tui.composition import create_blueprint, create_chunk_blueprint
from lofi_focus_tui.config import MasteringConfig
from lofi_focus_tui.devices import choose_device
from lofi_focus_tui.domain import (
    BackendState,
    BackendStatus,
    ExportResponse,
    SessionRequest,
)
from lofi_focus_tui.generation.base import GenerationCancelledError, GenerationResult, ModelAdapter
from lofi_focus_tui.generation.refiner import PromptRefiner, RefinementPolicy
from lofi_focus_tui.generation.settings import GenerationSettings
from lofi_focus_tui.history import HistoryStore, SessionRecord
from lofi_focus_tui.options import (
    ENERGY_OPTIONS,
    FOCUS_OPTIONS,
    PRESET_OPTIONS,
    TEXTURE_OPTIONS,
    VIBE_OPTIONS,
)
from lofi_focus_tui.presets import expand_preset
from lofi_focus_tui.prompt_safety import map_style_tags
from lofi_focus_tui.quality import AudioboxAnalyzer, QualityReport, build_report


@dataclass(frozen=True)
class _QueuedSession:
    session_id: str
    preset: str
    result: GenerationResult
    output_path: str | None
    chunk_count: int
    device_backend: str
    task_id: str


class SessionManager:
    _SHUTDOWN_TIMEOUT_SECONDS = 2.0

    def __init__(
        self,
        model: ModelAdapter,
        generation_defaults: GenerationSettings | None = None,
        render_seconds_limit: int | None = None,
        chunk_seconds: int | None = None,
        crossfade_seconds: float = 2.0,
        max_chunk_attempts: int = 3,
        playback: PlaybackManager | None = None,
        output_manager: OutputManager | None = None,
        history_store: HistoryStore | None = None,
        quality_analyzer: AudioboxAnalyzer | None = None,
        refinement_path: Path | None = None,
        refinement_policy: RefinementPolicy | None = None,
        mastering_config: MasteringConfig | None = None,
    ) -> None:
        self.model = model
        self.generation_defaults = generation_defaults
        self.render_seconds_limit = render_seconds_limit
        self.chunk_seconds = chunk_seconds
        self.crossfade_seconds = crossfade_seconds
        self.max_chunk_attempts = max(1, max_chunk_attempts)
        self.playback = playback or PlaybackManager()
        self.output_manager = output_manager
        self.history_store = history_store
        self.quality_analyzer = quality_analyzer
        self.refinement_path = refinement_path
        self.refinement_policy = refinement_policy
        self.mastering_config = mastering_config or MasteringConfig()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="lofi-generation")
        self._lock = Lock()
        self._futures_lock = Lock()
        self._playback_lock = Lock()
        self._commit_lock = Lock()
        self._history_lock = Lock()
        self._resource_lock = Lock()
        self._tasks: dict[str, GenerationTask] = {}
        self._futures: set[Future[None]] = set()
        self._active_future: Future[None] | None = None
        self._generation_task_id: str | None = None
        self._queued_session: _QueuedSession | None = None
        self._running_tasks = 0
        self._closed = False
        self._resources_closed = False
        self._generation_started: float | None = None
        self._chunk_started: float | None = None
        self._chunk_seconds: float | None = None
        self._status_message_at: float = 0.0
        self._status = BackendStatus(
            state=BackendState.IDLE,
            message="ready",
            backend=model.name,
            playback=self._playback_mode(),
            recent_sessions=self._recent_session_labels(),
        )

    def health(self) -> BackendStatus:
        should_advance = False
        with self._lock:
            if (
                self._status.state == BackendState.PLAYING
                and getattr(self.playback, "finished", False)
            ):
                if self._queued_session is not None:
                    should_advance = True
                else:
                    self._status = self._status.model_copy(
                        update={"state": BackendState.READY, "message": "finished"}
                    )
        if should_advance:
            advanced = self._promote_queued_session()
            if advanced is not None:
                return advanced
        with self._lock:
            status = self._status.model_copy()
            live_fields = self._live_generation_fields_locked(status)
        return status.model_copy(update={**live_fields, **self._playback_status_fields()})

    def _compute_live_progress(
        self,
        chunk_index: int,
        chunk_count: int,
        stored_progress: float,
        stored_message: str,
        now: float,
    ) -> tuple[float, str | None]:
        elapsed = now - self._generation_started
        if chunk_index >= chunk_count:
            progress = min(0.99, max(0.95, stored_progress))
            if now - self._status_message_at < 4.0:
                return progress, None
            stage = re.sub(r",\s*\d+s elapsed$", "", stored_message).strip()
            if not stage or stage.startswith(("generated chunk", "generating")):
                stage = "finalizing audio"
            return progress, f"{stage}, {int(elapsed)}s elapsed"
        chunk_elapsed = now - self._chunk_started if self._chunk_started is not None else elapsed
        expected = 15.0
        if self._chunk_seconds:
            # Observed wall-clock for turbo steps runs at roughly half the
            # audio duration plus fixed overhead; used only as the crawl rate.
            expected = max(15.0, 0.5 * self._chunk_seconds + 15.0)
        fraction = 1.0 - exp(-chunk_elapsed / expected)
        share = (chunk_index + 0.95 * fraction) / chunk_count
        progress = min(0.95, 0.05 + 0.9 * share)
        if now - self._status_message_at < 4.0:
            return progress, None
        chunk_label = ""
        if chunk_count > 1:
            chunk_label = f"chunk {chunk_index + 1}/{chunk_count}, "
        return progress, f"generating {chunk_label}{int(elapsed)}s elapsed"

    def _live_generation_fields_locked(self, status: BackendStatus) -> dict[str, float | str]:
        """Animate progress while a generation runs (foreground or background)."""
        if self._generation_started is None:
            return {}
        now = monotonic()
        if status.state == BackendState.GENERATING and status.chunk_count > 0:
            progress, message = self._compute_live_progress(
                status.chunk_index,
                status.chunk_count,
                status.progress,
                status.message,
                now,
            )
            fields: dict[str, float | str] = {
                "progress": progress,
                "generation_progress": progress,
            }
            if message is not None:
                fields["message"] = message
                fields["generation_message"] = message
            return fields
        if (
            status.generating
            and status.state in (BackendState.PLAYING, BackendState.PAUSED)
            and status.generation_chunk_count > 0
        ):
            progress, message = self._compute_live_progress(
                status.generation_chunk_index,
                status.generation_chunk_count,
                status.generation_progress,
                status.generation_message,
                now,
            )
            fields = {"generation_progress": progress}
            if message is not None:
                fields["generation_message"] = message
            return fields
        return {}

    def start_session(
        self, request: SessionRequest, *, keep_playing: bool = True
    ) -> BackendStatus:
        self._ensure_open()
        device = choose_device(request.device_preference)
        safe_request = request.model_copy(update={"style_tags": map_style_tags(request.style_tags)})
        plan = expand_preset(safe_request)
        blueprint = create_blueprint(plan)
        blueprint = self._apply_refinement_adjustments(blueprint)
        duration_seconds, chunk_durations = self._resolve_timing(request, device)
        settings = request.generation or self.generation_defaults
        return self._submit_session_task(
            safe_request=safe_request,
            plan=plan,
            blueprint=blueprint,
            duration_seconds=duration_seconds,
            chunk_durations=chunk_durations,
            settings=settings,
            device_backend=device.backend,
            keep_playing=keep_playing,
            source_audio=None,
            source_sample_rate=0,
            extended_from=None,
        )

    def extend_session(
        self,
        session_id: str,
        duration_minutes: int,
        *,
        keep_playing: bool = True,
    ) -> tuple[BackendStatus, SessionRequest]:
        """Keep an existing clip intact and generate an audio-conditioned continuation."""
        self._ensure_open()
        record, saved_meta = self._load_saved_session_context(session_id)
        source_path = Path(record.audio_path).expanduser()
        if not source_path.is_file():
            raise FileNotFoundError(f"saved audio not found: {source_path}")

        orig_audio, orig_sr = read_wav_file(source_path)
        orig_stereo = ensure_stereo(orig_audio)
        existing_seconds = (
            len(orig_stereo) / float(orig_sr)
            if orig_sr > 0
            else float(record.duration_seconds)
        )

        request = self.build_rerun_request(session_id, duration_minutes)
        device = choose_device(request.device_preference)
        safe_request = request.model_copy(
            update={
                "seed": record.seed,
                "style_tags": map_style_tags(request.style_tags),
            }
        )
        plan = expand_preset(safe_request)
        blueprint = create_blueprint(plan)
        blueprint = _lock_blueprint_to_saved(blueprint, saved_meta, str(source_path))

        target_seconds = duration_minutes * 60
        if self.render_seconds_limit is not None:
            target_seconds = min(target_seconds, self.render_seconds_limit)
        remaining_seconds = int(round(target_seconds - existing_seconds))
        if remaining_seconds <= 1:
            existing_mins = max(1, int(round(existing_seconds / 60.0)))
            raise ValueError(
                f"target duration must be longer than the existing {existing_mins}m clip"
            )

        chunk_durations = self._chunk_durations_for_seconds(remaining_seconds, device)
        settings = request.generation or self.generation_defaults
        status = self._submit_session_task(
            safe_request=safe_request,
            plan=plan,
            blueprint=blueprint,
            duration_seconds=int(round(existing_seconds + sum(chunk_durations))),
            chunk_durations=chunk_durations,
            settings=settings,
            device_backend=device.backend,
            keep_playing=keep_playing,
            source_audio=orig_stereo,
            source_sample_rate=orig_sr,
            extended_from=session_id,
        )
        return status, request

    def _submit_session_task(
        self,
        *,
        safe_request: SessionRequest,
        plan,
        blueprint,
        duration_seconds: int,
        chunk_durations: list[int],
        settings: GenerationSettings | None,
        device_backend: str,
        keep_playing: bool,
        source_audio: np.ndarray | None,
        source_sample_rate: int,
        extended_from: str | None,
    ) -> BackendStatus:
        task = GenerationTask(task_id=str(uuid4()), session_id=plan.session_id)
        recent_sessions = self._recent_session_labels()
        initial_msg = "extending clip" if extended_from else "generating"
        with self._playback_lock:
            with self._lock:
                self._ensure_open_locked()
                preserve_playback = keep_playing and self._has_active_playback_locked()
                self._cancel_active_task_locked()
                self._queued_session = None
                self._generation_task_id = task.task_id
                self._tasks[task.task_id] = task
                if preserve_playback:
                    status = self._status.model_copy(
                        update={
                            "active_task_id": task.task_id,
                            "generating": True,
                            "generation_progress": 0.0,
                            "generation_message": initial_msg,
                            "generation_chunk_index": 0,
                            "generation_chunk_count": len(chunk_durations),
                            "generation_error": None,
                            "queued_session_id": None,
                            "queued_preset": None,
                        }
                    )
                else:
                    self.playback.stop()
                    status = BackendStatus(
                        state=BackendState.GENERATING,
                        message=initial_msg,
                        active_session_id=plan.session_id,
                        progress=0.0,
                        active_task_id=task.task_id,
                        backend=self.model.name,
                        device=device_backend,
                        playback=self._playback_mode(),
                        recent_sessions=recent_sessions,
                        chunk_index=0,
                        chunk_count=len(chunk_durations),
                        generating=True,
                        generation_progress=0.0,
                        generation_message=initial_msg,
                        generation_chunk_index=0,
                        generation_chunk_count=len(chunk_durations),
                    )
                self._status = status
                future = self._executor.submit(
                    self._run_generation_task,
                    task,
                    safe_request,
                    plan,
                    blueprint,
                    duration_seconds,
                    chunk_durations,
                    settings,
                    device_backend,
                    source_audio,
                    source_sample_rate,
                    extended_from,
                )
                with self._futures_lock:
                    self._futures.add(future)
                self._active_future = future
        future.add_done_callback(self._forget_future)
        return status.model_copy(update=self._playback_status_fields())

    def wait_for_active_task(self, timeout: float = 5.0) -> BackendStatus:
        with self._lock:
            future = self._active_future
        if future is not None:
            try:
                future.result(timeout=timeout)
            except CancelledError:
                pass
        return self.health()

    def pause_session(self) -> BackendStatus:
        with self._playback_lock:
            with self._lock:
                self._ensure_open_locked()
                paused = self.playback.pause()
                if paused:
                    self._status = self._status.model_copy(
                        update={"state": BackendState.PAUSED, "message": "paused"}
                    )
                return self._status.model_copy(update=self._playback_status_fields())

    def resume_session(self) -> BackendStatus:
        with self._playback_lock:
            with self._lock:
                self._ensure_open_locked()
                resumed = self.playback.resume()
                if resumed:
                    self._status = self._status.model_copy(
                        update={"state": BackendState.PLAYING, "message": "playing"}
                    )
                return self._status.model_copy(update=self._playback_status_fields())

    def adjust_volume(self, delta: float) -> BackendStatus:
        with self._playback_lock:
            with self._lock:
                self._ensure_open_locked()
                self.playback.adjust_volume(delta)
                return self._status.model_copy(update=self._playback_status_fields())

    def seek_playback(self, seconds: float) -> BackendStatus:
        with self._playback_lock:
            with self._lock:
                self._ensure_open_locked()
                self.playback.seek(seconds)
                return self._status.model_copy(update=self._playback_status_fields())

    def restart_playback(self) -> BackendStatus:
        with self._playback_lock:
            with self._lock:
                self._ensure_open_locked()
                restarted = self.playback.restart()
                if restarted and self._status.state == BackendState.READY:
                    if getattr(self.playback.player, "state", None) != "playing":
                        self.playback.resume()
                    self._status = self._status.model_copy(
                        update={"state": BackendState.PLAYING, "message": "playing"}
                    )
                return self._status.model_copy(update=self._playback_status_fields())

    def toggle_loop(self) -> BackendStatus:
        with self._playback_lock:
            with self._lock:
                self._ensure_open_locked()
                toggle = getattr(self.playback, "toggle_loop", None)
                if callable(toggle):
                    toggle()
                return self._status.model_copy(update=self._playback_status_fields())

    def audio_meter(self, bands: int = 32, wave_points: int = 64) -> dict[str, object]:
        with self._lock:
            if self._closed or self._status.state != BackendState.PLAYING:
                return inactive_meter()
        clamped_bands = max(8, min(int(bands), 96))
        clamped_wave = max(16, min(int(wave_points), 128))
        return self.playback.meter(bands=clamped_bands, wave_points=clamped_wave)

    def toggle_favorite(self, session_id: str | None = None) -> tuple[bool, BackendStatus]:
        self._ensure_open()
        if self.history_store is None:
            raise RuntimeError("history store is not configured")
        with self._lock:
            target_id = session_id or self._status.active_session_id
        if not target_id:
            raise ValueError("no active session to favorite")
        with self._history_lock:
            record = self.history_store.find(target_id)
            if record is None:
                raise ValueError(f"Unknown session: {target_id}")
            new_state = not record.favorite
            self.history_store.mark_favorite(target_id, favorite=new_state)
        recent_sessions = self._recent_session_labels()
        with self._lock:
            self._status = self._status.model_copy(
                update={"recent_sessions": recent_sessions}
            )
            status = self._status.model_copy()
        return new_state, status.model_copy(update=self._playback_status_fields())

    def play_history(self, session_id: str) -> BackendStatus:
        """Load and play a previously generated session directly from disk."""
        self._ensure_open()
        record = None
        if self.history_store is not None:
            with self._history_lock:
                record = self.history_store.find(session_id)
        if record is None:
            raise ValueError(f"Unknown session: {session_id}")
        audio_path = Path(record.audio_path).expanduser()
        if not audio_path.is_file():
            raise FileNotFoundError(f"saved audio not found: {audio_path}")
        audio, sample_rate = read_wav_file(audio_path)
        stereo = ensure_stereo(audio)
        duration = len(stereo) / sample_rate if sample_rate > 0 else float(record.duration_seconds)
        result = GenerationResult(
            audio=stereo,
            sample_rate=sample_rate,
            duration_seconds=duration,
            metadata={
                "session_id": record.session_id,
                "output_path": str(audio_path),
                "source": "history",
            },
        )
        recent_sessions = self._recent_session_labels()
        with self._playback_lock:
            with self._lock:
                self._ensure_open_locked()
                self.playback.stop()
                self.playback.load(result)
                playback_mode = self._playback_mode()
                if playback_mode == "disabled":
                    message = f"loaded {record.preset}; playback disabled"
                elif getattr(self.playback, "last_error", None):
                    message = f"loaded {record.preset}; playback fallback"
                else:
                    message = f"playing saved · {record.preset}"
                bg_fields = self._background_status_fields_locked()
                self._status = BackendStatus(
                    state=BackendState.PLAYING,
                    message=message,
                    active_session_id=record.session_id,
                    progress=1.0,
                    active_task_id=self._generation_task_id,
                    output_path=str(audio_path),
                    recent_sessions=recent_sessions,
                    chunk_index=1,
                    chunk_count=1,
                    backend=self.model.name,
                    device=self._status.device,
                    playback=playback_mode,
                    **bg_fields,
                )
                return self._status.model_copy(update=self._playback_status_fields())

    def play_next(self) -> BackendStatus:
        self._ensure_open()
        status = self._promote_queued_session()
        if status is None:
            raise ValueError("no queued session ready")
        return status

    def _promote_queued_session(self) -> BackendStatus | None:
        recent_sessions = self._recent_session_labels()
        with self._playback_lock:
            with self._lock:
                self._ensure_open_locked()
                if self._queued_session is None:
                    return None
                queued = self._queued_session
                self._queued_session = None
                self.playback.stop()
                self.playback.load(queued.result)
                playback_mode = self._playback_mode()
                if playback_mode == "disabled":
                    message = "generated; playback disabled"
                elif getattr(self.playback, "last_error", None):
                    message = "generated; playback fallback"
                else:
                    message = "playing"
                bg = self._background_status_fields_locked()
                bg["queued_session_id"] = None
                bg["queued_preset"] = None
                if not bg["generating"]:
                    bg["generation_progress"] = 0.0
                    bg["generation_message"] = ""
                    bg["generation_chunk_index"] = 0
                    bg["generation_chunk_count"] = 0
                    bg["generation_error"] = None
                self._status = BackendStatus(
                    state=BackendState.PLAYING,
                    message=message,
                    active_session_id=queued.session_id,
                    progress=1.0,
                    active_task_id=self._generation_task_id,
                    output_path=queued.output_path,
                    recent_sessions=recent_sessions or list(self._status.recent_sessions),
                    chunk_index=queued.chunk_count,
                    chunk_count=queued.chunk_count,
                    backend=self.model.name,
                    device=queued.device_backend,
                    playback=playback_mode,
                    **bg,
                )
                return self._status.model_copy(update=self._playback_status_fields())

    def cancel_generation(self) -> BackendStatus:
        self._ensure_open()
        recent_sessions = self._recent_session_labels()
        with self._lock:
            self._ensure_open_locked()
            was_generating = (
                self._generation_task_id is not None
                or self._status.state == BackendState.GENERATING
                or self._status.generating
            )
            self._cancel_active_task_locked()
            self._queued_session = None
            if self._has_active_playback_locked():
                self._status = self._status.model_copy(
                    update={
                        "active_task_id": None,
                        "generating": False,
                        "generation_progress": 0.0,
                        "generation_message": "",
                        "generation_chunk_index": 0,
                        "generation_chunk_count": 0,
                        "generation_error": None,
                        "queued_session_id": None,
                        "queued_preset": None,
                    }
                )
            elif was_generating:
                self._status = BackendStatus(
                    state=BackendState.IDLE,
                    message="stopped",
                    backend=self.model.name,
                    playback=self._playback_mode(),
                    recent_sessions=recent_sessions,
                )
            else:
                self._status = self._status.model_copy(
                    update={
                        "queued_session_id": None,
                        "queued_preset": None,
                        "generation_message": "",
                        "generation_error": None,
                    }
                )
            return self._status.model_copy(update=self._playback_status_fields())

    def export_current(self, directory: str) -> ExportResponse:
        with self._playback_lock:
            with self._lock:
                self._ensure_open_locked()
                if self.output_manager is None:
                    raise RuntimeError("no completed audio session to export")
                output_path = self._status.output_path
                if output_path is None:
                    raise RuntimeError("no completed audio session to export")
                output_manager = self.output_manager
        audio_path, metadata_path = output_manager.export_session(
            Path(output_path), Path(directory)
        )
        return ExportResponse(
            message="session exported",
            audio_path=str(audio_path),
            metadata_path=str(metadata_path),
        )

    def stop_session(self) -> BackendStatus:
        self._ensure_open()
        recent_sessions = self._recent_session_labels()
        with self._playback_lock:
            with self._lock:
                self._ensure_open_locked()
                self._cancel_active_task_locked()
                self._queued_session = None
                self.playback.stop()
                self._status = BackendStatus(
                    state=BackendState.IDLE,
                    message="stopped",
                    backend=self.model.name,
                    playback=self._playback_mode(),
                    recent_sessions=recent_sessions,
                )
                return self._status.model_copy(update=self._playback_status_fields())

    def shutdown(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            active_future = self._active_future
            self._queued_session = None
            task_id = self._generation_task_id or self._status.active_task_id
            if task_id is not None:
                active_task = self._tasks.get(task_id)
                if active_task is not None:
                    active_task.cancel_event.set()
            self._generation_task_id = None
            self._status = BackendStatus(
                state=BackendState.IDLE,
                message="closed",
                backend=self.model.name,
                playback=self._playback_mode(),
                recent_sessions=list(self._status.recent_sessions),
            )

        with self._playback_lock:
            self.playback.stop()

        if active_future is not None:
            try:
                active_future.result(timeout=self._SHUTDOWN_TIMEOUT_SECONDS)
            except (CancelledError, TimeoutError):
                pass

        with self._futures_lock:
            futures = tuple(self._futures)
        for future in futures:
            if not future.running() and not future.done():
                future.cancel()
        with self._futures_lock:
            should_finalize = all(future.done() for future in self._futures)
        if should_finalize:
            self._finalize_resources()

    def _run_generation_task(
        self,
        task: GenerationTask,
        request: SessionRequest,
        plan,
        blueprint,
        duration_seconds: int,
        chunk_durations: list[int],
        settings: GenerationSettings | None,
        device_backend: str,
        source_audio: np.ndarray | None = None,
        source_sample_rate: int = 0,
        extended_from: str | None = None,
    ) -> None:
        with self._lock:
            self._running_tasks += 1
            self._generation_started = monotonic()
            self._chunk_started = self._generation_started
        try:
            if self._is_active_task(task):
                self._update_task_status(
                    task,
                    state=BackendState.GENERATING,
                    message="extending clip" if extended_from else "generating",
                    progress=0.5,
                    device_backend=device_backend,
                    chunk_index=0,
                    chunk_count=len(chunk_durations),
                )
                result = self._generate_session_result(
                    task=task,
                    plan=plan,
                    blueprint=blueprint,
                    chunk_durations=chunk_durations,
                    settings=settings,
                    device_backend=device_backend,
                )
                if source_audio is not None:
                    self._last_refinement_log = []
                    final_report = None
                    result = self._master_session_result(
                        task,
                        request,
                        plan,
                        result,
                        len(chunk_durations),
                        device_backend,
                    )
                    result = self._stitch_extension(
                        source_audio=source_audio,
                        source_sample_rate=source_sample_rate,
                        continuation=result,
                        session_id=plan.session_id,
                        extended_from=extended_from,
                    )
                else:
                    result, final_report, refinement_log = self._refine_until_accepted(
                        task,
                        plan,
                        blueprint,
                        chunk_durations,
                        settings,
                        device_backend,
                        result,
                    )
                    self._last_refinement_log = refinement_log
                    result = self._master_session_result(
                        task,
                        request,
                        plan,
                        result,
                        len(chunk_durations),
                        device_backend,
                    )
                self._complete_task_success(
                    task,
                    request,
                    plan,
                    blueprint,
                    result,
                    duration_seconds,
                    len(chunk_durations),
                    settings,
                    device_backend,
                )
                self._analyze_quality(
                    task, request, plan, result, device_backend, precomputed=final_report
                )
        except Exception as exc:
            if isinstance(exc, GenerationCancelledError):
                self._update_task_status(
                    task,
                    state=BackendState.IDLE,
                    message="stopped",
                    progress=task.progress,
                    device_backend=device_backend,
                    chunk_count=len(chunk_durations),
                )
            else:
                self._update_task_status(
                    task,
                    state=BackendState.ERROR,
                    message="generation failed",
                    progress=task.progress,
                    device_backend=device_backend,
                    error=str(exc),
                    chunk_count=len(chunk_durations),
                )
        finally:
            with self._lock:
                self._running_tasks -= 1
                should_finalize = self._closed and self._running_tasks == 0
            if should_finalize:
                self._finalize_resources()

    def _stitch_extension(
        self,
        *,
        source_audio: np.ndarray,
        source_sample_rate: int,
        continuation: GenerationResult,
        session_id: str,
        extended_from: str | None,
    ) -> GenerationResult:
        """Join the preserved original clip to a newly generated continuation."""
        sr = continuation.sample_rate
        orig = source_audio
        if source_sample_rate > 0 and source_sample_rate != sr:
            orig = _resample_stereo_linear(orig, source_sample_rate, sr)
        orig_seconds = len(orig) / float(sr) if sr > 0 else 0.0
        trimmed_orig = trim_edge_silence(orig, sr, edge="end")
        trimmed_cont = trim_edge_silence(continuation.audio, sr, edge="start")
        combined = crossfade(trimmed_orig, trimmed_cont, sr, self.crossfade_seconds)
        ceiling_db = self.mastering_config.true_peak_db
        if np.max(np.abs(combined)) > 10.0 ** (ceiling_db / 20.0):
            combined, _ = apply_true_peak_limiter(
                combined,
                sample_rate=sr,
                ceiling_dbtp=ceiling_db,
            )
        metadata = dict(continuation.metadata)
        metadata.update(
            {
                "session_id": session_id,
                "extended_from": extended_from,
                "original_duration_seconds": round(orig_seconds, 2),
                "actual_duration_seconds": len(combined) / float(sr),
            }
        )
        return GenerationResult(
            audio=np.asarray(combined, dtype=np.float32),
            sample_rate=sr,
            duration_seconds=len(combined) / float(sr),
            metadata=metadata,
        )

    def _master_session_result(
        self,
        task: GenerationTask,
        request: SessionRequest,
        plan,
        result: GenerationResult,
        chunk_count: int,
        device_backend: str,
    ) -> GenerationResult:
        """Apply post-generation studio mastering before playback and disk export."""
        self._raise_if_cancelled(task)
        config = self.mastering_config
        requested_profile = (
            request.master_profile
            if request.master_profile is not None
            else (config.profile if config.enabled else "off")
        )
        resolved_profile = resolve_mastering_profile(
            requested_profile,
            preset=plan.preset,
            texture=plan.texture,
        )
        if resolved_profile != "off" and result.sample_rate >= 8000:
            self._update_task_status(
                task,
                state=BackendState.GENERATING,
                message=f"mastering audio ({resolved_profile})",
                progress=0.96,
                device_backend=device_backend,
                chunk_index=chunk_count,
                chunk_count=chunk_count,
            )
        mastered_audio, report = master_session_audio(
            result.audio,
            result.sample_rate,
            profile=requested_profile,
            preset=plan.preset,
            texture=plan.texture,
            backend=config.backend,
            target_lufs=config.target_lufs,
            true_peak_db=config.true_peak_db,
        )
        updated_metadata = {**dict(result.metadata), "mastering": report.to_dict()}
        return replace(result, audio=mastered_audio, metadata=updated_metadata)

    def _refine_until_accepted(
        self,
        task: GenerationTask,
        plan,
        blueprint,
        chunk_durations: list[int],
        settings: GenerationSettings | None,
        device_backend: str,
        result: GenerationResult,
    ) -> tuple[GenerationResult, QualityReport | None, list[dict]]:
        """Regenerate takes that miss the quality targets before playback.

        Each retry carries the report-driven prompt adjustments (escalated
        when the same aspect failed before) and a fresh seed; the strongest
        take across attempts is the one the session delivers.
        """
        log: list[dict] = []
        if self.refinement_policy is None or self.quality_analyzer is None:
            return result, None, log

        def score(candidate: GenerationResult) -> QualityReport:
            self._update_task_status(
                task,
                state=BackendState.GENERATING,
                message="scoring audio quality",
                progress=0.96,
                device_backend=device_backend,
                chunk_index=len(chunk_durations),
                chunk_count=len(chunk_durations),
            )
            scores = self.quality_analyzer.scores_for(
                candidate.audio, candidate.sample_rate
            )
            return build_report(candidate.audio, candidate.sample_rate, scores)

        report = score(result)
        log.append(self._refinement_entry(1, blueprint, report))
        best_result, best_report = result, report
        best_rank = self.refinement_policy.rank(report)
        refiner = PromptRefiner(self.refinement_policy)
        max_attempts = self.refinement_policy.max_attempts

        attempts = 1
        while attempts < max_attempts and not self.refinement_policy.accepts(report):
            self._raise_if_cancelled(task)
            adjustments = refiner.adjustments_for(report)
            if not adjustments:
                break
            attempt = attempts + 1
            seed = refiner.next_seed(blueprint.seed, attempts)
            retry_blueprint = blueprint.model_copy(
                update={"quality_adjustments": adjustments, "seed": seed}
            )
            retry_settings = settings
            if settings is not None and settings.seed >= 0:
                retry_settings = settings.model_copy(update={"seed": seed})
            pq_note = (
                f" · last PQ {report.scores.pq:.1f}" if report.scores.pq is not None else ""
            )
            self._update_task_status(
                task,
                state=BackendState.GENERATING,
                message=f"refining take {attempt}/{max_attempts}{pq_note}",
                progress=task.progress,
                device_backend=device_backend,
                chunk_index=0,
                chunk_count=len(chunk_durations),
            )
            result = self._generate_session_result(
                task=task,
                plan=plan,
                blueprint=retry_blueprint,
                chunk_durations=chunk_durations,
                settings=retry_settings,
                device_backend=device_backend,
            )
            report = score(result)
            log.append(self._refinement_entry(attempt, retry_blueprint, report))
            rank = self.refinement_policy.rank(report)
            if rank > best_rank:
                best_result, best_report, best_rank = result, report, rank
            attempts += 1
        return best_result, best_report, log

    @staticmethod
    def _refinement_entry(attempt: int, blueprint, report: QualityReport) -> dict:
        return {
            "attempt": attempt,
            "seed": blueprint.seed,
            "adjustments": list(blueprint.quality_adjustments),
            "report": report.to_dict(),
        }

    def _apply_refinement_adjustments(self, blueprint):
        """Carry the last quality report's prompt asks into this session."""
        if self.refinement_path is None or not self.refinement_path.exists():
            return blueprint
        try:
            state = loads(self.refinement_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return blueprint
        adjustments = [str(item) for item in state.get("adjustments", []) if str(item).strip()]
        if not adjustments:
            return blueprint
        return blueprint.model_copy(update={"quality_adjustments": adjustments})

    def _analyze_quality(
        self,
        task,
        request,
        plan,
        result,
        device_backend: str,
        precomputed: QualityReport | None = None,
    ) -> None:
        """Score the finished take and record the next prompt's adjustments.

        Runs after playback starts; analysis failures never fail the session —
        the report simply degrades to the local measurements.
        """
        if precomputed is not None:
            self._record_quality_report(task, plan, result, precomputed, device_backend)
            return
        scores = None
        if self.quality_analyzer is not None:
            scores = self.quality_analyzer.scores_for(result.audio, result.sample_rate)
        try:
            report = build_report(result.audio, result.sample_rate, scores)
            self._record_quality_report(task, plan, result, report, device_backend)
        except Exception:
            pass

    def _record_quality_report(
        self,
        task,
        plan,
        result,
        report: QualityReport,
        device_backend: str,
    ) -> None:
        payload = report.to_dict()
        analyzer = self.quality_analyzer
        if analyzer is not None and getattr(analyzer, "last_error", None):
            payload["analyzer_error"] = analyzer.last_error
        refinement_log = getattr(self, "_last_refinement_log", None)
        if refinement_log:
            payload["refinement"] = refinement_log
        metadata_path = getattr(self, "_last_metadata_path", None)
        if metadata_path is not None and Path(metadata_path).exists():
            try:
                document = loads(Path(metadata_path).read_text(encoding="utf-8"))
                document["quality"] = payload
                Path(metadata_path).write_text(
                    dumps(document, indent=2), encoding="utf-8"
                )
            except (OSError, ValueError):
                pass
        if self.refinement_path is not None:
            try:
                self.refinement_path.parent.mkdir(parents=True, exist_ok=True)
                self.refinement_path.write_text(
                    dumps(
                        {
                            "session_id": plan.session_id,
                            "adjustments": list(report.suggestions),
                            "report": payload,
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
            except OSError:
                pass
        if report.scores.pq is not None and not self._closed:
            with self._lock:
                current_state = self._status.state
                active_id = self._status.active_session_id
                queued_id = self._status.queued_session_id
                chunk_index = self._status.chunk_index
                chunk_count = self._status.chunk_count
            if active_id in (task.session_id, plan.session_id) and current_state in (
                BackendState.PLAYING,
                BackendState.PAUSED,
            ):
                prefix = "paused" if current_state == BackendState.PAUSED else "playing"
                with self._lock:
                    if not self._closed and self._status.active_session_id in (
                        task.session_id,
                        plan.session_id,
                    ):
                        self._status_message_at = monotonic()
                        self._status = self._status.model_copy(
                            update={
                                "message": f"{prefix} · quality PQ {report.scores.pq:.1f}",
                                "chunk_index": chunk_index,
                                "chunk_count": chunk_count,
                            }
                        )
            elif queued_id in (task.session_id, plan.session_id):
                with self._lock:
                    if not self._closed and self._status.queued_session_id in (
                        task.session_id,
                        plan.session_id,
                    ):
                        self._status_message_at = monotonic()
                        self._status = self._status.model_copy(
                            update={
                                "generation_message": (
                                    f"up next: {plan.preset} · "
                                    f"PQ {report.scores.pq:.1f} (n to play)"
                                )
                            }
                        )

    def _update_task_status(
        self,
        task: GenerationTask,
        state: BackendState,
        message: str,
        progress: float,
        device_backend: str,
        output_path: str | None = None,
        error: str | None = None,
        chunk_index: int = 0,
        chunk_count: int = 0,
    ) -> None:
        with self._lock:
            if not self._is_active_task_locked(task):
                return
            task.update(state, message, progress)
            if output_path is not None:
                task.output_path = output_path
            if error is not None:
                task.error = error
            if state != BackendState.GENERATING:
                self._generation_started = None
                self._chunk_started = None
                self._chunk_seconds = None
                self._generation_task_id = None
            self._status_message_at = monotonic()
            if self._has_active_playback_locked():
                if state == BackendState.GENERATING:
                    updates: dict[str, object] = {
                        "active_task_id": task.task_id,
                        "generating": True,
                        "generation_progress": progress,
                        "generation_message": message,
                        "generation_chunk_index": chunk_index,
                        "generation_chunk_count": chunk_count,
                        "generation_error": error,
                    }
                elif state == BackendState.ERROR:
                    err_text = error or message
                    updates = {
                        "active_task_id": None,
                        "generating": False,
                        "generation_progress": 0.0,
                        "generation_message": f"next failed: {err_text}",
                        "generation_chunk_index": 0,
                        "generation_chunk_count": 0,
                        "generation_error": err_text,
                    }
                else:
                    updates = {
                        "active_task_id": None,
                        "generating": False,
                        "generation_progress": 0.0,
                        "generation_message": "",
                        "generation_chunk_index": 0,
                        "generation_chunk_count": 0,
                        "generation_error": None,
                    }
                self._status = self._status.model_copy(update=updates)
                return

            self._status = BackendStatus(
                state=task.state,
                message=task.message,
                active_session_id=task.session_id,
                progress=task.progress,
                active_task_id=task.task_id if state == BackendState.GENERATING else None,
                output_path=task.output_path,
                error=task.error,
                recent_sessions=list(self._status.recent_sessions),
                chunk_index=chunk_index,
                chunk_count=chunk_count,
                backend=self.model.name,
                device=device_backend,
                playback=self._playback_mode(),
                generating=(state == BackendState.GENERATING),
                generation_progress=(progress if state == BackendState.GENERATING else 0.0),
                generation_message=(message if state == BackendState.GENERATING else ""),
                generation_chunk_index=chunk_index,
                generation_chunk_count=chunk_count,
                generation_error=(error if state == BackendState.ERROR else None),
            )

    def _chunk_durations_for_seconds(self, total_seconds: int, device) -> list[int]:
        if self.chunk_seconds is None:
            per_chunk = self.render_seconds_limit or device.recommended_render_seconds or 30
            if device.recommended_render_seconds:
                per_chunk = min(per_chunk, device.recommended_render_seconds)
            per_chunk = max(1, per_chunk)
            if total_seconds <= per_chunk:
                return [total_seconds]
            count = max(1, ceil(total_seconds / per_chunk))
            return [
                min(per_chunk, total_seconds - (idx * per_chunk))
                for idx in range(count)
            ]
        chunk_seconds = max(1, self.chunk_seconds)
        chunk_count = max(1, ceil(total_seconds / chunk_seconds))
        return [
            min(chunk_seconds, total_seconds - (idx * chunk_seconds))
            for idx in range(chunk_count)
        ]

    def _resolve_timing(self, request: SessionRequest, device) -> tuple[int, list[int]]:
        requested_seconds = request.duration_minutes * 60
        if self.chunk_seconds is None:
            duration_limit = self.render_seconds_limit or device.recommended_render_seconds or 30
            if device.recommended_render_seconds:
                duration_limit = min(duration_limit, device.recommended_render_seconds)
            duration_seconds = min(duration_limit, requested_seconds)
            return duration_seconds, [duration_seconds]

        duration_seconds = requested_seconds
        if self.render_seconds_limit is not None:
            duration_seconds = min(duration_seconds, self.render_seconds_limit)
        return duration_seconds, self._chunk_durations_for_seconds(duration_seconds, device)

    def _generate_session_result(
        self,
        task: GenerationTask,
        plan,
        blueprint,
        chunk_durations: list[int],
        settings: GenerationSettings | None,
        device_backend: str,
    ) -> GenerationResult:
        chunk_results = []
        chunk_metadata = []
        chunk_count = len(chunk_durations)
        handoff: list[str] = []
        is_extension = bool(blueprint.reference_audio_path)
        for chunk_index, chunk_duration in enumerate(chunk_durations):
            self._raise_if_cancelled(task)
            with self._lock:
                self._chunk_started = monotonic()
                self._chunk_seconds = float(chunk_duration)
            chunk_blueprint = (
                blueprint
                if (chunk_count == 1 and not is_extension)
                else create_chunk_blueprint(
                    plan,
                    chunk_index,
                    chunk_count,
                    continuation_constraints=handoff,
                    base_blueprint=blueprint,
                )
            )
            chunk_settings = settings
            if is_extension:
                chunk_seed = blueprint.seed + (chunk_index + 1) * 1013
                chunk_notes = list(chunk_blueprint.continuation_constraints)
                mid_groove_note = (
                    "begins mid-groove at full energy, continuing the established texture"
                )
                if mid_groove_note not in chunk_notes:
                    chunk_notes.append(mid_groove_note)
                chunk_blueprint = chunk_blueprint.model_copy(
                    update={
                        "seed": chunk_seed,
                        "section": (
                            "steady_work"
                            if chunk_blueprint.section in ("", "warmup", "settle")
                            else chunk_blueprint.section
                        ),
                        "continuation_constraints": chunk_notes,
                    }
                )
                if settings is not None and settings.seed >= 0:
                    chunk_settings = settings.model_copy(update={"seed": chunk_seed})
            result = self._generate_chunk_with_retries(
                task,
                chunk_blueprint,
                duration_seconds=chunk_duration,
                settings=chunk_settings,
                chunk_index=chunk_index,
                chunk_count=chunk_count,
                device_backend=device_backend,
            )
            self._raise_if_cancelled(task)
            result = self._trim_internal_chunk_edges(result, chunk_index, chunk_count)
            retry_count = 0
            boundary_report = None
            if chunk_results:
                boundary_report = analyze_boundary(
                    chunk_results[-1].audio,
                    result.audio,
                    sample_rate=result.sample_rate,
                )
                if boundary_report.severe:
                    result = self._retry_chunk_if_needed(
                        task=task,
                        previous=chunk_results[-1],
                        result=result,
                        report=boundary_report,
                        chunk_blueprint=chunk_blueprint,
                        chunk_index=chunk_index,
                        chunk_duration=chunk_duration,
                        settings=settings,
                    )
                    retry_count = 1
                    boundary_report = analyze_boundary(
                        chunk_results[-1].audio,
                        result.audio,
                        sample_rate=result.sample_rate,
                    )
                handoff = continuation_notes(boundary_report)
            else:
                handoff = []
            chunk_results.append(result)
            chunk_metadata.append(
                {
                    "index": chunk_index,
                    "duration_seconds": chunk_duration,
                    "profile": analyze_chunk(result.audio, result.sample_rate).to_dict(),
                    "boundary": (
                        boundary_report.to_dict() if boundary_report is not None else None
                    ),
                    "handoff": list(handoff),
                    "retry_count": retry_count,
                }
            )
            self._update_task_status(
                task,
                state=BackendState.GENERATING,
                message=f"generated chunk {chunk_index + 1}/{chunk_count}",
                progress=0.5 + ((chunk_index + 1) / chunk_count * 0.45),
                device_backend=device_backend,
                chunk_index=chunk_index + 1,
                chunk_count=chunk_count,
            )
        return self._stitch_chunk_results(plan.session_id, chunk_results, chunk_metadata)

    def _generate_chunk_with_retries(
        self,
        task: GenerationTask,
        chunk_blueprint,
        duration_seconds: int,
        settings: GenerationSettings | None,
        chunk_index: int,
        chunk_count: int,
        device_backend: str,
    ) -> GenerationResult:
        """Generate one chunk, retrying transient backend failures.

        Remote backends occasionally fail a single generation (e.g. fp16 NaN
        latents on pre-Ampere GPUs) while the next attempt succeeds; a fresh
        seed per attempt gives the model another draw instead of failing the
        whole session. Cancellation is never retried.
        """
        last_error: Exception | None = None
        for attempt in range(1, self.max_chunk_attempts + 1):
            self._raise_if_cancelled(task)
            try:
                return self._generate_chunk(
                    task,
                    chunk_blueprint,
                    duration_seconds=duration_seconds,
                    settings=settings,
                )
            except GenerationCancelledError:
                raise
            except Exception as exc:
                last_error = exc
                if attempt >= self.max_chunk_attempts:
                    break
                retry_blueprint = chunk_blueprint.model_copy(
                    update={"seed": chunk_blueprint.seed + attempt * 997}
                )
                retry_settings = settings
                if settings is not None and settings.seed >= 0:
                    retry_settings = settings.model_copy(
                        update={"seed": chunk_blueprint.seed + attempt * 997}
                    )
                chunk_blueprint = retry_blueprint
                settings = retry_settings
                self._update_task_status(
                    task,
                    state=BackendState.GENERATING,
                    message=(
                        f"retrying chunk {chunk_index + 1}/{chunk_count} "
                        f"(attempt {attempt + 1} of {self.max_chunk_attempts})"
                    ),
                    progress=task.progress,
                    device_backend=device_backend,
                    chunk_index=chunk_index,
                    chunk_count=chunk_count,
                    error=str(exc),
                )
        raise RuntimeError(
            f"chunk {chunk_index + 1}/{chunk_count} failed after "
            f"{self.max_chunk_attempts} attempts: {last_error}"
        )

    @staticmethod
    def _trim_internal_chunk_edges(
        result: GenerationResult,
        chunk_index: int,
        chunk_count: int,
    ) -> GenerationResult:
        """Drop the model's song-ending fades at internal chunk boundaries.

        The first chunk keeps its intro and the last keeps its outro; only the
        trailing fade of non-final chunks and the leading fade of non-first
        chunks are removed so the crossfade joins energetic passages.
        """
        if chunk_count <= 1:
            return result
        audio = result.audio
        if chunk_index < chunk_count - 1:
            audio = trim_edge_silence(audio, result.sample_rate, edge="end")
        if chunk_index > 0:
            audio = trim_edge_silence(audio, result.sample_rate, edge="start")
        if audio is result.audio:
            return result
        return replace(
            result,
            audio=audio,
            duration_seconds=len(audio) / result.sample_rate,
        )

    def _generate_chunk(
        self,
        task: GenerationTask,
        blueprint,
        duration_seconds: int,
        settings: GenerationSettings | None,
    ) -> GenerationResult:
        generate = self.model.generate
        parameters = signature(generate).parameters
        if "cancel_event" in parameters:
            result = generate(
                blueprint,
                duration_seconds=duration_seconds,
                settings=settings,
                cancel_event=task.cancel_event,
            )
        else:
            result = generate(blueprint, duration_seconds=duration_seconds, settings=settings)
        return replace(result, audio=ensure_stereo(result.audio))

    @staticmethod
    def _raise_if_cancelled(task: GenerationTask) -> None:
        if task.cancel_event.is_set():
            raise GenerationCancelledError("generation cancelled")

    def _retry_chunk_if_needed(
        self,
        task: GenerationTask,
        previous: GenerationResult,
        result: GenerationResult,
        report,
        chunk_blueprint,
        chunk_index: int,
        chunk_duration: int,
        settings: GenerationSettings | None,
    ) -> GenerationResult:
        if not report.severe:
            return result

        retry_seed = chunk_blueprint.seed + chunk_index + 1
        retry_blueprint = chunk_blueprint.model_copy(
            update={
                "seed": retry_seed,
                "continuation_constraints": continuation_notes(report),
            }
        )
        retry_settings = settings
        if settings is not None and settings.seed >= 0:
            retry_settings = settings.model_copy(update={"seed": retry_seed})
        retry_result = self._generate_chunk(
            task,
            retry_blueprint,
            duration_seconds=chunk_duration,
            settings=retry_settings,
        )
        retry_report = analyze_boundary(
            previous.audio,
            retry_result.audio,
            sample_rate=retry_result.sample_rate,
        )
        if not retry_report.accepted:
            warnings = ", ".join(retry_report.warnings)
            raise RuntimeError(f"chunk continuity failed: {warnings}")
        return retry_result

    def _stitch_chunk_results(
        self,
        session_id: str,
        chunk_results: list[GenerationResult],
        chunk_metadata: list[dict],
    ) -> GenerationResult:
        first = chunk_results[0]
        audio = first.audio
        sample_rate = first.sample_rate
        for result in chunk_results[1:]:
            if result.sample_rate != sample_rate:
                raise RuntimeError("chunk sample rates differ")
            audio = crossfade(audio, result.audio, sample_rate, self.crossfade_seconds)
        metadata = dict(chunk_results[-1].metadata)
        metadata.update(
            {
                "session_id": session_id,
                "chunk_count": len(chunk_results),
                "requested_duration_seconds": sum(
                    result.duration_seconds for result in chunk_results
                ),
                "actual_duration_seconds": len(audio) / sample_rate,
                "chunks": chunk_metadata,
            }
        )
        return GenerationResult(
            audio=audio,
            sample_rate=sample_rate,
            duration_seconds=len(audio) / sample_rate,
            metadata=metadata,
        )

    def _complete_task_success(
        self,
        task: GenerationTask,
        request: SessionRequest,
        plan,
        blueprint,
        result,
        duration_seconds: int,
        chunk_count: int,
        settings: GenerationSettings | None,
        device_backend: str,
    ) -> None:
        with self._commit_lock:
            with self._lock:
                if not self._is_active_task_locked(task):
                    return
                output_manager = self.output_manager
                output_path = self._output_path(result.metadata)
                metadata_path = None
                record = None
            if output_manager is not None:
                prepared = self._prepare_output_record(
                    task=task,
                    output_manager=output_manager,
                    request=request,
                    plan=plan,
                    blueprint=blueprint,
                    result=result,
                    duration_seconds=duration_seconds,
                    settings=settings,
                    device_backend=device_backend,
                )
                if prepared is None:
                    return
                output_path, metadata_path, record = prepared

        recent_sessions = None
        history_appended = False
        if record is not None and self.history_store is not None:
            with self._lock:
                should_drop = not self._is_active_task_locked(task)
            if should_drop:
                self._cleanup_output_artifacts(output_path, metadata_path)
                return
            try:
                with self._history_lock:
                    self.history_store.append(record)
                history_appended = True
            except Exception:
                self._try_rollback_history_record(record)
                self._cleanup_output_artifacts(output_path, metadata_path)
                raise
            if not self._is_active_task(task):
                self._try_rollback_history_record(record)
                self._cleanup_output_artifacts(output_path, metadata_path)
                return
            try:
                recent_sessions = self._recent_session_labels()
            except Exception:
                self._try_rollback_history_record(record)
                self._cleanup_output_artifacts(output_path, metadata_path)
                raise

        should_drop = False
        try:
            with self._playback_lock:
                with self._lock:
                    if not self._is_active_task_locked(task):
                        should_drop = True
                    elif self._has_active_playback_locked():
                        self._queued_session = _QueuedSession(
                            session_id=plan.session_id,
                            preset=plan.preset,
                            result=result,
                            output_path=output_path,
                            chunk_count=chunk_count,
                            device_backend=device_backend,
                            task_id=task.task_id,
                        )
                        self._generation_started = None
                        self._chunk_started = None
                        self._chunk_seconds = None
                        self._generation_task_id = None
                        self._status_message_at = monotonic()
                        self._status = self._status.model_copy(
                            update={
                                "active_task_id": None,
                                "recent_sessions": list(
                                    recent_sessions
                                    if recent_sessions is not None
                                    else self._status.recent_sessions
                                ),
                                "generating": False,
                                "generation_progress": 1.0,
                                "generation_message": f"up next: {plan.preset} (n to play)",
                                "generation_chunk_index": chunk_count,
                                "generation_chunk_count": chunk_count,
                                "generation_error": None,
                                "queued_session_id": plan.session_id,
                                "queued_preset": plan.preset,
                            }
                        )
                    else:
                        self.playback.load(result)
                        if not self._is_active_task_locked(task):
                            should_drop = True
                        else:
                            self._queued_session = None
                            self._generation_started = None
                            self._chunk_started = None
                            self._chunk_seconds = None
                            self._generation_task_id = None
                            task.output_path = output_path
                            playback_mode = self._playback_mode()
                            if playback_mode == "disabled":
                                message = "generated; playback disabled"
                            elif getattr(self.playback, "last_error", None):
                                message = "generated; playback fallback"
                            else:
                                message = "playing"
                            task.update(BackendState.PLAYING, message, 1.0)
                            self._status = BackendStatus(
                                    state=task.state,
                                    message=task.message,
                                    active_session_id=task.session_id,
                                    progress=task.progress,
                                    active_task_id=task.task_id,
                                    output_path=task.output_path,
                                    error=task.error,
                                    recent_sessions=list(
                                        recent_sessions
                                        if recent_sessions is not None
                                        else self._status.recent_sessions
                                    ),
                                    chunk_index=chunk_count,
                                    chunk_count=chunk_count,
                                    backend=self.model.name,
                                    device=device_backend,
                                    playback=playback_mode,
                                )
        except Exception:
            if history_appended and record is not None:
                self._try_rollback_history_record(record)
            self._cleanup_output_artifacts(output_path, metadata_path)
            raise
        if should_drop:
            if history_appended and record is not None:
                self._try_rollback_history_record(record)
            self._cleanup_output_artifacts(output_path, metadata_path)

    def _prepare_output_record(
        self,
        task: GenerationTask,
        output_manager: OutputManager,
        request: SessionRequest,
        plan,
        blueprint,
        result,
        duration_seconds: int,
        settings: GenerationSettings | None,
        device_backend: str,
    ) -> tuple[str, str, SessionRecord] | None:
        if not self._is_active_task(task):
            return None
        directory = output_manager.create_session_dir(plan.session_id, plan.preset)
        audio_path = directory / "audio.wav"
        metadata_path = directory / "metadata.json"
        if not self._is_active_task(task):
            self._cleanup_output_artifacts(audio_path, metadata_path)
            return None
        try:
            with self._lock:
                chunk_count = max(
                    1, self._status.generation_chunk_count or self._status.chunk_count
                )
            self._update_task_status(
                task,
                state=BackendState.GENERATING,
                message="mastering & saving audio",
                progress=0.97,
                device_backend=device_backend,
                chunk_index=chunk_count,
                chunk_count=chunk_count,
            )
            audio_path = Path(output_manager.save_wav(result, directory))
        except Exception:
            self._cleanup_output_artifacts(audio_path, metadata_path)
            raise
        if not self._is_active_task(task):
            self._cleanup_output_artifacts(audio_path, metadata_path)
            return None
        metadata = {
            "seed": plan.seed,
            "request": request.model_dump(mode="json"),
            "plan": plan.model_dump(mode="json"),
            "blueprint": blueprint.model_dump(mode="json"),
            "settings": settings.model_dump(mode="json") if settings is not None else None,
            "device": device_backend,
            "duration_seconds": duration_seconds,
            "actual_duration_seconds": result.duration_seconds,
            "generation": result.metadata,
            "mastering": (
                result.metadata.get("mastering")
                if isinstance(result.metadata, dict)
                else None
            ),
        }
        if not self._is_active_task(task):
            self._cleanup_output_artifacts(audio_path, metadata_path)
            return None
        try:
            metadata_path = Path(output_manager.save_metadata(metadata, directory))
        except Exception:
            self._cleanup_output_artifacts(audio_path, metadata_path)
            raise
        if not self._is_active_task(task):
            self._cleanup_output_artifacts(audio_path, metadata_path)
            return None
        record = SessionRecord(
            session_id=plan.session_id,
            preset=plan.preset,
            focus=plan.focus,
            created_at=datetime.now(UTC).isoformat(),
            duration_seconds=duration_seconds,
            audio_path=str(audio_path),
            metadata_path=str(metadata_path),
            seed=plan.seed,
            tags=list(request.style_tags),
        )
        self._last_metadata_path = str(metadata_path)
        return str(audio_path), str(metadata_path), record

    @staticmethod
    def _cleanup_output_artifacts(
        audio_path: str | Path | None,
        metadata_path: str | Path | None,
    ) -> None:
        paths = [Path(path) for path in (metadata_path, audio_path) if path is not None]
        for path in paths:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        if paths:
            try:
                paths[0].parent.rmdir()
            except OSError:
                pass

    def _is_active_task(self, task: GenerationTask) -> bool:
        with self._lock:
            return self._is_active_task_locked(task)

    def _is_active_task_locked(self, task: GenerationTask) -> bool:
        return not self._closed and self._generation_task_id == task.task_id

    def _has_active_playback_locked(self) -> bool:
        return (
            self._status.state in (BackendState.PLAYING, BackendState.PAUSED)
            and self.playback.current is not None
        )

    def _background_status_fields_locked(self) -> dict[str, object]:
        return {
            "generating": self._status.generating,
            "generation_progress": self._status.generation_progress,
            "generation_message": self._status.generation_message,
            "generation_chunk_index": self._status.generation_chunk_index,
            "generation_chunk_count": self._status.generation_chunk_count,
            "generation_error": self._status.generation_error,
            "queued_session_id": self._status.queued_session_id,
            "queued_preset": self._status.queued_preset,
        }

    def _forget_future(self, future: Future[None]) -> None:
        with self._futures_lock:
            self._futures.discard(future)

    def _rollback_history_record(self, record: SessionRecord) -> None:
        if self.history_store is not None:
            with self._history_lock:
                records = self.history_store._read_records()
                updated = [item for item in records if item.session_id != record.session_id]
                if len(updated) != len(records):
                    self.history_store._write_records(updated)
        with self._lock:
            closed = self._closed
        if not closed:
            return
        recent_sessions = self._recent_session_labels()
        with self._lock:
            if self._closed:
                self._status = self._status.model_copy(
                    update={"recent_sessions": recent_sessions}
                )

    def _try_rollback_history_record(self, record: SessionRecord) -> None:
        try:
            self._rollback_history_record(record)
        except Exception:
            pass

    def _ensure_open(self) -> None:
        with self._lock:
            self._ensure_open_locked()

    def _ensure_open_locked(self) -> None:
        if self._closed:
            raise RuntimeError("session manager is closed")

    def _finalize_resources(self) -> None:
        with self._resource_lock:
            if self._resources_closed:
                return
            self._resources_closed = True
            try:
                close = getattr(self.model, "close", None)
                if callable(close):
                    close()
            finally:
                self._executor.shutdown(wait=False, cancel_futures=True)

    def recent_records(self, limit: int = 9) -> list[SessionRecord]:
        """Most recent history records, newest first, for rerun selection."""
        if self.history_store is None:
            return []
        with self._history_lock:
            return self.history_store.list(limit=limit)

    def _load_saved_session_context(self, session_id: str) -> tuple[SessionRecord, dict]:
        record = None
        if self.history_store is not None:
            with self._history_lock:
                record = self.history_store.find(session_id)
        if record is None:
            raise ValueError(f"Unknown session: {session_id}")
        metadata: dict = {}
        try:
            parsed = loads(Path(record.metadata_path).read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                metadata = parsed
        except (OSError, ValueError):
            metadata = {}
        return record, metadata

    def build_rerun_request(self, session_id: str, duration_minutes: int) -> SessionRequest:
        """Rebuild a rerunnable request from a history record.

        Parameters come from the session's saved request metadata; anything
        missing or stale falls back to the history record, then to defaults.
        Only the duration is overridden so the rerun reproduces the original
        musical intent at a different length.
        """
        record, metadata = self._load_saved_session_context(session_id)
        saved: dict = {}
        if isinstance(metadata.get("request"), dict):
            saved = metadata["request"]

        focus = record.focus if record.focus in FOCUS_OPTIONS else "deep_work"
        if isinstance(saved.get("focus"), str) and saved["focus"] in FOCUS_OPTIONS:
            focus = saved["focus"]
        preset = record.preset if record.preset in PRESET_OPTIONS else "classic_lofi"
        if isinstance(saved.get("preset"), str) and saved["preset"] in PRESET_OPTIONS:
            preset = saved["preset"]
        energy = "steady"
        if isinstance(saved.get("energy"), str) and saved["energy"] in ENERGY_OPTIONS:
            energy = saved["energy"]

        style_tags = saved.get("style_tags")
        if not isinstance(style_tags, list) or not any(
            isinstance(tag, str) and tag.strip() for tag in style_tags
        ):
            style_tags = [tag for tag in record.tags if ":" not in tag]
        style_tags = [str(tag).strip() for tag in style_tags if str(tag).strip()]

        prompt = saved.get("prompt")
        prompt = prompt[:512] if isinstance(prompt, str) else ""
        vocal_mode = saved.get("vocal_mode")
        if vocal_mode not in ("instrumental", "vocals"):
            vocal_mode = "instrumental"
        vibe = "auto"
        saved_vibe = saved.get("vibe")
        if isinstance(saved_vibe, str):
            normalized_vibe = saved_vibe.strip().lower()
            if normalized_vibe in VIBE_OPTIONS:
                vibe = normalized_vibe

        texture = None
        saved_texture = saved.get("texture")
        if isinstance(saved_texture, str):
            normalized_texture = saved_texture.strip().lower()
            if normalized_texture in TEXTURE_OPTIONS:
                texture = normalized_texture

        keys_choice = _saved_choice(saved.get("keys_choice"))
        drums_choice = _saved_choice(saved.get("drums_choice"))
        bass_choice = _saved_choice(saved.get("bass_choice"))
        if keys_choice is not None and keys_choice not in _variant_pool(preset, "motif"):
            keys_choice = None
        if drums_choice is not None and drums_choice not in _variant_pool(preset, "drum_feel"):
            drums_choice = None
        if bass_choice is not None and bass_choice not in _variant_pool(preset, "bass_behavior"):
            bass_choice = None
        master_profile = None
        saved_master = saved.get("master_profile")
        if isinstance(saved_master, str):
            normalized_master = saved_master.strip().lower()
            if normalized_master in VALID_MASTERING_PROFILES:
                master_profile = normalized_master

        return SessionRequest(
            focus=focus,
            preset=preset,
            duration_minutes=duration_minutes,
            energy=energy,
            style_tags=style_tags,
            prompt=prompt,
            vocal_mode=vocal_mode,
            avoid_tags=["vocals"] if vocal_mode == "instrumental" else [],
            vibe=vibe,
            texture=texture,
            keys_choice=keys_choice,
            drums_choice=drums_choice,
            bass_choice=bass_choice,
            master_profile=master_profile,
        )

    def _recent_session_labels(self) -> list[str]:
        if self.history_store is None:
            return []
        labels = []
        with self._history_lock:
            records = self.history_store.list(limit=5)
        for record in records:
            favorite = " *" if record.favorite else ""
            labels.append(f"{record.session_id[:8]} {record.preset}{favorite}")
        return labels

    def _cancel_active_task_locked(self) -> None:
        if self._active_future is not None:
            self._active_future.cancel()
        task_id = self._generation_task_id or self._status.active_task_id
        if task_id is not None:
            active_task = self._tasks.get(task_id)
            if active_task is not None:
                active_task.cancel_event.set()
        self._generation_task_id = None
        self._generation_started = None
        self._chunk_started = None
        self._chunk_seconds = None

    def _playback_mode(self) -> str:
        return str(getattr(self.playback, "mode", "custom"))

    def _playback_status_fields(self) -> dict[str, object]:
        sample_rate = getattr(self.playback, "sample_rate", None)
        channels = getattr(self.playback, "channels", None)
        return {
            "volume": float(getattr(self.playback, "volume", 0.8)),
            "position_seconds": float(getattr(self.playback, "position_seconds", 0.0)),
            "duration_seconds": float(getattr(self.playback, "duration_seconds", 0.0)),
            "loop": bool(getattr(self.playback, "loop", False)),
            "sample_rate": int(sample_rate) if sample_rate is not None else None,
            "channels": int(channels) if channels is not None else None,
        }

    @staticmethod
    def _output_path(metadata: dict[str, str]) -> str | None:
        return metadata.get("output_path") or metadata.get("path")


def _lock_blueprint_to_saved(blueprint, saved_meta: dict, reference_audio_path: str):
    """Preserve saved tempo, key, instruments, and reference audio when extending."""
    saved_bp = saved_meta.get("blueprint") if isinstance(saved_meta, dict) else None
    updates: dict[str, object] = {"reference_audio_path": reference_audio_path}
    if isinstance(saved_bp, dict):
        for field in (
            "tempo_bpm",
            "key_center",
            "meter",
            "motif",
            "drum_feel",
            "bass_behavior",
            "genre_tags",
            "style_family",
            "sound_design_tags",
        ):
            val = saved_bp.get(field)
            if val:
                updates[field] = val
    return blueprint.model_copy(update=updates)


def _resample_stereo_linear(
    samples: np.ndarray,
    src_sr: int,
    dst_sr: int,
) -> np.ndarray:
    """Lightweight linear resampler for mismatched extend sample rates."""
    if src_sr <= 0 or dst_sr <= 0 or len(samples) == 0 or src_sr == dst_sr:
        return samples
    out_frames = max(1, int(round(len(samples) * float(dst_sr) / float(src_sr))))
    x_old = np.linspace(0.0, 1.0, len(samples), endpoint=False)
    x_new = np.linspace(0.0, 1.0, out_frames, endpoint=False)
    out = np.empty((out_frames, samples.shape[1]), dtype=np.float32)
    for ch in range(samples.shape[1]):
        out[:, ch] = np.interp(x_new, x_old, samples[:, ch]).astype(np.float32)
    return out


def _saved_choice(value) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    return normalized or None


def _variant_pool(preset: str, field: str) -> set[str]:
    preset_option = PRESET_OPTIONS.get(preset)
    if preset_option is None:
        return set()
    return {getattr(variant, field) for variant in preset_option.variants}
