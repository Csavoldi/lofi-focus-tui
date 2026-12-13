import asyncio
import threading
from enum import Enum

import pytest
from textual.widgets import Input

from lofi_focus_tui.config import AppConfig
from lofi_focus_tui.domain import BackendState, BackendStatus, EnergyLevel, ExportResponse
from lofi_focus_tui.options import (
    ENERGY_OPTIONS,
    FOCUS_OPTIONS,
    PRESET_OPTIONS,
    STYLE_OPTIONS,
    TEXTURE_OPTIONS,
    VIBE_OPTIONS,
)
from lofi_focus_tui.tui import app as app_module
from lofi_focus_tui.tui import widgets as widgets_module
from lofi_focus_tui.tui.app import LofiFocusApp
from lofi_focus_tui.tui.themes import THEMES
from lofi_focus_tui.tui.widgets import (
    DURATIONS,
    cycle_optional_choice,
    cycle_value,
    next_longer_duration,
    prompt_summary,
    render_controls,
    render_play_history_menu,
    render_rerun_duration_menu,
    render_rerun_menu,
    render_session,
    render_status,
)
from lofi_focus_tui.ui_state import UiState, UiStateStore


def status_text(app: LofiFocusApp) -> str:
    parts = []
    for selector in ("#status", "#session", "#history", "#controls"):
        widget = app.query_one(selector)
        if hasattr(widget, "renderable"):
            renderable = widget.renderable
        else:
            renderable = widget.render()
        parts.append(str(renderable))
    return "\n".join(parts)


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("", "(category-generated)"),
        ("  \n\t", "(category-generated)"),
        ("  warm piano  ", "warm piano"),
        ("é" * 80, "é" * 80),
        ("x" * 81, f"{'x' * 77}..."),
    ],
)
def test_prompt_summary_strips_and_limits_prompt(prompt, expected):
    assert prompt_summary(prompt) == expected


def test_render_session_includes_prompt_summary_and_vocal_mode():
    rendered = render_session(
        "deep_work", "classic_lofi", 30, "steady", "lofi, neo_soul",
        "  warm piano  ", "instrumental",
    )

    assert "vibe: auto" in rendered
    assert "feel: " in rendered
    assert "BPM" in str(rendered)
    assert "prompt: warm piano" in rendered
    assert "mode: instrumental" in rendered


def test_render_session_displays_explicit_vibe_and_harmony_preview():
    rendered = str(
        render_session(
            "deep_work",
            "classic_lofi",
            30,
            EnergyLevel.STEADY,
            "lofi, neo_soul",
            "",
            "instrumental",
            vibe="rainy_melancholy",
        )
    )

    assert f"vibe: rainy_melancholy — {VIBE_OPTIONS['rainy_melancholy'].description}" in rendered
    assert "feel: " in rendered
    assert "Minor" in rendered
    assert "BPM" in rendered


def test_render_session_falls_back_gracefully_for_unknown_vibe():
    rendered = str(
        render_session(
            "deep_work",
            "classic_lofi",
            30,
            EnergyLevel.STEADY,
            "lofi, neo_soul",
            vibe="legacy_unknown",
        )
    )

    assert "vibe: legacy_unknown — custom vibe" in rendered
    assert "feel:" not in rendered


def test_render_controls_lists_key_5_for_vibe():
    rendered = str(render_controls(BackendStatus(state="idle", message="ready")))

    assert "5 vibe" in rendered


def test_render_status_shows_error_reason_only_in_error_state():
    failing = BackendStatus(
        state=BackendState.ERROR, message="generation failed", error="connection refused"
    )
    idle = BackendStatus(state=BackendState.IDLE, message="ready", error="stale")

    rendered = str(render_status(failing))

    assert "error: connection refused" in rendered
    assert "stale" not in str(render_status(idle))


@pytest.mark.asyncio
async def test_tui_composes_blurred_prompt_editor_with_max_length():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test() as pilot:
        prompt = pilot.app.query_one("#prompt", Input)

        assert prompt.max_length == 512
        assert prompt.value == ""
        assert pilot.app.focused is None


@pytest.mark.asyncio
async def test_prompt_input_border_is_styled_and_visible():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test() as pilot:
        border = pilot.app.query_one("#prompt", Input).styles.border_top

    assert border[0] == "round"
    assert border[1].hex == "#666666"


@pytest.mark.asyncio
async def test_tui_prompt_focus_lifecycle_preserves_editor_value():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test() as pilot:
        prompt = pilot.app.query_one("#prompt", Input)
        await pilot.press("i")
        assert pilot.app.focused is prompt

        await pilot.press("space", "space", *"freeform", "space", *"idea", "space", "space")
        value = prompt.value
        await pilot.press("escape")
        assert pilot.app.focused is None
        assert prompt.value == value

        await pilot.press("i")
        await pilot.press("enter")
        assert pilot.app.focused is None
        assert prompt.value == value
        assert "prompt: freeform idea" in str(pilot.app.query_one("#session").render())


