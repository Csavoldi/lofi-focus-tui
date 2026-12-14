//! Theme palettes: maps the daemon's theme specs onto ratatui colors.

use ratatui::style::Color;

use crate::api::{SkinPaletteSpec, ThemeSpec, VisSpec};

#[derive(Debug, Clone, Copy)]
pub struct Palette {
    pub label: Color,
    pub value: Color,
    pub desc: Color,
    pub accent: Color,
    pub info: Color,
    pub ok: Color,
    pub error: Color,
    /// Skin-provided backgrounds; ``None`` lets the terminal default show.
    pub bg: Option<Color>,
    pub panel_bg: Option<Color>,
    pub selected_bg: Option<Color>,
}

impl Palette {
    pub fn from_spec(spec: &ThemeSpec) -> Self {
        Self {
            label: parse_color(&spec.label),
            value: parse_color(&spec.value),
            desc: parse_color(&spec.desc),
            accent: parse_color(&spec.accent),
            info: parse_color(&spec.info),
            ok: parse_color(&spec.ok),
            error: parse_color(&spec.error),
            bg: None,
            panel_bg: None,
            selected_bg: None,
        }
    }

    /// Full palette from a `/skins` entry (built-in theme or .wsz skin).
    pub fn from_skin(spec: &SkinPaletteSpec) -> Self {
        Self {
            label: parse_color(&spec.label),
            value: parse_color(&spec.value),
            desc: parse_color(&spec.desc),
            accent: parse_color(&spec.accent),
            info: parse_color(&spec.info),
            ok: parse_color(&spec.ok),
            error: parse_color(&spec.error),
            bg: optional_color(&spec.bg),
            panel_bg: optional_color(&spec.panel_bg),
            selected_bg: optional_color(&spec.selected_bg),
        }
    }

    /// Neutral fallback used when the daemon serves no themes.
    pub fn fallback() -> Self {
        Self {
            label: Color::DarkGray,
            value: Color::Gray,
            desc: Color::DarkGray,
            accent: Color::LightBlue,
            info: Color::Cyan,
            ok: Color::Green,
            error: Color::Red,
            bg: None,
            panel_bg: None,
            selected_bg: None,
        }
    }

    pub fn state_color(&self, state: &str) -> Color {
        match state {
            "planning" | "generating" => self.info,
            "ready" | "playing" => self.ok,
            "paused" => self.accent,
            "error" => self.error,
            _ => self.label,
        }
    }
}

/// Visualizer palette from a `/skins` `vis` block: dark panel, a 16-stop
/// bottom-to-top spectrum ramp, 5 oscilloscope colors, the peak-hold cap,
/// and the grid-line color.
#[derive(Debug, Clone, Copy)]
pub struct VisPalette {
    pub bg: Color,
    /// Grid lines behind the visualizer; dark neutral when a skin omits one.
    /// Plumbed end-to-end from `/skins`; the multi-row visualizer renders it.
    pub grid: Color,
    pub spectrum: [Color; 16],
    pub scope: [Color; 5],
    pub peak: Color,
}

/// Oscilloscope fallback colors, mirroring the Python parser's defaults.
const CLASSIC_SCOPE: [(u8, u8, u8); 5] = [
    (0, 255, 0),
    (0, 224, 64),
    (0, 192, 128),
    (0, 160, 192),
    (0, 128, 255),
];

/// Classic spectrum stop ``index`` (0 = bottom): a linear green-to-red ramp.
/// 255/15 = 17 exactly, so the ramp needs no rounding.
fn classic_stop(index: usize) -> Color {
    Color::Rgb((17 * index) as u8, (17 * (15 - index)) as u8, 0)
}

impl VisPalette {
    pub fn from_spec(spec: &VisSpec) -> Self {
        Self {
            bg: parse_color(&spec.bg),
            grid: grid_color(&spec.grid),
            spectrum: std::array::from_fn(|index| match spec.spectrum.get(index) {
                Some(hex) => parse_color(hex),
                None => classic_stop(index),
            }),
            scope: std::array::from_fn(|index| {
                let (r, g, b) = CLASSIC_SCOPE[index];
                match spec.scope.get(index) {
                    Some(hex) => parse_color(hex),
                    None => Color::Rgb(r, g, b),
                }
            }),
            peak: parse_color(&spec.peak),
        }
    }

