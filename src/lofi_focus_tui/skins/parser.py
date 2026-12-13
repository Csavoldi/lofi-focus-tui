"""Hardened reader for classic Winamp ``.wsz`` skin archives.

A ``.wsz`` file is a plain ZIP produced by 1998-2005 era Winamp skins. Real
archives are messy: mixed-case member names, an extra nesting folder, CRLF
line endings, truncated or comment-laden ``viscolor.txt``, and ``pledit.txt``
hex values without a leading ``#``. This module parses that mess into
structured payloads and refuses anything hostile (path traversal, zip bombs,
disallowed extensions) by raising :class:`SkinParseError` — never by crashing
the caller with a raw ``zipfile`` or ``OSError``.

Per the locked design decision, no skin assets ship in this repository; every
archive is user-supplied, so all limits here are enforced before any member
byte is decompressed.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

__all__ = [
    "ALLOWED_EXTENSIONS",
    "DEFAULT_BG",
    "DEFAULT_GRID",
    "DEFAULT_PEAK",
    "DEFAULT_SCOPE",
    "DEFAULT_SPECTRUM",
    "MAX_COMPRESSED_BYTES",
    "MAX_FILE_COUNT",
    "MAX_UNCOMPRESSED_BYTES",
    "PleditText",
    "RGB",
    "SkinColors",
    "SkinParseError",
    "WszArchive",
    "load_wsz",
    "parse_pledit",
    "parse_viscolor",
]

MAX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024
MAX_COMPRESSED_BYTES = 5 * 1024 * 1024
MAX_FILE_COUNT = 256
ALLOWED_EXTENSIONS = frozenset({".bmp", ".png", ".txt", ".ini", ".cur"})

RGB = tuple[int, int, int]

DEFAULT_BG: RGB = (0, 0, 0)
DEFAULT_GRID: RGB = (48, 48, 48)
DEFAULT_PEAK: RGB = (255, 255, 255)


def _green_to_red(stops: int) -> tuple[RGB, ...]:
    """Linear green-to-red ramp, index 0 at the bottom of the analyzer."""
    span = stops - 1
    return tuple(
        (round(255 * i / span), round(255 * (span - i) / span), 0) for i in range(stops)
    )


# Bottom-to-top (index 0 = lowest bar level), matching ``SkinColors.spectrum``.
DEFAULT_SPECTRUM: tuple[RGB, ...] = _green_to_red(16)
DEFAULT_SCOPE: tuple[RGB, ...] = (
    (0, 255, 0),
    (0, 224, 64),
    (0, 192, 128),
    (0, 160, 192),
    (0, 128, 255),
)


class SkinParseError(Exception):
    """Raised when a .wsz archive is unreadable, hostile, or over quota."""


@dataclass(frozen=True)
class SkinColors:
    """Visualizer palette normalized from ``viscolor.txt``.

    ``spectrum`` holds 16 stops ordered bottom-to-top (index 0 = lowest bar
    level, index 15 = top) — the reverse of the file's top-to-bottom layout.
    """

    bg: RGB = DEFAULT_BG
    grid: RGB = DEFAULT_GRID
    spectrum: tuple[RGB, ...] = DEFAULT_SPECTRUM
    scope: tuple[RGB, ...] = DEFAULT_SCOPE
    peak: RGB = DEFAULT_PEAK


@dataclass(frozen=True)
class PleditText:
    """Normalized ``[Text]`` colors from ``pledit.txt`` (``#rrggbb`` or None)."""

    normal: str | None = None
    current: str | None = None
    normal_bg: str | None = None
    selected_bg: str | None = None
    mb_fg: str | None = None
    mb_bg: str | None = None
    font: str | None = None


@dataclass(frozen=True)
class WszArchive:
    """Validated .wsz contents: allowed members plus parsed text payloads."""

    files: dict[str, bytes]
    vis: SkinColors
    pledit: PleditText | None
    warnings: tuple[str, ...]
    source: Path | None


def _strip_comment(line: str) -> str:
    cut = len(line)
    for marker in ("//", ";"):
        index = line.find(marker)
        if 0 <= index < cut:
            cut = index
    return line[:cut].strip()


def _parse_rgb(line: str | None, default: RGB) -> RGB:
    if line is None:
        return default
    cleaned = _strip_comment(line)
    if not cleaned:
        return default
    # real .wsz packs carry trailing commas ("0,128,255,") and stray spaces;
    # drop blank fields, then require exactly three
    parts = [part for part in cleaned.split(",") if part.strip()]
    if len(parts) != 3:
        return default
    try:
        values = tuple(int(part.strip()) for part in parts)
    except ValueError:
        return default
    if any(value < 0 or value > 255 for value in values):
        return default
    return (values[0], values[1], values[2])


def parse_viscolor(text: str | None) -> SkinColors:
    """Parse ``viscolor.txt`` content, padding malformed lines with defaults.

    File layout (0-based lines): 0 = analyzer background, 1 = grid dots,
    2..17 = 16 spectrum gradient stops top-to-bottom, 18..22 = 5 oscilloscope
    colors, 23 = peak-hold cap color.
    """
    if text is None:
        return SkinColors()
    lines = text.lstrip("\ufeff").splitlines()

    def line_at(index: int) -> str | None:
        return lines[index] if index < len(lines) else None

    # Line 2 is the TOP stop; DEFAULT_SPECTRUM is bottom-to-top, so the
    # per-line default for top-to-bottom position i is DEFAULT_SPECTRUM[15 - i].
    spectrum_top_to_bottom = tuple(
        _parse_rgb(line_at(2 + i), DEFAULT_SPECTRUM[15 - i]) for i in range(16)
    )
    return SkinColors(
        bg=_parse_rgb(line_at(0), DEFAULT_BG),
        grid=_parse_rgb(line_at(1), DEFAULT_GRID),
        spectrum=tuple(reversed(spectrum_top_to_bottom)),
        scope=tuple(_parse_rgb(line_at(18 + i), DEFAULT_SCOPE[i]) for i in range(5)),
        peak=_parse_rgb(line_at(23), DEFAULT_PEAK),
    )


_PLEDIT_KEYS = {
    "normal": "normal",
    "current": "current",
    "normalbg": "normal_bg",
    "selectedbg": "selected_bg",
    "mbfg": "mb_fg",
    "mbbg": "mb_bg",
    "font": "font",
}


def _normalize_hex(value: str) -> str | None:
    candidate = value[1:] if value.startswith("#") else value
    if len(candidate) != 6:
        return None
    try:
        int(candidate, 16)
    except ValueError:
        return None
    return f"#{candidate.lower()}"


def parse_pledit(text: str | None) -> PleditText:
    """Parse the ``[Text]`` section of ``pledit.txt`` into normalized colors.

    Keys are matched case-insensitively; hex values may omit the leading ``#``.
    Invalid hex becomes ``None`` so callers can fall back to other sources.
    """
    if text is None:
        return PleditText()
    in_text_section = False
    values: dict[str, str] = {}
    for raw_line in text.lstrip("\ufeff").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            in_text_section = line[1:-1].strip().lower() == "text"
            continue
        if not in_text_section or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip().lower()
        if key not in _PLEDIT_KEYS or key in values:
            continue
        value = value.strip()
        if key == "font":
            values[key] = value
            continue
        normalized = _normalize_hex(value)
        if normalized is not None:
            values[key] = normalized
    return PleditText(
        normal=values.get("normal"),
        current=values.get("current"),
        normal_bg=values.get("normalbg"),
        selected_bg=values.get("selectedbg"),
        mb_fg=values.get("mbfg"),
        mb_bg=values.get("mbbg"),
        font=values.get("font") or None,
    )


def _is_safe_member(name: str) -> bool:
    normalized = name.replace("\\", "/")
    if normalized.startswith("/"):
        return False
    if re.match(r"^[A-Za-z]:", normalized):
        return False
    return ".." not in normalized.split("/")


def _decode_text(data: bytes | None) -> str | None:
    if data is None:
        return None
    return data.decode("utf-8", errors="replace")


def load_wsz(source: Path | bytes) -> WszArchive:
    """Load and validate a .wsz archive from a path or raw bytes.

    Enforces the compressed/uncompressed size caps, entry count, path
    traversal, and extension allow-list before decompressing members. Skipped
    members are reported in ``warnings`` so a quirky-but-usable skin still
    loads; only hostile or over-quota archives raise :class:`SkinParseError`.
    """
    origin: Path | None = None
    if isinstance(source, Path):
        origin = source
        try:
            compressed_size = source.stat().st_size
        except OSError as exc:
            raise SkinParseError(f"cannot read skin archive: {exc}") from exc
        # fail fast on oversized files: never read them into memory
        if compressed_size > MAX_COMPRESSED_BYTES:
            raise SkinParseError("skin archive exceeds the compressed size limit")
        try:
            blob = source.read_bytes()
        except OSError as exc:
            raise SkinParseError(f"cannot read skin archive: {exc}") from exc
    else:
        blob = bytes(source)
        compressed_size = len(blob)
    if compressed_size > MAX_COMPRESSED_BYTES:
        raise SkinParseError("skin archive exceeds the compressed size limit")

    try:
        archive = zipfile.ZipFile(io.BytesIO(blob))
    except (zipfile.BadZipFile, ValueError) as exc:
        raise SkinParseError(f"not a valid .wsz archive: {exc}") from exc

    warnings: list[str] = []
    files: dict[str, bytes] = {}
    depths: dict[str, int] = {}
    total_uncompressed = 0
    with archive:
        entries = archive.infolist()
        if len(entries) > MAX_FILE_COUNT:
            raise SkinParseError("skin archive contains too many entries")
        declared_total = sum(info.file_size for info in entries)
        if declared_total > MAX_UNCOMPRESSED_BYTES:
            raise SkinParseError("skin archive exceeds the uncompressed size limit")
        for info in entries:
            name = info.filename
            if name.endswith(("/", "\\")):
                continue  # directory entry
            if not _is_safe_member(name):
                warnings.append(f"skipped unsafe member: {name}")
                continue
            base = name.replace("\\", "/").rsplit("/", 1)[-1].lower()
            if PurePosixPath(base).suffix not in ALLOWED_EXTENSIONS:
                warnings.append(f"skipped disallowed member: {name}")
                continue
            depth = name.count("/") + name.count("\\")
            if base in files and depths.get(base, 1 << 30) <= depth:
                continue  # an existing shallower-or-equal member wins
            try:
                data = archive.read(info)
            except (
                zipfile.BadZipFile,
                RuntimeError,
                NotImplementedError,
                OSError,
            ):
                warnings.append(f"skipped unreadable member: {name}")
                continue
            total_uncompressed += len(data)
            if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                raise SkinParseError(
                    "skin archive exceeds the uncompressed size limit"
                )
            files[base] = data
            depths[base] = depth

    vis = parse_viscolor(_decode_text(files.get("viscolor.txt")))
    pledit_bytes = files.get("pledit.txt")
    pledit = (
        parse_pledit(_decode_text(pledit_bytes)) if pledit_bytes is not None else None
    )
    return WszArchive(
        files=files,
        vis=vis,
        pledit=pledit,
        warnings=tuple(warnings),
        source=origin,
    )