@pytest.mark.asyncio
async def test_tui_focused_command_keys_edit_prompt_without_actions():
    backend_client = FakeSessionManager()
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("i")
        await pilot.press(*"sv1p2345")

        assert pilot.app.query_one("#prompt", Input).value == "sv1p2345"
        assert backend_client.requests == []
        assert pilot.app.vocal_mode == "instrumental"
        assert pilot.app.focus == "deep_work"
        assert pilot.app.preset == "classic_lofi"
        assert pilot.app.vibe == "auto"


@pytest.mark.asyncio
async def test_tui_unfocused_command_keys_dispatch_actions():
    backend_client = FakeSessionManager()
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("s")
        await pilot.press("v", "1", "p", "2", "3", "4", "5")

    assert backend_client.started is True
    assert pilot.app.vocal_mode == "vocals"
    assert pilot.app.focus == "reading"
    assert pilot.app.preset == "neo_soul"
    assert pilot.app.duration_minutes == 45
    assert pilot.app.energy == "high"
    assert pilot.app.style_tags == "ambient, tape"
    assert pilot.app.vibe == "warm_nostalgia"


@pytest.mark.asyncio
async def test_tui_prompt_summary_refreshes_from_editor_value():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test() as pilot:
        prompt = pilot.app.query_one("#prompt", Input)
        await pilot.press("i")
        await pilot.press("space", "space", *"freeform", "space", *"idea", "space", "space")
        assert "prompt: freeform idea" in str(pilot.app.query_one("#session").render())

        await pilot.press("escape")
        await pilot.app.action_cycle_focus()
        await pilot.app.refresh_status()

        assert prompt.value == "  freeform idea  "
        assert "prompt: freeform idea" in str(pilot.app.query_one("#session").render())


@pytest.mark.asyncio
async def test_tui_prompt_input_max_length_reaches_request_limit():
    backend_client = FakeSessionManager()
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("i")
        prompt = pilot.app.query_one("#prompt", Input)
        for _ in range(513):
            prompt.insert_text_at_cursor("x")
        assert prompt.value == "x" * 512
        await pilot.press("enter")
        await pilot.press("s")

    assert backend_client.requests[0].prompt == "x" * 512


@pytest.mark.asyncio
async def test_tui_start_request_uses_stripped_prompt_and_vocal_mode():
    backend_client = FakeSessionManager()
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        prompt = pilot.app.query_one("#prompt", Input)
        prompt.value = "  late night  "
        await pilot.app.action_start_session()
        await pilot.press("v")
        await pilot.app.action_start_session()

    instrumental, vocal = backend_client.requests
    assert instrumental.prompt == "late night"
    assert instrumental.vocal_mode == "instrumental"
    assert instrumental.avoid_tags == ["vocals"]
    assert vocal.prompt == "late night"
    assert vocal.vocal_mode == "vocals"
    assert vocal.avoid_tags == []


@pytest.mark.asyncio
async def test_tui_prompt_editor_value_survives_category_changes():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test() as pilot:
        prompt = pilot.app.query_one("#prompt", Input)
        prompt.value = "  freeform idea  "
        await pilot.app.action_cycle_focus()

        assert prompt.value == "  freeform idea  "
        assert "prompt: freeform idea" in str(pilot.app.query_one("#session").render())


class FakeSessionManager:
    def __init__(self) -> None:
        self.started = False
        self.paused = False
        self.resumed = False
        self.stopped = False
        self.volume_deltas = []
        self.seek_seconds = []
        self.restarted = False
        self.exported_directories = []
        self.export_error = None
        self.export_started = None
        self.export_release = None
        self.export_thread_ids = []

        self.records = []
        self.rerun_builds = []
        self.played_history = []
        self.loop = False
        self.favorite_toggles = 0
        self.status_calls = 0
        self.shutdown_called = False
        self.requests = []
        self.statuses = [
            BackendStatus(state="idle", message="ready", backend="mock", device="cpu")
        ]

    def health(self) -> BackendStatus:
        self.status_calls += 1
        if len(self.statuses) > 1:
            return self.statuses.pop(0)
        return self.statuses[0]

    def shutdown(self) -> None:
        self.shutdown_called = True

    def start_session(self, request):
        self.started = True
        self.requests.append(request)
        return BackendStatus(
            state="generating",
            message="generating",
            active_session_id="session-1",
            active_task_id="task-1",
            backend="mock",
            device="cpu",
        )

    def pause_session(self) -> BackendStatus:
        self.paused = True
        return BackendStatus(state="paused", message="paused", backend="mock", device="cpu")

    def resume_session(self) -> BackendStatus:
        self.resumed = True
        return BackendStatus(state="playing", message="playing", backend="mock", device="cpu")

    def stop_session(self) -> BackendStatus:
        self.stopped = True
        return BackendStatus(state="idle", message="stopped", backend="mock", device="cpu")

    def adjust_volume(self, delta: float) -> BackendStatus:
        self.volume_deltas.append(delta)
        return BackendStatus(state="playing", message="playing", backend="mock", device="cpu")

    def seek_playback(self, seconds: float) -> BackendStatus:
        self.seek_seconds.append(seconds)
        return BackendStatus(state="playing", message="playing", backend="mock", device="cpu")

    def restart_playback(self) -> BackendStatus:
        self.restarted = True
        return BackendStatus(state="playing", message="playing", backend="mock", device="cpu")

    def toggle_loop(self) -> BackendStatus:
        self.loop = not self.loop
        return BackendStatus(
            state="playing", message="playing", backend="mock", device="cpu", loop=self.loop
        )

    def toggle_favorite(self, session_id: str | None = None):
        self.favorite_toggles += 1
        fav = bool(self.favorite_toggles % 2)
        recent = ["abc12345 classic_lofi *" if fav else "abc12345 classic_lofi"]
        return fav, BackendStatus(
            state="playing",
            message="playing",
            backend="mock",
            device="cpu",
            recent_sessions=recent,
        )

    def play_history(self, session_id: str) -> BackendStatus:
        self.played_history.append(session_id)
        return BackendStatus(
            state="playing",
            message="playing saved · classic_lofi",
            active_session_id=session_id,
            backend="mock",
            device="cpu",
            duration_seconds=300.0,
        )

    def recent_records(self, limit: int = 9):
        return self.records[:limit]

    def build_rerun_request(self, session_id: str, duration_minutes: int):
        self.rerun_builds.append((session_id, duration_minutes))
        return rerun_request_from_record(self, session_id, duration_minutes)

    def export_current(self, directory: str) -> ExportResponse:
        self.exported_directories.append(directory)
        self.export_thread_ids.append(threading.get_ident())
        if self.export_started is not None:
            self.export_started.set()
            self.export_release.wait()
        if self.export_error:
            raise RuntimeError(self.export_error)
        return ExportResponse(
            message="session exported",
            audio_path=f"{directory}/audio.wav",
            metadata_path=f"{directory}/metadata.json",
        )


