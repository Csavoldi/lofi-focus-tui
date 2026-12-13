import asyncio

from rich.markup import escape
from rich.text import Text
from textual.app import App, ComposeResult
from textual.containers import VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Input, Static

from lofi_focus_tui.backend.session_manager import SessionManager
from lofi_focus_tui.config import AppConfig
from lofi_focus_tui.domain import BackendState, BackendStatus, EnergyLevel, SessionRequest
from lofi_focus_tui.history import SessionRecord
from lofi_focus_tui.options import (
    ENERGY_OPTIONS,
    FOCUS_OPTIONS,
    PRESET_OPTIONS,
    STYLE_OPTIONS,
    TEXTURE_OPTIONS,
    VIBE_OPTIONS,
)
from lofi_focus_tui.tui.themes import DEFAULT_THEME, THEMES, Theme
from lofi_focus_tui.tui.widgets import (
    DURATIONS,
    cycle_optional_choice,
    cycle_value,
    next_longer_duration,
    parse_style_tags,
    render_controls,
    render_history,
    render_option_guide,
    render_play_history_menu,
    render_rerun_duration_menu,
    render_rerun_menu,
    render_session,
    render_status,
)
from lofi_focus_tui.ui_state import UiState, UiStateStore


class OptionGuideScreen(ModalScreen[None]):
    BINDINGS = [
        ("h", "app.pop_screen", "Close guide"),
        ("escape", "app.pop_screen", "Close guide"),
        ("q", "app.quit", "Quit"),
    ]

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="option-guide-scroll"):
            yield Static(render_option_guide(self.app.active_theme), id="option-guide")


class ExportScreen(ModalScreen[None]):
    AUTO_FOCUS = "*"
    BINDINGS = [
        ("escape", "app.pop_screen", "Cancel export"),
        ("q", "app.quit", "Quit"),
    ]

    def compose(self) -> ComposeResult:
        yield Static("export directory:", id="export-prompt")
        yield Input(value="~/Music/lofi-focus-tui", id="export-directory")
        yield Static("", id="export-error")
        yield Static("Enter to export · Escape to cancel", id="export-hint")

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        try:
            response = await asyncio.to_thread(
                self.app.session_manager.export_current, event.value
            )
        except Exception as exc:
            self.query_one("#export-error", Static).update(
                Text(str(exc), style=self.app.active_theme.error)
            )
            return
        self.app.notify(escape(response.message))
        self.app.pop_screen()


class PlayHistoryScreen(ModalScreen[SessionRecord | None]):
    AUTO_FOCUS = None
    BINDINGS = [
        (str(index), f"pick({index})", f"Session {index}") for index in range(1, 10)
    ] + [
        ("escape", "cancel", "Cancel"),
    ]

    def __init__(self, records: list[SessionRecord]) -> None:
        super().__init__()
        self.records = records

    def compose(self) -> ComposeResult:
        yield Static(
            render_play_history_menu(self.records, self.app.active_theme),
            id="play-history-menu",
        )

    def action_pick(self, index: int) -> None:
        if 1 <= index <= len(self.records):
            self.dismiss(self.records[index - 1])

    def action_cancel(self) -> None:
        self.dismiss(None)


class RerunHistoryScreen(ModalScreen[SessionRecord | None]):
    AUTO_FOCUS = None
    BINDINGS = [
        (str(index), f"pick({index})", f"Session {index}") for index in range(1, 10)
    ] + [
        ("escape", "cancel", "Cancel"),
    ]

    def __init__(self, records: list[SessionRecord]) -> None:
        super().__init__()
        self.records = records

    def compose(self) -> ComposeResult:
        yield Static(render_rerun_menu(self.records, self.app.active_theme), id="rerun-menu")

    def action_pick(self, index: int) -> None:
        if 1 <= index <= len(self.records):
            self.dismiss(self.records[index - 1])

    def action_cancel(self) -> None:
        self.dismiss(None)


