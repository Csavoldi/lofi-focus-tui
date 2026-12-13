"""Skin discovery, import, and selection for lofi-focus-tui.

The manager merges three sources into one list of :class:`SkinEntry`
objects: built-in ``themes.py`` palettes, user drop-in ``.wsz`` files in
the config skins directory, and imported/archived ``.wsz`` files in the
cache skins directory (the same directory the Webamp museum installer
writes to in Phase 2). Per the locked design decision no skin assets ship
in this repository — every ``.wsz`` is user-supplied, and an empty skin
set degrades gracefully to the configured built-in theme.

The active skin id persists through :class:`~lofi_focus_tui.ui_state.UiStateStore`
so daemon restarts keep the user's choice; a persisted id that no longer
resolves degrades to the built-in theme instead of crashing.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from lofi_focus_tui.audio.cache import default_cache_dir as default_app_cache_dir
from lofi_focus_tui.skins.palette import SkinPalette, VisPalette, build_palette, build_vis, rgb_of
from lofi_focus_tui.skins.parser import RGB, SkinColors, SkinParseError, WszArchive, load_wsz
from lofi_focus_tui.tui.themes import DEFAULT_THEME, THEMES
from lofi_focus_tui.ui_state import UiStateStore

__all__ = ["SkinEntry", "SkinError", "SkinManager"]

SkinSource = Literal["builtin", "local", "museum"]

# Built-in analyzers follow the handoff's /skins example: dark panel,
# theme-value peak cap, classic green-to-red ramp.
_BUILTIN_VIS_BG: RGB = (18, 18, 24)


def _default_config_dir() -> Path:
    return Path.home() / ".config" / "lofi-focus-tui"


def _file_md5(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True)
class SkinEntry:
    """One selectable skin: a built-in theme or a user-supplied .wsz file."""

    id: str
    name: str
    source: SkinSource
    wsz_path: Path | None
    palette: SkinPalette
    vis: VisPalette
    warnings: tuple[str, ...] = ()

    def to_json(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "source": self.source,
            "wsz_path": str(self.wsz_path) if self.wsz_path is not None else None,
            "palette": self.palette.to_json(),
            "vis": self.vis.to_json(),
        }
        if self.warnings:
            payload["warnings"] = list(self.warnings)
        return payload


class SkinError(Exception):
    """Raised for unknown skin ids, bad import paths, and corrupt archives."""


class SkinManager:
    """Scan, import, and select skins; persist the active choice.

    All paths and the state store are injectable for tests; production
    defaults mirror the app's config/cache layout. Listing never raises:
    unreadable or corrupt ``.wsz`` files are skipped and reported through
    :attr:`warnings` after each :meth:`skins` call.
    """

    def __init__(
        self,
        config_dir: Path | None = None,
        cache_dir: Path | None = None,
        state_store: UiStateStore | None = None,
        theme_name: str = DEFAULT_THEME,
    ) -> None:
        config_root = config_dir if config_dir is not None else _default_config_dir()
        cache_root = cache_dir if cache_dir is not None else default_app_cache_dir()
        self.config_skins_dir = config_root / "skins"
        self.cache_skins_dir = cache_root / "skins"
        self._state = state_store if state_store is not None else UiStateStore()
        self.theme_name = theme_name if theme_name in THEMES else DEFAULT_THEME
        self.warnings: list[str] = []

    # -- listing ---------------------------------------------------------------

    def skins(self) -> list[SkinEntry]:
        """Return built-ins first, then local .wsz files (config, then cache).

        Locals are sorted by name within each directory; duplicates (same
        content md5) resolve to the config-directory copy. Scan problems
        land in :attr:`warnings` instead of raising.
        """
        self.warnings = []
        seen: set[str] = set()
        entries = self._builtin_entries()
        entries.extend(self._scan_dir(self.config_skins_dir, seen))
        entries.extend(self._scan_dir(self.cache_skins_dir, seen, self._cache_index()))
        return entries

    def _cache_index(self) -> dict[str, dict[str, Any]]:
        """Museum install metadata (``index.json``) written by skins.museum."""
        path = self.cache_skins_dir / "index.json"
        try:
            raw = json.loads(path.read_text())
        except (OSError, ValueError):
            return {}
        if not isinstance(raw, dict):
            return {}
        return {key: value for key, value in raw.items() if isinstance(value, dict)}

    def get(self, skin_id: str) -> SkinEntry | None:
        for entry in self.skins():
            if entry.id == skin_id:
                return entry
        return None

    def _builtin_entries(self) -> list[SkinEntry]:
        entries: list[SkinEntry] = []
        for theme in THEMES.values():
            vis = build_vis(
                SkinColors(
                    bg=_BUILTIN_VIS_BG,
                    peak=rgb_of(theme.value) or (255, 255, 255),
                )
            )
            entries.append(
                SkinEntry(
                    id=f"builtin:{theme.name}",
                    name=theme.name,
                    source="builtin",
                    wsz_path=None,
                    palette=build_palette(None, None, theme),
                    vis=vis,
                )
            )
        return entries

    def _scan_dir(
        self,
        directory: Path,
        seen: set[str],
        index: dict[str, dict[str, Any]] | None = None,
    ) -> list[SkinEntry]:
        entries: list[SkinEntry] = []
        try:
            candidates = sorted(
                path
                for path in directory.iterdir()
                if path.is_file() and path.suffix.lower() == ".wsz"
            )
        except OSError:
            return entries  # missing or unreadable skins directory: no local skins
        for path in candidates:
            try:
                digest = _file_md5(path)
            except OSError as exc:
                self.warnings.append(f"{path.name}: {exc}")
                continue
            skin_id = f"wsz:{digest}"
            if skin_id in seen:
                continue
            try:
                archive = load_wsz(path)
            except SkinParseError as exc:
                self.warnings.append(f"{path.name}: {exc}")
                continue
            seen.add(skin_id)
            meta = (index or {}).get(digest)
            entries.append(
                self._entry_from_archive(
                    skin_id,
                    path,
                    archive,
                    source="museum" if meta is not None else "local",
                    name=str(meta.get("name") or path.stem) if meta else None,
                )
            )
        return entries

    def _entry_from_archive(
        self,
        skin_id: str,
        path: Path,
        archive: WszArchive,
        *,
        source: SkinSource = "local",
        name: str | None = None,
    ) -> SkinEntry:
        return SkinEntry(
            id=skin_id,
            name=name if name is not None else path.stem,
            source=source,
            wsz_path=path,
            palette=build_palette(archive.pledit, archive.files, THEMES[self.theme_name]),
            vis=build_vis(archive.vis),
            warnings=archive.warnings,
        )

    # -- selection ----------------------------------------------------------------

    @property
    def active_skin_id(self) -> str:
        """Persisted skin id when it still resolves, else the built-in theme."""
        persisted = self._state.load().skin
        if persisted is not None and any(
            entry.id == persisted for entry in self.skins()
        ):
            return persisted
        return f"builtin:{self.theme_name}"

    @property
    def active_skin(self) -> SkinEntry:
        wanted = self.active_skin_id
        for entry in self.skins():
            if entry.id == wanted:
                return entry
        # Unreachable in practice: active_skin_id only returns resolvable ids.
        return next(
            entry
            for entry in self._builtin_entries()
            if entry.id == f"builtin:{self.theme_name}"
        )

    def select(self, skin_id: str) -> SkinEntry:
        """Persist ``skin_id`` as the active skin and return its entry."""
        entry = self.get(skin_id)
        if entry is None:
            raise SkinError(f"unknown skin: {skin_id}")
        state = self._state.load()
        state.skin = skin_id
        self._state.save(state)
        return entry

    # -- import -------------------------------------------------------------------

    def import_wsz(self, path: Path | str) -> SkinEntry:
        """Validate a user-supplied .wsz and archive it under the cache dir.

        The copy is content-addressed (``<md5>.wsz``) and written atomically,
        so re-importing the same skin is a no-op and a crash mid-copy can
        never leave a half-written archive behind.
        """
        source = Path(path).expanduser()
        if source.suffix.lower() != ".wsz":
            raise SkinError("skin files must use the .wsz extension")
        if not source.is_file():
            raise SkinError(f"skin file not found: {source}")
        try:
            digest = _file_md5(source)
        except OSError as exc:
            raise SkinError(f"cannot read skin file: {exc}") from exc
        try:
            archive = load_wsz(source)
        except SkinParseError as exc:
            raise SkinError(f"invalid skin archive: {exc}") from exc
        self.cache_skins_dir.mkdir(parents=True, exist_ok=True)
        destination = self.cache_skins_dir / f"{digest}.wsz"
        if not destination.exists():
            temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
            try:
                shutil.copy2(source, temporary)
                os.replace(temporary, destination)
            except OSError:
                temporary.unlink(missing_ok=True)
                raise
        return self._entry_from_archive(f"wsz:{digest}", destination, archive)
