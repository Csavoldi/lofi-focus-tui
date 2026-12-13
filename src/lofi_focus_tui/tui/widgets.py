from rich.text import Text

from lofi_focus_tui.domain import BackendStatus, EnergyLevel
from lofi_focus_tui.generation.vibe_engine import solve_musical_params
from lofi_focus_tui.options import (
    ENERGY_OPTIONS,
    FOCUS_OPTIONS,
    PRESET_OPTIONS,
    STYLE_OPTIONS,
    TEXTURE_OPTIONS,
    VIBE_OPTIONS,
)
from lofi_focus_tui.presets import _tempo_range
from lofi_focus_tui.tui.themes import DEFAULT_THEME, THEMES, Theme

DURATIONS = [5, 25, 30, 45, 60, 90]


def cycle_value(values, current):
    values = list(values)
    try:
        return values[(values.index(current) + 1) % len(values)]
    except ValueError:
        return values[0]

def cycle_optional_choice(pool: list[str], current: str | None) -> str | None:
    """Cycle instrument pins with ``auto`` (``None``) at index 0.

    ``None`` -> ``pool[0]`` -> ... -> ``pool[-1]`` -> ``None`` again, so every
    pin spends time back on auto-pick before the cycle repeats.
    """
    if current is None:
        return pool[0] if pool else None
    try:
        index = pool.index(current)
    except ValueError:
        return pool[0] if pool else None
    if index + 1 < len(pool):
        return pool[index + 1]
    return None


def parse_style_tags(style_tags: str) -> list[str]:
    return [tag.strip() for tag in style_tags.split(",") if tag.strip()]


def next_longer_duration(current_minutes: int) -> int:
    for value in DURATIONS:
        if value > current_minutes:
            return value
    return DURATIONS[-1]


def prompt_summary(prompt: str) -> str:
    prompt = prompt.strip()
    if not prompt:
        return "(category-generated)"
    return prompt if len(prompt) <= 80 else f"{prompt[:77]}..."


def _resolve_theme(theme: Theme | None) -> Theme:
    return theme or THEMES[DEFAULT_THEME]


def _style_description(style_tags) -> str:
    for key, option in STYLE_OPTIONS.items():
        if str(key) == str(style_tags):
            return option.description
    return "custom style tags from history"


def _texture_description(texture: str) -> str:
    option = TEXTURE_OPTIONS.get(texture)
    return option.description if option is not None else "custom texture"


def _field_line(label: str, value: str, value_style: str) -> Text:
    line = Text()
    line.append(f"{label}: ", style="dim")
    line.append(value, style=value_style)
    return line


def _option_line(label: str, value: str, description: str, theme: Theme) -> Text:
    line = Text()
    line.append(f"{label}: ", style=theme.label)
    line.append(value, style=theme.value)
    line.append(f" — {description}", style=theme.desc)
    return line


def _bar(fraction: float, width: int, theme: Theme) -> Text:
    filled = max(0, min(width, round(fraction * width)))
    bar = Text()
    bar.append("█" * filled, style=theme.accent)
    bar.append("░" * (width - filled), style=theme.label)
    return bar


def _bar_line(label: str, value: str, fraction: float, theme: Theme) -> Text:
    line = Text()
    line.append(f"{label}: ", style=theme.label)
    line.append(value, style=theme.value)
    line.append(" ")
    line.append(_bar(fraction, 10, theme))
    return line


def _join_lines(lines: list[Text]) -> Text:
    text = Text()
    for index, line in enumerate(lines):
        if index:
            text.append("\n")
        text.append(line)
    return text