class RerunDurationScreen(ModalScreen[int | None]):
    AUTO_FOCUS = None
    BINDINGS = [
        (str(index), f"pick({index})", f"{index}") for index in range(1, 10)
    ] + [
        ("enter", "pick_recommended", "Longer rerun"),
        ("escape", "cancel", "Cancel"),
    ]

    def __init__(self, record: SessionRecord) -> None:
        super().__init__()
        self.record = record
        self.recommended = next_longer_duration(
            max(1, round(record.duration_seconds / 60))
        )

    def compose(self) -> ComposeResult:
        yield Static(
            render_rerun_duration_menu(self.record, self.app.active_theme),
            id="rerun-duration",
        )

    def action_pick(self, index: int) -> None:
        if 1 <= index <= len(DURATIONS):
            self.dismiss(DURATIONS[index - 1])

    def action_pick_recommended(self) -> None:
        self.dismiss(self.recommended)

    def action_cancel(self) -> None:
        self.dismiss(None)


class LofiFocusApp(App[None]):
    AUTO_FOCUS = None
    BINDINGS = [
        ("i", "focus_prompt", "Edit prompt"),
        ("v", "toggle_vocal_mode", "Vocal mode"),
        ("escape", "blur_prompt", "Stop editing prompt"),
        ("s", "start_session", "Start"),
        ("space", "toggle_pause", "Pause/Resume"),
        ("x", "stop_session", "Stop"),
        ("r", "refresh_status", "Refresh"),
        ("1", "cycle_focus", "Focus"),
        ("p", "cycle_preset", "Music preset"),
        ("2", "cycle_duration", "Duration"),
        ("3", "cycle_energy", "Energy"),
        ("4", "cycle_style_tags", "Style"),
        ("5", "cycle_vibe", "Vibe"),
        ("6", "cycle_keys", "Keys pin"),
        ("7", "cycle_drums", "Drums pin"),
        ("8", "cycle_bass", "Bass pin"),
        ("9", "cycle_texture", "Texture"),
        ("t", "cycle_theme", "Theme"),
        ("left_square_bracket", "volume_down", "Volume down"),
        ("right_square_bracket", "volume_up", "Volume up"),
        ("comma", "rewind", "Rewind"),
        ("full_stop", "forward", "Forward"),
        ("0", "restart", "Restart"),
        ("n", "play_next", "Next"),
        ("l", "toggle_loop", "Loop"),
        ("f", "toggle_favorite", "Favorite"),
        ("e", "show_export", "Export"),
        ("o", "show_play_history", "Play history"),
        ("y", "show_rerun", "Rerun history"),
        ("h", "show_guide", "Guide"),
        ("q", "quit", "Quit"),
    ]
    CSS = """
    Screen {
        align: center middle;
    }
    #status, #session, #prompt, #history, #controls {
        width: 64;
        height: auto;
        margin: 1 0;
    }
    #option-guide-scroll {
        width: 64;
        height: auto;
        max-height: 90%;
        scrollbar-size-vertical: 0;
    }
    #option-guide, #export-prompt, #export-directory, #export-error, #export-hint {
        width: 64;
    }
    #play-history-menu, #rerun-menu, #rerun-duration {
        width: 64;
        height: auto;
    }
    #export-hint {
        color: #666666;
    }
    #prompt {
        border: round #666666;
    }
    #prompt:focus {
        border: round #d4a25c;
    }
    """

    def __init__(
        self,
        session_manager: SessionManager,
        config: AppConfig,
        ui_state_store: UiStateStore | None = None,
    ) -> None:
        super().__init__()
        self.session_manager = session_manager
        self.config = config
        self.ui_state_store = ui_state_store
        self.active_theme: Theme = THEMES.get(config.theme, THEMES[DEFAULT_THEME])
        self.status = BackendStatus(
            state="idle",
            message="starting",
            backend="local",
            device="unknown",
        )
        self.focus = "deep_work"
        self.preset = "classic_lofi"
        self.duration_minutes = 30
        self.energy = EnergyLevel.STEADY
        self.style_tags = "lofi, neo_soul"
        self.vibe = "auto"
        self.prompt = ""
        self.vocal_mode = "instrumental"
        self.texture: str | None = None
        self.keys_choice: str | None = None
        self.drums_choice: str | None = None
        self.bass_choice: str | None = None
        if self.ui_state_store is not None:
            self._load_ui_state()

    def compose(self) -> ComposeResult:
        yield Static(render_status(self.status, self.active_theme), id="status")
        yield Static(self._render_session(), id="session")
        yield Input(
            value=self.prompt,
            max_length=512,
            placeholder="optional prompt — press i to edit, enter/esc to finish",
            id="prompt",
        )
        yield Static(render_controls(self.status, self.active_theme), id="controls")
        yield Static(render_history(self.status, self.active_theme), id="history")

    def _render_session(self) -> Text:
        return render_session(
            self.focus,
            self.preset,
            self.duration_minutes,
            self.energy,
            self.style_tags,
            self.prompt,
            self.vocal_mode,
            self.active_theme,
            self.vibe,
            self.texture,
            self.keys_choice,
            self.drums_choice,
            self.bass_choice,
        )

    def _persist_ui_state(self) -> None:
        if self.ui_state_store is None:
            return
        self.ui_state_store.save(
            UiState(
                focus=self.focus,
                preset=self.preset,
                vibe=self.vibe,
                duration_minutes=self.duration_minutes,
                energy=self.energy,
                style_tags=self.style_tags,
                texture=self.texture,
                keys_choice=self.keys_choice,
                drums_choice=self.drums_choice,
                bass_choice=self.bass_choice,
                vocal_mode=self.vocal_mode,
            )
        )

    def _load_ui_state(self) -> None:
        state = self.ui_state_store.load()
        self.focus = state.focus if state.focus in FOCUS_OPTIONS else "deep_work"
        self.preset = state.preset if state.preset in PRESET_OPTIONS else "classic_lofi"
        self.vibe = state.vibe if state.vibe in VIBE_OPTIONS else "auto"
        self.duration_minutes = (
            state.duration_minutes if state.duration_minutes in DURATIONS else 30
        )
        self.energy = (
            EnergyLevel(state.energy) if state.energy in ENERGY_OPTIONS else EnergyLevel.STEADY
        )
        self.style_tags = (
            state.style_tags if state.style_tags in STYLE_OPTIONS else "lofi, neo_soul"
        )
        self.texture = (
            state.texture if state.texture is None or state.texture in TEXTURE_OPTIONS else None
        )
        self.keys_choice = self._valid_pin(state.keys_choice, "motif")
        self.drums_choice = self._valid_pin(state.drums_choice, "drum_feel")
        self.bass_choice = self._valid_pin(state.bass_choice, "bass_behavior")
        self.vocal_mode = state.vocal_mode

    def _valid_pin(self, value: str | None, variant_field: str) -> str | None:
        if value is None:
            return None
        pool = [
            getattr(variant, variant_field)
            for variant in PRESET_OPTIONS[self.preset].variants
        ]
        return value if value in pool else None

    async def on_mount(self) -> None:
        await self.refresh_status()
        self.set_interval(1.0, self.refresh_status)
        self.set_focus(None)

    async def on_unmount(self) -> None:
        self.session_manager.shutdown()

    async def refresh_status(self) -> None:
        self.status = self.session_manager.health()
        self._refresh_display()

    def action_focus_prompt(self) -> None:
        self.set_focus(self.query_one("#prompt", Input))

    def action_blur_prompt(self) -> None:
        self.set_focus(None)
        self._refresh_display()
        self._persist_ui_state()

    def action_toggle_vocal_mode(self) -> None:
        self.vocal_mode = "vocals" if self.vocal_mode == "instrumental" else "instrumental"
        self._persist_ui_state()
        self._refresh_display()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "prompt":
            self._refresh_display()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "prompt":
            self.set_focus(None)
            self._refresh_display()
            self._persist_ui_state()

    def on_input_blurred(self, event: Input.Blurred) -> None:
        if event.input.id == "prompt":
            self._refresh_display()
            self._persist_ui_state()

    async def action_start_session(self) -> None:
        self.prompt = self.query_one("#prompt", Input).value.strip()
        request = SessionRequest(
            focus=self.focus,
            preset=self.preset,
            duration_minutes=self.duration_minutes,
            energy=self.energy,
            style_tags=parse_style_tags(self.style_tags),
            prompt=self.prompt,
            vocal_mode=self.vocal_mode,
            avoid_tags=["vocals"] if self.vocal_mode == "instrumental" else [],
            vibe=self.vibe,
            texture=self.texture,
            keys_choice=self.keys_choice,
            drums_choice=self.drums_choice,
            bass_choice=self.bass_choice,
        )
        self._persist_ui_state()
        self.status = self.session_manager.start_session(request)
        self._refresh_display()

    async def action_toggle_pause(self) -> None:
        if self.status.state == BackendState.PAUSED:
            self.status = self.session_manager.resume_session()
        elif self.status.state == BackendState.READY:
            self.status = self.session_manager.restart_playback()
        else:
            self.status = self.session_manager.pause_session()
        self._refresh_display()

    async def action_stop_session(self) -> None:
        self.status = self.session_manager.stop_session()
        self._refresh_display()

    async def action_volume_down(self) -> None:
        self.status = self.session_manager.adjust_volume(-0.1)
        self._refresh_display()

    async def action_volume_up(self) -> None:
        self.status = self.session_manager.adjust_volume(0.1)
        self._refresh_display()

    async def action_rewind(self) -> None:
        self.status = self.session_manager.seek_playback(-10.0)
        self._refresh_display()

    async def action_forward(self) -> None:
        self.status = self.session_manager.seek_playback(10.0)
        self._refresh_display()

    async def action_restart(self) -> None:
        self.status = self.session_manager.restart_playback()
        self._refresh_display()

    async def action_play_next(self) -> None:
        try:
            self.status = self.session_manager.play_next()
        except Exception as exc:
            self.notify(escape(str(exc)), severity="warning")
            return
        self._refresh_display()
        self.notify("playing queued session")

    async def action_toggle_loop(self) -> None:
        self.status = self.session_manager.toggle_loop()
        self._refresh_display()
        self.notify("loop enabled" if self.status.loop else "loop disabled")

    async def action_toggle_favorite(self) -> None:
        try:
            is_favorite, status = self.session_manager.toggle_favorite()
        except Exception as exc:
            self.notify(escape(str(exc)), severity="warning")
            return
        self.status = status
        self._refresh_display()
        self.notify("starred session" if is_favorite else "removed star")

    async def action_refresh_status(self) -> None:
        await self.refresh_status()

    async def action_cycle_focus(self) -> None:
        self.focus = cycle_value(FOCUS_OPTIONS, self.focus)
        self._persist_ui_state()
        self._refresh_display()

    async def action_cycle_preset(self) -> None:
        self.preset = cycle_value(PRESET_OPTIONS, self.preset)
        self._reset_invalid_pins()
        self._persist_ui_state()
        self._refresh_display()

    def _reset_invalid_pins(self) -> None:
        """Drop pins that are not in the active preset's variant pools.

        Preset variant pools are disjoint vocabularies, so a pinned value from
        the previous preset can never resolve in the new one — it falls back to
        ``auto``. The texture cycler keeps its explicit choice (the catalog is
        global, not preset-scoped); only unset textures stay unset.
        """
        motifs = self._motif_pool()
        drum_feels = self._drum_pool()
        bass_behaviors = self._bass_pool()
        if self.keys_choice is not None and self.keys_choice not in motifs:
            self.keys_choice = None
        if self.drums_choice is not None and self.drums_choice not in drum_feels:
            self.drums_choice = None
        if self.bass_choice is not None and self.bass_choice not in bass_behaviors:
            self.bass_choice = None

    async def action_cycle_duration(self) -> None:
        self.duration_minutes = cycle_value(DURATIONS, self.duration_minutes)
        self._persist_ui_state()
        self._refresh_display()

    async def action_cycle_energy(self) -> None:
        self.energy = cycle_value(ENERGY_OPTIONS, self.energy)
        self._persist_ui_state()
        self._refresh_display()

    async def action_cycle_style_tags(self) -> None:
        self.style_tags = cycle_value(STYLE_OPTIONS, self.style_tags)
        self._persist_ui_state()
        self._refresh_display()

    async def action_cycle_vibe(self) -> None:
        self.vibe = cycle_value(VIBE_OPTIONS, self.vibe)
        self._persist_ui_state()
        self._refresh_display()

    async def action_cycle_keys(self) -> None:
        self.keys_choice = cycle_optional_choice(self._motif_pool(), self.keys_choice)
        self._persist_ui_state()
        self._refresh_display()

    async def action_cycle_drums(self) -> None:
        self.drums_choice = cycle_optional_choice(self._drum_pool(), self.drums_choice)
        self._persist_ui_state()
        self._refresh_display()

    async def action_cycle_bass(self) -> None:
        self.bass_choice = cycle_optional_choice(self._bass_pool(), self.bass_choice)
        self._persist_ui_state()
        self._refresh_display()

    async def action_cycle_texture(self) -> None:
        self.texture = cycle_value(TEXTURE_OPTIONS, self.texture)
        self._persist_ui_state()
        self._refresh_display()

    def _motif_pool(self) -> list[str]:
        return [variant.motif for variant in PRESET_OPTIONS[self.preset].variants]

    def _drum_pool(self) -> list[str]:
        return [variant.drum_feel for variant in PRESET_OPTIONS[self.preset].variants]

    def _bass_pool(self) -> list[str]:
        return [variant.bass_behavior for variant in PRESET_OPTIONS[self.preset].variants]

    async def action_cycle_theme(self) -> None:
        names = list(THEMES)
        self.active_theme = THEMES[names[(names.index(self.active_theme.name) + 1) % len(names)]]
        self._refresh_display()

    def action_show_guide(self) -> None:
        self.push_screen(OptionGuideScreen())

    def action_show_export(self) -> None:
        self.push_screen(ExportScreen())

    def action_show_play_history(self) -> None:
        records = self.session_manager.recent_records()
        if not records:
            self.notify("no previous sessions in history yet", severity="warning")
            return
        self.push_screen(PlayHistoryScreen(records), self._on_play_history_picked)

    def _on_play_history_picked(self, record: SessionRecord | None) -> None:
        if record is None:
            return
        self.run_worker(self._load_and_play_history(record), exclusive=True)

    async def _load_and_play_history(self, record: SessionRecord) -> None:
        try:
            self.status = await asyncio.to_thread(
                self.session_manager.play_history, record.session_id
            )
        except Exception as exc:
            self.notify(escape(f"could not play session: {exc}"), severity="error")
            return
        self._refresh_display()
        self.notify(escape(f"playing saved {record.session_id[:8]} ({record.preset})"))

    def action_show_rerun(self) -> None:
        records = self.session_manager.recent_records()
        if not records:
            self.notify("no previous sessions in history yet", severity="warning")
            return
        self.push_screen(RerunHistoryScreen(records), self._on_rerun_session_picked)

    def _on_rerun_session_picked(self, record: SessionRecord | None) -> None:
        if record is None:
            return
        self.push_screen(
            RerunDurationScreen(record),
            lambda minutes: self._start_rerun(record, minutes),
        )

    def _start_rerun(self, record: SessionRecord, duration_minutes: int | None) -> None:
        if duration_minutes is None:
            return
        try:
            request = self.session_manager.build_rerun_request(
                record.session_id, duration_minutes
            )
        except Exception as exc:
            self.notify(escape(f"could not rerun session: {exc}"), severity="error")
            return
        self.focus = request.focus
        self.preset = request.preset
        self.duration_minutes = request.duration_minutes
        self.energy = request.energy
        self.style_tags = ", ".join(request.style_tags)
        self.vibe = request.vibe
        self.prompt = request.prompt
        self.vocal_mode = request.vocal_mode
        self.texture = request.texture
        self.keys_choice = request.keys_choice
        self.drums_choice = request.drums_choice
        self.bass_choice = request.bass_choice
        self.query_one("#prompt", Input).value = self.prompt
        self._persist_ui_state()
        self.status = self.session_manager.start_session(request)
        self._refresh_display()
        self.notify(
            escape(f"rerunning {record.session_id[:8]} at {duration_minutes} minutes")
        )

    def _refresh_display(self) -> None:
        self.prompt = self.query_one("#prompt", Input).value.strip()
        self.query_one("#status", Static).update(render_status(self.status, self.active_theme))
        self.query_one("#session", Static).update(self._render_session())
        self.query_one("#controls", Static).update(render_controls(self.status, self.active_theme))
        self.query_one("#history", Static).update(render_history(self.status, self.active_theme))