@pytest.mark.asyncio
async def test_tui_unmount_shuts_down_session_manager():
    session_manager = FakeSessionManager()
    app = LofiFocusApp(session_manager=session_manager, config=AppConfig())

    await app.on_unmount()

    assert session_manager.shutdown_called is True


@pytest.mark.asyncio
async def test_tui_mount_reads_manager_health():
    session_manager = FakeSessionManager()
    session_manager.statuses = [
        BackendStatus(state="playing", message="manager status", backend="mock", device="cpu")
    ]
    app = LofiFocusApp(session_manager=session_manager, config=AppConfig())

    async with app.run_test() as pilot:
        assert pilot.app.status.message == "manager status"

    assert session_manager.status_calls >= 1


@pytest.mark.asyncio
async def test_tui_initializes_independent_focus_and_preset():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    assert app.focus == "deep_work"
    assert app.preset == "classic_lofi"


@pytest.mark.asyncio
async def test_tui_renders_session_labels_with_descriptions():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test() as pilot:
        text = status_text(pilot.app)

    assert f"focus: deep_work — {FOCUS_OPTIONS['deep_work'].description}" in str(text)
    assert "backend: mock" in str(text)
    assert f"preset: classic_lofi — {PRESET_OPTIONS['classic_lofi'].description}" in str(text)
    assert f"energy: steady — {ENERGY_OPTIONS['steady'].description}" in str(text)
    assert f"style: lofi, neo_soul — {STYLE_OPTIONS['lofi, neo_soul'].description}" in str(text)
    assert f"vibe: auto — {VIBE_OPTIONS['auto'].description}" in str(text)
    assert "feel: " in str(text)
    assert "5 vibe" in str(text)


def test_tui_duration_options_include_short_real_generation_smoke_test():
    assert 5 in DURATIONS


@pytest.mark.asyncio
async def test_tui_start_action_updates_session_state():
    backend_client = FakeSessionManager()
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.app.action_start_session()
        text = status_text(pilot.app)

    assert backend_client.started is True
    assert "state: generating" in str(text)


@pytest.mark.asyncio
async def test_tui_start_action_uses_selected_session_values():
    backend_client = FakeSessionManager()
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("1")
        await pilot.press("p")
        await pilot.press("2")
        await pilot.press("3")
        await pilot.press("4")
        await pilot.press("5")
        await pilot.app.action_start_session()

    request = backend_client.requests[0]
    assert request.focus == "reading"
    assert request.preset == "neo_soul"
    assert request.duration_minutes == 45
    assert request.energy == "high"
    assert request.style_tags == ["ambient", "tape"]
    assert request.vibe == "warm_nostalgia"


@pytest.mark.asyncio
async def test_tui_vibe_key_cycles_catalog_and_updates_harmony_preview():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test() as pilot:
        assert pilot.app.vibe == "auto"
        await pilot.press("5")
        assert pilot.app.vibe == "warm_nostalgia"
        await pilot.press("5")
        assert pilot.app.vibe == "rainy_melancholy"
        session_text = str(pilot.app.query_one("#session").render())
        assert "vibe: rainy_melancholy" in session_text
        assert "feel: " in session_text
        assert "Minor" in session_text

        for _ in range(len(VIBE_OPTIONS) - 2):
            await pilot.press("5")
        assert pilot.app.vibe == "auto"


@pytest.mark.asyncio
async def test_tui_keys_cycle_focus_preset_and_duration_independently():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("1")
        assert pilot.app.focus == "reading"
        assert pilot.app.preset == "classic_lofi"

        await pilot.press("p")
        assert pilot.app.preset == "neo_soul"

        await pilot.press("2")
        assert pilot.app.duration_minutes == 45


