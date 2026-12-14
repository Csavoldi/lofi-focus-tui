"""Durable TUI session settings persisted as a single JSON document.

Mirrors the atomic write pattern in :mod:`lofi_focus_tui.history` so that a
crash mid-write never leaves a half-written state file behind, and so every
failure mode (missing file, corrupt JSON, unknown or mistyped field) degrades
to application defaults instead of crashing app startup.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from lofi_focus_tui.audio.cache import default_cache_dir

__all__ = [
    "DEFAULT_VIZ_MODE",
    "VIZ_MODES",
    "UiState",
    "UiStateStore",
    "default_ui_state_path",
]

# Visualizer modes accepted by POST /ui/viz and reported via GET /options.
VIZ_MODES: tuple[str, ...] = ("spectrum", "scope", "vu", "mirror", "off")
DEFAULT_VIZ_MODE = "spectrum"


def default_ui_state_path() -> Path:
    """Return the canonical on-disk location for persisted UI state."""
    return default_cache_dir() / "ui_state.json"


class UiState(BaseModel):
    """Snapshot of the selectable TUI session settings.

    Field defaults mirror ``LofiFocusApp.__init__`` so a first run with no
    state file behaves exactly like the hardcoded defaults.
    """

    model_config = ConfigDict(extra="ignore")

    focus: str = "deep_work"
    preset: str = "classic_lofi"
    vibe: str = "auto"
    duration_minutes: int = 30
    energy: str = "steady"
    style_tags: str = "lofi, neo_soul"
    texture: str | None = None
    keys_choice: str | None = None
    drums_choice: str | None = None
    bass_choice: str | None = None
    vocal_mode: Literal["instrumental", "vocals"] = "instrumental"
    # Active skin id (e.g. "builtin:city_pop" or "wsz:<md5>"); None = built-in.
    skin: str | None = None
    # Visualizer mode for the ratatui frontend (see :data:`VIZ_MODES`).
    viz_mode: Literal["spectrum", "scope", "vu", "mirror", "off"] = DEFAULT_VIZ_MODE


class UiStateStore:
    """Load/save :class:`UiState` to a single JSON file atomically.

    Every load failure path returns defaults; callers may rely on
    :meth:`load` never raising.
    """

    def __init__(self, path: Path | None = None) -> None:
        self.path = default_ui_state_path() if path is None else Path(path)

    def load(self) -> UiState:
        """Return the persisted state, or defaults if the file is unusable."""
        try:
            raw = self.path.read_text(encoding="utf-8")
        except OSError:
            return UiState()
        try:
            payload: Any = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return UiState()
        try:
            return UiState.model_validate(payload)
        except ValidationError:
            return UiState()

    def save(self, state: UiState) -> None:
        """Write ``state`` atomically, creating parent dirs as needed."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as state_file:
                temporary_path = Path(state_file.name)
                state_file.write(state.model_dump_json())
                state_file.flush()
                os.fsync(state_file.fileno())
            os.replace(temporary_path, self.path)
        except BaseException:
            if temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise
