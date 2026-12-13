//! Theme palettes: maps the daemon's theme specs onto ratatui colors.

use ratatui::style::Color;

use crate::api::ThemeSpec;

#[derive(Debug, Clone, Copy)]
pub struct Palette {
    pub label: Color,
    pub value: Color,
    pub desc: Color,
    pub accent: Color,
    pub info: Color,
    pub ok: Color,
    pub error: Color,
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

/// Parses `#rrggbb` hex specs; falls back to terminal grays for `dim`-style names.
pub fn parse_color(spec: &str) -> Color {
    if let Some(hex) = spec.strip_prefix('#') {
        if hex.len() == 6 {
            if let (Ok(r), Ok(g), Ok(b)) = (
                u8::from_str_radix(&hex[0..2], 16),
                u8::from_str_radix(&hex[2..4], 16),
                u8::from_str_radix(&hex[4..6], 16),
            ) {
                return Color::Rgb(r, g, b);
            }
        }
    }
    match spec {
        "dim" => Color::DarkGray,
        _ => Color::Gray,
    }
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
}