@pytest.mark.asyncio
async def test_tui_renders_string_values_after_legacy_enum_cycles(monkeypatch):
    class LegacyValue(str, Enum):
        READING = "reading"
        NEO_SOUL = "neo_soul"
        AMBIENT_TAPE = "ambient, tape"

    cycled_values = iter(
        (LegacyValue.READING, LegacyValue.NEO_SOUL, LegacyValue.AMBIENT_TAPE)
    )
    monkeypatch.setattr(app_module, "cycle_value", lambda *_: next(cycled_values))
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("1")
        await pilot.press("p")
        await pilot.press("4")
        text = str(status_text(pilot.app))

    assert (
        "focus: reading" in text
        and "preset: neo_soul" in text
        and "style: ambient, tape" in text
    )


def test_tui_registers_main_and_help_bindings():
    keys = {binding[0] for binding in LofiFocusApp.BINDINGS}

    assert keys == {
        "i", "v", "escape", "1", "p", "2", "3", "4", "5", "6", "7", "8", "9",
        "t", "s", "space", "x", "r", "q", "h",
        "left_square_bracket", "right_square_bracket", "comma", "full_stop", "0", "e", "y",
        "n", "l", "f", "o",
    }


    for module in (app_module, widgets_module):
        assert module.FOCUS_OPTIONS is FOCUS_OPTIONS
        assert module.PRESET_OPTIONS is PRESET_OPTIONS
        assert module.ENERGY_OPTIONS is ENERGY_OPTIONS
        assert module.STYLE_OPTIONS is STYLE_OPTIONS
        assert module.VIBE_OPTIONS is VIBE_OPTIONS
        assert module.TEXTURE_OPTIONS is TEXTURE_OPTIONS

    for name in ("PRESETS", "ENERGIES", "STYLE_TAG_SETS"):
        assert not hasattr(widgets_module, name)


@pytest.mark.asyncio
async def test_tui_pause_resume_and_stop_actions_call_backend():
    backend_client = FakeSessionManager()
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        pilot.app.status = BackendStatus(
            state="playing", message="playing", backend="mock", device="cpu"
        )
        await pilot.app.action_toggle_pause()
        await pilot.app.action_toggle_pause()
        await pilot.app.action_stop_session()
        text = status_text(pilot.app)

    assert backend_client.paused is True
    assert backend_client.resumed is True
    assert backend_client.stopped is True
    assert "state: idle" in str(text)


@pytest.mark.asyncio
async def test_tui_playback_keys_call_backend_controls():
    backend_client = FakeSessionManager()
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        pilot.app.status = BackendStatus(
            state="playing", message="playing", backend="mock", device="cpu"
        )
        await pilot.press("]", "[", ".", ",", "0")

    assert backend_client.volume_deltas == [0.1, -0.1]
    assert backend_client.seek_seconds == [10.0, -10.0]
    assert backend_client.restarted is True


@pytest.mark.asyncio
async def test_tui_export_modal_submits_default_directory():
    backend_client = FakeSessionManager()
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("e")
        assert pilot.app.screen is not pilot.app.default_screen
        await pilot.press("enter")

    assert backend_client.exported_directories == ["~/Music/lofi-focus-tui"]


@pytest.mark.asyncio
async def test_tui_export_modal_keeps_open_on_error_and_closes_on_escape():
    backend_client = FakeSessionManager()
    backend_client.export_error = "permission denied"
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("e")
        await pilot.press("enter")
        assert pilot.app.screen is not pilot.app.default_screen
        assert "permission denied" in str(pilot.app.screen.query_one("#export-error").render())
        await pilot.press("escape")
        assert pilot.app.screen is pilot.app.default_screen


