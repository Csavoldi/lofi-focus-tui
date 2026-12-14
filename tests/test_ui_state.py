from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from lofi_focus_tui.ui_state import (
    DEFAULT_VIZ_MODE,
    VIZ_MODES,
    UiState,
    UiStateStore,
    default_ui_state_path,
)


def test_default_ui_state_path_lives_in_cache_dir() -> None:
    path = default_ui_state_path()
    assert path.name == "ui_state.json"
    assert path.parent.name == "lofi-focus-tui"


def test_default_state_matches_app_init_defaults() -> None:
    state = UiState()
    assert state.focus == "deep_work"
    assert state.preset == "classic_lofi"
    assert state.vibe == "auto"
    assert state.duration_minutes == 30
    assert state.energy == "steady"
    assert state.style_tags == "lofi, neo_soul"
    assert state.texture is None
    assert state.keys_choice is None
    assert state.drums_choice is None
    assert state.bass_choice is None
    assert state.vocal_mode == "instrumental"
    assert state.skin is None
    assert state.viz_mode == "spectrum"
    assert DEFAULT_VIZ_MODE == "spectrum"
    assert VIZ_MODES == ("spectrum", "scope", "vu", "mirror", "off")


def test_round_trip_preserves_every_field(tmp_path: Path) -> None:
    store = UiStateStore(tmp_path / "ui_state.json")
    state = UiState(
        focus="reading",
        preset="jazz_vinyl",
        vibe="midnight_flow",
        duration_minutes=90,
        energy="high",
        style_tags="jazz, vinyl",
        texture="rainy window",
        keys_choice="rhodes",
        drums_choice="brushed",
        bass_choice="upright",
        vocal_mode="vocals",
        viz_mode="mirror",
    )

    store.save(state)
    loaded = store.load()

    assert loaded == state
    assert loaded.vocal_mode == "vocals"
    assert loaded.viz_mode == "mirror"


@pytest.mark.parametrize("mode", VIZ_MODES)
def test_every_viz_mode_round_trips(tmp_path: Path, mode: str) -> None:
    store = UiStateStore(tmp_path / "ui_state.json")
    store.save(UiState(viz_mode=mode))  # type: ignore[arg-type]
    assert store.load().viz_mode == mode


def test_invalid_viz_mode_degrades_to_default(tmp_path: Path) -> None:
    path = tmp_path / "ui_state.json"
    path.write_text(json.dumps({"viz_mode": "karaoke"}), encoding="utf-8")
    assert UiStateStore(path).load().viz_mode == "spectrum"


def test_state_with_optional_choices_round_trips(tmp_path: Path) -> None:
    store = UiStateStore(tmp_path / "ui_state.json")
    state = UiState(texture="tape hiss", keys_choice=None, drums_choice="lofi snap")
    store.save(state)
    loaded = store.load()
    assert loaded.texture == "tape hiss"
    assert loaded.keys_choice is None
    assert loaded.drums_choice == "lofi snap"


def test_missing_file_returns_defaults(tmp_path: Path) -> None:
    store = UiStateStore(tmp_path / "does_not_exist" / "ui_state.json")
    assert store.load() == UiState()


def test_corrupt_json_returns_defaults(tmp_path: Path) -> None:
    path = tmp_path / "ui_state.json"
    path.write_text("{not json", encoding="utf-8")
    store = UiStateStore(path)
    assert store.load() == UiState()


def test_json_of_wrong_shape_returns_defaults(tmp_path: Path) -> None:
    path = tmp_path / "ui_state.json"
    path.write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")
    store = UiStateStore(path)
    assert store.load() == UiState()


def test_unreadable_file_returns_defaults(tmp_path: Path) -> None:
    path = tmp_path / "ui_state.json"
    path.mkdir()
    store = UiStateStore(path)
    assert store.load() == UiState()


def test_invalid_field_values_degrade_without_crashing(tmp_path: Path) -> None:
    path = tmp_path / "ui_state.json"
    payload = {
        "focus": "deep_work",
        "preset": "classic_lofi",
        "vibe": "auto",
        "duration_minutes": "half an hour",
        "energy": "steady",
        "style_tags": "lofi, neo_soul",
        "vocal_mode": "a cappella",
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    store = UiStateStore(path)
    # A mistyped or unknown field invalidates the document; startup must not crash.
    assert store.load() == UiState()


def test_extra_unknown_keys_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "ui_state.json"
    payload = {
        "focus": "coding",
        "future_field": {"nested": True},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    store = UiStateStore(path)
    loaded = store.load()
    assert loaded.focus == "coding"
    assert loaded == UiState(focus="coding")


def test_save_creates_missing_parent_directories(tmp_path: Path) -> None:
    path = tmp_path / "deep" / "nested" / "ui_state.json"
    store = UiStateStore(path)
    store.save(UiState(duration_minutes=45))
    assert path.exists()
    assert store.load().duration_minutes == 45


def test_save_leaves_no_temp_files_behind(tmp_path: Path) -> None:
    store = UiStateStore(tmp_path / "ui_state.json")
    store.save(UiState())
    leftovers = [entry.name for entry in tmp_path.iterdir() if entry.name != "ui_state.json"]
    assert leftovers == []


def test_failed_save_cleans_up_temp_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = tmp_path / "state_dir"
    directory.mkdir()
    store = UiStateStore(directory / "ui_state.json")

    def exploding_replace(src: object, dst: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "replace", exploding_replace)
    with pytest.raises(OSError):
        store.save(UiState())

    leftovers = [entry.name for entry in directory.iterdir()]
    assert leftovers == []


def test_save_overwrites_previous_state(tmp_path: Path) -> None:
    store = UiStateStore(tmp_path / "ui_state.json")
    store.save(UiState(focus="reading", duration_minutes=15))
    store.save(UiState(focus="wind_down", duration_minutes=60))
    loaded = store.load()
    assert loaded.focus == "wind_down"
    assert loaded.duration_minutes == 60