    /// Neutral fallback used when the daemon serves no skin payload.
    pub fn fallback() -> Self {
        Self {
            bg: Color::Rgb(0x12, 0x12, 0x18),
            grid: Color::Rgb(DEFAULT_GRID.0, DEFAULT_GRID.1, DEFAULT_GRID.2),
            spectrum: std::array::from_fn(classic_stop),
            scope: std::array::from_fn(|index| {
                let (r, g, b) = CLASSIC_SCOPE[index];
                Color::Rgb(r, g, b)
            }),
            peak: Color::White,
        }
    }
}

/// Parses an optional background; absent or empty stays ``None`` so the
/// terminal's own background shows through.
fn optional_color(spec: &Option<String>) -> Option<Color> {
    match spec.as_deref() {
        Some(text) if !text.trim().is_empty() => Some(parse_color(text)),
        _ => None,
    }
}

/// Parses `#rrggbb` hex specs; falls back to terminal grays for `dim`-style names.
pub fn parse_color(spec: &str) -> Color {
    if let Some(color) = parse_hex(spec) {
        return color;
    }
    match spec {
        "dim" => Color::DarkGray,
        _ => Color::Gray,
    }
}

/// Strict `#rrggbb` parse; `None` for anything else (no gray fallback).
fn parse_hex(spec: &str) -> Option<Color> {
    let hex = spec.strip_prefix('#')?;
    if hex.len() != 6 {
        return None;
    }
    let (Ok(r), Ok(g), Ok(b)) = (
        u8::from_str_radix(&hex[0..2], 16),
        u8::from_str_radix(&hex[2..4], 16),
        u8::from_str_radix(&hex[4..6], 16),
    ) else {
        return None;
    };
    Some(Color::Rgb(r, g, b))
}

/// Dark-neutral grid fallback, mirroring the Python parser's `DEFAULT_GRID`.
const DEFAULT_GRID: (u8, u8, u8) = (0x30, 0x30, 0x30);