@pytest.mark.asyncio
async def test_tui_export_runs_in_worker_without_blocking_event_loop():
    session_manager = FakeSessionManager()
    session_manager.export_started = threading.Event()
    session_manager.export_release = threading.Event()
    app = LofiFocusApp(session_manager=session_manager, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("e")
        export_input = pilot.app.screen.query_one("#export-directory", Input)
        ticks = 0

        async def heartbeat() -> None:
            nonlocal ticks
            while not session_manager.export_release.is_set():
                ticks += 1
                await asyncio.sleep(0)

        heartbeat_task = asyncio.create_task(heartbeat())
        submit_task = asyncio.create_task(
            pilot.app.screen.on_input_submitted(Input.Submitted(export_input, "/tmp/export"))
        )
        deadline = asyncio.get_running_loop().time() + 1
        while (
            not session_manager.export_started.is_set()
            and asyncio.get_running_loop().time() < deadline
        ):
            await asyncio.sleep(0.001)
        assert session_manager.export_started.is_set()
        await asyncio.sleep(0.01)
        assert ticks > 0
        assert session_manager.export_thread_ids[0] != threading.get_ident()
        session_manager.export_release.set()
        await submit_task
        heartbeat_task.cancel()
        try:
            await heartbeat_task
        except asyncio.CancelledError:
            pass


@pytest.mark.asyncio
async def test_tui_refresh_status_updates_progress_text():
    backend_client = FakeSessionManager()
    backend_client.statuses = [
        BackendStatus(state="idle", message="ready", backend="mock", device="cpu"),
        BackendStatus(
            state="generating",
            message="rendering",
            backend="mock",
            device="cpu",
            progress=0.42,
        ),
    ]
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.app.refresh_status()
        text = status_text(pilot.app)

    assert "progress: 42%" in str(text)
    assert "message: rendering" in str(text)


@pytest.mark.asyncio
async def test_tui_renders_recent_history():
    backend_client = FakeSessionManager()
    backend_client.statuses = [
        BackendStatus(
            state="playing",
            message="playing",
            backend="mock",
            device="cpu",
            recent_sessions=["abc12345 deep_work", "def67890 reading *"],
        )
    ]
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        text = status_text(pilot.app)

    assert "recent:" in str(text)
    assert "abc12345 deep_work" in str(text)
    assert "def67890 reading *" in str(text)


@pytest.mark.asyncio
async def test_tui_renders_chunk_progress():
    backend_client = FakeSessionManager()
    backend_client.statuses = [
        BackendStatus(
            state="generating",
            message="generated chunk 2/5",
            backend="mock",
            device="cpu",
            progress=0.6,
            chunk_index=2,
            chunk_count=5,
        )
    ]
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        text = status_text(pilot.app)

    assert "chunks: 2/5" in str(text)


@pytest.mark.asyncio
async def test_tui_registers_periodic_status_polling():
    backend_client = FakeSessionManager()
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())
    intervals = []

    def record_interval(seconds, callback, *args, **kwargs):
        intervals.append((seconds, callback.__name__))

    app.set_interval = record_interval

    async with app.run_test():
        pass

    assert intervals == [(1.0, "refresh_status")]


@pytest.mark.asyncio
async def test_tui_option_guide_renders_every_shared_catalog_description():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("h")
        guide = pilot.app.screen
        text = str(guide.query_one("#option-guide").render())

    assert guide is not pilot.app.default_screen
    for catalog in (
        FOCUS_OPTIONS,
        PRESET_OPTIONS,
        ENERGY_OPTIONS,
        STYLE_OPTIONS,
        VIBE_OPTIONS,
        THEMES,
    ):
        for option in catalog.values():
            assert option.description in text


@pytest.mark.asyncio
async def test_tui_option_guide_renders_texture_catalog():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("h")
        text = str(pilot.app.screen.query_one("#option-guide").render())

    for option in TEXTURE_OPTIONS.values():
        assert option.description in text


@pytest.mark.asyncio
async def test_tui_cycles_instrument_pins_and_texture():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test() as pilot:
        assert pilot.app.keys_choice is None
        assert pilot.app.drums_choice is None
        assert pilot.app.bass_choice is None
        assert pilot.app.texture is None

        await pilot.press("6")
        assert pilot.app.keys_choice == PRESET_OPTIONS["classic_lofi"].variants[0].motif
        await pilot.press("6")
        assert pilot.app.keys_choice == PRESET_OPTIONS["classic_lofi"].variants[1].motif
        for _ in range(len(PRESET_OPTIONS["classic_lofi"].variants) - 1):
            await pilot.press("6")
        assert pilot.app.keys_choice is None

        await pilot.press("7")
        assert pilot.app.drums_choice == PRESET_OPTIONS["classic_lofi"].variants[0].drum_feel
        await pilot.press("8")
        assert pilot.app.bass_choice == PRESET_OPTIONS["classic_lofi"].variants[0].bass_behavior

        await pilot.press("9")
        assert pilot.app.texture == "clean"
        await pilot.press("9")
        assert pilot.app.texture == "vinyl_crackle"

        session_text = str(pilot.app.query_one("#session").render())
        assert "texture: vinyl_crackle" in session_text
        assert "keys: " in session_text
        assert "drums: " in session_text
        assert "bass: " in session_text


@pytest.mark.asyncio
async def test_tui_modal_screens_center_their_content_at_110_columns():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test(size=(110, 50)) as pilot:
        await pilot.press("h")
        guide = pilot.app.screen.query_one("#option-guide")
        assert guide.region.width == 64
        assert guide.region.x == (110 - 64) // 2

        await pilot.press("escape")
        await pilot.press("e")
        export_input = pilot.app.screen.query_one("#export-directory", Input)
        assert export_input.region.width == 64
        assert export_input.region.x == (110 - 64) // 2


@pytest.mark.asyncio
async def test_tui_option_guide_blocks_main_controls_and_backend_calls():
    backend_client = FakeSessionManager()
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("h")
        selections = (
            pilot.app.focus,
            pilot.app.preset,
            pilot.app.duration_minutes,
            pilot.app.energy,
            pilot.app.style_tags,
            pilot.app.vibe,
            pilot.app.active_theme,
        )
        status_calls = backend_client.status_calls
        await pilot.press("1", "p", "2", "3", "4", "5", "t", "s", "space", "x", "r")

    assert (
        pilot.app.focus,
        pilot.app.preset,
        pilot.app.duration_minutes,
        pilot.app.energy,
        pilot.app.style_tags,
        pilot.app.vibe,
        pilot.app.active_theme,
    ) == selections
    assert backend_client.status_calls == status_calls
    assert backend_client.requests == []
    assert backend_client.started is False
    assert backend_client.paused is False
    assert backend_client.resumed is False
    assert backend_client.stopped is False


