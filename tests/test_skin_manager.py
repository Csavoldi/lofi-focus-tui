"""Tests for the skin manager: discovery, import, and selection (Task 3).

Fixtures synthesize .wsz archives in memory — per the locked design
decision, the repo ships no skin assets of any kind.
"""

from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import Path

import pytest

from lofi_focus_tui.skins.manager import SkinError, SkinManager
from lofi_focus_tui.tui.themes import DEFAULT_THEME, THEMES
from lofi_focus_tui.ui_state import UiState, UiStateStore

FULL_VISCOLOR = "\n".join(f"{i},{i + 1},{i + 2}" for i in range(24))
FULL_PLEDIT = "[Text]\nNormal=FFFFFF\nCurrent=#00FF00\nNormalBG=000000\n"


def make_wsz(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def md5_of(blob: bytes) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    digest.update(blob)
    return digest.hexdigest()


def skin_blob() -> bytes:
    return make_wsz(
        {
            "VisColor.txt": FULL_VISCOLOR.encode(),
            "Pledit.TXT": FULL_PLEDIT.encode(),
        }
    )


def make_manager(tmp_path: Path, **kwargs) -> SkinManager:
    options = {
        "config_dir": tmp_path / "config",
        "cache_dir": tmp_path / "cache",
        "state_store": UiStateStore(tmp_path / "state.json"),
    }
    options.update(kwargs)
    return SkinManager(**options)


# --- built-in entries ------------------------------------------------------------


def test_builtin_entries_match_themes(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    skins = manager.skins()
    assert [entry.id for entry in skins] == [f"builtin:{name}" for name in THEMES]
    city = manager.get("builtin:city_pop")
    assert city is not None
    assert city.source == "builtin"
    assert city.wsz_path is None
    assert city.palette.value == THEMES["city_pop"].value
    assert city.palette.bg is None
    # Built-in vis follows the handoff's /skins example: dark panel,
    # theme-value peak cap, classic green-to-red ramp.
    assert city.vis.bg == "#121218"
    assert city.vis.peak == "#e8e2d2"
    assert city.vis.spectrum[0] == "#00ff00"
    assert city.vis.spectrum[15] == "#ff0000"
    assert len(city.vis.scope) == 5


def test_active_skin_defaults_to_configured_builtin_theme(tmp_path: Path) -> None:
    manager = make_manager(tmp_path, theme_name="neon_tokyo")
    assert manager.active_skin_id == "builtin:neon_tokyo"
    assert manager.active_skin.palette.accent == THEMES["neon_tokyo"].accent
    # Unknown theme names degrade to the default theme.
    broken = make_manager(tmp_path, theme_name="no_such_theme")
    assert broken.active_skin_id == f"builtin:{DEFAULT_THEME}"


# --- scanning ---------------------------------------------------------------------


def test_scan_finds_wsz_in_config_dir(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    skins_dir = tmp_path / "config" / "skins"
    skins_dir.mkdir(parents=True)
    blob = skin_blob()
    (skins_dir / "My Skin.wsz").write_bytes(blob)
    entry = manager.get(f"wsz:{md5_of(blob)}")
    assert entry is not None
    assert entry.source == "local"
    assert entry.name == "My Skin"
    assert entry.wsz_path == skins_dir / "My Skin.wsz"
    assert entry.palette.value == "#ffffff"
    assert entry.vis.spectrum[0] == "#111213"  # bottom stop = viscolor line 17


def test_scan_dedupes_config_over_cache(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    blob = skin_blob()
    (tmp_path / "config" / "skins").mkdir(parents=True)
    (tmp_path / "cache" / "skins").mkdir(parents=True)
    (tmp_path / "config" / "skins" / "a.wsz").write_bytes(blob)
    (tmp_path / "cache" / "skins" / "b.wsz").write_bytes(blob)
    matches = [entry for entry in manager.skins() if entry.id == f"wsz:{md5_of(blob)}"]
    assert len(matches) == 1
    assert matches[0].wsz_path == tmp_path / "config" / "skins" / "a.wsz"


def test_listing_order_builtins_then_locals_sorted(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    skins_dir = tmp_path / "config" / "skins"
    skins_dir.mkdir(parents=True)
    (skins_dir / "zeta.wsz").write_bytes(skin_blob())
    short_viscolor = "\n".join(f"{i},{i + 1},{i + 2}" for i in range(23))
    (skins_dir / "alpha.wsz").write_bytes(
        make_wsz({"viscolor.txt": short_viscolor.encode()})
    )
    skins = manager.skins()
    assert all(entry.source == "builtin" for entry in skins[: len(THEMES)])
    assert [entry.name for entry in skins if entry.source == "local"] == [
        "alpha",
        "zeta",
    ]


def test_corrupt_wsz_is_skipped_with_warning(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    skins_dir = tmp_path / "config" / "skins"
    skins_dir.mkdir(parents=True)
    (skins_dir / "broken.wsz").write_bytes(b"this is not a zip archive")
    skins = manager.skins()
    assert all(entry.name != "broken" for entry in skins)
    assert any("broken.wsz" in warning for warning in manager.warnings)


def test_parser_warnings_attach_to_entry(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    skins_dir = tmp_path / "config" / "skins"
    skins_dir.mkdir(parents=True)
    blob = make_wsz({"skin.exe": b"MZ", "viscolor.txt": FULL_VISCOLOR.encode()})
    (skins_dir / "quirky.wsz").write_bytes(blob)
    entry = manager.get(f"wsz:{md5_of(blob)}")
    assert entry is not None
    assert entry.name == "quirky"
    assert len(entry.warnings) == 1
    assert "skin.exe" in entry.warnings[0]


# --- import -------------------------------------------------------------------------


def test_import_copies_to_cache_and_is_idempotent(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    blob = skin_blob()
    source = tmp_path / "downloaded.wsz"
    source.write_bytes(blob)
    entry = manager.import_wsz(source)
    assert entry.id == f"wsz:{md5_of(blob)}"
    cached = tmp_path / "cache" / "skins" / f"{md5_of(blob)}.wsz"
    assert cached.exists()
    assert entry.wsz_path == cached
    again = manager.import_wsz(source)
    assert again.id == entry.id
    assert manager.get(entry.id) is not None


def test_import_accepts_user_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "s.wsz").write_bytes(skin_blob())
    entry = make_manager(tmp_path).import_wsz("~/Downloads/s.wsz")
    assert entry.id == f"wsz:{md5_of(skin_blob())}"


def test_import_rejects_bad_inputs(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    with pytest.raises(SkinError):
        manager.import_wsz(tmp_path / "missing.wsz")
    notes = tmp_path / "notes.txt"
    notes.write_bytes(skin_blob())
    with pytest.raises(SkinError):
        manager.import_wsz(notes)
    corrupt = tmp_path / "corrupt.wsz"
    corrupt.write_bytes(b"nope")
    with pytest.raises(SkinError):
        manager.import_wsz(corrupt)


# --- selection & persistence ----------------------------------------------------------


def test_select_persists_across_manager_instances(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    blob = skin_blob()
    skins_dir = tmp_path / "config" / "skins"
    skins_dir.mkdir(parents=True)
    (skins_dir / "a.wsz").write_bytes(blob)
    skin_id = f"wsz:{md5_of(blob)}"
    entry = manager.select(skin_id)
    assert entry.id == skin_id
    revived = make_manager(tmp_path)
    assert revived.active_skin_id == skin_id
    assert revived.active_skin.id == skin_id


def test_select_unknown_skin_raises(tmp_path: Path) -> None:
    with pytest.raises(SkinError):
        make_manager(tmp_path).select("wsz:deadbeef")


def test_persisted_skin_that_vanished_falls_back(tmp_path: Path) -> None:
    UiStateStore(tmp_path / "state.json").save(UiState(skin="wsz:deadbeef"))
    manager = make_manager(tmp_path)
    assert manager.active_skin_id == f"builtin:{DEFAULT_THEME}"
    assert manager.active_skin.id == f"builtin:{DEFAULT_THEME}"


# --- JSON shape -------------------------------------------------------------------------


def test_entry_to_json_matches_handoff_shape(tmp_path: Path) -> None:
    entry = make_manager(tmp_path).get("builtin:city_pop")
    assert entry is not None
    payload = entry.to_json()
    assert payload["id"] == "builtin:city_pop"
    assert payload["name"] == "city_pop"
    assert payload["source"] == "builtin"
    assert payload["wsz_path"] is None
    assert payload["palette"]["value"] == "#e8e2d2"
    assert len(payload["vis"]["spectrum"]) == 16
    assert "warnings" not in payload  # omitted when empty
