"""Maps parsed .wsz skin data onto lofi-focus-tui palettes and vis colors.

Every foreground color that will be drawn on a skin-provided background is
checked against the WCAG 4.5:1 contrast ratio and lightened or darkened
toward the nearest legible variant, so novelty skins (neon-on-light,
dark-on-dark) can never produce an illegible UI — the worst case is shifted
colors, never unreadable text. When a skin ships no usable ``pledit.txt``,
colors are sampled from its bitmaps through Pillow when available.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from io import BytesIO
from typing import Any

try:
    from PIL import Image  # optional extra: pyproject [skins]
except ImportError:  # pragma: no cover - exercised only without Pillow
    Image = None

from lofi_focus_tui.skins.parser import RGB, PleditText, SkinColors
from lofi_focus_tui.tui.themes import Theme

__all__ = [
    "MIN_CONTRAST",
    "SkinPalette",
    "VisPalette",
    "build_palette",
    "build_vis",
    "contrast_ratio",
    "ensure_contrast",
    "hex_of",
    "relative_luminance",
    "rgb_of",
]

MIN_CONTRAST = 4.5

_WHITE: RGB = (255, 255, 255)
_DARK_REFERENCE: RGB = (0, 0, 0)
_MAX_SAMPLE_PIXELS = 400_000
_BRIGHT_LUMINANCE = 0.25


def hex_of(rgb: RGB) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def rgb_of(value: str | None) -> RGB | None:
    """Parse a ``#rrggbb``/``rrggbb`` string, or None when invalid."""
    if not value:
        return None
    text = value.strip()
    if text.startswith("#"):
        text = text[1:]
    if len(text) != 6:
        return None
    try:
        return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
    except ValueError:
        return None


def _channel(value: int) -> float:
    scaled = value / 255
    if scaled <= 0.04045:
        return scaled / 12.92
    return ((scaled + 0.055) / 1.055) ** 2.4


def relative_luminance(rgb: RGB) -> float:
    """WCAG 2.x relative luminance, 0.0 (black) to 1.0 (white)."""
    r, g, b = (_channel(channel) for channel in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(first: RGB, second: RGB) -> float:
    lum_a = relative_luminance(first)
    lum_b = relative_luminance(second)
    lighter, darker = max(lum_a, lum_b), min(lum_a, lum_b)
    return (lighter + 0.05) / (darker + 0.05)


def _mix(first: RGB, second: RGB, amount: float) -> RGB:
    return (
        round(first[0] + (second[0] - first[0]) * amount),
        round(first[1] + (second[1] - first[1]) * amount),
        round(first[2] + (second[2] - first[2]) * amount),
    )


def _step_toward(current: RGB, target: RGB) -> RGB:
    stepped = []
    for channel, goal in zip(current, target):
        if channel < goal:
            channel += 1
        elif channel > goal:
            channel -= 1
        stepped.append(channel)
    return (stepped[0], stepped[1], stepped[2])


def ensure_contrast(fg: RGB, bg: RGB, min_ratio: float = MIN_CONTRAST) -> RGB:
    """Return ``fg`` lightened or darkened until it reaches ``min_ratio``.

    Steps the foreground toward white and toward black in lockstep and keeps
    the candidate that reaches the ratio with the smallest per-channel
    movement. White reaches WCAG AA whenever the background luminance is at
    most ~0.183 and black whenever it is at least ~0.175, so at least one
    direction always qualifies; the endpoint fallback below is a guard.
    """
    if contrast_ratio(fg, bg) >= min_ratio:
        return fg
    best_movement: int | None = None
    best_color: RGB | None = None
    for target in (_WHITE, _DARK_REFERENCE):
        current = fg
        for _ in range(256):
            current = _step_toward(current, target)
            if contrast_ratio(current, bg) >= min_ratio:
                movement = sum(abs(current[i] - fg[i]) for i in range(3))
                if best_movement is None or movement < best_movement:
                    best_movement = movement
                    best_color = current
                break
    if best_color is None:  # pragma: no cover - mathematically unreachable
        return max(
            (_WHITE, _DARK_REFERENCE), key=lambda color: contrast_ratio(color, bg)
        )
    return best_color


def ensure_contrast_all(
    fg: RGB, bases: list[RGB], min_ratio: float = MIN_CONTRAST
) -> RGB:
    """Minimum-movement ``fg`` reaching ``min_ratio`` against *every* base.

    The UI renders one normalized foreground on several surfaces (terminal
    background, panel background, selected-row background), so a single color
    must clear the ratio on all of them at once.
    """
    if all(contrast_ratio(fg, base) >= min_ratio for base in bases):
        return fg
    best_movement: int | None = None
    best_color: RGB | None = None
    for target in (_WHITE, _DARK_REFERENCE):
        current = fg
        for _ in range(256):
            current = _step_toward(current, target)
            if all(contrast_ratio(current, base) >= min_ratio for base in bases):
                movement = sum(abs(current[i] - fg[i]) for i in range(3))
                if best_movement is None or movement < best_movement:
                    best_movement = movement
                    best_color = current
                break
    if best_color is None:  # pragma: no cover - bases share one family after clamping
        return ensure_contrast(fg, bases[0], min_ratio)
    return best_color


def _clamp_bg_family(bg: RGB, reference: RGB, min_ratio: float = MIN_CONTRAST) -> RGB:
    """Keep a declared panel background in ``reference``'s luminance family.

    Normalized foregrounds are tuned for the NormalBG family (light text on a
    dark ref, dark text on a light ref). A panel declared on the opposite side
    of the spectrum would render them illegibly, so step the panel toward the
    end of the spectrum that makes the family's text color legible against it.
    """
    white_ref = contrast_ratio(_WHITE, reference) >= min_ratio
    if white_ref:
        text_color = _WHITE
        if contrast_ratio(text_color, bg) >= min_ratio:
            return bg
    elif contrast_ratio(_DARK_REFERENCE, bg) >= min_ratio:
        return bg
    else:
        text_color = _DARK_REFERENCE
    best_movement: int | None = None
    best_color: RGB | None = None
    for target in (_WHITE, _DARK_REFERENCE):
        current = bg
        for _ in range(256):
            current = _step_toward(current, target)
            if contrast_ratio(text_color, current) >= min_ratio:
                movement = sum(abs(current[i] - bg[i]) for i in range(3))
                if best_movement is None or movement < best_movement:
                    best_movement = movement
                    best_color = current
                break
    return best_color if best_color is not None else bg


@dataclass(frozen=True)
class SkinPalette:
    """Flat ``#rrggbb`` palette matching the Rust ``ThemeSpec`` wire shape."""

    name: str
    description: str
    label: str
    value: str
    desc: str
    accent: str
    info: str
    ok: str
    error: str
    bg: str | None = None
    panel_bg: str | None = None
    selected_bg: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "label": self.label,
            "value": self.value,
            "desc": self.desc,
            "accent": self.accent,
            "info": self.info,
            "ok": self.ok,
            "error": self.error,
            "bg": self.bg,
            "panel_bg": self.panel_bg,
            "selected_bg": self.selected_bg,
        }