@pytest.mark.asyncio
async def test_tui_option_guide_q_quits_through_app_binding():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("h")
        assert any(binding[1] == "app.quit" for binding in pilot.app.screen.BINDINGS)
        await pilot.press("q")

    assert pilot.app._exit is True


@pytest.mark.asyncio
@pytest.mark.parametrize("close_key", ["escape", "h"])
async def test_tui_option_guide_closes_with_escape_or_h(close_key):
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("h")
        assert pilot.app.screen is not pilot.app.default_screen
        await pilot.press(close_key)
        assert pilot.app.screen is pilot.app.default_screen


@pytest.mark.asyncio
async def test_tui_theme_key_cycles_theme_and_renders_line():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test() as pilot:
        assert "theme: city_pop" in str(pilot.app.query_one("#session").render())
        await pilot.press("t")
        text = str(pilot.app.query_one("#session").render())

    assert pilot.app.active_theme.name == "neon_tokyo"
    assert "theme: neon_tokyo" in text


@pytest.mark.asyncio
async def test_tui_theme_key_wraps_around_full_catalog():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    async with app.run_test() as pilot:
        for _ in range(len(THEMES)):
            await pilot.press("t")

    assert pilot.app.active_theme.name == "city_pop"


@pytest.mark.asyncio
async def test_tui_uses_theme_from_config():
    config = AppConfig(theme="vhs")
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=config)

    async with app.run_test() as pilot:
        text = str(pilot.app.query_one("#session").render())

    assert app.config is config
    assert pilot.app.active_theme.name == "vhs"
    assert "theme: vhs" in text


def test_tui_falls_back_to_default_theme_for_unknown_config_theme():
    app = LofiFocusApp(
        session_manager=FakeSessionManager(), config=AppConfig(theme="glitter")
    )

    assert app.active_theme.name == "city_pop"


def make_tui_record(session_id="oldone-123"):
    from lofi_focus_tui.history import SessionRecord

    return SessionRecord(
        session_id=session_id,
        preset="classic_lofi",
        focus="reading",
        created_at="2026-10-24T20:00:00+00:00",
        duration_seconds=300,
        audio_path="/tmp/audio.wav",
        metadata_path="/tmp/metadata.json",
        seed=7,
        tags=["lofi", "neo_soul"],
    )


def rerun_request_from_record(session_manager, session_id, duration_minutes):
    from lofi_focus_tui.domain import SessionRequest

    record = next(r for r in session_manager.records if r.session_id == session_id)
    return SessionRequest(
        focus=record.focus,
        preset=record.preset,
        duration_minutes=duration_minutes,
        energy=EnergyLevel.HIGH,
        style_tags=["lofi", "neo_soul"],
        prompt="rainy window light",
        vibe="rainy_melancholy",
        texture="vinyl_crackle",
        keys_choice=PRESET_OPTIONS["classic_lofi"].variants[0].motif,
        drums_choice=PRESET_OPTIONS["classic_lofi"].variants[0].drum_feel,
        bass_choice=PRESET_OPTIONS["classic_lofi"].variants[0].bass_behavior,
    )


