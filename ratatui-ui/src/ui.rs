//! Rendering: panels, animated equalizer, progress/volume bars, modals.

use ratatui::{
    layout::{Alignment, Constraint, Layout, Rect},
    style::{Modifier, Style},
    text::{Line, Span},
    widgets::{Block, BorderType, Borders, Clear, Paragraph, Wrap},
    Frame,
};

use crate::app::{
    App, ClickTarget, HistoryAction, HitRegion, Modal, SettingField, ToastKind, VizMode, EQ_BARS,
    EXPORT_DEFAULT_DIR,
};
use crate::app::TransportAction;
use crate::theme::{Palette, VisPalette};

const EQ_RAMP: [char; 8] = ['▁', '▂', '▃', '▄', '▅', '▆', '▇', '█'];
const SPINNER: [char; 10] = ['⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏'];

const KEYBAR_SETUP: [(&str, &str); 12] = [
    ("s", "start"),
    ("space", "pause"),
    ("x", "stop"),
    ("i", "prompt"),
    ("v", "mode"),
    ("1", "focus"),
    ("p", "preset"),
    ("2", "duration"),
    ("3", "energy"),
    ("4", "style"),
    ("5", "vibe"),
    ("6", "master"),
];

const KEYBAR_PLAYBACK: [(&str, &str); 15] = [
    ("w", "viz"),
    ("t", "theme"),
    ("[ ]", "volume"),
    (", .", "seek"),
    ("0", "restart"),
    ("n", "next"),
    ("l", "loop"),
    ("f", "star"),
    ("e", "export"),
    ("o", "history"),
    ("y", "rerun"),
    ("g", "extend"),
    ("h", "guide"),
    ("q", "quit"),
    ("esc", "close"),
];

pub fn render(frame: &mut Frame, app: &mut App) {
    app.hit_map.clear();
    let area = frame.area();
    if area.width < 64 || area.height < 18 {
        render_too_small(frame, area);
        return;
    }
    if let Some(bg) = app.palette.bg {
        let backdrop = Block::new().style(Style::new().bg(bg));
        frame.render_widget(backdrop, area);
    }
    render_base(frame, app, area);
    if app.modal != Modal::None {
        render_modal(frame, app, area);
    }
}

fn push_hit(hit_map: &mut Vec<HitRegion>, rect: Rect, target: ClickTarget) {
    if rect.width > 0 && rect.height > 0 {
        hit_map.push(HitRegion { rect, target });
    }
}

fn render_base(frame: &mut Frame, app: &mut App, area: Rect) {
    let middle_constraints = [Constraint::Percentage(58), Constraint::Percentage(42)];
    if app.classic_chrome {
        let chunks = Layout::vertical([
            Constraint::Length(1), // header
            Constraint::Length(7), // now playing
            Constraint::Min(5),    // session | recent
            Constraint::Length(1), // toast line
            Constraint::Length(1), // transport strip
            Constraint::Length(2), // keybar
        ])
        .split(area);
        render_header(frame, app, chunks[0]);
        render_now_playing(frame, app, chunks[1]);
        let middle = Layout::horizontal(middle_constraints).split(chunks[2]);
        render_session(frame, app, middle[0]);
        render_recent(frame, app, middle[1]);
        render_toast_line(frame, app, chunks[3]);
        render_transport_strip(frame, app, chunks[4]);
        render_keybar(frame, app, chunks[5]);
        return;
    }
    let chunks = Layout::vertical([
        Constraint::Length(1), // header
        Constraint::Length(7), // now playing
        Constraint::Min(5),    // session | recent
        Constraint::Length(1), // toast line
        Constraint::Length(2), // keybar
    ])
    .split(area);

    render_header(frame, app, chunks[0]);
    render_now_playing(frame, app, chunks[1]);
    let middle = Layout::horizontal(middle_constraints).split(chunks[2]);
    render_session(frame, app, middle[0]);
    render_recent(frame, app, middle[1]);
    render_toast_line(frame, app, chunks[3]);
    render_keybar(frame, app, chunks[4]);
}

fn panel(title: &str, palette: Palette) -> Block<'static> {
    Block::new()
        .title(Line::from(Span::styled(
            format!(" {title} "),
            Style::new()
                .fg(palette.accent)
                .add_modifier(Modifier::BOLD),
        )))
        .borders(Borders::ALL)
        .border_type(BorderType::Rounded)
        .border_style(Style::new().fg(palette.label))
}

fn inner_rect(area: Rect) -> Rect {
    Rect {
        x: area.x + 1,
        y: area.y + 1,
        width: area.width.saturating_sub(2),
        height: area.height.saturating_sub(2),
    }
}

// ---------------------------------------------------------------- header

fn render_header(frame: &mut Frame, app: &mut App, area: Rect) {
    let palette = app.palette;
    if app.classic_chrome {
        if let Some(bg) = palette.panel_bg.or(palette.selected_bg) {
            let bar = Block::new().style(Style::new().bg(bg));
            frame.render_widget(bar, area);
        }
    }
    let skin_name = app.active_skin_name();
    let left = Paragraph::new(Line::from(vec![
        Span::styled(
            "♫ LOFI FOCUS",
            Style::new()
                .fg(palette.accent)
                .add_modifier(Modifier::BOLD),
        ),
        Span::styled(
            format!("  {skin_name}"),
            Style::new().fg(palette.desc),
        ),
    ]));
    frame.render_widget(left, area);
    if area.width > 14 {
        let name_w = (area.width - 14).min(skin_name.chars().count() as u16);
        push_hit(
            &mut app.hit_map,
            Rect::new(area.x + 14, area.y, name_w.max(1), 1),
            ClickTarget::OpenSkins,
        );
    }

    let generating = app.status.is_generating();
    let bg_generating = app.status.is_background_generating();
    let dot = if app.daemon_down {
        palette.error
    } else {
        palette.state_color(&app.status.state)
    };
    let mut right_spans = vec![Span::styled(
        format!("{} ", app.status.backend),
        Style::new().fg(palette.desc),
    )];
    if generating || bg_generating || app.busy {
        right_spans.push(Span::styled(
            format!("{} ", SPINNER[(app.now() * 10.0) as usize % SPINNER.len()]),
            Style::new().fg(palette.info),
        ));
    }
    right_spans.push(Span::styled("● ", Style::new().fg(dot)));
    right_spans.push(Span::styled(
        app.status.state.clone(),
        Style::new().fg(dot).add_modifier(Modifier::BOLD),
    ));
    if bg_generating {
        right_spans.push(Span::styled(
            " +next",
            Style::new().fg(palette.info),
        ));
    } else if app.status.queued_preset.is_some() {
        right_spans.push(Span::styled(
            " +queued",
            Style::new().fg(palette.ok),
        ));
    }
    let right =
        Paragraph::new(Line::from(right_spans)).alignment(Alignment::Right);
    frame.render_widget(right, area);
}

// ----------------------------------------------------------- now playing

fn render_now_playing(frame: &mut Frame, app: &mut App, area: Rect) {
    let palette = app.palette;
    let block = panel("now playing", palette);
    frame.render_widget(block, area);
    let inner = inner_rect(area);
    let rows = Layout::vertical([Constraint::Length(1); 5]).split(inner);

    frame.render_widget(track_line(app, rows[0].width as usize), rows[0]);
    push_hit(&mut app.hit_map, rows[0], ClickTarget::TrackToggle);

    frame.render_widget(Paragraph::new(eq_line(app, rows[1].width as usize)), rows[1]);
    push_hit(&mut app.hit_map, rows[1], ClickTarget::Visualizer);

    let (left_label, right_label, bar_w, frac) = progress_layout(app, rows[2].width as usize);
    frame.render_widget(
        Paragraph::new(progress_line_with(&left_label, &right_label, bar_w, frac, palette)),
        rows[2],
    );
    let bar_x = rows[2].x + left_label.chars().count() as u16 + 1;
    let bar_rect = rows[2].intersection(Rect {
        x: bar_x,
        y: rows[2].y,
        width: bar_w as u16,
        height: 1,
    });
    push_hit(&mut app.hit_map, bar_rect, ClickTarget::ProgressBar);

    frame.render_widget(Paragraph::new(info_line(app)), rows[3]);
    let vol_rect = rows[3].intersection(Rect {
        x: rows[3].x + 4,
        y: rows[3].y,
        width: 10,
        height: 1,
    });
    push_hit(&mut app.hit_map, vol_rect, ClickTarget::VolumeBar);
    let loop_label = if app.status.loop_enabled { "loop on" } else { "loop off" };
    let loop_len = loop_label.chars().count() as u16;
    let loop_rect = rows[3].intersection(Rect {
        x: rows[3].x + 23,
        y: rows[3].y,
        width: loop_len,
        height: 1,
    });
    push_hit(&mut app.hit_map, loop_rect, ClickTarget::LoopToggle);
    if matches!(app.status.state.as_str(), "playing" | "paused") {
        let viz_len = app.viz_mode.as_str().chars().count() as u16;
        let viz_rect = rows[3].intersection(Rect {
            x: rows[3].x + 23 + loop_len + 4,
            y: rows[3].y,
            width: viz_len,
            height: 1,
        });
        push_hit(&mut app.hit_map, viz_rect, ClickTarget::Visualizer);
    }

    render_message_or_queue_row(frame, app, rows[4]);
}

fn render_message_or_queue_row(frame: &mut Frame, app: &mut App, area: Rect) {
    let palette = app.palette;
    let width = area.width as usize;

    if app.status.is_background_generating() {
        let spinner = SPINNER[(app.now() * 10.0) as usize % SPINNER.len()];
        let pct = (app.status.generation_progress.clamp(0.0, 1.0) * 100.0).round() as u32;
        let bar_cells = 8usize;
        let filled = ((app.status.generation_progress.clamp(0.0, 1.0) * bar_cells as f64).round()
            as usize)
            .min(bar_cells);
        let cancel_text = " [cancel]";
        let bar_suffix = format!("  {}{}{:>3}%", "█".repeat(filled), "░".repeat(bar_cells - filled), pct);
        let fixed_w = 2 + 6 + bar_suffix.chars().count() + cancel_text.chars().count();
        let msg_budget = width.saturating_sub(fixed_w).max(6);
        let raw_msg = if app.status.generation_message.is_empty() {
            "generating"
        } else {
            app.status.generation_message.as_str()
        };
        let msg = truncate(raw_msg, msg_budget);

        let prefix_len = 2 + 6 + msg.chars().count() + bar_suffix.chars().count();
        let cancel_rect = area.intersection(Rect {
            x: area.x + prefix_len as u16 + 1,
            y: area.y,
            width: 8,
            height: 1,
        });
        push_hit(&mut app.hit_map, cancel_rect, ClickTarget::CancelGeneration);

        let line = Line::from(vec![
            Span::styled(format!("{spinner} "), Style::new().fg(palette.info)),
            Span::styled("next: ", Style::new().fg(palette.accent).add_modifier(Modifier::BOLD)),
            Span::styled(msg, Style::new().fg(palette.value)),
            Span::styled(
                format!("  {}", "█".repeat(filled)),
                Style::new().fg(palette.accent),
            ),
            Span::styled(
                "░".repeat(bar_cells - filled),
                Style::new().fg(palette.desc),
            ),
            Span::styled(format!(" {:>3}%", pct), Style::new().fg(palette.desc)),
            Span::styled(
                cancel_text.to_string(),
                Style::new().fg(if app.hover == Some(ClickTarget::CancelGeneration) {
                    palette.error
                } else {
                    palette.label
                }),
            ),
        ]);
        frame.render_widget(Paragraph::new(truncate_line(line, width)), area);
        return;
    }

    if let Some(preset) = app.status.queued_preset.as_deref() {
        push_hit(&mut app.hit_map, area, ClickTarget::PlayNext);
        let action_color = if app.hover == Some(ClickTarget::PlayNext) {
            palette.value
        } else {
            palette.accent
        };
        let line = Line::from(vec![
            Span::styled("✓ ", Style::new().fg(palette.ok)),
            Span::styled(
                format!("up next: {preset} — auto-plays next  "),
                Style::new().fg(palette.value),
            ),
            Span::styled(
                "[n play now]".to_string(),
                Style::new().fg(action_color).add_modifier(Modifier::BOLD),
            ),
        ]);
        frame.render_widget(Paragraph::new(truncate_line(line, width)), area);
        return;
    }

    if app.status.state != "error" {
        if let Some(err) = app.status.generation_error.as_deref() {
            let line = Line::from(Span::styled(
                truncate(&format!("✕ next failed: {err}"), width),
                Style::new().fg(palette.error),
            ));
            frame.render_widget(Paragraph::new(line), area);
            return;
        }
    }

    frame.render_widget(
        Paragraph::new(message_line(app)).wrap(Wrap { trim: false }),
        area,
    );
}

/// Scrolling-title helper: returns `text` when it fits `width`, otherwise a
/// window that scrolls at 4 chars/second through `text` plus a 6-space gap.
fn marquee_text(text: &str, width: usize, now: f64) -> String {
    let chars: Vec<char> = text.chars().collect();
    if width == 0 || chars.is_empty() {
        return String::new();
    }
    if chars.len() <= width {
        return text.to_string();
    }
    let gap = 6usize;
    let padded_len = chars.len() + gap;
    let offset = ((now * 4.0) as usize) % padded_len;
    let mut padded = chars.clone();
    padded.extend(std::iter::repeat(' ').take(gap));
    (0..width)
        .map(|i| padded[(offset + i) % padded_len])
        .collect()
}

/// Classic segmented clock: position and duration as background-filled
/// segments separated by a slash; `--:--` placeholders without a duration.
fn segmented_time_line(pos: f64, dur: f64, palette: Palette) -> Line<'static> {
    let pos_s = if dur > 0.0 {
        clock(pos)
    } else {
        "--:--".to_string()
    };
    let dur_s = if dur > 0.0 {
        clock(dur)
    } else {
        "--:--".to_string()
    };
    Line::from(vec![
        Span::styled(format!(" {pos_s} "), segment_style(palette)),
        Span::styled(" / ", Style::new().fg(palette.label)),
        Span::styled(format!(" {dur_s} "), segment_style(palette)),
    ])
}

fn segment_style(palette: Palette) -> Style {
    let mut style = Style::new().fg(palette.value);
    if let Some(bg) = palette.panel_bg.or(palette.selected_bg) {
        style = style.bg(bg);
    }
    style
}

fn track_line(app: &App, width: usize) -> Paragraph<'static> {
    let palette = app.palette;
    let pick = |items: &Vec<crate::api::OptionItem>, idx: usize| -> String {
        items
            .get(idx)
            .map(|item| item.value.clone())
            .unwrap_or_else(|| "?".to_string())
    };
    let preset = pick(&app.options.preset, app.sel.preset);
    let focus = pick(&app.options.focus, app.sel.focus);
    let duration = app
        .options
        .durations
        .get(app.sel.duration)
        .copied()
        .unwrap_or(0);
    if app.classic_chrome {
        let content = format!(
            "{preset} · {focus} · {duration} min · {}",
            app.vocal_mode.as_str()
        );
        let scrolled = marquee_text(&content, width.saturating_sub(2), app.now());
        return Paragraph::new(Line::from(vec![
            Span::styled(
                "♪ ",
                Style::new()
                    .fg(palette.accent)
                    .add_modifier(Modifier::BOLD),
            ),
            Span::styled(scrolled, Style::new().fg(palette.value)),
        ]));
    }
    Paragraph::new(Line::from(vec![
        Span::styled("♪ ", Style::new().fg(palette.accent)),
        Span::styled(
            preset,
            Style::new()
                .fg(palette.value)
                .add_modifier(Modifier::BOLD),
        ),
        Span::styled(" · ", Style::new().fg(palette.label)),
        Span::styled(focus, Style::new().fg(palette.value)),
        Span::styled(" · ", Style::new().fg(palette.label)),
        Span::styled(format!("{duration} min"), Style::new().fg(palette.value)),
        Span::styled(" · ", Style::new().fg(palette.label)),
        Span::styled(
            app.vocal_mode.as_str().to_string(),
            Style::new().fg(palette.desc),
        ),
    ]))
}