@dataclass(frozen=True)
class VisPalette:
    """Visualizer colors for the spectrum analyzer and oscilloscope."""

    bg: str
    peak: str
    spectrum: tuple[str, ...]  # 16 stops, bottom-to-top
    scope: tuple[str, ...]  # 5 waveform colors
    grid: str = "#303030"  # viscolor.txt line 2 (analyzer grid dots)

    def to_json(self) -> dict[str, Any]:
        return {
            "bg": self.bg,
            "peak": self.peak,
            "spectrum": list(self.spectrum),
            "scope": list(self.scope),
            "grid": self.grid,
        }


def build_vis(colors: SkinColors) -> VisPalette:
    """Normalize parsed ``viscolor.txt`` colors into the /skins vis block."""
    return VisPalette(
        bg=hex_of(colors.bg),
        peak=hex_of(colors.peak),
        spectrum=tuple(hex_of(stop) for stop in colors.spectrum),
        scope=tuple(hex_of(color) for color in colors.scope),
        grid=hex_of(colors.grid),
    )


def _palette_from_theme(base: Theme) -> SkinPalette:
    """Built-in themes pass through untouched — zero behavior change."""
    return SkinPalette(
        name=base.name,
        description=base.description,
        label=base.label,
        value=base.value,
        desc=base.desc,
        accent=base.accent,
        info=base.info,
        ok=base.ok,
        error=base.error,
    )


_PLEDIT_COLOR_KEYS = (
    "normal",
    "current",
    "normal_bg",
    "selected_bg",
    "mb_fg",
    "mb_bg",
)


def _pledit_has_colors(pledit: PleditText | None) -> bool:
    if pledit is None:
        return False
    return any(getattr(pledit, key) is not None for key in _PLEDIT_COLOR_KEYS)