@pytest.mark.asyncio
async def test_tui_rerun_flow_restarts_session_with_longer_duration():
    session_manager = FakeSessionManager()
    session_manager.records = [make_tui_record()]
    app = LofiFocusApp(session_manager=session_manager, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("y")
        await pilot.pause()
        assert pilot.app.screen.query_one("#rerun-menu")

        await pilot.press("1")
        await pilot.pause()
        assert pilot.app.screen.query_one("#rerun-duration")

        await pilot.press("enter")
        await pilot.pause()

        request = session_manager.requests[-1]
        assert session_manager.rerun_builds == [("oldone-123", 25)]
        assert request.duration_minutes == 25
        assert request.focus == "reading"
        assert request.energy == EnergyLevel.HIGH
        assert request.prompt == "rainy window light"
        assert request.vibe == "rainy_melancholy"
        assert pilot.app.vibe == "rainy_melancholy"
        session_text = str(pilot.app.query_one("#session").render())
        assert "duration: 25 minutes" in session_text
        assert "focus: reading" in session_text
        assert "vibe: rainy_melancholy" in session_text
        assert len(pilot.app.screen.query("#rerun-duration")) == 0
        assert request.texture == "vinyl_crackle"
        assert request.keys_choice == PRESET_OPTIONS["classic_lofi"].variants[0].motif
        assert request.drums_choice == PRESET_OPTIONS["classic_lofi"].variants[0].drum_feel
        assert request.bass_choice == PRESET_OPTIONS["classic_lofi"].variants[0].bass_behavior
        assert pilot.app.texture == "vinyl_crackle"
        assert pilot.app.keys_choice == PRESET_OPTIONS["classic_lofi"].variants[0].motif
        assert pilot.app.drums_choice == PRESET_OPTIONS["classic_lofi"].variants[0].drum_feel
        assert pilot.app.bass_choice == PRESET_OPTIONS["classic_lofi"].variants[0].bass_behavior
        session_text = str(pilot.app.query_one("#session").render())
        assert "texture: vinyl_crackle" in session_text


@pytest.mark.asyncio
async def test_tui_rerun_flow_number_key_picks_explicit_duration():
    session_manager = FakeSessionManager()
    session_manager.records = [make_tui_record()]
    app = LofiFocusApp(session_manager=session_manager, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("y", "1", "4")
        await pilot.pause()

    assert session_manager.requests[-1].duration_minutes == 45


@pytest.mark.asyncio
async def test_tui_rerun_flow_esc_cancels_without_starting():
    session_manager = FakeSessionManager()
    session_manager.records = [make_tui_record()]
    app = LofiFocusApp(session_manager=session_manager, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("y", "1", "escape")
        await pilot.pause()
        assert session_manager.requests == []
        await pilot.press("y", "escape")
        await pilot.pause()

    assert session_manager.requests == []


@pytest.mark.asyncio
async def test_tui_rerun_flow_without_history_does_not_open_screen():
    session_manager = FakeSessionManager()
    app = LofiFocusApp(session_manager=session_manager, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("y")
        await pilot.pause()

        assert len(pilot.app.screen.query("#rerun-menu")) == 0
    assert session_manager.requests == []


def test_next_longer_duration_walks_the_duration_ladder():
    assert next_longer_duration(5) == 25
    assert next_longer_duration(25) == 30
    assert next_longer_duration(30) == 45
    assert next_longer_duration(90) == 90


def test_render_rerun_menu_lists_records_with_durations():
    record = make_tui_record(session_id="abcd5678-ef")
    rendered = str(render_rerun_menu([record]))
    assert "1" in rendered
    assert "classic_lofi" in rendered
    assert "reading" in rendered
    assert "5m" in rendered
    assert "esc cancels" in rendered


def test_render_rerun_duration_menu_marks_original_and_recommended():
    record = make_tui_record()
    rendered = str(render_rerun_duration_menu(record))
    assert "original" in rendered
    assert "longer rerun" in rendered
    assert "enter picks 25" in rendered


def test_render_session_falls_back_for_unknown_style_combination():
    rendered = render_session(
        "deep_work", "classic_lofi", 25, "steady", "exotic, tags", "", "instrumental"
    )
    assert "custom style tags from history" in str(rendered)


def test_cycle_value_falls_back_for_unknown_value():
    assert cycle_value(["a", "b", "c"], "unknown") == "a"


def test_render_status_formats_mmss_position_bar_and_loop_indicator():
    status = BackendStatus(
        state=BackendState.PLAYING,
        message="playing",
        position_seconds=96.4,
        duration_seconds=300.0,
        loop=True,
    )
    rendered = str(render_status(status))
    assert "position: 1:36 / 5:00" in rendered
    assert "loop: on" in rendered


def test_render_status_and_export_error_render_brackets_literally():
    status = BackendStatus(
        state=BackendState.ERROR,
        message="[bold]boom [/notatag]",
        error="[/bad]",
    )
    rendered = str(render_status(status))
    assert "[bold]boom [/notatag]" in rendered
    assert "[/bad]" in rendered


@pytest.mark.asyncio
async def test_tui_export_error_with_brackets_does_not_crash():
    backend_client = FakeSessionManager()
    backend_client.export_error = "bad path [/notatag]"
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("e")
        await pilot.press("enter")
        error_text = str(pilot.app.screen.query_one("#export-error").render())

    assert "bad path [/notatag]" in error_text


@pytest.mark.asyncio
async def test_tui_loop_and_favorite_keys_update_status():
    backend_client = FakeSessionManager()
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("l")
        assert backend_client.loop is True
        assert "loop: on" in status_text(pilot.app)

        await pilot.press("f")
        assert backend_client.favorite_toggles == 1
        assert "abc12345 classic_lofi *" in status_text(pilot.app)


@pytest.mark.asyncio
async def test_tui_play_history_modal_loads_selected_session():
    session_manager = FakeSessionManager()
    session_manager.records = [make_tui_record(session_id="saved-999")]
    app = LofiFocusApp(session_manager=session_manager, config=AppConfig())

    async with app.run_test() as pilot:
        await pilot.press("o")
        await pilot.pause()
        assert pilot.app.screen.query_one("#play-history-menu")

        await pilot.press("1")
        await pilot.pause()
        await pilot.app.workers.wait_for_complete()
        text = status_text(pilot.app)

    assert session_manager.played_history == ["saved-999"]
    assert "playing saved" in text


@pytest.mark.asyncio
async def test_tui_space_replays_when_ready():
    backend_client = FakeSessionManager()
    app = LofiFocusApp(session_manager=backend_client, config=AppConfig())

    async with app.run_test() as pilot:
        pilot.app.status = BackendStatus(
            state=BackendState.READY, message="finished", backend="mock", device="cpu"
        )
        await pilot.press("space")

    assert backend_client.restarted is True


def test_render_play_history_menu_lists_saved_records():
    record = make_tui_record(session_id="abcd5678-ef")
    rendered = str(render_play_history_menu([record]))
    assert "play a saved session" in rendered
    assert "classic_lofi" in rendered
    assert "number plays saved audio" in rendered


def test_cycle_optional_choice_walks_pool_and_returns_to_auto():
    pool = ["a", "b", "c"]
    assert cycle_optional_choice(pool, None) == "a"
    assert cycle_optional_choice(pool, "a") == "b"
    assert cycle_optional_choice(pool, "b") == "c"
    assert cycle_optional_choice(pool, "c") is None
    assert cycle_optional_choice([], None) is None
    assert cycle_optional_choice(pool, "not-in-pool") == "a"


def test_render_session_shows_auto_for_unset_texture_and_pins():
    rendered = str(render_session("deep_work", "classic_lofi", 30, "steady", "lofi, neo_soul"))
    assert "texture: auto" in rendered
    assert "keys: auto" in rendered
    assert "drums: auto" in rendered
    assert "bass: auto" in rendered


def test_render_session_shows_explicit_texture_and_pins():
    rendered = str(
        render_session(
            "deep_work",
            "classic_lofi",
            30,
            "steady",
            "lofi, neo_soul",
            "",
            "instrumental",
            None,
            "auto",
            "vinyl_crackle",
            "soft Rhodes",
            "brushed kit",
            "sub bass",
        )
    )
    assert "texture: vinyl_crackle" in rendered
    assert "keys: soft Rhodes" in rendered
    assert "drums: brushed kit" in rendered
    assert "bass: sub bass" in rendered


@pytest.mark.asyncio
async def test_tui_preset_change_resets_invalid_pins(tmp_path):
    store = UiStateStore(tmp_path / "ui_state.json")
    store.save(
        UiState(
            preset="classic_lofi",
            keys_choice=PRESET_OPTIONS["classic_lofi"].variants[0].motif,
            drums_choice=PRESET_OPTIONS["classic_lofi"].variants[0].drum_feel,
            bass_choice=PRESET_OPTIONS["classic_lofi"].variants[0].bass_behavior,
        )
    )
    app = LofiFocusApp(
        session_manager=FakeSessionManager(), config=AppConfig(), ui_state_store=store
    )

    async with app.run_test() as pilot:
        assert pilot.app.preset == "classic_lofi"
        assert (
            pilot.app.keys_choice == PRESET_OPTIONS["classic_lofi"].variants[0].motif
        )
        await pilot.press("p")
        assert pilot.app.preset == "neo_soul"
        assert pilot.app.keys_choice is None
        assert pilot.app.drums_choice is None
        assert pilot.app.bass_choice is None


@pytest.mark.asyncio
async def test_tui_ui_state_store_round_trips_options(tmp_path):
    store = UiStateStore(tmp_path / "ui_state.json")
    app = LofiFocusApp(
        session_manager=FakeSessionManager(), config=AppConfig(), ui_state_store=store
    )

    async with app.run_test() as pilot:
        await pilot.press("1")  # focus
        await pilot.press("p")  # preset
        await pilot.press("2")  # duration
        await pilot.press("3")  # energy
        await pilot.press("4")  # style
        await pilot.press("5")  # vibe
        await pilot.press("9")  # texture
        await pilot.press("6")  # keys
        await pilot.press("7")  # drums
        await pilot.press("8")  # bass

    saved = store.load()
    assert saved.focus == "reading"
    assert saved.preset == "neo_soul"
    assert saved.duration_minutes == 45
    assert saved.energy == "high"
    assert saved.style_tags == "ambient, tape"
    assert saved.vibe == "warm_nostalgia"
    assert saved.texture == "clean"
    assert saved.keys_choice == PRESET_OPTIONS["neo_soul"].variants[0].motif
    assert saved.drums_choice == PRESET_OPTIONS["neo_soul"].variants[0].drum_feel
    assert saved.bass_choice == PRESET_OPTIONS["neo_soul"].variants[0].bass_behavior


@pytest.mark.asyncio
async def test_tui_ui_state_store_load_validates_fields(tmp_path):
    store = UiStateStore(tmp_path / "ui_state.json")
    store.save(
        UiState(
            focus="not_a_focus",
            preset="not_a_preset",
            vibe="not_a_vibe",
            duration_minutes=7,
            energy="not_an_energy",
            style_tags="not a style",
            texture="not_a_texture",
            keys_choice="not_a_pin",
            drums_choice="not_a_pin",
            bass_choice="not_a_pin",
        )
    )
    app = LofiFocusApp(
        session_manager=FakeSessionManager(), config=AppConfig(), ui_state_store=store
    )

    assert app.focus == "deep_work"
    assert app.preset == "classic_lofi"
    assert app.vibe == "auto"
    assert app.duration_minutes == 30
    assert app.energy == EnergyLevel.STEADY
    assert app.style_tags == "lofi, neo_soul"
    assert app.texture is None
    assert app.keys_choice is None
    assert app.drums_choice is None
    assert app.bass_choice is None


@pytest.mark.asyncio
async def test_tui_without_ui_state_store_stays_on_defaults():
    app = LofiFocusApp(session_manager=FakeSessionManager(), config=AppConfig())

    assert app.ui_state_store is None
    assert app.focus == "deep_work"
    assert app.preset == "classic_lofi"
    assert app.vibe == "auto"
    assert app.duration_minutes == 30
    assert app.energy == EnergyLevel.STEADY
    assert app.style_tags == "lofi, neo_soul"
    assert app.texture is None
    assert app.keys_choice is None
    assert app.drums_choice is None
    assert app.bass_choice is None