fn eq_line(app: &App, width: usize) -> Line<'static> {
    if app.viz_mode == VizMode::Oscilloscope
        && matches!(app.status.state.as_str(), "playing" | "paused")
    {
        return scope_line(
            &app.smooth_wave,
            width,
            app.palette,
            app.vis,
            app.status.state == "paused",
        );
    }
    let palette = app.palette;
    let vis = app.vis;
    let mut spans = Vec::with_capacity(width);
    for i in 0..width {
        let src = if width > EQ_BARS {
            i * EQ_BARS / width
        } else {
            i
        };
        let h = app.eq_height(src) as usize;
        let color = if app.status.state.as_str() == "paused" {
            palette.desc
        } else if app.eq_peak_height(src) as usize > h {
            vis.peak
        } else {
            // Bottom-to-top height map: stop 0 at the base, stop 15 at full height.
            vis.spectrum[h * 15 / 7]
        };
        spans.push(Span::styled(
            EQ_RAMP[h].to_string(),
            Style::new().fg(color),
        ));
    }
    Line::from(spans)
}

pub fn scope_line(
    samples: &[f64],
    width: usize,
    palette: Palette,
    vis: VisPalette,
    paused: bool,
) -> Line<'static> {
    const LEFT_DOTS: [u8; 4] = [0x01, 0x02, 0x04, 0x40];
    const RIGHT_DOTS: [u8; 4] = [0x08, 0x10, 0x20, 0x80];
    let mut spans = Vec::with_capacity(width);
    if width == 0 {
        return Line::from(spans);
    }
    let sample_at = |sub: usize| -> f64 {
        if samples.is_empty() {
            return 0.0;
        }
        let max_sub = (width * 2).saturating_sub(1).max(1);
        let pos = (sub as f64) * ((samples.len() - 1) as f64) / (max_sub as f64);
        let lo = pos.floor() as usize;
        let hi = (lo + 1).min(samples.len() - 1);
        let frac = pos - (lo as f64);
        (samples[lo] * (1.0 - frac) + samples[hi] * frac).clamp(-1.0, 1.0)
    };
    let row_for = |val: f64| -> usize {
        ((1.0 - val.clamp(-1.0, 1.0)) * 1.5).round().clamp(0.0, 3.0) as usize
    };
    let mut prev_row = row_for(sample_at(0));
    for col in 0..width {
        let s_left = sample_at(col * 2);
        let s_right = sample_at(col * 2 + 1);
        let r_left = row_for(s_left);
        let r_right = row_for(s_right);

        let mut bits: u8 = 0;
        for row in prev_row.min(r_left)..=prev_row.max(r_left) {
            bits |= LEFT_DOTS[row];
        }
        for row in r_left.min(r_right)..=r_left.max(r_right) {
            bits |= RIGHT_DOTS[row];
        }
        prev_row = r_right;

        let amp = s_left.abs().max(s_right.abs());
        let color = if paused {
            palette.desc
        } else {
            vis.scope[((amp * 5.0) as usize).min(4)]
        };
        let glyph = char::from_u32(0x2800 + bits as u32).unwrap_or('⠀');
        spans.push(Span::styled(
            glyph.to_string(),
            Style::new().fg(color).bg(vis.bg),
        ));
    }
    Line::from(spans)
}

pub fn clock(seconds: f64) -> String {
    let total = seconds.max(0.0) as u64;
    let hours = total / 3600;
    let minutes = (total % 3600) / 60;
    let secs = total % 60;
    if hours > 0 {
        format!("{hours}:{minutes:02}:{secs:02}")
    } else {
        format!("{minutes}:{secs:02}")
    }
}

fn progress_layout(app: &App, width: usize) -> (String, String, usize, f64) {
    let (frac, left_label, right_label) = if app.status.is_generating() {
        let frac = app.status.progress.clamp(0.0, 1.0);
        (
            frac,
            "gen".to_string(),
            format!("{:>3}%", (frac * 100.0).round() as u32),
        )
    } else if app.status.duration_seconds > 0.0 {
        let pos = app.display_position();
        let dur = app.status.duration_seconds;
        (
            (pos / dur).clamp(0.0, 1.0),
            clock(pos),
            clock(dur),
        )
    } else {
        (0.0, "--:--".to_string(), "--:--".to_string())
    };
    let bar_w = width.saturating_sub(16).max(6);
    (left_label, right_label, bar_w, frac)
}

fn progress_line_with(
    left_label: &str,
    right_label: &str,
    bar_w: usize,
    frac: f64,
    palette: Palette,
) -> Line<'static> {
    let filled = ((frac * bar_w as f64).round() as usize).min(bar_w);
    let empties = bar_w - filled;

    let mut spans = vec![Span::styled(
        format!("{left_label} "),
        Style::new().fg(palette.value),
    )];
    for _ in 0..filled {
        spans.push(Span::styled("█", Style::new().fg(palette.accent)));
    }
    if empties > 0 {
        spans.push(Span::styled("●", Style::new().fg(palette.info)));
        for _ in 1..empties {
            spans.push(Span::styled("░", Style::new().fg(palette.desc)));
        }
    }
    spans.push(Span::styled(
        format!(" {right_label}"),
        Style::new().fg(palette.desc),
    ));
    Line::from(spans)
}

fn info_line(app: &App) -> Line<'static> {
    let palette = app.palette;
    let vol = app.status.volume.clamp(0.0, 1.0);
    let cells = 10usize;
    let filled = (vol * cells as f64).round() as usize;

    let mut spans = vec![Span::styled("vol ", Style::new().fg(palette.desc))];
    for i in 0..cells {
        let (ch, color) = if i < filled {
            ("█", palette.value)
        } else {
            ("░", palette.desc)
        };
        spans.push(Span::styled(ch.to_string(), Style::new().fg(color)));
    }
    spans.push(Span::styled(
        format!(" {:>3}%    ", (vol * 100.0).round()),
        Style::new().fg(palette.desc),
    ));
    spans.push(Span::styled(
        if app.status.loop_enabled {
            "loop on"
        } else {
            "loop off"
        },
        Style::new().fg(if app.status.loop_enabled {
            palette.ok
        } else {
            palette.desc
        }),
    ));
    if matches!(app.status.state.as_str(), "playing" | "paused") {
        spans.push(Span::styled(
            format!("    {}", app.viz_mode.as_str()),
            Style::new().fg(palette.info),
        ));
    }
    if app.current_favorite() {
        spans.push(Span::styled(
            "    ★ favorited",
            Style::new().fg(palette.accent),
        ));
    }
    if app.status.chunk_count > 1 {
        spans.push(Span::styled(
            format!(
                "    chunk {}/{}",
                app.status.chunk_index.clamp(1, app.status.chunk_count),
                app.status.chunk_count
            ),
            Style::new().fg(palette.desc),
        ));
    }
    Line::from(spans)
}

fn message_line(app: &App) -> Line<'static> {
    let palette = app.palette;
    if app.status.state == "error" {
        return Line::from(Span::styled(
            format!("✕ {}", app.status.error.as_deref().unwrap_or("generation failed")),
            Style::new().fg(palette.error),
        ));
    }
    Line::from(Span::styled(
        app.status.message.clone(),
        Style::new().fg(palette.desc),
    ))
}

// --------------------------------------------------------------- session