def _palette_from_pledit(pledit: PleditText, base: Theme) -> SkinPalette:
    bg = rgb_of(pledit.normal_bg)
    # Without a declared background the terminal's own (dark) background shows
    # through, so contrast is guaranteed against black — the same assumption
    # every built-in theme is designed under.
    reference = bg if bg is not None else _DARK_REFERENCE

    normal = rgb_of(pledit.normal)
    current = rgb_of(pledit.current)

    # The UI also paints these foregrounds on panel_bg (segmented clock,
    # 48 kHz/STEREO pills, header bar) and selected_bg (modal rows): clamp
    # those backgrounds into the reference's luminance family, then normalize
    # against every surface actually rendered.
    panel_bg_rgb = rgb_of(pledit.mb_bg)
    selected_bg_rgb = rgb_of(pledit.selected_bg)
    if panel_bg_rgb is not None:
        panel_bg_rgb = _clamp_bg_family(panel_bg_rgb, reference)
    if selected_bg_rgb is not None:
        selected_bg_rgb = _clamp_bg_family(selected_bg_rgb, reference)
    bases = [reference]
    if panel_bg_rgb is not None:
        bases.append(panel_bg_rgb)
    if selected_bg_rgb is not None:
        bases.append(selected_bg_rgb)

    value = ensure_contrast_all(normal or rgb_of(base.value) or _WHITE, bases)
    if normal is not None and bg is not None:
        desc = ensure_contrast_all(_mix(normal, bg, 0.5), bases)
    else:
        desc = ensure_contrast_all(normal or rgb_of(base.desc) or _WHITE, bases)

    label_rgb = rgb_of(base.label)
    label = (
        hex_of(ensure_contrast_all(label_rgb, bases))
        if label_rgb is not None
        else base.label
    )

    accent = ensure_contrast_all(current or rgb_of(base.accent) or _WHITE, bases)
    # ok/info/error never render on panel_bg/selected_bg surfaces — the
    # terminal background (reference) is the only surface they need.
    ok = ensure_contrast(current or rgb_of(base.ok) or _WHITE, reference)
    info = ensure_contrast(
        rgb_of(pledit.mb_fg) or rgb_of(base.info) or _WHITE, reference
    )
    error = ensure_contrast(rgb_of(base.error) or _WHITE, reference)

    return SkinPalette(
        name=base.name,
        description=base.description,
        label=label,
        value=hex_of(value),
        desc=hex_of(desc),
        accent=hex_of(accent),
        info=hex_of(info),
        ok=hex_of(ok),
        error=hex_of(error),
        bg=pledit.normal_bg,
        panel_bg=hex_of(panel_bg_rgb) if panel_bg_rgb is not None else None,
        selected_bg=hex_of(selected_bg_rgb) if selected_bg_rgb is not None else None,
    )


def _sample_bitmap_palette(
    files: dict[str, bytes] | None,
) -> dict[str, RGB | None] | None:
    """Pillow fallback: sample dominant colors out of ``main.bmp``.

    Returns ``{"bg": ..., "accent": ...}`` or None when Pillow is unavailable,
    the bitmap is missing or corrupt, or the image is empty. Sampling never
    raises — a skin with an unreadable backdrop simply keeps base colors.
    """
    if Image is None or not files:
        return None
    data = files.get("main.bmp")
    if data is None:
        return None
    try:
        with Image.open(BytesIO(data)) as image:
            rgb_image = image.convert("RGB")
            width, height = rgb_image.size
            if width * height > _MAX_SAMPLE_PIXELS:
                scale = (_MAX_SAMPLE_PIXELS / (width * height)) ** 0.5
                rgb_image = rgb_image.resize(
                    (max(1, int(width * scale)), max(1, int(height * scale))),
                    Image.Resampling.NEAREST,
                )
            # tobytes() instead of getdata(): Pillow 13's stubs type the
            # latter as the non-Iterable ImagingCore, which upsets type
            # checkers even though list(im.getdata()) works at runtime.
            raw = rgb_image.tobytes()
            pixels = [(raw[i], raw[i + 1], raw[i + 2]) for i in range(0, len(raw) - 2, 3)]
    except Exception:
        return None
    if not pixels:
        return None
    counts = Counter(pixels)
    bg = counts.most_common(1)[0][0]
    bright = Counter(
        {
            color: count
            for color, count in counts.items()
            if color != bg and relative_luminance(color) > _BRIGHT_LUMINANCE
        }
    )
    accent = bright.most_common(1)[0][0] if bright else None
    return {"bg": bg, "accent": accent}


def _palette_from_sampled(
    sampled: dict[str, RGB | None], base: Theme
) -> SkinPalette | None:
    bg = sampled.get("bg")
    if bg is None:
        return None
    value = ensure_contrast(sampled.get("accent") or rgb_of(base.value) or _WHITE, bg)
    desc = ensure_contrast(_mix(value, bg, 0.5), bg)
    accent = ensure_contrast(rgb_of(base.accent) or value, bg)
    info = ensure_contrast(rgb_of(base.info) or value, bg)
    ok = ensure_contrast(rgb_of(base.ok) or value, bg)
    error = ensure_contrast(rgb_of(base.error) or value, bg)
    label_rgb = rgb_of(base.label)
    label = (
        hex_of(ensure_contrast(label_rgb, bg)) if label_rgb is not None else base.label
    )
    return SkinPalette(
        name=base.name,
        description=base.description,
        label=label,
        value=hex_of(value),
        desc=hex_of(desc),
        accent=hex_of(accent),
        info=hex_of(info),
        ok=hex_of(ok),
        error=hex_of(error),
        bg=hex_of(bg),
    )


def build_palette(
    pledit: PleditText | None,
    files: dict[str, bytes] | None,
    base: Theme,
) -> SkinPalette:
    """Build the UI palette for one skin, never returning an illegible pair.

    Priority: ``pledit.txt`` colors → sampled ``main.bmp`` colors (Pillow,
    optional) → the base built-in theme untouched.
    """
    if pledit is not None and _pledit_has_colors(pledit):
        return _palette_from_pledit(pledit, base)
    sampled = _sample_bitmap_palette(files)
    if sampled is not None:
        palette = _palette_from_sampled(sampled, base)
        if palette is not None:
            return palette
    return _palette_from_theme(base)
