//! Application state: selection, modals, toasts, key handling, command dispatch.

use std::sync::mpsc::Sender;
use std::time::{Duration, Instant};

use crossterm::event::{KeyCode, KeyEvent, KeyModifiers, MouseButton, MouseEvent, MouseEventKind};
use ratatui::layout::{Position, Rect};
use serde_json::{json, Value};

use crate::api::{AudioMeter, MuseumHit, OptionItem, OptionsPayload, Record, SkinEntry, Status};
use crate::theme::{Palette, VisPalette};

pub const EQ_BARS: usize = 96;

/// Classic Winamp peak-hold gravity: how far each peak falls per visualizer tick.
const PEAK_GRAVITY: f64 = 0.025;
pub const MAX_PROMPT: usize = 512;
pub const EXPORT_DEFAULT_DIR: &str = "~/Music/lofi-focus-tui";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum VocalMode {
    Instrumental,
    Vocals,
}

impl VocalMode {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Instrumental => "instrumental",
            Self::Vocals => "vocals",
        }
    }

    pub fn toggle(self) -> Self {
        match self {
            Self::Instrumental => Self::Vocals,
            Self::Vocals => Self::Instrumental,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum VizMode {
    Spectrum,
    Oscilloscope,
}

impl VizMode {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Spectrum => "spectrum",
            Self::Oscilloscope => "scope",
        }
    }

    pub fn toggle(self) -> Self {
        match self {
            Self::Spectrum => Self::Oscilloscope,
            Self::Oscilloscope => Self::Spectrum,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum HistoryAction {
    Play,
    Rerun,
    Extend,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Modal {
    None,
    Guide { scroll: usize },
    History { action: HistoryAction },
    DurationPicker { record: usize, extend: bool },
    Export,
    Skins { idx: usize, scroll: usize },
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ToastKind {
    Info,
    Ok,
    Err,
}

#[derive(Debug, Clone)]
pub struct Toast {
    pub msg: String,
    pub kind: ToastKind,
    pub expires: f64,
}

#[derive(Debug, Clone)]
pub enum Command {
    Start(Value),
    PlayNext,
    CancelGeneration,
    Pause,
    Resume,
    Stop,
    Restart,
    Volume(f64),
    Seek(f64),
    ToggleLoop,
    ToggleFavorite,
    PlayHistory(String),
    Rerun(String, i32),
    Extend(String, i32),
    Export(String),
    RefreshHistory,
    Ping,
    RefreshSkins,
    SelectSkin(String),
    ImportSkin(String),
    MuseumSearch(String),
    MuseumInstall(String),
}

#[derive(Debug)]
pub enum InMsg {
    Status(Result<Status, String>),
    Records(Vec<Record>),
    Toast(String, ToastKind),
    RerunApplied(Value),
    FavoriteToggled(bool),
    Skins(Vec<SkinEntry>, String),
    SkinsSearched(String, Vec<MuseumHit>),
    SkinApplied(SkinEntry),
    Idle,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SettingField {
    Focus,
    Preset,
    Energy,
    Style,
    Vibe,
    Master,
    Duration,
    Prompt,
    VocalMode,
    Theme,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TransportAction {
    Restart,
    Play,
    Pause,
    Stop,
    Next,
    Export,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ClickTarget {
    Setting(SettingField),
    SettingPrev(SettingField),
    SettingNext(SettingField),
    Visualizer,
    ProgressBar,
    VolumeBar,
    LoopToggle,
    TrackToggle,
    RecentSession(usize),
    KeyAction(char),
    ModalBackdrop,
    ModalBody,
    ModalHistoryRow(usize),
    ModalSkinRow(usize),
    ModalSkinSearchRow(usize),
    ModalRerunDuration(i32),
    OpenSkins,
    Transport(TransportAction),
    PlayNext,
    CancelGeneration,
}

#[derive(Debug, Clone, Copy)]
pub struct HitRegion {
    pub rect: Rect,
    pub target: ClickTarget,
}

#[derive(Debug, Clone, Copy, Default)]
pub struct Selection {
    pub focus: usize,
    pub preset: usize,
    pub duration: usize,
    pub energy: usize,
    pub style: usize,
    pub vibe: usize,
    pub master: usize,
}

pub struct App {
    pub status: Status,
    pub status_at: std::time::Instant,
    pub daemon_down: bool,
    pub options: OptionsPayload,
    pub palette: Palette,
    pub vis: VisPalette,
    pub theme_idx: usize,
    pub sel: Selection,
    pub prompt: String,
    pub editing: bool,
    pub prompt_draft: String,
    pub cursor: usize,
    pub vocal_mode: VocalMode,
    pub viz_mode: VizMode,
    pub meter: AudioMeter,
    pub meter_at: Option<Instant>,
    pub smooth_bands: [f64; EQ_BARS],
    pub smooth_wave: [f64; EQ_BARS],
    pub eq_peaks: [f64; EQ_BARS],
    pub modal: Modal,
    pub records: Vec<Record>,
    pub export_draft: String,
    pub export_cursor: usize,
    pub toasts: Vec<Toast>,
    pub busy: bool,
    pub should_quit: bool,
    pub t0: std::time::Instant,
    pub eq_snapshot: [u8; EQ_BARS],
    pub hit_map: Vec<HitRegion>,
    pub hover: Option<ClickTarget>,
    pub skins: Vec<SkinEntry>,
    pub active_skin_id: String,
    pub classic_chrome: bool,
    pub skin_importing: bool,
    pub skin_import_draft: String,
    pub skin_import_cursor: usize,
    pub skin_searching: bool,
    pub skin_search_query: String,
    pub skin_search_cursor: usize,
    pub skin_search_results: Vec<MuseumHit>,
    pub skin_searched_query: String,
    last_state: String,
    last_queued_id: Option<String>,
}

impl App {
    pub fn new(options: OptionsPayload) -> Self {
        let theme_idx = options
            .themes
            .iter()
            .position(|theme| theme.name == options.default_theme)
            .unwrap_or(0);
        let palette = options
            .themes
            .get(theme_idx)
            .map(Palette::from_spec)
            .unwrap_or_else(Palette::fallback);
        Self {
            status: Status::connecting(),
            status_at: std::time::Instant::now(),
            daemon_down: false,
            options,
            palette,
            vis: VisPalette::fallback(),
            theme_idx,
            sel: Selection::default(),
            prompt: String::new(),
            editing: false,
            prompt_draft: String::new(),
            cursor: 0,
            vocal_mode: VocalMode::Instrumental,
            viz_mode: VizMode::Spectrum,
            meter: AudioMeter::default(),
            meter_at: None,
            smooth_bands: [0.0; EQ_BARS],
            smooth_wave: [0.0; EQ_BARS],
            eq_peaks: [0.0; EQ_BARS],
            modal: Modal::None,
            records: Vec::new(),
            export_draft: EXPORT_DEFAULT_DIR.to_string(),
            export_cursor: EXPORT_DEFAULT_DIR.chars().count(),
            toasts: Vec::new(),
            busy: false,
            should_quit: false,
            t0: std::time::Instant::now(),
            eq_snapshot: [1; EQ_BARS],
            hit_map: Vec::new(),
            hover: None,
            skins: Vec::new(),
            active_skin_id: String::new(),
            classic_chrome: false,
            skin_importing: false,
            skin_import_draft: String::new(),
            skin_import_cursor: 0,
            skin_searching: false,
            skin_search_query: String::new(),
            skin_search_cursor: 0,
            skin_search_results: Vec::new(),
            skin_searched_query: String::new(),
            last_state: String::new(),
            last_queued_id: None,
        }
    }

    /// Resolves default selection indices once options are known.
    pub fn init_selection(&mut self) {
        self.sel.focus = index_of_items(&self.options.focus, "deep_work");
        self.sel.preset = index_of_items(&self.options.preset, "classic_lofi");
        self.sel.duration = self
            .options
            .durations
            .iter()
            .position(|d| *d == 30)
            .unwrap_or(0);
        self.sel.energy = index_of_items(&self.options.energy, "steady");
        self.sel.style = index_of_items(&self.options.style, "lofi, neo_soul");
        self.sel.vibe = index_of_items(&self.options.vibe, "auto");
        self.sel.master = index_of_items(&self.options.master, "auto");
    }

    pub fn now(&self) -> f64 {
        self.t0.elapsed().as_secs_f64()
    }

    pub fn theme_name(&self) -> String {
        self.options
            .themes
            .get(self.theme_idx)
            .map(|theme| theme.name.clone())
            .unwrap_or_else(|| "none".to_string())
    }

    pub fn cycle_theme(&mut self) {
        self.cycle_theme_step(1);
    }

    pub fn cycle_theme_step(&mut self, delta: i32) {
        if self.options.themes.is_empty() {
            return;
        }
        self.theme_idx = Self::cycle_idx(self.options.themes.len(), self.theme_idx, delta);
        self.palette = Palette::from_spec(&self.options.themes[self.theme_idx]);
        self.toast(format!("theme: {}", self.theme_name()), ToastKind::Info);
    }

    pub fn hit_test(&self, col: u16, row: u16) -> Option<HitRegion> {
        let pos = Position::new(col, row);
        self.hit_map
            .iter()
            .rev()
            .find(|region| region.rect.contains(pos))
            .copied()
    }

    pub fn hover_setting(&self) -> Option<SettingField> {
        match self.hover {
            Some(ClickTarget::Setting(f))
            | Some(ClickTarget::SettingPrev(f))
            | Some(ClickTarget::SettingNext(f)) => Some(f),
            _ => None,
        }
    }

    pub fn cycle_setting(&mut self, field: SettingField, delta: i32) {
        match field {
            SettingField::Focus => {
                self.sel.focus = Self::cycle_idx(self.options.focus.len(), self.sel.focus, delta);
            }
            SettingField::Preset => {
                self.sel.preset = Self::cycle_idx(self.options.preset.len(), self.sel.preset, delta);
            }
            SettingField::Energy => {
                self.sel.energy = Self::cycle_idx(self.options.energy.len(), self.sel.energy, delta);
            }
            SettingField::Style => {
                self.sel.style = Self::cycle_idx(self.options.style.len(), self.sel.style, delta);
            }
            SettingField::Vibe => {
                self.sel.vibe = Self::cycle_idx(self.options.vibe.len(), self.sel.vibe, delta);
            }
            SettingField::Master => {
                self.sel.master =
                    Self::cycle_idx(self.options.master.len(), self.sel.master, delta);
            }
            SettingField::Duration => {
                self.sel.duration =
                    Self::cycle_idx(self.options.durations.len(), self.sel.duration, delta);
            }
            SettingField::VocalMode => {
                self.vocal_mode = self.vocal_mode.toggle();
            }
            SettingField::Theme => self.cycle_theme_step(delta),
            SettingField::Prompt => self.begin_edit(),
        }
    }

    pub fn toast(&mut self, msg: impl Into<String>, kind: ToastKind) {
        let expires = self.now() + 4.0;
        self.toasts.push(Toast {
            msg: msg.into(),
            kind,
            expires,
        });
        if self.toasts.len() > 3 {
            self.toasts.remove(0);
        }
    }

    pub fn expire_toasts(&mut self) {
        let now = self.now();
        self.toasts.retain(|toast| toast.expires > now);
    }

    pub fn apply_status(&mut self, status: Status) {
        self.status = status;
        self.status_at = std::time::Instant::now();
        self.daemon_down = false;
    }

    pub fn status_err(&mut self, err: String) {
        if !self.daemon_down {
            self.daemon_down = true;
            self.toast(format!("lofi-serve unreachable: {err}"), ToastKind::Err);
        }
    }

    /// Position smoothed between polls while playing.
    pub fn display_position(&self) -> f64 {
        let base = self.status.position_seconds;
        if self.status.state == "playing" && self.status.duration_seconds > 0.0 {
            let extra = self.status_at.elapsed().as_secs_f64();
            (base + extra).min(self.status.duration_seconds)
        } else {
            base
        }
    }

    pub fn current_favorite(&self) -> bool {
        let active = self.status.active_session_id.as_deref();
        active.is_some()
            && self
                .records
                .iter()
                .any(|record| Some(record.session_id.as_str()) == active && record.favorite)
    }

    /// Live equalizer height for bar `i` (0..=7): prefers live playback FFT meter,
    /// falling back to layered sines only before any meter sample has arrived.
    pub fn eq_live(&self, i: usize) -> u8 {
        if self.has_live_meter() || self.meter_at.is_some() {
            let v = self.smooth_bands[i.min(EQ_BARS - 1)] * 7.0;
            return v.clamp(0.0, 7.0).round() as u8;
        }
        let t = self.now();
        let x = i as f64;
        let v = 3.5
            + 2.6 * (t * 1.7 + x * 0.55).sin() * (t * 0.9 + x * 0.23).cos()
            + 1.4 * (t * 2.6 + x * 1.13).sin();
        v.clamp(0.0, 7.0).round() as u8
    }

    pub fn apply_meter(&mut self, meter: AudioMeter) {
        self.meter = meter;
        self.meter_at = Some(Instant::now());
    }

    pub fn has_live_meter(&self) -> bool {
        self.meter.active
            && !self.meter.bands.is_empty()
            && self
                .meter_at
                .map(|t| t.elapsed() < Duration::from_millis(800))
                .unwrap_or(false)
    }

    fn resample_linear(src: &[f64], dst_len: usize, i: usize) -> f64 {
        if src.is_empty() {
            return 0.0;
        }
        if src.len() == 1 || dst_len <= 1 {
            return src[0];
        }
        let pos = (i as f64) * ((src.len() - 1) as f64) / ((dst_len - 1) as f64);
        let lo = pos.floor() as usize;
        let hi = (lo + 1).min(src.len() - 1);
        let frac = pos - (lo as f64);
        src[lo] * (1.0 - frac) + src[hi] * frac
    }

    pub fn tick_visualizer(&mut self) {
        if self.status.state == "playing" && self.has_live_meter() {
            for i in 0..EQ_BARS {
                let target_band = Self::resample_linear(&self.meter.bands, EQ_BARS, i).clamp(0.0, 1.0);
                let prev = self.smooth_bands[i];
                let alpha = if target_band >= prev { 0.65 } else { 0.22 };
                self.smooth_bands[i] = prev + (target_band - prev) * alpha;
                self.eq_peaks[i] = target_band.max(self.eq_peaks[i] - PEAK_GRAVITY);

                if !self.meter.wave.is_empty() {
                    let target_wave =
                        Self::resample_linear(&self.meter.wave, EQ_BARS, i).clamp(-1.0, 1.0);
                    self.smooth_wave[i] += (target_wave - self.smooth_wave[i]) * 0.7;
                }
            }
            return;
        }
        if self.status.state == "paused" {
            return;
        }
        for i in 0..EQ_BARS {
            self.smooth_bands[i] *= 0.78;
            self.smooth_wave[i] *= 0.75;
            self.eq_peaks[i] = (self.eq_peaks[i] - PEAK_GRAVITY).max(0.0);
        }
    }

    pub fn eq_height(&self, i: usize) -> u8 {
        let state = self.status.state.as_str();
        let h = match state {
            "playing" => self.eq_live(i),
            "paused" => self.eq_snapshot.get(i).copied().unwrap_or(1),
            "planning" | "generating" => {
                let v = 2.0 + 1.6 * (self.now() * 0.8 + i as f64 * 0.4).sin();
                v.clamp(0.0, 7.0).round() as u8
            }
            _ => 1,
        };
        h.min(7)
    }

    /// Peak-hold height for bar `i`, on the same 0..=7 scale as `eq_height`.
    pub fn eq_peak_height(&self, i: usize) -> u8 {
        (self.eq_peaks[i].clamp(0.0, 1.0) * 7.0).round() as u8
    }

    pub fn update_eq_snapshot(&mut self) {
        if self.status.state != "playing" {
            return;
        }
        for i in 0..EQ_BARS {
            self.eq_snapshot[i] = self.eq_live(i);
        }
    }

    pub fn style_value(&self) -> String {
        self.options
            .style
            .get(self.sel.style)
            .map(|item| item.value.clone())
            .unwrap_or_default()
    }

    pub fn parse_style_tags(style: &str) -> Vec<String> {
        style
            .split(',')
            .map(str::trim)
            .filter(|tag| !tag.is_empty())
            .map(str::to_string)
            .collect()
    }

    pub fn start_payload(&self) -> Value {
        let pick = |items: &[OptionItem], idx: usize| -> String {
            items
                .get(idx)
                .map(|item| item.value.clone())
                .unwrap_or_default()
        };
        let master = pick(&self.options.master, self.sel.master);
        let master_value = if master.is_empty() {
            Value::Null
        } else {
            Value::String(master)
        };
        json!({
            "focus": pick(&self.options.focus, self.sel.focus),
            "preset": pick(&self.options.preset, self.sel.preset),
            "duration_minutes": self.options.durations.get(self.sel.duration).copied().unwrap_or(30),
            "energy": pick(&self.options.energy, self.sel.energy),
            "style_tags": Self::parse_style_tags(&self.style_value()),
            "avoid_tags": if self.vocal_mode == VocalMode::Instrumental {
                vec!["vocals"]
            } else {
                vec![]
            },
            "prompt": self.prompt,
            "vocal_mode": self.vocal_mode.as_str(),
            "vibe": pick(&self.options.vibe, self.sel.vibe),
            "master_profile": master_value,
            "device_preference": "auto",
        })
    }

    pub fn cycle_idx(len: usize, current: usize, delta: i32) -> usize {
        if len == 0 {
            return 0;
        }
        let value = current as i64 + delta as i64;
        value.rem_euclid(len as i64) as usize
    }

    pub fn next_longer_duration(&self, minutes: i64) -> i32 {
        self.options
            .durations
            .iter()
            .copied()
            .find(|d| *d as i64 > minutes)
            .unwrap_or_else(|| *self.options.durations.last().unwrap_or(&30))
    }

    fn send(&mut self, tx: &Sender<Command>, cmd: Command) {
        self.busy = true;
        let _ = tx.send(cmd);
    }

    pub fn on_key(&mut self, key: KeyEvent, tx: &Sender<Command>) {
        if key.modifiers.contains(KeyModifiers::CONTROL) && key.code == KeyCode::Char('c') {
            self.should_quit = true;
            return;
        }
        if self.editing {
            self.on_prompt_key(key);
            return;
        }
        match self.modal {
            Modal::Guide { scroll } => return self.on_guide_key(key, scroll),
            Modal::History { action } => return self.on_history_key(key, action, tx),
            Modal::DurationPicker { record, extend } => {
                return self.on_duration_key(key, record, extend, tx)
            }
            Modal::Export => return self.on_export_key(key, tx),
            Modal::Skins { .. } => return self.on_skins_key(key, tx),
            Modal::None => {}
        }
        match key.code {
            KeyCode::Char('q') => self.should_quit = true,
            KeyCode::Char('i') => self.begin_edit(),
            KeyCode::Char('v') => self.vocal_mode = self.vocal_mode.toggle(),
            KeyCode::Char('s') => {
                let payload = self.start_payload();
                self.send(tx, Command::Start(payload));
            }
            KeyCode::Char(' ') => self.on_space(tx),
            KeyCode::Char('x') => self.send(tx, Command::Stop),
            KeyCode::Char('r') => {
                self.send(tx, Command::RefreshHistory);
                self.send(tx, Command::Ping);
            }
            KeyCode::Char('1') => self.sel.focus = Self::cycle_idx(self.options.focus.len(), self.sel.focus, 1),
            KeyCode::Char('p') => self.sel.preset = Self::cycle_idx(self.options.preset.len(), self.sel.preset, 1),
            KeyCode::Char('2') => self.sel.duration = Self::cycle_idx(self.options.durations.len(), self.sel.duration, 1),
            KeyCode::Char('3') => self.sel.energy = Self::cycle_idx(self.options.energy.len(), self.sel.energy, 1),
            KeyCode::Char('4') => self.sel.style = Self::cycle_idx(self.options.style.len(), self.sel.style, 1),
            KeyCode::Char('5') => self.sel.vibe = Self::cycle_idx(self.options.vibe.len(), self.sel.vibe, 1),
            KeyCode::Char('6') => self.sel.master = Self::cycle_idx(self.options.master.len(), self.sel.master, 1),
            KeyCode::Char('t') => self.cycle_theme(),
            KeyCode::Char('w') => {
                self.viz_mode = self.viz_mode.toggle();
                self.toast(format!("visualizer: {}", self.viz_mode.as_str()), ToastKind::Info);
            }
            KeyCode::Char('[') => self.send(tx, Command::Volume(-0.1)),
            KeyCode::Char(']') => self.send(tx, Command::Volume(0.1)),
            KeyCode::Char(',') => self.send(tx, Command::Seek(-10.0)),
            KeyCode::Char('.') => self.send(tx, Command::Seek(10.0)),
            KeyCode::Char('0') => self.send(tx, Command::Restart),
            KeyCode::Char('n') => {
                if self.status.queued_session_id.is_some() {
                    self.send(tx, Command::PlayNext);
                } else {
                    self.toast("no queued track ready yet", ToastKind::Info);
                }
            }
            KeyCode::Char('c') => {
                if self.status.is_background_generating() || self.status.queued_session_id.is_some() {
                    self.send(tx, Command::CancelGeneration);
                }
            }
            KeyCode::Char('l') => self.send(tx, Command::ToggleLoop),
            KeyCode::Char('f') => self.send(tx, Command::ToggleFavorite),
            KeyCode::Char('e') => {
                self.export_draft = EXPORT_DEFAULT_DIR.to_string();
                self.export_cursor = EXPORT_DEFAULT_DIR.chars().count();
                self.modal = Modal::Export;
            }
            KeyCode::Char('o') => self.open_history(tx),
            KeyCode::Char('y') => self.open_rerun(tx),
            KeyCode::Char('g') => self.open_extend(tx),
            KeyCode::Char('k') => self.open_skins(tx),
            KeyCode::Char('C') if !key.modifiers.contains(KeyModifiers::CONTROL) => {
                self.classic_chrome = !self.classic_chrome;
                self.toast(
                    format!(
                        "classic chrome: {}",
                        if self.classic_chrome { "on" } else { "off" }
                    ),
                    ToastKind::Info,
                );
            }
            KeyCode::Char('h') => self.modal = Modal::Guide { scroll: 0 },
            _ => {}
        }
    }

    pub fn on_mouse(&mut self, mouse: MouseEvent, tx: &Sender<Command>) {
        let hit = self.hit_test(mouse.column, mouse.row);
        if matches!(mouse.kind, MouseEventKind::Moved) {
            self.hover = hit.map(|region| region.target);
            return;
        }

        if self.modal != Modal::None {
            match mouse.kind {
                MouseEventKind::ScrollUp => {
                    if let Modal::Guide { scroll } = self.modal {
                        self.modal = Modal::Guide {
                            scroll: scroll.saturating_sub(3),
                        };
                    } else if let Modal::Skins { idx, scroll } = self.modal {
                        self.modal = Modal::Skins {
                            idx,
                            scroll: scroll.saturating_sub(3),
                        };
                    }
                }
                MouseEventKind::ScrollDown => {
                    if let Modal::Guide { scroll } = self.modal {
                        self.modal = Modal::Guide { scroll: scroll + 3 };
                    } else if let Modal::Skins { idx, scroll } = self.modal {
                        // clamp against the list actually rendered: museum
                        // results in search mode, installed skins otherwise
                        let rows = if self.skin_searching {
                            self.skin_search_results.len()
                        } else {
                            self.skins.len()
                        };
                        self.modal = Modal::Skins {
                            idx,
                            scroll: (scroll + 3).min(rows.saturating_sub(1)),
                        };
                    }
                }
                MouseEventKind::Down(MouseButton::Left) => match hit.map(|h| h.target) {
                    Some(ClickTarget::ModalHistoryRow(idx)) => {
                        if let Modal::History { action } = self.modal {
                            if let Some(record) = self.records.get(idx).cloned() {
                                match action {
                                    HistoryAction::Play => {
                                        self.modal = Modal::None;
                                        self.send(tx, Command::PlayHistory(record.session_id));
                                    }
                                    HistoryAction::Rerun => {
                                        self.modal = Modal::DurationPicker {
                                            record: idx,
                                            extend: false,
                                        };
                                    }
                                    HistoryAction::Extend => {
                                        self.modal = Modal::DurationPicker {
                                            record: idx,
                                            extend: true,
                                        };
                                    }
                                }
                            }
                        }
                    }
                    Some(ClickTarget::ModalRerunDuration(minutes)) => {
                        if let Modal::DurationPicker { record, extend } = self.modal {
                            self.dispatch_duration_pick(record, minutes, extend, tx);
                        }
                    }
                    Some(ClickTarget::ModalSkinRow(idx)) => {
                        if let Modal::Skins { .. } = self.modal {
                            if let Some(skin) = self.skins.get(idx) {
                                let id = skin.id.clone();
                                self.modal = Modal::None;
                                self.send(tx, Command::SelectSkin(id));
                            }
                        }
                    }
                    Some(ClickTarget::ModalSkinSearchRow(idx)) => {
                        if let Modal::Skins { .. } = self.modal {
                            if let Some(hit) = self.skin_search_results.get(idx).cloned() {
                                self.modal = Modal::None;
                                self.skin_searching = false;
                                self.send(tx, Command::MuseumInstall(hit.md5));
                            }
                        }
                    }
                    Some(ClickTarget::ModalBody) => {}
                    _ => {
                        self.modal = Modal::None;
                    }
                },
                _ => {}
            }
            return;
        }

        if self.editing {
            if matches!(mouse.kind, MouseEventKind::Down(MouseButton::Left)) {
                if matches!(
                    hit.map(|h| h.target),
                    Some(ClickTarget::Setting(SettingField::Prompt))
                ) {
                    return;
                }
                self.prompt = self.prompt_draft.clone();
                self.editing = false;
            } else {
                return;
            }
        }

        match mouse.kind {
            MouseEventKind::ScrollUp | MouseEventKind::ScrollDown => {
                let delta = if matches!(mouse.kind, MouseEventKind::ScrollUp) {
                    -1
                } else {
                    1
                };
                if let Some(region) = hit {
                    match region.target {
                        ClickTarget::Setting(f)
                        | ClickTarget::SettingPrev(f)
                        | ClickTarget::SettingNext(f)
                            if f != SettingField::Prompt =>
                        {
                            self.cycle_setting(f, delta);
                        }
                        ClickTarget::VolumeBar => {
                            let step = if delta < 0 { 0.1 } else { -0.1 };
                            self.send(tx, Command::Volume(step));
                        }
                        ClickTarget::ProgressBar => {
                            if self.status.duration_seconds > 0.0 && !self.status.is_generating() {
                                let step = if delta < 0 { -10.0 } else { 10.0 };
                                self.send(tx, Command::Seek(step));
                            }
                        }
                        _ => {}
                    }
                }
            }
            MouseEventKind::Down(MouseButton::Right) => {
                if let Some(region) = hit {
                    match region.target {
                        ClickTarget::Setting(f)
                        | ClickTarget::SettingPrev(f)
                        | ClickTarget::SettingNext(f)
                            if f != SettingField::Prompt =>
                        {
                            self.cycle_setting(f, -1);
                        }
                        ClickTarget::Visualizer => {
                            self.viz_mode = self.viz_mode.toggle();
                            self.toast(
                                format!("visualizer: {}", self.viz_mode.as_str()),
                                ToastKind::Info,
                            );
                        }
                        _ => {}
                    }
                }
            }
            MouseEventKind::Down(MouseButton::Left) => {
                if let Some(region) = hit {
                    match region.target {
                        ClickTarget::SettingPrev(f) => self.cycle_setting(f, -1),
                        ClickTarget::SettingNext(f) | ClickTarget::Setting(f) => {
                            self.cycle_setting(f, 1);
                        }
                        ClickTarget::Visualizer => {
                            self.viz_mode = self.viz_mode.toggle();
                            self.toast(
                                format!("visualizer: {}", self.viz_mode.as_str()),
                                ToastKind::Info,
                            );
                        }
                        ClickTarget::LoopToggle => self.send(tx, Command::ToggleLoop),
                        ClickTarget::TrackToggle => self.on_space(tx),
                        ClickTarget::VolumeBar => {
                            let rel = (mouse.column.saturating_sub(region.rect.x) + 1) as f64;
                            let target = (rel / (region.rect.width.max(1) as f64)).clamp(0.0, 1.0);
                            let delta = target - self.status.volume;
                            if delta.abs() > 0.005 {
                                self.send(tx, Command::Volume(delta));
                            }
                        }
                        ClickTarget::ProgressBar => {
                            if self.status.duration_seconds > 0.0 && !self.status.is_generating() {
                                let denom = region.rect.width.saturating_sub(1).max(1) as f64;
                                let frac = (mouse.column.saturating_sub(region.rect.x) as f64
                                    / denom)
                                    .clamp(0.0, 1.0);
                                let target = frac * self.status.duration_seconds;
                                let delta = target - self.display_position();
                                self.send(tx, Command::Seek(delta));
                            }
                        }
                        ClickTarget::RecentSession(idx) => {
                            if let Some(record) = self.records.get(idx).cloned() {
                                self.send(tx, Command::PlayHistory(record.session_id));
                            }
                        }
                        ClickTarget::KeyAction(ch) => {
                            self.on_key(KeyEvent::from(KeyCode::Char(ch)), tx);
                        }
                        ClickTarget::OpenSkins => self.open_skins(tx),
                        ClickTarget::Transport(action) => {
                            self.dispatch_transport(action, tx);
                        }
                        ClickTarget::PlayNext => self.send(tx, Command::PlayNext),
                        ClickTarget::CancelGeneration => self.send(tx, Command::CancelGeneration),
                        ClickTarget::ModalBackdrop
                        | ClickTarget::ModalBody
                        | ClickTarget::ModalHistoryRow(_)
                        | ClickTarget::ModalSkinRow(_)
                        | ClickTarget::ModalSkinSearchRow(_)
                        | ClickTarget::ModalRerunDuration(_) => {}
                    }
                }
            }
            _ => {}
        }
    }

    fn on_space(&mut self, tx: &Sender<Command>) {
        match self.status.state.as_str() {
            "paused" => self.send(tx, Command::Resume),
            "ready" => self.send(tx, Command::Restart),
            _ => self.send(tx, Command::Pause),
        }
    }

    fn open_history(&mut self, tx: &Sender<Command>) {
        if self.records.is_empty() {
            self.send(tx, Command::RefreshHistory);
            self.toast("no previous sessions in history yet", ToastKind::Info);
            return;
        }
        self.modal = Modal::History {
            action: HistoryAction::Play,
        };
    }

    fn open_rerun(&mut self, tx: &Sender<Command>) {
        if self.records.is_empty() {
            self.send(tx, Command::RefreshHistory);
            self.toast("no previous sessions in history yet", ToastKind::Info);
            return;
        }
        self.modal = Modal::History {
            action: HistoryAction::Rerun,
        };
    }

    fn open_extend(&mut self, tx: &Sender<Command>) {
        if let Some(active_id) = self.status.active_session_id.as_deref() {
            if let Some(idx) = self
                .records
                .iter()
                .position(|record| record.session_id == active_id)
            {
                self.modal = Modal::DurationPicker {
                    record: idx,
                    extend: true,
                };
                return;
            }
        }
        if self.records.is_empty() {
            self.send(tx, Command::RefreshHistory);
            self.toast("no saved sessions to extend yet", ToastKind::Info);
            return;
        }
        self.modal = Modal::History {
            action: HistoryAction::Extend,
        };
    }

    fn dispatch_duration_pick(
        &mut self,
        record: usize,
        minutes: i32,
        extend: bool,
        tx: &Sender<Command>,
    ) {
        let Some(record_item) = self.records.get(record).cloned() else {
            self.modal = Modal::None;
            return;
        };
        if extend && (minutes as i64) <= record_item.minutes() {
            self.toast(
                format!(
                    "pick a duration longer than {}m to extend",
                    record_item.minutes()
                ),
                ToastKind::Info,
            );
            return;
        }
        self.modal = Modal::None;
        let cmd = if extend {
            Command::Extend(record_item.session_id, minutes)
        } else {
            Command::Rerun(record_item.session_id, minutes)
        };
        self.send(tx, cmd);
    }

    fn begin_edit(&mut self) {
        self.prompt_draft = self.prompt.clone();
        self.cursor = self.prompt_draft.chars().count();
        self.editing = true;
    }

    fn on_prompt_key(&mut self, key: KeyEvent) {
        match key.code {
            KeyCode::Esc => self.editing = false,
            KeyCode::Enter => {
                self.prompt = self.prompt_draft.clone();
                self.editing = false;
            }
            KeyCode::Backspace => {
                if self.cursor > 0 {
                    let byte = self.byte_index(self.cursor - 1);
                    self.prompt_draft.remove(byte);
                    self.cursor -= 1;
                }
            }
            KeyCode::Delete => {
                if self.cursor < self.prompt_draft.chars().count() {
                    let byte = self.byte_index(self.cursor);
                    self.prompt_draft.remove(byte);
                }
            }
            KeyCode::Left => self.cursor = self.cursor.saturating_sub(1),
            KeyCode::Right => {
                if self.cursor < self.prompt_draft.chars().count() {
                    self.cursor += 1;
                }
            }
            KeyCode::Home => self.cursor = 0,
            KeyCode::End => self.cursor = self.prompt_draft.chars().count(),
            KeyCode::Char(c) => {
                if !key.modifiers.contains(KeyModifiers::CONTROL)
                    && self.prompt_draft.chars().count() < MAX_PROMPT
                {
                    let byte = self.byte_index(self.cursor);
                    self.prompt_draft.insert(byte, c);
                    self.cursor += 1;
                }
            }
            _ => {}
        }
    }

    fn byte_index(&self, char_idx: usize) -> usize {
        self.prompt_draft
            .char_indices()
            .nth(char_idx)
            .map(|(idx, _)| idx)
            .unwrap_or(self.prompt_draft.len())
    }

    fn on_guide_key(&mut self, key: KeyEvent, scroll: usize) {
        match key.code {
            KeyCode::Esc | KeyCode::Char('h') => self.modal = Modal::None,
            KeyCode::Down | KeyCode::Char('j') => self.modal = Modal::Guide { scroll: scroll + 1 },
            KeyCode::Up | KeyCode::Char('k') => self.modal = Modal::Guide { scroll: scroll.saturating_sub(1) },
            KeyCode::PageDown => self.modal = Modal::Guide { scroll: scroll + 10 },
            KeyCode::PageUp => self.modal = Modal::Guide { scroll: scroll.saturating_sub(10) },
            KeyCode::Char('q') => self.should_quit = true,
            _ => {}
        }
    }

    fn on_history_key(&mut self, key: KeyEvent, action: HistoryAction, tx: &Sender<Command>) {
        match key.code {
            KeyCode::Esc => self.modal = Modal::None,
            KeyCode::Char(c) if ('1'..='9').contains(&c) => {
                let idx = c as usize - '1' as usize;
                if let Some(record) = self.records.get(idx).cloned() {
                    match action {
                        HistoryAction::Play => {
                            self.modal = Modal::None;
                            self.send(tx, Command::PlayHistory(record.session_id));
                        }
                        HistoryAction::Rerun => {
                            self.modal = Modal::DurationPicker {
                                record: idx,
                                extend: false,
                            };
                        }
                        HistoryAction::Extend => {
                            self.modal = Modal::DurationPicker {
                                record: idx,
                                extend: true,
                            };
                        }
                    }
                }
            }
            _ => {}
        }
    }

    fn on_duration_key(
        &mut self,
        key: KeyEvent,
        record: usize,
        extend: bool,
        tx: &Sender<Command>,
    ) {
        match key.code {
            KeyCode::Esc => self.modal = Modal::None,
            KeyCode::Enter => {
                if let Some(record_item) = self.records.get(record) {
                    let minutes = record_item.minutes();
                    let longer = self.next_longer_duration(minutes);
                    self.dispatch_duration_pick(record, longer, extend, tx);
                }
            }
            KeyCode::Char(c) if ('1'..='9').contains(&c) => {
                let idx = c as usize - '1' as usize;
                if let Some(&minutes) = self.options.durations.get(idx) {
                    self.dispatch_duration_pick(record, minutes, extend, tx);
                }
            }
            _ => {}
        }
    }

    fn open_skins(&mut self, tx: &Sender<Command>) {
        let idx = self
            .skins
            .iter()
            .position(|skin| skin.id == self.active_skin_id)
            .unwrap_or(0);
        self.modal = Modal::Skins { idx, scroll: 0 };
        self.skin_importing = false;
        self.skin_searching = false;
        self.skin_search_query.clear();
        self.skin_search_cursor = 0;
        self.skin_search_results.clear();
        self.skin_searched_query.clear();
        self.send(tx, Command::RefreshSkins);
    }

    /// Applies a resolved skin: palette, visualizer, and the automatic chrome
    /// state. Builtin entries also sync 't' theme cycling; `announce` toasts.
    pub fn apply_skin(&mut self, entry: &SkinEntry, announce: bool) {
        self.palette = Palette::from_skin(&entry.palette);
        self.vis = VisPalette::from_spec(&entry.vis);
        self.active_skin_id = entry.id.clone();
        self.classic_chrome = entry.source != "builtin";
        if entry.source == "builtin" {
            if let Some(idx) = self
                .options
                .themes
                .iter()
                .position(|theme| theme.name == entry.name)
            {
                self.theme_idx = idx;
            }
        }
        if announce {
            self.toast(format!("skin: {}", entry.name), ToastKind::Ok);
        }
    }

    /// Daemon skin list + active id: refreshes the list and silently applies
    /// the active skin when it resolves (startup and after select/import).
    pub fn apply_skins(&mut self, skins: Vec<SkinEntry>, active: String) {
        self.skins = skins;
        self.active_skin_id = active.clone();
        if let Some(entry) = self.skins.iter().find(|skin| skin.id == active).cloned() {
            self.apply_skin(&entry, false);
        }
    }

    /// Museum search results: park the cursor on the first row. A response
    /// that lands after search mode closed is stale and dropped.
    pub fn apply_skin_search(&mut self, query: String, results: Vec<MuseumHit>) {
        if !self.skin_searching {
            return;
        }
        self.skin_search_results = results;
        self.skin_searched_query = query;
        // results may land while the user keeps editing: park the caret at
        // the end of the current draft so further typing appends
        self.skin_search_cursor = self.skin_search_query.chars().count();
        self.modal = Modal::Skins { idx: 0, scroll: 0 };
    }

    /// Header label: the active skin's name, or the current theme when none.
    pub fn active_skin_name(&self) -> String {
        if self.active_skin_id.is_empty() {
            return self.theme_name();
        }
        self.skins
            .iter()
            .find(|skin| skin.id == self.active_skin_id)
            .map(|skin| skin.name.clone())
            .unwrap_or_else(|| self.theme_name())
    }

    fn on_skins_key(&mut self, key: KeyEvent, tx: &Sender<Command>) {
        if self.skin_searching {
            self.on_skin_search_key(key, tx);
            return;
        }
        if self.skin_importing {
            self.on_skin_import_key(key, tx);
            return;
        }
        match key.code {
            KeyCode::Esc => self.modal = Modal::None,
            KeyCode::Down | KeyCode::Char('j') => {
                if let Modal::Skins { idx, .. } = self.modal {
                    let next = (idx + 1).min(self.skins.len().saturating_sub(1));
                    self.modal = Modal::Skins {
                        idx: next,
                        scroll: next,
                    };
                }
            }
            KeyCode::Up | KeyCode::Char('k') => {
                if let Modal::Skins { idx, .. } = self.modal {
                    let next = idx.saturating_sub(1);
                    self.modal = Modal::Skins {
                        idx: next,
                        scroll: next,
                    };
                }
            }
            KeyCode::Enter => {
                if let Modal::Skins { idx, .. } = self.modal {
                    if let Some(skin) = self.skins.get(idx) {
                        let id = skin.id.clone();
                        self.modal = Modal::None;
                        self.send(tx, Command::SelectSkin(id));
                    }
                }
            }
            KeyCode::Char('i') => {
                self.skin_importing = true;
                self.skin_import_draft.clear();
                self.skin_import_cursor = 0;
            }
            KeyCode::Char('s') => {
                self.skin_searching = true;
                self.skin_search_query.clear();
                self.skin_search_cursor = 0;
                self.skin_search_results.clear();
                self.skin_searched_query.clear();
            }
            _ => {}
        }
    }

    /// Museum search mode keys: free text in, install on Enter, Esc back to
    /// the list. Up/Down browse results exactly like the list mode.
    fn on_skin_search_key(&mut self, key: KeyEvent, tx: &Sender<Command>) {
        match key.code {
            KeyCode::Esc => {
                self.skin_searching = false;
                self.skin_search_query.clear();
                self.skin_search_cursor = 0;
                self.skin_search_results.clear();
                self.skin_searched_query.clear();
            }
            KeyCode::Enter => {
                let query = self.skin_search_query.trim().to_string();
                if query.is_empty() {
                    self.toast("search query is empty", ToastKind::Err);
                    return;
                }
                let highlighted = match self.modal {
                    Modal::Skins { idx, .. } => idx,
                    _ => 0,
                };
                if !self.skin_search_results.is_empty() && query == self.skin_searched_query {
                    if let Some(hit) = self.skin_search_results.get(highlighted).cloned() {
                        self.modal = Modal::None;
                        self.skin_searching = false;
                        self.send(tx, Command::MuseumInstall(hit.md5));
                    }
                } else {
                    self.send(tx, Command::MuseumSearch(query));
                }
            }
            KeyCode::Up => {
                if let Modal::Skins { idx, .. } = self.modal {
                    let next = idx.saturating_sub(1);
                    self.modal = Modal::Skins { idx: next, scroll: next };
                }
            }
            KeyCode::Down => {
                if let Modal::Skins { idx, .. } = self.modal {
                    let next = (idx + 1).min(self.skin_search_results.len().saturating_sub(1));
                    self.modal = Modal::Skins { idx: next, scroll: next };
                }
            }
            KeyCode::Backspace => {
                if self.skin_search_cursor > 0 {
                    let byte = self.skin_search_byte_index(self.skin_search_cursor - 1);
                    self.skin_search_query.remove(byte);
                    self.skin_search_cursor -= 1;
                }
            }
            KeyCode::Delete => {
                if self.skin_search_cursor < self.skin_search_query.chars().count() {
                    let byte = self.skin_search_byte_index(self.skin_search_cursor);
                    self.skin_search_query.remove(byte);
                }
            }
            KeyCode::Left => {
                self.skin_search_cursor = self.skin_search_cursor.saturating_sub(1);
            }
            KeyCode::Right => {
                if self.skin_search_cursor < self.skin_search_query.chars().count() {
                    self.skin_search_cursor += 1;
                }
            }
            KeyCode::Char(c) => {
                if !key.modifiers.contains(KeyModifiers::CONTROL)
                    && self.skin_search_query.chars().count() < 256
                {
                    let byte = self.skin_search_byte_index(self.skin_search_cursor);
                    self.skin_search_query.insert(byte, c);
                    self.skin_search_cursor += 1;
                }
            }
            _ => {}
        }
    }

    fn skin_search_byte_index(&self, char_idx: usize) -> usize {
        self.skin_search_query
            .char_indices()
            .nth(char_idx)
            .map(|(idx, _)| idx)
            .unwrap_or(self.skin_search_query.len())
    }

    fn on_skin_import_key(&mut self, key: KeyEvent, tx: &Sender<Command>) {
        match key.code {
            KeyCode::Esc => {
                self.skin_importing = false;
                self.skin_import_draft.clear();
                self.skin_import_cursor = 0;
            }
            KeyCode::Enter => {
                let path = self.skin_import_draft.trim().to_string();
                if path.is_empty() {
                    self.toast("skin path is empty", ToastKind::Err);
                    return;
                }
                self.skin_importing = false;
                self.send(tx, Command::ImportSkin(path));
            }
            KeyCode::Backspace => {
                if self.skin_import_cursor > 0 {
                    let byte = self.skin_import_byte_index(self.skin_import_cursor - 1);
                    self.skin_import_draft.remove(byte);
                    self.skin_import_cursor -= 1;
                }
            }
            KeyCode::Delete => {
                if self.skin_import_cursor < self.skin_import_draft.chars().count() {
                    let byte = self.skin_import_byte_index(self.skin_import_cursor);
                    self.skin_import_draft.remove(byte);
                }
            }
            KeyCode::Left => {
                self.skin_import_cursor = self.skin_import_cursor.saturating_sub(1)
            }
            KeyCode::Right => {
                if self.skin_import_cursor < self.skin_import_draft.chars().count() {
                    self.skin_import_cursor += 1;
                }
            }
            KeyCode::Char(c) => {
                if !key.modifiers.contains(KeyModifiers::CONTROL)
                    && self.skin_import_draft.chars().count() < 256
                {
                    let byte = self.skin_import_byte_index(self.skin_import_cursor);
                    self.skin_import_draft.insert(byte, c);
                    self.skin_import_cursor += 1;
                }
            }
            _ => {}
        }
    }

    fn skin_import_byte_index(&self, char_idx: usize) -> usize {
        self.skin_import_draft
            .char_indices()
            .nth(char_idx)
            .map(|(idx, _)| idx)
            .unwrap_or(self.skin_import_draft.len())
    }

    /// Classic transport strip dispatch: mirrors the key bindings for the
    /// Winamp-style buttons rendered when classic chrome is active.
    fn dispatch_transport(&mut self, action: TransportAction, tx: &Sender<Command>) {
        match action {
            TransportAction::Restart => self.send(tx, Command::Restart),
            TransportAction::Play => match self.status.state.as_str() {
                "paused" => self.send(tx, Command::Resume),
                "ready" | "playing" => self.send(tx, Command::Restart),
                _ => {
                    let payload = self.start_payload();
                    self.send(tx, Command::Start(payload));
                }
            },
            TransportAction::Pause => self.send(tx, Command::Pause),
            TransportAction::Stop => self.send(tx, Command::Stop),
            TransportAction::Next => self.send(tx, Command::PlayNext),
            TransportAction::Export => {
                self.export_draft = EXPORT_DEFAULT_DIR.to_string();
                self.export_cursor = EXPORT_DEFAULT_DIR.chars().count();
                self.modal = Modal::Export;
            }
        }
    }

    fn on_export_key(&mut self, key: KeyEvent, tx: &Sender<Command>) {
        match key.code {
            KeyCode::Esc => self.modal = Modal::None,
            KeyCode::Enter => {
                let directory = self.export_draft.trim().to_string();
                if directory.is_empty() {
                    self.toast("export directory is empty", ToastKind::Err);
                    return;
                }
                self.modal = Modal::None;
                self.send(tx, Command::Export(directory));
            }
            KeyCode::Backspace => {
                if self.export_cursor > 0 {
                    let byte = self.export_byte_index(self.export_cursor - 1);
                    self.export_draft.remove(byte);
                    self.export_cursor -= 1;
                }
            }
            KeyCode::Delete => {
                if self.export_cursor < self.export_draft.chars().count() {
                    let byte = self.export_byte_index(self.export_cursor);
                    self.export_draft.remove(byte);
                }
            }
            KeyCode::Left => self.export_cursor = self.export_cursor.saturating_sub(1),
            KeyCode::Right => {
                if self.export_cursor < self.export_draft.chars().count() {
                    self.export_cursor += 1;
                }
            }
            KeyCode::Char(c) => {
                if !key.modifiers.contains(KeyModifiers::CONTROL)
                    && self.export_draft.chars().count() < 256
                {
                    let byte = self.export_byte_index(self.export_cursor);
                    self.export_draft.insert(byte, c);
                    self.export_cursor += 1;
                }
            }
            _ => {}
        }
    }

    fn export_byte_index(&self, char_idx: usize) -> usize {
        self.export_draft
            .char_indices()
            .nth(char_idx)
            .map(|(idx, _)| idx)
            .unwrap_or(self.export_draft.len())
    }

    /// Syncs the selection UI from a rerun request echoed by the daemon.
    pub fn apply_rerun_request(&mut self, request: &Value) {
        let set_idx = |idx: &mut usize, items: &[OptionItem], value: &str| {
            if let Some(pos) = items.iter().position(|item| item.value == value) {
                *idx = pos;
            }
        };
        if let Some(value) = request.get("focus").and_then(Value::as_str) {
            set_idx(&mut self.sel.focus, &self.options.focus, value);
        }
        if let Some(value) = request.get("preset").and_then(Value::as_str) {
            set_idx(&mut self.sel.preset, &self.options.preset, value);
        }
        if let Some(value) = request.get("energy").and_then(Value::as_str) {
            set_idx(&mut self.sel.energy, &self.options.energy, value);
        }
        if let Some(minutes) = request.get("duration_minutes").and_then(Value::as_i64) {
            if let Some(pos) = self
                .options
                .durations
                .iter()
                .position(|d| *d as i64 == minutes)
            {
                self.sel.duration = pos;
            }
        }
        if let Some(tags) = request.get("style_tags").and_then(Value::as_array) {
            let joined = tags
                .iter()
                .filter_map(Value::as_str)
                .collect::<Vec<_>>()
                .join(", ");
            set_idx(&mut self.sel.style, &self.options.style, &joined);
        }
        if let Some(value) = request.get("vibe").and_then(Value::as_str) {
            set_idx(&mut self.sel.vibe, &self.options.vibe, value);
        }
        if let Some(value) = request.get("master_profile").and_then(Value::as_str) {
            set_idx(&mut self.sel.master, &self.options.master, value);
        } else if request.get("master_profile").is_some_and(Value::is_null) {
            self.sel.master = index_of_items(&self.options.master, "auto");
        }
        if let Some(prompt) = request.get("prompt").and_then(Value::as_str) {
            self.prompt = prompt.to_string();
        }
        if let Some(mode) = request.get("vocal_mode").and_then(Value::as_str) {
            self.vocal_mode = if mode == "vocals" {
                VocalMode::Vocals
            } else {
                VocalMode::Instrumental
            };
        }
    }

    /// True when the status transitioned into "playing" (refresh history then).
    pub fn took_playback_transition(&mut self) -> bool {
        let state = self.status.state.clone();
        let entered = state == "playing" && self.last_state != "playing";
        self.last_state = state;
        entered
    }

    /// True once when a newly generated background session lands in `queued_session_id`.
    pub fn took_queue_transition(&mut self) -> bool {
        let current = self.status.queued_session_id.clone();
        let entered = current.is_some() && current != self.last_queued_id;
        self.last_queued_id = current;
        entered
    }
}

fn index_of_items(items: &[OptionItem], value: &str) -> usize {
    items
        .iter()
        .position(|item| item.value == value)
        .unwrap_or(0)
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;

    fn test_options() -> OptionsPayload {
        serde_json::from_value(json!({
            "focus": [
                {"value": "deep_work", "description": "sustained attention"},
                {"value": "coding", "description": "engineering focus"}
            ],
            "preset": [
                {"value": "classic_lofi", "description": "dusty vinyl", "genre_tags": "lofi", "tempo_range": [70, 85]},
                {"value": "neo_soul", "description": "warm keys", "genre_tags": "soul", "tempo_range": [60, 80]}
            ],
            "energy": [
                {"value": "low", "description": "sparse"},
                {"value": "steady", "description": "consistent"}
            ],
            "style": [
                {"value": "lofi, neo_soul", "description": "dusty + warm"},
                {"value": "jazz", "description": "swing"}
            ],
            "vibe": [
                {"value": "auto", "description": "follows preset"},
                {"value": "rainy_melancholy", "description": "overcast window rain"},
                {"value": "midnight_flow", "description": "nocturnal groove"}
            ],
            "master": [
                {"value": "auto", "description": "match preset automatically"},
                {"value": "studio", "description": "balanced clarity"},
                {"value": "warm_tape", "description": "analog tape warmth"}
            ],
            "durations": [5, 25, 30, 45, 60, 90],
            "themes": [{
                "name": "city_pop", "description": "neon dusk", "label": "dim", "value": "#e8dcc8",
                "desc": "#9a8f80", "accent": "#d4a25c", "info": "#7fb3d3", "ok": "#8fbc8f", "error": "#d97757"
            }, {
                "name": "paper", "description": "warm minimal", "label": "dim", "value": "#3a3a3a",
                "desc": "#8a8a8a", "accent": "#c2703d", "info": "#5f87af", "ok": "#6a8f6a", "error": "#b85450"
            }],
            "default_theme": "city_pop"
        }))
        .unwrap()
    }

    pub(crate) fn test_app() -> App {
        let mut app = App::new(test_options());
        app.init_selection();
        app
    }

    #[test]
    fn selection_defaults_match_textual_app() {
        let app = test_app();
        assert_eq!(app.options.focus[app.sel.focus].value, "deep_work");
        assert_eq!(app.options.preset[app.sel.preset].value, "classic_lofi");
        assert_eq!(app.options.durations[app.sel.duration], 30);
        assert_eq!(app.options.energy[app.sel.energy].value, "steady");
        assert_eq!(app.options.style[app.sel.style].value, "lofi, neo_soul");
        assert_eq!(app.vocal_mode, VocalMode::Instrumental);
        assert_eq!(app.options.vibe[app.sel.vibe].value, "auto");
        assert_eq!(app.options.master[app.sel.master].value, "auto");
    }

    #[test]
    fn cycle_idx_wraps_both_ways() {
        assert_eq!(App::cycle_idx(4, 3, 1), 0);
        assert_eq!(App::cycle_idx(4, 0, -1), 3);
        assert_eq!(App::cycle_idx(1, 0, 5), 0);
        assert_eq!(App::cycle_idx(0, 0, 1), 0);
    }

    #[test]
    fn style_tags_parse() {
        assert_eq!(App::parse_style_tags("lofi, neo_soul"), vec!["lofi", "neo_soul"]);
        assert_eq!(App::parse_style_tags("  "), Vec::<String>::new());
        assert_eq!(App::parse_style_tags("jazz"), vec!["jazz"]);
    }

    #[test]
    fn next_longer_duration_picks_and_clamps() {
        let app = test_app();
        assert_eq!(app.next_longer_duration(30), 45);
        assert_eq!(app.next_longer_duration(5), 25);
        assert_eq!(app.next_longer_duration(90), 90);
    }

    #[test]
    fn start_payload_matches_session_request_shape() {
        let app = test_app();
        let payload = app.start_payload();
        assert_eq!(payload["focus"], "deep_work");
        assert_eq!(payload["preset"], "classic_lofi");
        assert_eq!(payload["duration_minutes"], 30);
        assert_eq!(payload["energy"], "steady");
        assert_eq!(payload["vibe"], "auto");
        assert_eq!(payload["master_profile"], "auto");
        assert_eq!(payload["style_tags"], json!(["lofi", "neo_soul"]));
        assert_eq!(payload["avoid_tags"], json!(["vocals"]));
        assert_eq!(payload["vocal_mode"], "instrumental");
    }

    #[test]
    fn prompt_editing_inserts_backspaces_and_commits() {
        let (tx, _rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        app.on_key(key(KeyCode::Char('i')), &tx);
        assert!(app.editing);
        for c in "rain".chars() {
            app.on_key(key(KeyCode::Char(c)), &tx);
        }
        assert_eq!(app.prompt_draft, "rain");
        app.on_key(key(KeyCode::Backspace), &tx);
        assert_eq!(app.prompt_draft, "rai");
        app.on_key(key(KeyCode::Enter), &tx);
        assert!(!app.editing);
        assert_eq!(app.prompt, "rai");
    }

    #[test]
    fn prompt_editing_esc_reverts() {
        let (tx, _rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        app.prompt = "keep".to_string();
        app.on_key(key(KeyCode::Char('i')), &tx);
        app.on_key(key(KeyCode::Char('x')), &tx);
        app.on_key(key(KeyCode::Esc), &tx);
        assert_eq!(app.prompt, "keep");
        assert!(!app.editing);
    }

    #[test]
    fn prompt_length_is_capped() {
        let (tx, _rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        app.on_key(key(KeyCode::Char('i')), &tx);
        for _ in 0..(MAX_PROMPT + 50) {
            app.on_key(key(KeyCode::Char('a')), &tx);
        }
        assert_eq!(app.prompt_draft.chars().count(), MAX_PROMPT);
    }

    #[test]
    fn eq_heights_stay_in_range_for_all_states() {
        let mut app = test_app();
        for state in ["idle", "planning", "generating", "ready", "playing", "paused", "error"] {
            app.status.state = state.to_string();
            for i in [0, 7, 42, EQ_BARS - 1] {
                let h = app.eq_height(i);
                assert!(h <= 7, "state {state} bar {i} height {h}");
            }
        }
    }

    #[test]
    fn display_position_interpolates_while_playing() {
        let mut app = test_app();
        app.status.state = "playing".to_string();
        app.status.position_seconds = 10.0;
        app.status.duration_seconds = 60.0;
        app.status_at = std::time::Instant::now();
        let pos = app.display_position();
        assert!((10.0..=60.0).contains(&pos));

        app.status.position_seconds = 59.0;
        app.status.duration_seconds = 60.0;
        std::thread::sleep(std::time::Duration::from_millis(5));
        assert!(app.display_position() <= 60.0);
    }

    #[test]
    fn theme_cycles_and_recolors() {
        let mut app = test_app();
        assert_eq!(app.theme_name(), "city_pop");
        app.cycle_theme();
        assert_eq!(app.theme_name(), "paper");
        assert_eq!(app.palette.accent, ratatui::style::Color::Rgb(0xc2, 0x70, 0x3d));
        app.cycle_theme();
        assert_eq!(app.theme_name(), "city_pop");
    }

    #[test]
    fn rerun_request_syncs_selection() {
        let mut app = test_app();
        let request = json!({
            "focus": "coding", "preset": "neo_soul", "duration_minutes": 45,
            "energy": "low", "style_tags": ["jazz"], "prompt": "custom",
            "vocal_mode": "vocals", "vibe": "midnight_flow", "master_profile": "warm_tape"
        });
        app.apply_rerun_request(&request);
        assert_eq!(app.options.focus[app.sel.focus].value, "coding");
        assert_eq!(app.options.preset[app.sel.preset].value, "neo_soul");
        assert_eq!(app.options.durations[app.sel.duration], 45);
        assert_eq!(app.options.energy[app.sel.energy].value, "low");
        assert_eq!(app.options.style[app.sel.style].value, "jazz");
        assert_eq!(app.prompt, "custom");
        assert_eq!(app.vocal_mode, VocalMode::Vocals);
        assert_eq!(app.options.vibe[app.sel.vibe].value, "midnight_flow");
        assert_eq!(app.options.master[app.sel.master].value, "warm_tape");
    }

    #[test]
    fn playback_transition_detected_once() {
        let mut app = test_app();
        app.status.state = "generating".to_string();
        assert!(!app.took_playback_transition());
        app.status.state = "playing".to_string();
        assert!(app.took_playback_transition());
        assert!(!app.took_playback_transition());
    }

    #[test]
    fn key_5_cycles_vibe() {
        let (tx, _rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        assert_eq!(app.options.vibe[app.sel.vibe].value, "auto");
        app.on_key(key(KeyCode::Char('5')), &tx);
        assert_eq!(app.options.vibe[app.sel.vibe].value, "rainy_melancholy");
        app.on_key(key(KeyCode::Char('5')), &tx);
        assert_eq!(app.options.vibe[app.sel.vibe].value, "midnight_flow");
        app.on_key(key(KeyCode::Char('5')), &tx);
        assert_eq!(app.options.vibe[app.sel.vibe].value, "auto");
    }

    #[test]
    fn key_6_and_mouse_cycle_master_profile() {
        let (tx, _rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        assert_eq!(app.options.master[app.sel.master].value, "auto");
        app.on_key(key(KeyCode::Char('6')), &tx);
        assert_eq!(app.options.master[app.sel.master].value, "studio");
        assert_eq!(app.start_payload()["master_profile"], "studio");
        app.on_key(key(KeyCode::Char('6')), &tx);
        assert_eq!(app.options.master[app.sel.master].value, "warm_tape");

        render_for_test(&mut app);
        let (mx, my) = region_center(&app, ClickTarget::Setting(SettingField::Master));
        app.on_mouse(mouse_ev(MouseEventKind::Down(MouseButton::Left), mx, my), &tx);
        assert_eq!(app.options.master[app.sel.master].value, "auto");
        app.on_mouse(mouse_ev(MouseEventKind::ScrollDown, mx, my), &tx);
        assert_eq!(app.options.master[app.sel.master].value, "studio");
    }

    #[test]
    fn key_w_toggles_viz_mode() {
        let (tx, _rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        assert_eq!(app.viz_mode, VizMode::Spectrum);
        app.on_key(key(KeyCode::Char('w')), &tx);
        assert_eq!(app.viz_mode, VizMode::Oscilloscope);
        app.on_key(key(KeyCode::Char('w')), &tx);
        assert_eq!(app.viz_mode, VizMode::Spectrum);
    }

    #[test]
    fn apply_meter_and_tick_visualizer_drive_live_eq_heights() {
        let mut app = test_app();
        app.status.state = "playing".to_string();
        let mut bands = vec![0.0; 32];
        for b in &mut bands[..8] {
            *b = 1.0;
        }
        app.apply_meter(AudioMeter {
            active: true,
            bands,
            wave: vec![0.0, 0.8, -0.8, 0.2],
            rms: 0.4,
            peak: 0.8,
        });
        for _ in 0..8 {
            app.tick_visualizer();
        }
        assert!(app.eq_height(2) > app.eq_height(EQ_BARS - 4));
        assert!(app.smooth_wave.iter().any(|w| w.abs() > 0.1));

        app.apply_meter(AudioMeter {
            active: false,
            ..Default::default()
        });
        let before = app.smooth_bands[2];
        app.tick_visualizer();
        assert!(app.smooth_bands[2] < before);
    }

    #[test]
    fn eq_peaks_snap_up_to_live_levels() {
        let mut app = test_app();
        app.status.state = "playing".to_string();
        app.apply_meter(AudioMeter {
            active: true,
            bands: vec![1.0; 32],
            wave: vec![0.0; 4],
            rms: 0.5,
            peak: 1.0,
        });
        app.tick_visualizer();
        assert!(
            app.eq_peaks[2] > 0.9,
            "peak should snap up to the live level"
        );
        assert!(app.eq_peaks.iter().all(|p| *p <= 1.0));
    }

    #[test]
    fn eq_peaks_decay_with_gravity_when_silence() {
        let mut app = test_app();
        app.status.state = "playing".to_string();
        app.apply_meter(AudioMeter {
            active: true,
            bands: vec![1.0; 32],
            wave: vec![],
            rms: 0.5,
            peak: 1.0,
        });
        app.tick_visualizer();
        let start = app.eq_peaks[2];
        assert!(start > 0.9);
        app.apply_meter(AudioMeter {
            active: false,
            ..Default::default()
        });
        for _ in 0..20 {
            app.tick_visualizer();
        }
        let end = app.eq_peaks[2];
        assert!(end < start, "peak must fall with gravity");
        assert!(
            (0.4..0.6).contains(&end),
            "20 ticks at 0.025 gravity ≈ 0.5, got {end}"
        );
        assert!(app.eq_peaks.iter().all(|p| *p >= 0.0));
    }

    #[test]
    fn eq_peak_height_maps_peaks_to_the_0_to_7_range() {
        let mut app = test_app();
        app.eq_peaks[0] = 1.0;
        app.eq_peaks[1] = 0.5;
        app.eq_peaks[2] = 0.0;
        assert_eq!(app.eq_peak_height(0), 7);
        assert_eq!(app.eq_peak_height(1), 4);
        assert_eq!(app.eq_peak_height(2), 0);
    }

    fn key(code: KeyCode) -> KeyEvent {
        KeyEvent::from(code)
    }

    fn mouse_ev(kind: MouseEventKind, column: u16, row: u16) -> MouseEvent {
        MouseEvent {
            kind,
            column,
            row,
            modifiers: KeyModifiers::NONE,
        }
    }

    fn render_for_test(app: &mut App) {
        let backend = ratatui::backend::TestBackend::new(100, 30);
        let mut terminal = ratatui::Terminal::new(backend).unwrap();
        terminal.draw(|frame| crate::ui::render(frame, app)).unwrap();
    }

    fn region_center(app: &App, target: ClickTarget) -> (u16, u16) {
        let region = app
            .hit_map
            .iter()
            .rev()
            .find(|r| r.target == target)
            .unwrap_or_else(|| panic!("missing hit region for {target:?}"));
        (region.rect.x, region.rect.y)
    }

    #[test]
    fn mouse_cycles_settings_on_left_right_and_scroll() {
        let (tx, _rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        render_for_test(&mut app);

        let (px, py) = region_center(&app, ClickTarget::Setting(SettingField::Preset));
        app.on_mouse(mouse_ev(MouseEventKind::Down(MouseButton::Left), px, py), &tx);
        assert_eq!(app.options.preset[app.sel.preset].value, "neo_soul");

        app.on_mouse(mouse_ev(MouseEventKind::Down(MouseButton::Right), px, py), &tx);
        assert_eq!(app.options.preset[app.sel.preset].value, "classic_lofi");

        // Hovering reveals ‹ / › stepper targets cleanly
        app.on_mouse(mouse_ev(MouseEventKind::Moved, px, py), &tx);
        assert_eq!(app.hover_setting(), Some(SettingField::Preset));
        render_for_test(&mut app);
        let (prev_x, prev_y) = region_center(&app, ClickTarget::SettingPrev(SettingField::Preset));
        app.on_mouse(mouse_ev(MouseEventKind::Down(MouseButton::Left), prev_x, prev_y), &tx);
        assert_eq!(app.options.preset[app.sel.preset].value, "neo_soul");

        let (vx, vy) = region_center(&app, ClickTarget::Setting(SettingField::Vibe));
        app.on_mouse(mouse_ev(MouseEventKind::ScrollDown, vx, vy), &tx);
        assert_eq!(app.options.vibe[app.sel.vibe].value, "rainy_melancholy");
        app.on_mouse(mouse_ev(MouseEventKind::ScrollUp, vx, vy), &tx);
        assert_eq!(app.options.vibe[app.sel.vibe].value, "auto");

        let (dx, dy) = region_center(&app, ClickTarget::Setting(SettingField::Duration));
        app.on_mouse(mouse_ev(MouseEventKind::Down(MouseButton::Left), dx, dy), &tx);
        assert_eq!(app.options.durations[app.sel.duration], 45);

        let (mx, my) = region_center(&app, ClickTarget::Setting(SettingField::VocalMode));
        app.on_mouse(mouse_ev(MouseEventKind::Down(MouseButton::Left), mx, my), &tx);
        assert_eq!(app.vocal_mode, VocalMode::Vocals);

        let (tx_col, tx_row) = region_center(&app, ClickTarget::Setting(SettingField::Theme));
        app.on_mouse(
            mouse_ev(MouseEventKind::Down(MouseButton::Left), tx_col, tx_row),
            &tx,
        );
        assert_eq!(app.theme_name(), "paper");
    }

    #[test]
    fn mouse_click_prompt_edits_and_outside_click_commits() {
        let (tx, _rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        render_for_test(&mut app);

        let (px, py) = region_center(&app, ClickTarget::Setting(SettingField::Prompt));
        app.on_mouse(mouse_ev(MouseEventKind::Down(MouseButton::Left), px, py), &tx);
        assert!(app.editing);
        for c in "rain".chars() {
            app.on_key(key(KeyCode::Char(c)), &tx);
        }

        let (mx, my) = region_center(&app, ClickTarget::Setting(SettingField::VocalMode));
        app.on_mouse(mouse_ev(MouseEventKind::Down(MouseButton::Left), mx, my), &tx);
        assert!(!app.editing);
        assert_eq!(app.prompt, "rain");
        assert_eq!(app.vocal_mode, VocalMode::Vocals);
    }

    #[test]
    fn mouse_toggles_visualizer_plays_recent_and_handles_modals() {
        let (tx, rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        app.records.push(Record {
            session_id: "abc12345-6789".to_string(),
            preset: "classic_lofi".to_string(),
            focus: "deep_work".to_string(),
            created_at: "2026-12-12T20:00".to_string(),
            duration_seconds: 300,
            ..Default::default()
        });
        render_for_test(&mut app);

        let (vx, vy) = region_center(&app, ClickTarget::Visualizer);
        app.on_mouse(mouse_ev(MouseEventKind::Down(MouseButton::Left), vx, vy), &tx);
        assert_eq!(app.viz_mode, VizMode::Oscilloscope);

        let (rx_col, rx_row) = region_center(&app, ClickTarget::RecentSession(0));
        app.on_mouse(
            mouse_ev(MouseEventKind::Down(MouseButton::Left), rx_col, rx_row),
            &tx,
        );
        match rx.try_recv().unwrap() {
            Command::PlayHistory(id) => assert_eq!(id, "abc12345-6789"),
            other => panic!("expected PlayHistory, got {other:?}"),
        }

        app.modal = Modal::Guide { scroll: 0 };
        render_for_test(&mut app);
        app.on_mouse(mouse_ev(MouseEventKind::ScrollDown, 50, 15), &tx);
        assert_eq!(app.modal, Modal::Guide { scroll: 3 });
        app.on_mouse(mouse_ev(MouseEventKind::Down(MouseButton::Left), 0, 0), &tx);
        assert_eq!(app.modal, Modal::None);
    }

    #[test]
    fn key_and_mouse_handle_background_queue_play_next_and_cancel() {
        let (tx, rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        app.status.state = "playing".to_string();
        app.status.duration_seconds = 120.0;
        app.status.position_seconds = 10.0;
        app.status.generating = true;
        app.status.generation_progress = 0.4;
        app.status.generation_message = "generating chunk 1/2".to_string();
        assert!(app.status.is_background_generating());
        assert!(!app.status.is_generating());

        render_for_test(&mut app);
        let (cx, cy) = region_center(&app, ClickTarget::CancelGeneration);
        app.on_mouse(mouse_ev(MouseEventKind::Down(MouseButton::Left), cx, cy), &tx);
        assert!(matches!(rx.try_recv().unwrap(), Command::CancelGeneration));

        app.status.generating = false;
        app.status.queued_session_id = Some("next-123".to_string());
        app.status.queued_preset = Some("neo_soul".to_string());
        assert!(app.took_queue_transition());
        assert!(!app.took_queue_transition());

        render_for_test(&mut app);
        let (nx, ny) = region_center(&app, ClickTarget::PlayNext);
        app.on_mouse(mouse_ev(MouseEventKind::Down(MouseButton::Left), nx, ny), &tx);
        assert!(matches!(rx.try_recv().unwrap(), Command::PlayNext));

        app.on_key(key(KeyCode::Char('n')), &tx);
        assert!(matches!(rx.try_recv().unwrap(), Command::PlayNext));
    }

    #[test]
    fn extend_key_picks_active_record_or_history_and_dispatches_longer_duration() {
        let (tx, rx) = std::sync::mpsc::channel();
        let mut app = test_app();

        // No active session -> g opens history selector in Extend mode.
        app.records.push(Record {
            session_id: "clip-5m-1111".to_string(),
            preset: "classic_lofi".to_string(),
            focus: "deep_work".to_string(),
            created_at: "2026-12-12T20:00".to_string(),
            duration_seconds: 300,
            ..Default::default()
        });
        app.on_key(key(KeyCode::Char('g')), &tx);
        assert_eq!(
            app.modal,
            Modal::History {
                action: HistoryAction::Extend
            }
        );

        // Selecting record 1 opens DurationPicker in extend mode.
        app.on_key(key(KeyCode::Char('1')), &tx);
        assert_eq!(
            app.modal,
            Modal::DurationPicker {
                record: 0,
                extend: true
            }
        );

        // Picking 5m (index 0) is rejected because 5m <= 5m clip.
        app.on_key(key(KeyCode::Char('1')), &tx);
        assert!(rx.try_recv().is_err());
        assert_eq!(
            app.modal,
            Modal::DurationPicker {
                record: 0,
                extend: true
            }
        );

        // Active session in records -> g jumps directly to DurationPicker in extend mode.
        app.modal = Modal::None;
        app.status.active_session_id = Some("clip-5m-1111".to_string());
        app.on_key(key(KeyCode::Char('g')), &tx);
        assert_eq!(
            app.modal,
            Modal::DurationPicker {
                record: 0,
                extend: true
            }
        );

        // Index 6 in durations is 90m -> emits Command::Extend("clip-5m-1111", 90).
        let idx_90 = app
            .options
            .durations
            .iter()
            .position(|&m| m == 90)
            .expect("90m preset duration");
        let digit = char::from_digit((idx_90 + 1) as u32, 10).unwrap();
        app.on_key(key(KeyCode::Char(digit)), &tx);
        assert_eq!(app.modal, Modal::None);
        match rx.try_recv().unwrap() {
            Command::Extend(id, mins) => {
                assert_eq!(id, "clip-5m-1111");
                assert_eq!(mins, 90);
            }
            other => panic!("expected Extend, got {other:?}"),
        }
    }

    fn skin_entry(id: &str, name: &str, source: &str) -> SkinEntry {
        SkinEntry {
            id: id.to_string(),
            name: name.to_string(),
            source: source.to_string(),
            palette: crate::api::SkinPaletteSpec {
                accent: "#ff00aa".to_string(),
                ..Default::default()
            },
            ..Default::default()
        }
    }

    #[test]
    fn k_key_opens_skins_modal_and_refreshes() {
        let (tx, rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        app.on_key(key(KeyCode::Char('k')), &tx);
        assert!(matches!(app.modal, Modal::Skins { idx: 0, scroll: 0 }));
        assert!(matches!(rx.try_recv(), Ok(Command::RefreshSkins)));
    }

    #[test]
    fn apply_skins_sets_palette_vis_and_chrome() {
        let mut app = test_app();
        let wsz = skin_entry("wsz:abc123", "Alpha", "local");
        app.apply_skins(vec![wsz], "wsz:abc123".to_string());
        assert_eq!(app.active_skin_id, "wsz:abc123");
        assert_eq!(
            app.palette.accent,
            ratatui::style::Color::Rgb(255, 0, 170)
        );
        assert!(app.classic_chrome);

        let mut builtin_app = test_app();
        builtin_app.apply_skins(
            vec![skin_entry("builtin:classic", "classic", "builtin")],
            "builtin:classic".to_string(),
        );
        assert!(!builtin_app.classic_chrome);
    }

    #[test]
    fn apply_skin_syncs_builtin_theme_and_toasts() {
        let mut app = test_app();
        let last = app.options.themes.len() - 1;
        let name = app.options.themes[last].name.clone();
        let entry = SkinEntry {
            name: name.clone(),
            source: "builtin".to_string(),
            ..Default::default()
        };
        app.apply_skin(&entry, true);
        assert_eq!(app.theme_idx, last);
        assert!(app.toasts.iter().any(|t| t.msg.contains(&name)));
    }

    #[test]
    fn skins_modal_down_then_enter_selects() {
        let (tx, rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        app.skins = vec![
            skin_entry("wsz:a", "A", "local"),
            skin_entry("wsz:b", "B", "museum"),
        ];
        app.modal = Modal::Skins { idx: 0, scroll: 0 };
        app.on_key(key(KeyCode::Down), &tx);
        assert!(matches!(app.modal, Modal::Skins { idx: 1, .. }));
        app.on_key(key(KeyCode::Enter), &tx);
        assert!(matches!(app.modal, Modal::None));
        assert!(matches!(rx.try_recv(), Ok(Command::SelectSkin(id)) if id == "wsz:b"));
    }

    #[test]
    fn skins_modal_up_clamps_and_esc_closes() {
        let (tx, _rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        app.skins = vec![skin_entry("wsz:a", "A", "local")];
        app.modal = Modal::Skins { idx: 0, scroll: 0 };
        app.on_key(key(KeyCode::Up), &tx);
        assert!(matches!(app.modal, Modal::Skins { idx: 0, .. }));
        app.on_key(key(KeyCode::Esc), &tx);
        assert!(matches!(app.modal, Modal::None));
    }

    #[test]
    fn skins_import_typing_and_enter() {
        let (tx, rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        app.modal = Modal::Skins { idx: 0, scroll: 0 };
        app.on_key(key(KeyCode::Char('i')), &tx);
        assert!(app.skin_importing);
        for ch in "/tmp/x.wsz".chars() {
            app.on_key(key(KeyCode::Char(ch)), &tx);
        }
        assert_eq!(app.skin_import_draft, "/tmp/x.wsz");
        assert_eq!(app.skin_import_cursor, 10);
        app.on_key(key(KeyCode::Enter), &tx);
        assert!(!app.skin_importing);
        assert!(matches!(app.modal, Modal::Skins { .. }));
        assert!(matches!(rx.try_recv(), Ok(Command::ImportSkin(p)) if p == "/tmp/x.wsz"));

        // Esc during import cancels the import but keeps the modal open
        app.on_key(key(KeyCode::Char('i')), &tx);
        app.on_key(key(KeyCode::Esc), &tx);
        assert!(!app.skin_importing);
        assert!(matches!(app.modal, Modal::Skins { .. }));

        // Empty draft + Enter stays in import mode and sends nothing
        app.on_key(key(KeyCode::Char('i')), &tx);
        app.on_key(key(KeyCode::Enter), &tx);
        assert!(app.skin_importing);
        assert!(rx.try_recv().is_err());
    }

    #[test]
    fn modal_skin_row_click_selects() {
        let (tx, rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        app.skins = vec![
            skin_entry("wsz:a", "A", "local"),
            skin_entry("wsz:b", "B", "local"),
        ];
        app.modal = Modal::Skins { idx: 0, scroll: 0 };
        render_for_test(&mut app);
        let (x, y) = region_center(&app, ClickTarget::ModalSkinRow(1));
        app.on_mouse(mouse_ev(MouseEventKind::Down(MouseButton::Left), x, y), &tx);
        assert!(matches!(app.modal, Modal::None));
        assert!(matches!(rx.try_recv(), Ok(Command::SelectSkin(id)) if id == "wsz:b"));
    }

    #[test]
    fn header_skin_name_click_opens_skins_modal() {
        let (tx, _rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        render_for_test(&mut app);
        let (x, y) = region_center(&app, ClickTarget::OpenSkins);
        app.on_mouse(mouse_ev(MouseEventKind::Down(MouseButton::Left), x, y), &tx);
        assert!(matches!(app.modal, Modal::Skins { .. }));
    }

    #[test]
    fn active_skin_name_prefers_active_skin() {
        let mut app = test_app();
        assert_eq!(app.active_skin_name(), app.theme_name());
        app.skins = vec![skin_entry("wsz:a", "Alpha", "local")];
        app.active_skin_id = "wsz:a".to_string();
        assert_eq!(app.active_skin_name(), "Alpha");
        app.active_skin_id = "wsz:missing".to_string();
        assert_eq!(app.active_skin_name(), app.theme_name());
    }

    #[test]
    fn capital_c_toggles_classic_chrome() {
        let (tx, _rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        assert!(!app.classic_chrome);
        app.on_key(key(KeyCode::Char('C')), &tx);
        assert!(app.classic_chrome);
        assert!(app
            .toasts
            .iter()
            .any(|t| t.msg.contains("classic chrome: on")));
        app.on_key(key(KeyCode::Char('C')), &tx);
        assert!(!app.classic_chrome);
        // Ctrl+'C' must not toggle (reserved for future copy semantics)
        app.on_key(
            KeyEvent::new(KeyCode::Char('C'), KeyModifiers::CONTROL),
            &tx,
        );
        assert!(!app.classic_chrome);
    }

    #[test]
    fn transport_clicks_dispatch_commands() {
        let (tx, rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        app.classic_chrome = true;
        render_for_test(&mut app);

        let click = |app: &mut App, action: TransportAction, tx: &Sender<Command>| {
            let (x, y) = region_center(app, ClickTarget::Transport(action));
            app.on_mouse(mouse_ev(MouseEventKind::Down(MouseButton::Left), x, y), tx);
        };

        // paused → Play resumes
        app.status.state = "paused".to_string();
        click(&mut app, TransportAction::Play, &tx);
        assert!(matches!(rx.try_recv(), Ok(Command::Resume)));

        // ready → Play restarts
        app.status.state = "ready".to_string();
        click(&mut app, TransportAction::Play, &tx);
        assert!(matches!(rx.try_recv(), Ok(Command::Restart)));

        click(&mut app, TransportAction::Restart, &tx);
        assert!(matches!(rx.try_recv(), Ok(Command::Restart)));
        click(&mut app, TransportAction::Pause, &tx);
        assert!(matches!(rx.try_recv(), Ok(Command::Pause)));
        click(&mut app, TransportAction::Stop, &tx);
        assert!(matches!(rx.try_recv(), Ok(Command::Stop)));
        click(&mut app, TransportAction::Next, &tx);
        assert!(matches!(rx.try_recv(), Ok(Command::PlayNext)));

        // ^ mirrors the 'e' export modal
        click(&mut app, TransportAction::Export, &tx);
        assert!(matches!(app.modal, Modal::Export));
    }

    fn museum_hit(md5: &str, name: &str) -> crate::api::MuseumHit {
        crate::api::MuseumHit {
            md5: md5.to_string(),
            name: name.to_string(),
            ..Default::default()
        }
    }

    const MD5_A: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const MD5_B: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";

    #[test]
    fn skin_search_mode_queries_and_installs_highlighted() {
        let (tx, rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        app.modal = Modal::Skins { idx: 0, scroll: 0 };
        app.on_key(key(KeyCode::Char('s')), &tx);
        assert!(app.skin_searching);
        for ch in "base".chars() {
            app.on_key(key(KeyCode::Char(ch)), &tx);
        }
        assert_eq!(app.skin_search_query, "base");
        app.on_key(key(KeyCode::Enter), &tx);
        assert!(matches!(rx.try_recv(), Ok(Command::MuseumSearch(q)) if q == "base"));

        // results arrive: cursor resets to the first row
        app.apply_skin_search(
            "base".to_string(),
            vec![museum_hit(MD5_A, "Alpha"), museum_hit(MD5_B, "Beta")],
        );
        assert_eq!(app.skin_search_results.len(), 2);
        assert_eq!(app.skin_searched_query, "base");
        assert!(matches!(app.modal, Modal::Skins { idx: 0, .. }));

        // Down moves through results; Enter installs the highlighted one
        app.on_key(key(KeyCode::Down), &tx);
        assert!(matches!(app.modal, Modal::Skins { idx: 1, .. }));
        app.on_key(key(KeyCode::Enter), &tx);
        assert!(matches!(app.modal, Modal::None));
        assert!(!app.skin_searching);
        assert!(matches!(rx.try_recv(), Ok(Command::MuseumInstall(md5)) if md5 == MD5_B));
    }

    #[test]
    fn skin_search_edited_query_re_searches_and_esc_exits() {
        let (tx, rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        app.modal = Modal::Skins { idx: 0, scroll: 0 };
        app.on_key(key(KeyCode::Char('s')), &tx);
        for ch in "base".chars() {
            app.on_key(key(KeyCode::Char(ch)), &tx);
        }
        app.on_key(key(KeyCode::Enter), &tx);
        assert!(matches!(rx.try_recv(), Ok(Command::MuseumSearch(q)) if q == "base"));
        app.apply_skin_search("base".to_string(), vec![museum_hit(MD5_A, "Alpha")]);
        // edited query → Enter searches again instead of installing
        app.on_key(key(KeyCode::Char('!')), &tx);
        app.on_key(key(KeyCode::Enter), &tx);
        assert!(matches!(rx.try_recv(), Ok(Command::MuseumSearch(q)) if q == "base!"));
        assert!(matches!(app.modal, Modal::Skins { .. }));
        // Esc leaves search mode but keeps the list modal open
        app.on_key(key(KeyCode::Esc), &tx);
        assert!(!app.skin_searching);
        assert!(app.skin_search_query.is_empty());
        assert!(app.skin_search_results.is_empty());
        assert!(matches!(app.modal, Modal::Skins { .. }));
    }

    #[test]
    fn skin_search_empty_query_toasts_and_stays() {
        let (tx, rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        app.modal = Modal::Skins { idx: 0, scroll: 0 };
        app.on_key(key(KeyCode::Char('s')), &tx);
        app.on_key(key(KeyCode::Enter), &tx);
        assert!(rx.try_recv().is_err());
        assert!(app.skin_searching);
        assert!(app.toasts.iter().any(|t| t.msg.contains("empty")));
    }

    #[test]
    fn skin_search_stale_results_are_dropped() {
        let mut app = test_app();
        // search mode never opened → the late response must not pop the modal
        app.apply_skin_search("base".to_string(), vec![museum_hit(MD5_A, "Alpha")]);
        assert!(app.skin_search_results.is_empty());
        assert!(matches!(app.modal, Modal::None));
    }

    #[test]
    fn skin_search_result_click_installs() {
        let (tx, rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        app.modal = Modal::Skins { idx: 0, scroll: 0 };
        app.skin_searching = true;
        app.skin_search_query = "base".to_string();
        app.skin_searched_query = "base".to_string();
        app.skin_search_results =
            vec![museum_hit(MD5_A, "Alpha"), museum_hit(MD5_B, "Beta")];
        render_for_test(&mut app);
        let (x, y) = region_center(&app, ClickTarget::ModalSkinSearchRow(1));
        app.on_mouse(mouse_ev(MouseEventKind::Down(MouseButton::Left), x, y), &tx);
        assert!(matches!(app.modal, Modal::None));
        assert!(!app.skin_searching);
        assert!(matches!(rx.try_recv(), Ok(Command::MuseumInstall(md5)) if md5 == MD5_B));
    }

    #[test]
    fn skins_search_mode_wheel_scroll_clamps_against_results() {
        let (tx, _rx) = std::sync::mpsc::channel();
        let mut app = test_app();
        // nothing installed: the old clamp (skins.len()) pinned scroll at 0
        // and made museum results below the fold unreachable by mouse
        app.skins = vec![];
        app.modal = Modal::Skins { idx: 0, scroll: 0 };
        app.skin_searching = true;
        app.skin_search_results = vec![
            museum_hit(MD5_A, "Alpha"),
            museum_hit(MD5_B, "Beta"),
            museum_hit(&"c".repeat(32), "Gamma"),
        ];
        app.on_mouse(mouse_ev(MouseEventKind::ScrollDown, 5, 5), &tx);
        let Modal::Skins { scroll, .. } = app.modal else {
            panic!("modal closed");
        };
        assert_eq!(scroll, 2, "wheel must scroll through search results");
        app.on_mouse(mouse_ev(MouseEventKind::ScrollDown, 5, 5), &tx);
        let Modal::Skins { scroll, .. } = app.modal else {
            panic!("modal closed");
        };
        assert_eq!(scroll, 2, "scroll must clamp at the last result");
    }
}