fn render_session(frame: &mut Frame, app: &mut App, area: Rect) {
    let palette = app.palette;
    let block = panel("session", palette);
    frame.render_widget(block, area);
    let inner = inner_rect(area);
    let width = inner.width as usize;
    let hovered_field = app.hover_setting();
    let hover_target = app.hover;

    struct RowSpec {
        field: SettingField,
        label: &'static str,
        value: String,
        description: String,
    }

    let mut specs: Vec<RowSpec> = Vec::with_capacity(10);
    for (field, label, item_idx, items) in [
        (SettingField::Focus, "focus", app.sel.focus, &app.options.focus),
        (SettingField::Preset, "preset", app.sel.preset, &app.options.preset),
        (SettingField::Energy, "energy", app.sel.energy, &app.options.energy),
        (SettingField::Style, "style", app.sel.style, &app.options.style),
        (SettingField::Vibe, "vibe", app.sel.vibe, &app.options.vibe),
        (SettingField::Master, "master", app.sel.master, &app.options.master),
    ] {
        specs.push(RowSpec {
            field,
            label,
            value: items
                .get(item_idx)
                .map(|item| item.value.clone())
                .unwrap_or_default(),
            description: items
                .get(item_idx)
                .map(|item| item.description.clone())
                .unwrap_or_default(),
        });
    }
    specs.push(RowSpec {
        field: SettingField::Duration,
        label: "duration",
        value: format!(
            "{} minutes",
            app.options
                .durations
                .get(app.sel.duration)
                .copied()
                .unwrap_or(0)
        ),
        description: String::new(),
    });
    specs.push(RowSpec {
        field: SettingField::Prompt,
        label: "prompt",
        value: if app.prompt.is_empty() {
            "(auto from presets)".to_string()
        } else {
            app.prompt.clone()
        },
        description: String::new(),
    });
    specs.push(RowSpec {
        field: SettingField::VocalMode,
        label: "mode",
        value: app.vocal_mode.as_str().to_string(),
        description: if app.vocal_mode == crate::app::VocalMode::Instrumental {
            "avoid vocals".to_string()
        } else {
            "vocals allowed".to_string()
        },
    });
    if let Some(theme) = app.options.themes.get(app.theme_idx) {
        specs.push(RowSpec {
            field: SettingField::Theme,
            label: "theme",
            value: theme.name.clone(),
            description: theme.description.clone(),
        });
    }

    let max_rows = inner.height as usize;
    let mut rows: Vec<Line<'static>> = Vec::with_capacity(specs.len().min(max_rows));
    for (idx, spec) in specs.into_iter().take(max_rows).enumerate() {
        let row_rect = Rect {
            x: inner.x,
            y: inner.y + idx as u16,
            width: inner.width,
            height: 1,
        };
        push_hit(&mut app.hit_map, row_rect, ClickTarget::Setting(spec.field));

        let is_hovered = hovered_field == Some(spec.field);
        if spec.field == SettingField::Prompt && app.editing {
            let prompt_label =
                Span::styled(format!("{:<9}", "prompt"), Style::new().fg(palette.accent));
            let mut spans = vec![prompt_label];
            spans.extend(input_spans(&app.prompt_draft, app.cursor, palette));
            rows.push(Line::from(spans));
            continue;
        }

        if spec.field != SettingField::Prompt && is_hovered {
            let val_len = spec.value.chars().count() as u16;
            let prev_rect = row_rect.intersection(Rect {
                x: row_rect.x + 9,
                y: row_rect.y,
                width: 2,
                height: 1,
            });
            let next_rect = row_rect.intersection(Rect {
                x: row_rect.x + 11 + val_len,
                y: row_rect.y,
                width: 2,
                height: 1,
            });
            push_hit(&mut app.hit_map, prev_rect, ClickTarget::SettingPrev(spec.field));
            push_hit(&mut app.hit_map, next_rect, ClickTarget::SettingNext(spec.field));
        }

        rows.push(kvp_line(
            spec.label,
            &spec.value,
            &spec.description,
            palette,
            width,
            is_hovered && spec.field != SettingField::Prompt,
            hover_target == Some(ClickTarget::SettingPrev(spec.field)),
            hover_target == Some(ClickTarget::SettingNext(spec.field)),
            is_hovered && spec.field == SettingField::Prompt,
        ));
    }

    frame.render_widget(Paragraph::new(rows), inner);
}

#[allow(clippy::too_many_arguments)]
fn kvp_line(
    label: &str,
    value: &str,
    description: &str,
    palette: Palette,
    width: usize,
    show_stepper: bool,
    prev_hot: bool,
    next_hot: bool,
    prompt_hovered: bool,
) -> Line<'static> {
    let label_style = if show_stepper || prompt_hovered {
        Style::new().fg(palette.accent).add_modifier(Modifier::BOLD)
    } else {
        Style::new().fg(palette.desc)
    };
    let value_style = if show_stepper || prompt_hovered {
        Style::new().fg(palette.value).add_modifier(Modifier::BOLD)
    } else {
        Style::new().fg(palette.value)
    };
    let mut spans = vec![Span::styled(format!("{label:<9}"), label_style)];
    let mut used = 9 + value.chars().count();
    if show_stepper {
        spans.push(Span::styled(
            "‹ ",
            Style::new()
                .fg(if prev_hot { palette.value } else { palette.accent })
                .add_modifier(Modifier::BOLD),
        ));
        spans.push(Span::styled(value.to_string(), value_style));
        spans.push(Span::styled(
            " ›",
            Style::new()
                .fg(if next_hot { palette.value } else { palette.accent })
                .add_modifier(Modifier::BOLD),
        ));
        used += 4;
    } else {
        spans.push(Span::styled(value.to_string(), value_style));
    }
    let desc_budget = width.saturating_sub(used + 3);
    if !description.is_empty() && desc_budget > 1 {
        spans.push(Span::styled(
            format!(" — {}", truncate(description, desc_budget.saturating_sub(3))),
            Style::new().fg(palette.desc),
        ));
    }
    Line::from(spans)
}

fn input_spans(draft: &str, cursor: usize, palette: Palette) -> Vec<Span<'static>> {
    let chars: Vec<char> = draft.chars().collect();
    let cursor = cursor.min(chars.len());
    let before: String = chars[..cursor].iter().collect();
    let after: String = chars[cursor..].iter().collect();
    let mut spans = vec![
        Span::styled(before, Style::new().fg(palette.value)),
        Span::styled(
            "▏",
            Style::new()
                .fg(palette.accent)
                .add_modifier(Modifier::REVERSED),
        ),
        Span::styled(after, Style::new().fg(palette.value)),
    ];
    if cursor == chars.len() {
        // keep a visible block at end-of-text
        spans[1] = Span::styled(
            " ",
            Style::new()
                .fg(palette.accent)
                .add_modifier(Modifier::REVERSED),
        );
    }
    spans
}

// ---------------------------------------------------------------- recent

fn render_recent(frame: &mut Frame, app: &mut App, area: Rect) {
    let palette = app.palette;
    let block = panel("recent", palette);
    frame.render_widget(block, area);
    let inner = inner_rect(area);
    let height = inner.height as usize;

    let mut rows: Vec<Line<'static>> = Vec::new();
    for (idx, record) in app.records.iter().take(height).enumerate() {
        let row_rect = Rect {
            x: inner.x,
            y: inner.y + idx as u16,
            width: inner.width,
            height: 1,
        };
        push_hit(&mut app.hit_map, row_rect, ClickTarget::RecentSession(idx));
        let hovered = app.hover == Some(ClickTarget::RecentSession(idx));

        let active = app
            .status
            .active_session_id
            .as_deref()
            .is_some_and(|id| id == record.session_id);
        let marker = if active {
            "▶ "
        } else if hovered {
            "▸ "
        } else {
            "  "
        };
        let star = if record.favorite { "★ " } else { "  " };
        let id_style = if hovered {
            Style::new().fg(palette.accent).add_modifier(Modifier::BOLD)
        } else {
            Style::new().fg(palette.value)
        };
        rows.push(Line::from(vec![
            Span::styled(
                marker.to_string(),
                Style::new().fg(if active {
                    palette.ok
                } else if hovered {
                    palette.accent
                } else {
                    palette.desc
                }),
            ),
            Span::styled(
                star.to_string(),
                Style::new().fg(if record.favorite {
                    palette.accent
                } else {
                    palette.desc
                }),
            ),
            Span::styled(record.short_id(), id_style),
            Span::styled(
                format!(" {} · {}m", record.preset, record.minutes()),
                Style::new().fg(if hovered { palette.value } else { palette.desc }),
            ),
        ]));
    }
    if rows.is_empty() {
        for label in app.status.recent_sessions.iter().take(height) {
            rows.push(Line::from(Span::styled(
                label.clone(),
                Style::new().fg(palette.desc),
            )));
        }
    }
    if rows.is_empty() {
        rows.push(Line::from(Span::styled(
            "(no sessions yet)",
            Style::new().fg(palette.desc),
        )));
    }
    frame.render_widget(Paragraph::new(rows), inner);
}

// ---------------------------------------------------------- toast + keys

fn render_toast_line(frame: &mut Frame, app: &App, area: Rect) {
    let palette = app.palette;
    let Some(toast) = app.toasts.last() else {
        return;
    };
    let (glyph, color) = match toast.kind {
        ToastKind::Info => ("ℹ", palette.info),
        ToastKind::Ok => ("✓", palette.ok),
        ToastKind::Err => ("✕", palette.error),
    };
    let line = Line::from(vec![
        Span::styled(format!("{glyph} "), Style::new().fg(color)),
        Span::styled(truncate(&toast.msg, area.width as usize), Style::new().fg(color)),
    ]);
    frame.render_widget(Paragraph::new(line), area);
}