/// Grid lines need *some* color even when a skin omits `vis.grid`: absent,
/// empty, or invalid values fall back to the dark neutral instead of the
/// bright gray `parse_color` would pick for arbitrary text.
fn grid_color(spec: &str) -> Color {
    parse_hex(spec.trim())
        .unwrap_or(Color::Rgb(DEFAULT_GRID.0, DEFAULT_GRID.1, DEFAULT_GRID.2))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_hex_colors() {
        assert_eq!(parse_color("#d4a25c"), Color::Rgb(0xd4, 0xa2, 0x5c));
        assert_eq!(parse_color("#000000"), Color::Rgb(0, 0, 0));
        assert_eq!(parse_color("#ffffff"), Color::Rgb(255, 255, 255));
    }

    #[test]
    fn falls_back_for_non_hex() {
        assert_eq!(parse_color("dim"), Color::DarkGray);
        assert_eq!(parse_color("nonsense"), Color::Gray);
        assert_eq!(parse_color("#d4a25"), Color::Gray); // too short
        assert_eq!(parse_color("#d4a25cz"), Color::Gray); // trailing junk
    }

    #[test]
    fn state_colors_map() {
        let palette = Palette::fallback();
        assert_eq!(palette.state_color("generating"), palette.info);
        assert_eq!(palette.state_color("playing"), palette.ok);
        assert_eq!(palette.state_color("paused"), palette.accent);
        assert_eq!(palette.state_color("error"), palette.error);
        assert_eq!(palette.state_color("idle"), palette.label);
    }

    #[test]
    fn palette_from_skin_maps_backgrounds() {
        let spec: SkinPaletteSpec = serde_json::from_str(
            r##"{"name":"neon","description":"d","label":"dim","value":"#ffffff",
                "desc":"#cccccc","accent":"#00ff00","info":"#7fa8d7","ok":"#86b57f",
                "error":"#d46a6a","bg":"#101010","panel_bg":"#181820","selected_bg":"#202030"}"##,
        )
        .unwrap();
        let palette = Palette::from_skin(&spec);
        assert_eq!(palette.value, Color::Rgb(255, 255, 255));
        assert_eq!(palette.accent, Color::Rgb(0, 255, 0));
        assert_eq!(palette.bg, Some(Color::Rgb(0x10, 0x10, 0x10)));
        assert_eq!(palette.panel_bg, Some(Color::Rgb(0x18, 0x18, 0x20)));
        assert_eq!(palette.selected_bg, Some(Color::Rgb(0x20, 0x20, 0x30)));
    }

    #[test]
    fn palette_from_spec_leaves_backgrounds_unset() {
        let spec: ThemeSpec = serde_json::from_str(
            r##"{"name":"city_pop","description":"d","label":"dim","value":"#e8e2d2",
                "desc":"#8f8a80","accent":"#d4a25c","info":"#7fa8d7","ok":"#86b57f",
                "error":"#d46a6a"}"##,
        )
        .unwrap();
        let palette = Palette::from_spec(&spec);
        assert_eq!(palette.bg, None);
        assert_eq!(palette.panel_bg, None);
        assert_eq!(palette.selected_bg, None);
    }

    #[test]
    fn vis_palette_parses_and_pads_short_ramps() {
        let spec: VisSpec = serde_json::from_value(serde_json::json!({
            "bg": "#121218",
            "peak": "#e8e2d2",
            "grid": "#3a3f4b",
            "spectrum": ["#0a141e", "#1e2832"],
            "scope": ["#112233"],
        }))
        .unwrap();
        let vis = VisPalette::from_spec(&spec);
        assert_eq!(vis.bg, Color::Rgb(0x12, 0x12, 0x18));
        assert_eq!(vis.peak, Color::Rgb(0xe8, 0xe2, 0xd2));
        assert_eq!(vis.grid, Color::Rgb(0x3a, 0x3f, 0x4b));
        // Stops present in the payload win over the classic ramps.
        assert_eq!(vis.spectrum[0], Color::Rgb(10, 20, 30));
        assert_eq!(vis.spectrum[1], Color::Rgb(30, 40, 50));
        // Missing stops fall back to the classic green-to-red ramp.
        assert_eq!(vis.spectrum[2], Color::Rgb(34, 221, 0));
        assert_eq!(vis.spectrum[15], Color::Rgb(255, 0, 0));
        assert_eq!(vis.scope[0], Color::Rgb(0x11, 0x22, 0x33));
        assert_eq!(vis.scope[1], Color::Rgb(0, 224, 64));
        assert_eq!(vis.scope[2], Color::Rgb(0, 192, 128));
    }

    #[test]
    fn vis_palette_grid_falls_back_to_dark_neutral() {
        // Absent, empty, and invalid grid values all land on #303030 — the
        // Python parser's DEFAULT_GRID — never on the bright parse_color gray.
        for grid in [None, Some(""), Some("nonsense"), Some("#3a3f4"), Some("dim")] {
            let mut payload = serde_json::json!({"bg": "#121218", "peak": "#ffffff"});
            if let Some(grid) = grid {
                payload["grid"] = serde_json::json!(grid);
            }
            let spec: VisSpec = serde_json::from_value(payload).unwrap();
            let vis = VisPalette::from_spec(&spec);
            assert_eq!(
                vis.grid,
                Color::Rgb(0x30, 0x30, 0x30),
                "grid {grid:?} should fall back to the dark neutral"
            );
        }
    }

    #[test]
    fn vis_palette_fallback_mirrors_builtin_defaults() {
        let vis = VisPalette::fallback();
        assert_eq!(vis.bg, Color::Rgb(0x12, 0x12, 0x18));
        assert_eq!(vis.grid, Color::Rgb(0x30, 0x30, 0x30));
        assert_eq!(vis.spectrum[0], Color::Rgb(0, 255, 0));
        assert_eq!(vis.spectrum[15], Color::Rgb(255, 0, 0));
        assert_eq!(
            vis.scope,
            [
                Color::Rgb(0, 255, 0),
                Color::Rgb(0, 224, 64),
                Color::Rgb(0, 192, 128),
                Color::Rgb(0, 160, 192),
                Color::Rgb(0, 128, 255),
            ]
        );
        assert_eq!(vis.peak, Color::White);
    }
}