def _format_clock(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def render_status(status: BackendStatus, theme: Theme | None = None) -> Text:
    theme = _resolve_theme(theme)
    progress = round(status.progress * 100)
    state = _enum_value(status.state)
    message_style = theme.error if state == "error" else theme.value
    if status.duration_seconds > 0:
        pos_fraction = max(0.0, min(1.0, status.position_seconds / status.duration_seconds))
        position_line = _bar_line(
            "position",
            f"{_format_clock(status.position_seconds)} / {_format_clock(status.duration_seconds)}",
            pos_fraction,
            theme,
        )
    else:
        position_line = _field_line("position", "0:00 / 0:00", theme.desc)
    lines = [
        _field_line("state", state, theme.state_styles.get(state, "")),
        _field_line("backend", f"{status.backend}  device: {status.device}", theme.value),
        _field_line("playback", status.playback, theme.value),
        _bar_line("volume", f"{round(status.volume * 100)}%", status.volume, theme),
        position_line,
        _bar_line("progress", f"{progress}%", status.progress, theme),
        _field_line("message", status.message, message_style),
    ]
    if status.loop:
        lines.append(_field_line("loop", "on", theme.accent))
    if state == "error" and status.error:
        lines.append(_field_line("error", status.error, theme.desc))
    if status.chunk_count > 1:
        lines.append(
            _field_line("chunks", f"{status.chunk_index}/{status.chunk_count}", theme.value)
        )
    if status.generating and state in ("playing", "paused"):
        pct = round(status.generation_progress * 100)
        label_val = f"{pct}% {status.generation_message}".strip()
        lines.append(_bar_line("next gen", label_val, status.generation_progress, theme))
    elif status.queued_preset:
        lines.append(
            _field_line("up next", f"{status.queued_preset} (press n to play now)", theme.accent)
        )
    elif status.generation_error and state in ("playing", "paused"):
        lines.append(_field_line("next err", status.generation_error, theme.error))
    return _join_lines(lines)


def _preview_feel(
    vibe: str,
    prompt: str,
    preset: str,
    energy: EnergyLevel | str,
    focus: str,
    style_tags: str,
) -> str | None:
    try:
        energy_value = _enum_value(energy)
        preset_key = _enum_value(preset)
        solved = solve_musical_params(
            vibe=_enum_value(vibe),
            prompt=prompt,
            preset=preset_key,
            energy=energy_value,
            focus=_enum_value(focus),
            seed=0,
            tempo_range=_tempo_range(
                PRESET_OPTIONS[preset_key].tempo_range,
                EnergyLevel(energy_value),
            ),
            style_tags=parse_style_tags(style_tags),
        )
    except Exception:
        return None
    return f"{solved.key_scale} · {solved.tempo_bpm} BPM · {solved.meter}"


def render_session(
    focus: str,
    preset: str,
    duration_minutes: int,
    energy: EnergyLevel,
    style_tags: str,
    prompt: str = "",
    vocal_mode: str = "instrumental",
    theme: Theme | None = None,
    vibe: str = "auto",
    texture: str | None = None,
    keys_choice: str | None = None,
    drums_choice: str | None = None,
    bass_choice: str | None = None,
) -> Text:
    theme = _resolve_theme(theme)
    vibe_value = _enum_value(vibe)
    vibe_option = VIBE_OPTIONS.get(vibe_value)
    vibe_description = vibe_option.description if vibe_option is not None else "custom vibe"
    lines = [
        _option_line("theme", theme.name, theme.description, theme),
        _option_line("focus", _enum_value(focus), FOCUS_OPTIONS[focus].description, theme),
        _option_line("preset", _enum_value(preset), PRESET_OPTIONS[preset].description, theme),
        _field_line("duration", f"{duration_minutes} minutes", theme.value),
        _option_line(
            "energy", _enum_value(energy), ENERGY_OPTIONS[energy].description, theme
        ),
        _option_line(
            "style",
            _enum_value(style_tags),
            _style_description(style_tags),
            theme,
        ),
        _option_line("vibe", vibe_value, vibe_description, theme),
        _option_line(
            "texture",
            _enum_value(texture) if texture is not None else "auto",
            _texture_description(_enum_value(texture)) if texture is not None else "auto",
            theme,
        ),
        _field_line(
            "keys", _enum_value(keys_choice) if keys_choice is not None else "auto", theme.value
        ),
        _field_line(
            "drums", _enum_value(drums_choice) if drums_choice is not None else "auto", theme.value
        ),
        _field_line(
            "bass", _enum_value(bass_choice) if bass_choice is not None else "auto", theme.value
        ),
    ]
    feel_summary = _preview_feel(vibe_value, prompt, preset, energy, focus, style_tags)
    if feel_summary is not None:
        lines.append(_field_line("feel", feel_summary, theme.desc))
    lines.extend(
        [
            _field_line("prompt", prompt_summary(prompt), theme.value),
            _field_line("mode", _enum_value(vocal_mode), theme.value),
        ]
    )
    return _join_lines(lines)


def render_option_guide(theme: Theme | None = None) -> Text:
    theme = _resolve_theme(theme)
    sections = (
        ("focus", FOCUS_OPTIONS),
        ("music preset", PRESET_OPTIONS),
        ("energy", ENERGY_OPTIONS),
        ("style", STYLE_OPTIONS),
        ("vibe", VIBE_OPTIONS),
        ("texture", TEXTURE_OPTIONS),
        ("theme", THEMES),
    )
    blocks = []
    for title, catalog in sections:
        block = Text()
        block.append(f"{title}:\n", style=theme.accent)
        for value, option in catalog.items():
            block.append("- ", style=theme.label)
            block.append(_enum_value(value), style=theme.value)
            block.append(f" — {option.description}\n", style=theme.desc)
        blocks.append(block)
    return _join_lines(blocks)


def render_controls(status: BackendStatus, theme: Theme | None = None) -> Text:
    theme = _resolve_theme(theme)
    state = _enum_value(status.state)
    if state == "paused":
        pause_label = "resume"
    elif state == "ready":
        pause_label = "replay"
    else:
        pause_label = "pause"
    loop_label = "loop on" if status.loop else "loop"
    option_pairs = (
        ("i", "prompt"),
        ("v", "mode"),
        ("1", "focus"),
        ("p", "preset"),
        ("2", "duration"),
        ("3", "energy"),
        ("4", "style"),
        ("5", "vibe"),
        ("6", "keys"),
        ("7", "drums"),
        ("8", "bass"),
        ("9", "texture"),
        ("t", "theme"),
        ("h", "guide"),
    )
    playback_pairs = (
        ("s", "start"),
        ("space", pause_label),
        ("x", "stop"),
        ("l", loop_label),
        ("[ ]", "volume"),
        (", .", "seek"),
        ("0", "restart"),
        ("f", "fav"),
        ("e", "export"),
        ("o", "play"),
        ("y", "rerun"),
        ("r", "refresh"),
    )
    lines = []
    for pairs in (option_pairs, playback_pairs):
        line = Text()
        for index, (key, label) in enumerate(pairs):
            if index:
                line.append("  ")
            line.append(key, style=theme.accent)
            line.append(f" {label}", style=theme.desc)
        lines.append(line)
    return _join_lines(lines)


def render_history(status: BackendStatus, theme: Theme | None = None) -> Text:
    theme = _resolve_theme(theme)
    text = Text()
    text.append("recent:\n", style=theme.label)
    if not status.recent_sessions:
        text.append("-", style=theme.desc)
    else:
        for index, entry in enumerate(status.recent_sessions[:5]):
            if index:
                text.append("\n")
            text.append(entry, style=theme.value)
    return text


def _enum_value(value) -> str:
    return value.value if hasattr(value, "value") else str(value)


def _record_minutes(record) -> int:
    return max(1, round(record.duration_seconds / 60))


def render_play_history_menu(records, theme: Theme | None = None) -> Text:
    theme = _resolve_theme(theme)
    lines = [Text("play a saved session — pick one:", style=theme.accent)]
    for index, record in enumerate(records, start=1):
        line = Text()
        line.append(f"{index} ", style=theme.accent)
        stamp = record.created_at[:16].replace("T", " ")
        line.append(f"{stamp}  ", style=theme.desc)
        line.append(
            f"{record.preset} · {record.focus} · {_record_minutes(record)}m",
            style=theme.value,
        )
        if record.favorite:
            line.append(" *", style=theme.accent)
        lines.append(line)
    lines.append(Text("number plays saved audio · esc cancels", style=theme.desc))
    return _join_lines(lines)


def render_rerun_menu(records, theme: Theme | None = None) -> Text:
    theme = _resolve_theme(theme)
    lines = [Text("rerun a previous session — pick one:", style=theme.accent)]
    for index, record in enumerate(records, start=1):
        line = Text()
        line.append(f"{index} ", style=theme.accent)
        stamp = record.created_at[:16].replace("T", " ")
        line.append(f"{stamp}  ", style=theme.desc)
        line.append(
            f"{record.preset} · {record.focus} · {_record_minutes(record)}m",
            style=theme.value,
        )
        if record.favorite:
            line.append(" *", style=theme.accent)
        lines.append(line)
    lines.append(Text("number picks · esc cancels", style=theme.desc))
    return _join_lines(lines)


def render_rerun_duration_menu(record, theme: Theme | None = None) -> Text:
    theme = _resolve_theme(theme)
    original = _record_minutes(record)
    recommended = next_longer_duration(original)
    lines = [
        Text(
            f"rerun {record.session_id[:8]} ({record.preset} · {original}m) at:",
            style=theme.accent,
        )
    ]
    for index, minutes in enumerate(DURATIONS, start=1):
        line = Text()
        line.append(f"{index} ", style=theme.accent)
        line.append(f"{minutes:>3} min", style=theme.value)
        if minutes == recommended:
            line.append("  ← longer rerun", style=theme.desc)
        elif minutes == original:
            line.append("  ← original", style=theme.desc)
        lines.append(line)
    lines.append(Text(
        f"enter picks {recommended} · number chooses · esc cancels", style=theme.desc
    ))
    return _join_lines(lines)