const TRANSPORT_BUTTONS: [(&str, TransportAction); 6] = [
    (" |< ", TransportAction::Restart),
    (" >  ", TransportAction::Play),
    (" || ", TransportAction::Pause),
    (" [] ", TransportAction::Stop),
    (" >| ", TransportAction::Next),
    (" ^  ", TransportAction::Export),
];

/// Classic Winamp transport strip: segmented clock, six clickable buttons,
/// and the 48 kHz / STEREO pills. Rendered only when classic chrome is on.
fn render_transport_strip(frame: &mut Frame, app: &mut App, area: Rect) {
    let palette = app.palette;
    let mut spans: Vec<Span<'static>> = Vec::new();
    let mut col = area.x;
    let right_edge = area.x + area.width;

    let clock_line =
        segmented_time_line(app.display_position(), app.status.duration_seconds, palette);
    for span in clock_line.spans.iter() {
        col += span.content.chars().count() as u16;
        spans.push(span.clone());
    }
    spans.push(Span::styled("   ", Style::new()));
    col += 3;

    for (label, action) in TRANSPORT_BUTTONS {
        let text = format!("[{label}]");
        let hovered = app.hover == Some(ClickTarget::Transport(action));
        let style = if hovered {
            Style::new()
                .fg(palette.value)
                .add_modifier(Modifier::BOLD)
        } else {
            Style::new().fg(palette.accent)
        };
        // Buttons render as 7-char cells ("[ xx ] "): the hit rect covers the
        // whole cell, so glyph columns and click targets cannot drift apart.
        let cell_width = text.chars().count() as u16 + 1;
        if col < right_edge {
            push_hit(
                &mut app.hit_map,
                Rect {
                    x: col,
                    y: area.y,
                    width: cell_width,
                    height: 1,
                },
                ClickTarget::Transport(action),
            );
        }
        spans.push(Span::styled(format!("{text} "), style));
        col += cell_width;
    }

    let pill = |s: &str| -> Span<'static> {
        let mut style = Style::new().fg(palette.label);
        if let Some(bg) = palette.panel_bg.or(palette.selected_bg) {
            style = style.bg(bg);
        }
        Span::styled(format!(" {s} "), style)
    };
    spans.push(Span::styled("   ", Style::new()));
    spans.push(pill("48 kHz"));
    spans.push(pill("STEREO"));

    frame.render_widget(
        Paragraph::new(truncate_line(Line::from(spans), area.width as usize)),
        area,
    );
}

fn render_keybar(frame: &mut Frame, app: &mut App, area: Rect) {
    let rows = Layout::vertical([Constraint::Length(1); 2]).split(area);
    render_keybar_row(frame, app, rows[0], &KEYBAR_SETUP);
    render_keybar_row(frame, app, rows[1], &KEYBAR_PLAYBACK);
}

fn key_action_char(key: &str) -> Option<char> {
    if key == "space" {
        return Some(' ');
    }
    let mut chars = key.chars();
    match (chars.next(), chars.next()) {
        (Some(ch), None) => Some(ch),
        _ => None,
    }
}

fn render_keybar_row(
    frame: &mut Frame,
    app: &mut App,
    area: Rect,
    pairs: &[(&str, &str)],
) {
    let palette = app.palette;
    let mut spans: Vec<Span<'static>> = Vec::new();
    let mut col = area.x;
    let right_edge = area.x + area.width;

    for (i, (key, label)) in pairs.iter().enumerate() {
        if i > 0 {
            col += 3;
            spans.push(Span::styled(" · ", Style::new().fg(palette.label)));
        }
        let action = key_action_char(key);
        let pill_w = (key.chars().count() + 1 + label.chars().count()) as u16;
        if let Some(ch) = action {
            if col < right_edge {
                push_hit(
                    &mut app.hit_map,
                    Rect {
                        x: col,
                        y: area.y,
                        width: pill_w.min(right_edge - col),
                        height: 1,
                    },
                    ClickTarget::KeyAction(ch),
                );
            }
        }
        let hovered = action.is_some_and(|ch| app.hover == Some(ClickTarget::KeyAction(ch)));
        spans.push(Span::styled(
            (*key).to_string(),
            Style::new()
                .fg(if hovered { palette.value } else { palette.accent })
                .add_modifier(Modifier::BOLD),
        ));
        spans.push(Span::styled(
            format!(" {label}"),
            Style::new().fg(if hovered { palette.accent } else { palette.desc }),
        ));
        col += pill_w;
    }

    frame.render_widget(
        Paragraph::new(truncate_line(Line::from(spans), area.width as usize)),
        area,
    );
}

// ---------------------------------------------------------------- modals

fn render_modal(frame: &mut Frame, app: &mut App, area: Rect) {
    let palette = app.palette;
    let (title, lines, hint) = match app.modal {
        Modal::Guide { scroll } => {
            let lines = guide_lines(app);
            let visible = window(&lines, scroll, area.height as usize);
            (
                "option guide".to_string(),
                visible,
                "↑/↓ scroll · click outside close".to_string(),
            )
        }
        Modal::History { action } => (
            match action {
                HistoryAction::Play => "play a saved session",
                HistoryAction::Rerun => "rerun a saved session",
                HistoryAction::Extend => "extend a saved clip",
            }
            .to_string(),
            history_lines(app, action),
            "click or number picks · esc cancels".to_string(),
        ),
        Modal::DurationPicker { record, extend } => (
            if extend {
                "extend clip duration"
            } else {
                "rerun duration"
            }
            .to_string(),
            duration_picker_lines(app, record, extend),
            "click or number chooses · enter = longer · esc cancels".to_string(),
        ),
        Modal::Export => (
            "export session".to_string(),
            export_lines(app),
            "enter exports · esc cancels".to_string(),
        ),
        Modal::Skins { idx, scroll } => {
            let lines = skin_lines(app, idx);
            let visible = window(&lines, scroll, area.height as usize);
            let hint = if app.skin_searching {
                "↑/↓ browse · enter installs · esc back to skins".to_string()
            } else if app.skin_importing {
                "enter imports the .wsz · esc cancels".to_string()
            } else {
                "↑/↓ browse · enter applies · s searches the museum · i imports · esc closes"
                    .to_string()
            };
            ("skins".to_string(), visible, hint)
        }
        Modal::None => return,
    };

    let width = (area.width.saturating_sub(4)).min(90).max(40);
    let height = ((lines.len() + 4) as u16)
        .min(area.height.saturating_sub(2))
        .max(8);
    let modal_area = Rect {
        x: area.x + (area.width - width) / 2,
        y: area.y + (area.height - height) / 2,
        width,
        height,
    };
    push_hit(&mut app.hit_map, area, ClickTarget::ModalBackdrop);
    push_hit(&mut app.hit_map, modal_area, ClickTarget::ModalBody);
    frame.render_widget(Clear, modal_area);

    let block = Block::new()
        .title(Line::from(Span::styled(
            format!(" {title} "),
            Style::new()
                .fg(palette.accent)
                .add_modifier(Modifier::BOLD),
        )))
        .borders(Borders::ALL)
        .border_type(BorderType::Rounded)
        .border_style(Style::new().fg(palette.accent));
    frame.render_widget(block, modal_area);

    let inner = inner_rect(modal_area);
    let body_height = inner.height.saturating_sub(1) as usize;
    match app.modal {
        Modal::History { .. } => {
            let visible_count = app.records.len().min(9).min(body_height);
            for idx in 0..visible_count {
                push_hit(
                    &mut app.hit_map,
                    Rect {
                        x: inner.x,
                        y: inner.y + idx as u16,
                        width: inner.width,
                        height: 1,
                    },
                    ClickTarget::ModalHistoryRow(idx),
                );
            }
        }
        Modal::DurationPicker { .. } => {
            for (idx, &minutes) in app.options.durations.iter().enumerate() {
                let row = idx + 2;
                if row < body_height {
                    push_hit(
                        &mut app.hit_map,
                        Rect {
                            x: inner.x,
                            y: inner.y + row as u16,
                            width: inner.width,
                            height: 1,
                        },
                        ClickTarget::ModalRerunDuration(minutes),
                    );
                }
            }
        }
        Modal::Skins { scroll, .. } => {
            if app.skin_searching {
                let visible_count = app
                    .skin_search_results
                    .len()
                    .min(body_height.saturating_sub(2));
                for row in 0..visible_count {
                    push_hit(
                        &mut app.hit_map,
                        Rect {
                            x: inner.x,
                            y: inner.y + 1 + row as u16,
                            width: inner.width,
                            height: 1,
                        },
                        ClickTarget::ModalSkinSearchRow(scroll + row),
                    );
                }
            } else if !app.skin_importing {
                let visible_count = app.skins.len().min(body_height);
                for row in 0..visible_count {
                    push_hit(
                        &mut app.hit_map,
                        Rect {
                            x: inner.x,
                            y: inner.y + row as u16,
                            width: inner.width,
                            height: 1,
                        },
                        ClickTarget::ModalSkinRow(scroll + row),
                    );
                }
            }
        }
        _ => {}
    }
    let body: Vec<Line<'static>> = lines.into_iter().take(body_height).collect();
    frame.render_widget(Paragraph::new(body).wrap(Wrap { trim: false }), inner);

    let hint_area = Rect {
        x: inner.x,
        y: inner.y + body_height as u16,
        width: inner.width,
        height: 1,
    };
    frame.render_widget(
        Paragraph::new(Line::from(Span::styled(
            truncate(&hint, hint_area.width as usize),
            Style::new().fg(palette.desc),
        ))),
        hint_area,
    );
}

fn guide_lines(app: &App) -> Vec<Line<'static>> {
    let palette = app.palette;
    let mut lines: Vec<Line<'static>> = Vec::new();
    let section = |title: &str, lines: &mut Vec<Line<'static>>| {
        lines.push(Line::from(Span::styled(
            format!("{title}:"),
            Style::new()
                .fg(palette.accent)
                .add_modifier(Modifier::BOLD),
        )));
    };
    let item = |value: &str, description: &str, lines: &mut Vec<Line<'static>>| {
        lines.push(Line::from(vec![
            Span::styled("  ", Style::new().fg(palette.desc)),
            Span::styled(value.to_string(), Style::new().fg(palette.value)),
            Span::styled(
                format!(" — {description}"),
                Style::new().fg(palette.desc),
            ),
        ]));
    };

    section("focus", &mut lines);
    for option in &app.options.focus {
        item(&option.value, &option.description, &mut lines);
    }
    lines.push(Line::from(""));
    section("music presets", &mut lines);
    for option in &app.options.preset {
        item(&option.value, &option.description, &mut lines);
    }
    lines.push(Line::from(""));
    section("energy", &mut lines);
    for option in &app.options.energy {
        item(&option.value, &option.description, &mut lines);
    }
    lines.push(Line::from(""));
    section("style", &mut lines);
    for option in &app.options.style {
        item(&option.value, &option.description, &mut lines);
    }
    lines.push(Line::from(""));
    section("vibe (5 cycles)", &mut lines);
    for option in &app.options.vibe {
        item(&option.value, &option.description, &mut lines);
    }
    lines.push(Line::from(""));
    section("mastering (6 cycles)", &mut lines);
    for option in &app.options.master {
        item(&option.value, &option.description, &mut lines);
    }
    lines.push(Line::from(""));
    section("themes (t cycles)", &mut lines);
    for theme in &app.options.themes {
        item(&theme.name, &theme.description, &mut lines);
    }
    lines.push(Line::from(""));
    lines.push(Line::from(Span::styled(
        format!("default export dir: {EXPORT_DEFAULT_DIR}"),
        Style::new().fg(palette.desc),
    )));
    lines
}

fn history_lines(app: &App, action: HistoryAction) -> Vec<Line<'static>> {
    let palette = app.palette;
    let verb = match action {
        HistoryAction::Play => "play",
        HistoryAction::Rerun => "rerun",
        HistoryAction::Extend => "extend",
    };
    let mut lines: Vec<Line<'static>> = Vec::new();
    if app.records.is_empty() {
        lines.push(Line::from(Span::styled(
            "(no sessions yet)",
            Style::new().fg(palette.desc),
        )));
        return lines;
    }
    for (idx, record) in app.records.iter().enumerate().take(9) {
        let star = if record.favorite { " ★" } else { "" };
        lines.push(Line::from(vec![
            Span::styled(
                format!("{:<2}", idx + 1),
                Style::new()
                    .fg(palette.accent)
                    .add_modifier(Modifier::BOLD),
            ),
            Span::styled(
                format!("{}  ", record.date()),
                Style::new().fg(palette.desc),
            ),
            Span::styled(record.short_id(), Style::new().fg(palette.value)),
            Span::styled(
                format!(
                    "  {} · {} · {}m{}  [{}]",
                    record.preset,
                    record.focus,
                    record.minutes(),
                    star,
                    verb
                ),
                Style::new().fg(palette.desc),
            ),
        ]));
    }
    lines
}

fn duration_picker_lines(app: &App, record: usize, extend: bool) -> Vec<Line<'static>> {
    let palette = app.palette;
    let mut lines: Vec<Line<'static>> = Vec::new();
    let Some(record_item) = app.records.get(record) else {
        return lines;
    };
    let original = record_item.minutes();
    lines.push(Line::from(vec![
        Span::styled(record_item.short_id(), Style::new().fg(palette.value)),
        Span::styled(
            format!("  {} · {}m original", record_item.preset, original),
            Style::new().fg(palette.desc),
        ),
    ]));
    lines.push(Line::from(""));
    for (idx, duration) in app.options.durations.iter().enumerate() {
        let minutes = *duration as i64;
        let marker = if extend {
            if minutes > original {
                "  ← extend to this length"
            } else if minutes == original {
                "  (current length)"
            } else {
                "  (shorter)"
            }
        } else if minutes == original {
            "  ← original"
        } else if minutes > original {
            "  ← longer rerun"
        } else {
            ""
        };
        let value_color = if extend && minutes <= original {
            palette.desc
        } else {
            palette.value
        };
        lines.push(Line::from(vec![
            Span::styled(
                format!("{:<2}", idx + 1),
                Style::new()
                    .fg(palette.accent)
                    .add_modifier(Modifier::BOLD),
            ),
            Span::styled(
                format!("{minutes:>3} min{marker}"),
                Style::new().fg(value_color),
            ),
        ]));
    }
    lines
}

fn skin_lines(app: &App, idx: usize) -> Vec<Line<'static>> {
    let palette = app.palette;
    if app.skin_importing {
        let mut spans = vec![Span::styled("> ", Style::new().fg(palette.accent))];
        spans.extend(input_spans(&app.skin_import_draft, app.skin_import_cursor, palette));
        return vec![
            Line::from(spans),
            Line::from(Span::styled(
                "type the full path to a .wsz file, then enter",
                Style::new().fg(palette.desc),
            )),
        ];
    }
    if app.skin_searching {
        let mut header = vec![Span::styled("> ", Style::new().fg(palette.accent))];
        header.extend(input_spans(&app.skin_search_query, app.skin_search_cursor, palette));
        let mut lines = vec![Line::from(header)];
        if app.skin_search_results.is_empty() {
            lines.push(Line::from(Span::styled(
                if app.skin_searched_query.is_empty() {
                    "type a skin name, then enter — searches the Webamp museum"
                } else {
                    "no museum results for that query"
                },
                Style::new().fg(palette.desc),
            )));
            return lines;
        }
        for (row, hit) in app.skin_search_results.iter().enumerate() {
            let selected = row == idx;
            let swatch = hit
                .average_color
                .as_deref()
                .map(crate::theme::parse_color)
                .unwrap_or(palette.label);
            let mut spans = vec![
                Span::styled(
                    if selected { "❯ " } else { "  " },
                    Style::new().fg(palette.accent).add_modifier(Modifier::BOLD),
                ),
                Span::styled("█ ", Style::new().fg(swatch)),
                Span::styled(
                    hit.name.clone(),
                    if selected {
                        Style::new().fg(palette.value).add_modifier(Modifier::BOLD)
                    } else {
                        Style::new().fg(palette.value)
                    },
                ),
            ];
            if hit.installed {
                spans.push(Span::styled(" ✓installed", Style::new().fg(palette.ok)));
            }
            lines.push(Line::from(spans));
        }
        lines.push(Line::from(Span::styled(
            "enter installs the highlighted skin",
            Style::new().fg(palette.desc),
        )));
        return lines;
    }
    if app.skins.is_empty() {
        return vec![Line::from(Span::styled(
            "no skins yet — press i to import a .wsz",
            Style::new().fg(palette.desc),
        ))];
    }
    app.skins
        .iter()
        .enumerate()
        .map(|(row, skin)| {
            let selected = row == idx;
            let active = skin.id == app.active_skin_id;
            let mut spans = vec![
                Span::styled(
                    if selected { "❯ " } else { "  " },
                    Style::new()
                        .fg(palette.accent)
                        .add_modifier(Modifier::BOLD),
                ),
                Span::styled(
                    "█ ",
                    Style::new().fg(crate::theme::parse_color(&skin.palette.accent)),
                ),
                Span::styled(
                    skin.name.clone(),
                    if active {
                        Style::new()
                            .fg(palette.ok)
                            .add_modifier(Modifier::BOLD)
                    } else {
                        Style::new().fg(palette.value)
                    },
                ),
            ];
            if active {
                spans.push(Span::styled(" ✓", Style::new().fg(palette.ok)));
            }
            spans.push(Span::styled(
                format!("  [{}]", skin.source),
                Style::new().fg(palette.desc),
            ));
            Line::from(spans)
        })
        .collect()
}

fn export_lines(app: &App) -> Vec<Line<'static>> {
    let palette = app.palette;
    vec![
        Line::from(Span::styled(
            "Copy the current session's audio + metadata to:",
            Style::new().fg(palette.desc),
        )),
        Line::from(""),
        Line::from(vec![Span::styled(
            "dir  ",
            Style::new().fg(palette.desc),
        )]
        .into_iter()
        .chain(input_spans(&app.export_draft, app.export_cursor, palette))
        .collect::<Vec<_>>()),
        Line::from(""),
        Line::from(Span::styled(
            "~ expands to your home directory",
            Style::new().fg(palette.desc),
        )),
    ]
}

// ------------------------------------------------------------- utilities

fn window(lines: &[Line<'static>], scroll: usize, height: usize) -> Vec<Line<'static>> {
    let scroll = scroll.min(lines.len().saturating_sub(1));
    lines
        .iter()
        .skip(scroll)
        .take(height.saturating_sub(1))
        .cloned()
        .collect()
}

pub fn truncate(text: &str, width: usize) -> String {
    if text.chars().count() <= width {
        return text.to_string();
    }
    if width == 0 {
        return String::new();
    }
    let cut: String = text.chars().take(width.saturating_sub(1)).collect();
    format!("{cut}…")
}

fn truncate_line(line: Line<'static>, width: usize) -> Line<'static> {
    let total: usize = line.spans.iter().map(|s| s.content.chars().count()).sum();
    if total <= width {
        return line;
    }
    let mut out: Vec<Span<'static>> = Vec::new();
    let mut used = 0;
    for span in line.spans {
        let len = span.content.chars().count();
        if used + len <= width {
            used += len;
            out.push(span);
        } else {
            let take = width.saturating_sub(used);
            if take > 0 {
                let text: String = span.content.chars().take(take.saturating_sub(1)).collect();
                out.push(Span::styled(
                    format!("{text}…"),
                    span.style,
                ));
            }
            break;
        }
    }
    Line::from(out)
}

fn render_too_small(frame: &mut Frame, area: Rect) {
    let palette = Palette::fallback();
    let text = format!(
        "terminal too small — need at least 64×18 (now {}×{})\nq quits",
        area.width, area.height
    );
    let paragraph = Paragraph::new(text)
        .alignment(Alignment::Center)
        .style(Style::new().fg(palette.desc));
    frame.render_widget(paragraph, area);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn clock_formats() {
        assert_eq!(clock(0.0), "0:00");
        assert_eq!(clock(65.0), "1:05");
        assert_eq!(clock(59.9), "0:59");
        assert_eq!(clock(3661.0), "1:01:01");
        assert_eq!(clock(-5.0), "0:00");
    }

    #[test]
    fn truncate_adds_ellipsis() {
        assert_eq!(truncate("hello", 10), "hello");
        assert_eq!(truncate("hello", 5), "hello");
        assert_eq!(truncate("hello", 4), "hel…");
        assert_eq!(truncate("hello", 0), "");
    }

    #[test]
    fn truncate_line_respects_width() {
        let line = Line::from(vec![
            Span::raw("aaaa"),
            Span::raw("bbbb"),
            Span::raw("cccc"),
        ]);
        let cut = truncate_line(line, 7);
        let total: usize = cut.spans.iter().map(|s| s.content.chars().count()).sum();
        assert_eq!(total, 7);
    }

    #[test]
    fn window_clamps_scroll() {
        let lines: Vec<Line<'static>> = (0..5).map(|i| Line::from(format!("line {i}"))).collect();
        let view = window(&lines, 999, 3);
        // clamped scroll shows the last lines; height-1 rows because the hint takes one
        assert_eq!(view.len(), 1);
        assert_eq!(view[0].spans[0].content, "line 4");
        let view = window(&lines, 0, 3);
        assert_eq!(view.len(), 2);
        assert_eq!(view[0].spans[0].content, "line 0");
    }

    #[test]
    fn scope_line_renders_braille_chars_matching_width() {
        let palette = Palette::fallback();
        let vis = VisPalette::fallback();
        for samples in [
            vec![0.0; 16],
            vec![0.0, 0.9, -0.8, 0.3, -0.2, 0.5],
        ] {
            let line = scope_line(&samples, 20, palette, vis, false);
            let rendered: String = line.spans.iter().map(|s| s.content.as_ref()).collect();
            assert_eq!(rendered.chars().count(), 20);
            assert!(rendered.chars().all(|c| ('\u{2800}'..='\u{28FF}').contains(&c)));
        }
    }

    #[test]
    fn scope_line_paints_amp_mapped_scope_colors_on_vis_bg() {
        let palette = Palette::fallback();
        let vis = VisPalette::fallback();
        // Loud column (amp 0.9) → top scope stop; quiet column (amp ≈0.19) → first stop.
        let line = scope_line(&[0.9, -0.9, 0.1, 0.0], 4, palette, vis, false);
        assert_eq!(
            line.spans[0].style.fg,
            Some(ratatui::style::Color::Rgb(0, 128, 255))
        );
        assert_eq!(line.spans[2].style.fg, Some(ratatui::style::Color::Rgb(0, 255, 0)));
        assert!(line
            .spans
            .iter()
            .all(|s| s.style.bg == Some(ratatui::style::Color::Rgb(0x12, 0x12, 0x18))));
        let paused = scope_line(&[0.9, 0.0], 2, palette, vis, true);
        assert_eq!(paused.spans[0].style.fg, Some(palette.desc));
    }

    /// 16 visually distinct spectrum stops: Rgb(0x10 + i*0x0e, 0, 0).
    fn gradient_vis() -> VisPalette {
        let spectrum: Vec<String> = (0..16)
            .map(|i| format!("#{:02x}0000", 0x10 + i * 0x0e))
            .collect();
        VisPalette::from_spec(&crate::api::VisSpec {
            bg: "#121218".to_string(),
            peak: "#ffffff".to_string(),
            spectrum,
            scope: vec![],
        })
    }

    fn gradient_stop(i: usize) -> ratatui::style::Color {
        ratatui::style::Color::Rgb((0x10 + i * 0x0e) as u8, 0, 0)
    }

    #[test]
    fn eq_line_paints_height_mapped_spectrum_gradient_and_peak_caps() {
        let mut app = crate::app::tests::test_app();
        app.vis = gradient_vis();
        app.status.state = "playing".to_string();
        app.apply_meter(crate::api::AudioMeter {
            active: true,
            bands: vec![0.5; 32],
            wave: vec![],
            rms: 0.0,
            peak: 0.5,
        });
        // Bar heights: col0 h=7 (at peak → gradient top), col1 h=0 (bottom stop),
        // col2 h=4 at peak (mid stop), col3 h=4 under a 7 peak (cap color).
        app.smooth_bands[0] = 1.0;
        app.smooth_bands[1] = 0.0;
        app.smooth_bands[2] = 0.5;
        app.smooth_bands[3] = 0.5;
        app.eq_peaks[0] = 1.0;
        app.eq_peaks[1] = 0.0;
        app.eq_peaks[2] = 0.5;
        app.eq_peaks[3] = 1.0;
        let line = eq_line(&app, 4);
        assert_eq!(line.spans[0].style.fg, Some(gradient_stop(15)));
        assert_eq!(line.spans[1].style.fg, Some(gradient_stop(0)));
        assert_eq!(line.spans[2].style.fg, Some(gradient_stop(8)));
        assert_eq!(line.spans[3].style.fg, Some(app.vis.peak));
    }

    fn app_skin(id: &str, name: &str, source: &str) -> crate::api::SkinEntry {
        crate::api::SkinEntry {
            id: id.to_string(),
            name: name.to_string(),
            source: source.to_string(),
            ..Default::default()
        }
    }

    fn line_text(line: &Line) -> String {
        line.spans
            .iter()
            .map(|s| s.content.as_ref())
            .collect::<String>()
    }

    #[test]
    fn skin_lines_show_rows_badges_and_selection() {
        let mut app = crate::app::tests::test_app();
        app.skins = vec![
            app_skin("wsz:a", "Alpha", "local"),
            app_skin("builtin:classic", "classic", "builtin"),
        ];
        let lines = skin_lines(&app, 1);
        assert_eq!(lines.len(), 2);
        let first = line_text(&lines[0]);
        let second = line_text(&lines[1]);
        assert!(first.contains("Alpha"));
        assert!(first.contains("[local]"));
        assert!(second.contains("classic"));
        assert!(second.contains("[builtin]"));
        assert!(!first.contains('❯'));
        assert!(second.contains('❯'));
    }

    #[test]
    fn skin_lines_import_mode_shows_draft_and_hint() {
        let mut app = crate::app::tests::test_app();
        app.skin_importing = true;
        app.skin_import_draft = "/tmp/x.wsz".to_string();
        app.skin_import_cursor = 10;
        let lines = skin_lines(&app, 0);
        let joined = lines.iter().map(line_text).collect::<String>();
        assert!(joined.contains("/tmp/x.wsz"));
        assert!(joined.contains("> "));
    }

    #[test]
    fn skin_lines_search_mode_shows_query_results_and_hint() {
        let mut app = crate::app::tests::test_app();
        app.skin_searching = true;
        app.skin_search_query = "base".to_string();
        app.skin_search_cursor = 4;
        app.skin_search_results = vec![
            crate::api::MuseumHit {
                md5: "a".repeat(32),
                name: "Alpha".to_string(),
                average_color: Some("#ff0000".to_string()),
                ..Default::default()
            },
            crate::api::MuseumHit {
                md5: "b".repeat(32),
                name: "Beta".to_string(),
                installed: true,
                ..Default::default()
            },
        ];
        let lines = skin_lines(&app, 1);
        // query line + two results + install hint
        assert_eq!(lines.len(), 4);
        let first = line_text(&lines[0]);
        assert!(first.contains("> "));
        assert!(first.contains("base"));
        assert!(!line_text(&lines[1]).contains('❯'));
        assert!(line_text(&lines[1]).contains("Alpha"));
        let second = line_text(&lines[2]);
        assert!(second.contains('❯'));
        assert!(second.contains("Beta"));
        assert!(second.contains("installed"));
        assert!(line_text(&lines[3]).contains("enter"));
    }

    #[test]
    fn skin_lines_search_mode_empty_states() {
        let mut app = crate::app::tests::test_app();
        app.skin_searching = true;
        let lines = skin_lines(&app, 0);
        let joined = lines.iter().map(line_text).collect::<String>();
        assert!(joined.contains("museum"));
        assert!(!joined.contains("no museum results"));

        let mut searched = crate::app::tests::test_app();
        searched.skin_searching = true;
        searched.skin_searched_query = "zzz".to_string();
        let lines = skin_lines(&searched, 0);
        let joined = lines.iter().map(line_text).collect::<String>();
        assert!(joined.contains("no museum results"));
    }

    fn render_app(app: &mut App) {
        let backend = ratatui::backend::TestBackend::new(100, 30);
        let mut terminal = ratatui::Terminal::new(backend).unwrap();
        terminal.draw(|frame| render(frame, app)).unwrap();
    }

    #[test]
    fn marquee_text_fits_scrolls_and_wraps() {
        // fits → unchanged
        assert_eq!(marquee_text("abcdef", 10, 0.0), "abcdef");
        // scrolls from offset 0
        assert_eq!(marquee_text("abcdef", 3, 0.0), "abc");
        // offset (0.5s * 4) % (6+6 gap) = 2 → "cde"
        assert_eq!(marquee_text("abcdef", 3, 0.5), "cde");
        // offset (2.25s * 4) % (5+6 gap) = 9 → wraps through the gap: "  ab"
        assert_eq!(marquee_text("abcde", 4, 2.25), "  ab");
        // degenerate widths
        assert_eq!(marquee_text("abc", 0, 0.0), "");
        assert_eq!(marquee_text("", 4, 0.0), "");
    }

    #[test]
    fn segmented_time_line_renders_clock_segments() {
        let app = crate::app::tests::test_app();
        let mut palette = app.palette;
        palette.panel_bg = Some(ratatui::style::Color::Rgb(10, 20, 30));
        let line = segmented_time_line(65.0, 180.0, palette);
        let texts: Vec<&str> = line.spans.iter().map(|s| s.content.as_ref()).collect();
        assert_eq!(texts[0], " 1:05 ");
        assert_eq!(texts[1], " / ");
        assert_eq!(texts[2], " 3:00 ");
        assert_eq!(line.spans[0].style.bg, Some(ratatui::style::Color::Rgb(10, 20, 30)));
        assert_eq!(line.spans[2].style.bg, Some(ratatui::style::Color::Rgb(10, 20, 30)));
        // no duration → placeholder segments
        let line2 = segmented_time_line(0.0, 0.0, palette);
        let t2: Vec<&str> = line2.spans.iter().map(|s| s.content.as_ref()).collect();
        assert_eq!(t2[0], " --:-- ");
        assert_eq!(t2[2], " --:-- ");
    }

    #[test]
    fn transport_strip_renders_hits_only_in_classic_mode() {
        let mut app = crate::app::tests::test_app();
        render_app(&mut app);
        assert!(
            !app.hit_map
                .iter()
                .any(|r| matches!(r.target, ClickTarget::Transport(_)))
        );
        app.classic_chrome = true;
        render_app(&mut app);
        for action in [
            TransportAction::Restart,
            TransportAction::Play,
            TransportAction::Pause,
            TransportAction::Stop,
            TransportAction::Next,
            TransportAction::Export,
        ] {
            assert!(
                app.hit_map
                    .iter()
                    .any(|r| r.target == ClickTarget::Transport(action)),
                "missing hit target for {action:?}"
            );
        }
    }

    #[test]
    fn transport_hit_rects_align_with_rendered_glyphs() {
        let mut app = crate::app::tests::test_app();
        app.classic_chrome = true;
        let backend = ratatui::backend::TestBackend::new(120, 30);
        let mut terminal = ratatui::Terminal::new(backend).unwrap();
        terminal.draw(|frame| render(frame, &mut app)).unwrap();
        let mut rects: Vec<_> = app
            .hit_map
            .iter()
            .filter(|region| matches!(region.target, ClickTarget::Transport(_)))
            .map(|region| region.rect)
            .collect();
        rects.sort_by_key(|rect| rect.x);
        assert_eq!(rects.len(), 6);
        let buffer = terminal.backend().buffer();
        for rect in rects {
            let cell = &buffer[(rect.x, rect.y)];
            assert_eq!(
                cell.symbol(),
                "[",
                "hit rect at col {} does not start on a rendered transport button",
                rect.x
            );
        }
    }

    fn render_buffer(app: &mut App) -> ratatui::buffer::Buffer {
        let backend = ratatui::backend::TestBackend::new(100, 30);
        let mut terminal = ratatui::Terminal::new(backend).unwrap();
        terminal.draw(|frame| render(frame, app)).unwrap();
        terminal.backend().buffer().clone()
    }

    #[test]
    fn skin_background_paints_the_terminal() {
        let mut app = crate::app::tests::test_app();
        app.palette.bg = Some(ratatui::style::Color::Rgb(9, 8, 7));
        let buf = render_buffer(&mut app);
        assert!(
            buf.content()
                .iter()
                .any(|cell| cell.bg == ratatui::style::Color::Rgb(9, 8, 7)),
            "skin bg never reached the buffer"
        );
        // no skin bg → nothing paints that color
        let mut plain = crate::app::tests::test_app();
        let buf2 = render_buffer(&mut plain);
        assert!(!buf2
            .content()
            .iter()
            .any(|cell| cell.bg == ratatui::style::Color::Rgb(9, 8, 7)));
    }
}
