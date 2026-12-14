//! HTTP client + wire types for the `lofi-serve` control daemon.

use std::time::Duration;

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

/// Percent-encode a query string for the museum endpoint (space → `+`).
fn encode_query(value: &str) -> String {
    let mut encoded = String::new();
    for byte in value.bytes() {
        match byte {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => {
                encoded.push(byte as char)
            }
            b' ' => encoded.push('+'),
            _ => encoded.push_str(&format!("%{byte:02X}")),
        }
    }
    encoded
}

#[derive(Debug, Clone, Deserialize, Serialize, Default)]
#[serde(default)]
pub struct Status {
    pub state: String,
    pub message: String,
    pub active_session_id: Option<String>,
    pub progress: f64,
    pub output_path: Option<String>,
    pub error: Option<String>,
    pub recent_sessions: Vec<String>,
    pub chunk_index: u32,
    pub chunk_count: u32,
    pub backend: String,
    pub device: String,
    pub playback: String,
    pub volume: f64,
    pub position_seconds: f64,
    pub duration_seconds: f64,
    #[serde(rename = "loop")]
    pub loop_enabled: bool,
    pub generating: bool,
    pub generation_progress: f64,
    pub generation_message: String,
    pub generation_chunk_index: u32,
    pub generation_chunk_count: u32,
    pub generation_error: Option<String>,
    pub queued_session_id: Option<String>,
    pub queued_preset: Option<String>,
    /// Live playback format from the audio backend; `None` until reported.
    #[serde(default)]
    pub sample_rate: Option<u32>,
    #[serde(default)]
    pub channels: Option<u32>,
}

fn default_corr() -> f64 {
    1.0
}

#[derive(Debug, Clone, Deserialize, Serialize)]
#[serde(default)]
pub struct AudioMeter {
    pub active: bool,
    pub bands: Vec<f64>,
    pub wave: Vec<f64>,
    pub rms: f64,
    pub peak: f64,
    /// Right-channel waveform; empty on legacy mono payloads.
    pub wave_r: Vec<f64>,
    pub rms_l: f64,
    pub rms_r: f64,
    pub peak_l: f64,
    pub peak_r: f64,
    /// Stereo correlation in `-1.0..=1.0`; legacy mono payloads default to
    /// 1.0 (perfectly correlated), which renders as a collapsed mirror.
    #[serde(default = "default_corr")]
    pub corr: f64,
}

impl Default for AudioMeter {
    fn default() -> Self {
        Self {
            active: false,
            bands: Vec::new(),
            wave: Vec::new(),
            rms: 0.0,
            peak: 0.0,
            wave_r: Vec::new(),
            rms_l: 0.0,
            rms_r: 0.0,
            peak_l: 0.0,
            peak_r: 0.0,
            corr: default_corr(),
        }
    }
}

impl Status {
    pub fn connecting() -> Self {
        Self {
            state: "idle".to_string(),
            message: "connecting to lofi-serve…".to_string(),
            ..Default::default()
        }
    }

    pub fn is_generating(&self) -> bool {
        self.state == "planning" || self.state == "generating"
    }

    pub fn is_background_generating(&self) -> bool {
        self.generating && !self.is_generating()
    }
}

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct OptionItem {
    pub value: String,
    pub description: String,
    #[serde(default)]
    pub genre_tags: String,
    #[serde(default)]
    pub tempo_range: Vec<i64>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ThemeSpec {
    pub name: String,
    pub description: String,
    pub label: String,
    pub value: String,
    pub desc: String,
    pub accent: String,
    pub info: String,
    pub ok: String,
    pub error: String,
}

#[derive(Debug, Clone, Deserialize, Default)]
#[serde(default)]
pub struct OptionsPayload {
    pub focus: Vec<OptionItem>,
    pub preset: Vec<OptionItem>,
    pub energy: Vec<OptionItem>,
    pub style: Vec<OptionItem>,
    #[serde(default)]
    pub vibe: Vec<OptionItem>,
    #[serde(default)]
    pub master: Vec<OptionItem>,
    pub durations: Vec<i32>,
    pub themes: Vec<ThemeSpec>,
    pub default_theme: String,
    /// Daemon-persisted visualizer mode ("spectrum" / "scope" / "vu" /
    /// "mirror" / "off"); empty when the daemon has not stored one yet.
    #[serde(default)]
    pub viz_mode: String,
}

/// Palette block of a `/skins` entry — the full wire shape including the
/// optional skin-provided backgrounds.
#[derive(Debug, Clone, Deserialize, Default)]
#[serde(default)]
pub struct SkinPaletteSpec {
    pub name: String,
    pub description: String,
    pub label: String,
    pub value: String,
    pub desc: String,
    pub accent: String,
    pub info: String,
    pub ok: String,
    pub error: String,
    pub bg: Option<String>,
    pub panel_bg: Option<String>,
    pub selected_bg: Option<String>,
}

/// Visualizer block of a `/skins` entry: panel background, peak cap, ramps,
/// and the optional grid-line color.
#[derive(Debug, Clone, Deserialize, Default)]
#[serde(default)]
pub struct VisSpec {
    pub bg: String,
    pub peak: String,
    /// Grid-line color as `#rrggbb`; empty when the skin does not specify one.
    #[serde(default)]
    pub grid: String,
    pub spectrum: Vec<String>,
    pub scope: Vec<String>,
}

/// One selectable skin from `GET /skins`.
#[derive(Debug, Clone, Deserialize, Default)]
#[serde(default)]
pub struct SkinEntry {
    pub id: String,
    pub name: String,
    pub source: String,
    pub wsz_path: Option<String>,
    pub palette: SkinPaletteSpec,
    pub vis: VisSpec,
    pub warnings: Vec<String>,
}

/// One museum search result (daemon-sanitized: no raw URLs, NSFW filtered).
#[derive(Debug, Clone, Deserialize, Serialize, Default)]
#[serde(default)]
pub struct MuseumHit {
    pub md5: String,
    pub name: String,
    pub average_color: Option<String>,
    pub screenshot_url: Option<String>,
    pub installed: bool,
}

#[derive(Debug, Clone, Deserialize, Serialize, Default)]
#[serde(default)]
pub struct Record {
    pub session_id: String,
    pub preset: String,
    pub focus: String,
    pub created_at: String,
    pub duration_seconds: i64,
    pub audio_path: String,
    pub metadata_path: String,
    pub favorite: bool,
    pub seed: i64,
    pub tags: Vec<String>,
}

impl Record {
    pub fn short_id(&self) -> String {
        self.session_id.chars().take(8).collect()
    }

    pub fn minutes(&self) -> i64 {
        (self.duration_seconds as f64 / 60.0).round() as i64
    }

    pub fn date(&self) -> String {
        self.created_at.chars().take(16).collect::<String>().replace('T', " ")
    }
}

/// Small JSON-RPC-ish client over the daemon's HTTP API.
#[derive(Clone)]
pub struct Api {
    base: String,
    agent: ureq::Agent,
}

impl Api {
    pub fn new(base: &str) -> Self {
        let agent: ureq::Agent = ureq::Agent::config_builder()
            .timeout_connect(Some(Duration::from_secs(2)))
            .timeout_per_read(Some(Duration::from_secs(15)))
            .build()
            .into();
        Self {
            base: base.trim_end_matches('/').to_string(),
            agent,
        }
    }

    fn url(&self, path: &str) -> String {
        format!("{}{}", self.base, path)
    }

    fn check_ok(value: &Value) -> Result<(), String> {
        match value.get("ok").and_then(Value::as_bool) {
            Some(true) => Ok(()),
            _ => Err(value
                .get("error")
                .and_then(Value::as_str)
                .unwrap_or("lofi-serve returned an error")
                .to_string()),
        }
    }

    fn parse<T: serde::de::DeserializeOwned>(value: Value, field: &str) -> Result<T, String> {
        Self::check_ok(&value)?;
        value
            .get(field)
            .cloned()
            .ok_or_else(|| format!("response is missing `{field}`"))
            .and_then(|inner| serde_json::from_value(inner).map_err(|e| e.to_string()))
    }

    fn parse_bool(value: &Value, field: &str) -> Result<bool, String> {
        Self::check_ok(value)?;
        value
            .get(field)
            .and_then(Value::as_bool)
            .ok_or_else(|| format!("response is missing `{field}`"))
    }

    fn get_value(&self, path: &str) -> Result<Value, String> {
        let response = self
            .agent
            .get(&self.url(path))
            .call()
            .map_err(|e| e.to_string())?;
        response
            .into_body()
            .read_json::<Value>()
            .map_err(|e| e.to_string())
    }

    fn post_value(&self, path: &str, body: &Value) -> Result<Value, String> {
        let response = self
            .agent
            .post(&self.url(path))
            .send_json(body)
            .map_err(|e| e.to_string())?;
        response
            .into_body()
            .read_json::<Value>()
            .map_err(|e| e.to_string())
    }

    pub fn health(&self) -> Result<(), String> {
        Self::check_ok(&self.get_value("/health")?)
    }

    pub fn status(&self) -> Result<Status, String> {
        Self::parse(self.get_value("/status")?, "status")
    }

    pub fn meter(&self, bands: usize, wave: usize) -> Result<AudioMeter, String> {
        Self::parse(
            self.get_value(&format!("/meter?bands={bands}&wave={wave}"))?,
            "meter",
        )
    }

    pub fn options(&self) -> Result<OptionsPayload, String> {
        Self::parse(self.get_value("/options")?, "options")
    }

    /// Persist the visualizer mode daemon-side so restarts keep the choice.
    ///
    /// Returns `Ok(false)` when the running daemon predates `POST /ui/viz`
    /// (404/405/501): the endpoint is simply absent, which is not an error —
    /// the TUI keeps working with its local mode and stays quiet.
    pub fn set_viz_mode(&self, mode: &str) -> Result<bool, String> {
        let response = self
            .agent
            .post(&self.url("/ui/viz"))
            .send_json(&json!({"viz_mode": mode}));
        match response {
            Ok(response) => {
                let value: Value = response.into_body().read_json().map_err(|e| e.to_string())?;
                Self::check_ok(&value)?;
                Ok(true)
            }
            Err(ureq::Error::StatusCode(code)) if matches!(code, 404 | 405 | 501) => Ok(false),
            Err(err) => Err(err.to_string()),
        }
    }

    /// Available skins plus the active skin id.
    #[allow(dead_code)] // wired into Modal::Skins by the skins UI task
    pub fn skins(&self) -> Result<(Vec<SkinEntry>, String), String> {
        let value = self.get_value("/skins")?;
        Self::check_ok(&value)?;
        let skins: Vec<SkinEntry> = serde_json::from_value(
            value
                .get("skins")
                .cloned()
                .ok_or_else(|| "response is missing `skins`".to_string())?,
        )
        .map_err(|e| e.to_string())?;
        let active_skin_id = value
            .get("active_skin_id")
            .and_then(Value::as_str)
            .unwrap_or_default()
            .to_string();
        Ok((skins, active_skin_id))
    }

    /// Persist ``skin_id`` as the active skin; returns the resolved entry.
    #[allow(dead_code)] // wired into Modal::Skins by the skins UI task
    pub fn select_skin(&self, skin_id: &str) -> Result<SkinEntry, String> {
        let value = self.post_value("/skins/select", &json!({"skin_id": skin_id}))?;
        Self::parse(value, "skin")
    }

    /// Archive a user-supplied .wsz file; returns the new entry.
    /// ``select: true`` activates it in the same call — the TUI import
    /// flow applies what it imports (mirrors museum_install).
    #[allow(dead_code)] // wired into the Skins modal import flow
    pub fn import_skin(&self, path: &str) -> Result<SkinEntry, String> {
        let value = self.post_value("/skins/import", &json!({"path": path, "select": true}))?;
        Self::parse(value, "skin")
    }

    /// Search the Webamp Skin Museum; NSFW filtering happens daemon-side.
    pub fn museum_search(&self, query: &str, limit: u16) -> Result<Vec<MuseumHit>, String> {
        let value = self.get_value(&format!(
            "/skins/museum?q={}&limit={limit}",
            encode_query(query)
        ))?;
        Self::check_ok(&value)?;
        let items: Vec<MuseumHit> = serde_json::from_value(
            value
                .get("items")
                .cloned()
                .ok_or_else(|| "response is missing `items`".to_string())?,
        )
        .map_err(|e| e.to_string())?;
        Ok(items)
    }

    /// Download, verify, and cache a museum skin; the daemon selects it at once.
    pub fn museum_install(&self, md5: &str) -> Result<SkinEntry, String> {
        let value = self.post_value("/skins/install", &json!({"md5": md5, "select": true}))?;
        Self::parse(value, "skin")
    }

    pub fn history(&self, limit: u32) -> Result<Vec<Record>, String> {
        Self::parse(
            self.get_value(&format!("/history?limit={limit}"))?,
            "records",
        )
    }

    pub fn start(&self, payload: &Value) -> Result<Status, String> {
        Self::parse(self.post_value("/session/start", payload)?, "status")
    }

    pub fn play_next(&self) -> Result<Status, String> {
        self.simple("/session/next")
    }

    pub fn cancel_generation(&self) -> Result<Status, String> {
        self.simple("/generation/cancel")
    }

    fn simple(&self, path: &str) -> Result<Status, String> {
        Self::parse(self.post_value(path, &json!({}))?, "status")
    }

    pub fn pause(&self) -> Result<Status, String> {
        self.simple("/session/pause")
    }

    pub fn resume(&self) -> Result<Status, String> {
        self.simple("/session/resume")
    }

    pub fn stop(&self) -> Result<Status, String> {
        self.simple("/session/stop")
    }

    pub fn restart(&self) -> Result<Status, String> {
        self.simple("/session/restart")
    }

    pub fn toggle_loop(&self) -> Result<Status, String> {
        self.simple("/playback/loop")
    }

    pub fn volume(&self, delta: f64) -> Result<Status, String> {
        Self::parse(
            self.post_value("/playback/volume", &json!({"delta": delta}))?,
            "status",
        )
    }

    pub fn seek(&self, seconds: f64) -> Result<Status, String> {
        Self::parse(
            self.post_value("/playback/seek", &json!({"seconds": seconds}))?,
            "status",
        )
    }

    pub fn toggle_favorite(&self) -> Result<(bool, Status), String> {
        let value = self.post_value("/session/favorite", &json!({}))?;
        let favorite = Self::parse_bool(&value, "favorite")?;
        let status = Self::parse(value.clone(), "status")?;
        Ok((favorite, status))
    }

    pub fn play_history(&self, session_id: &str) -> Result<Status, String> {
        Self::parse(
            self.post_value("/history/play", &json!({"session_id": session_id}))?,
            "status",
        )
    }

    pub fn rerun(&self, session_id: &str, minutes: i32) -> Result<(Status, Value), String> {
        self.post_session_variant("/history/rerun", session_id, minutes)
    }

    pub fn extend(&self, session_id: &str, minutes: i32) -> Result<(Status, Value), String> {
        self.post_session_variant("/history/extend", session_id, minutes)
    }

    fn post_session_variant(
        &self,
        path: &str,
        session_id: &str,
        minutes: i32,
    ) -> Result<(Status, Value), String> {
        let value = self.post_value(
            path,
            &json!({"session_id": session_id, "duration_minutes": minutes}),
        )?;
        Self::check_ok(&value)?;
        let status: Status = serde_json::from_value(
            value.get("status").cloned().unwrap_or(Value::Null),
        )
        .map_err(|e| e.to_string())?;
        let request = value.get("request").cloned().unwrap_or(Value::Null);
        Ok((status, request))
    }

    pub fn export(&self, directory: &str) -> Result<String, String> {
        let value = self.post_value("/export", &json!({"directory": directory}))?;
        Self::check_ok(&value)?;
        Ok(value
            .get("audio_path")
            .and_then(Value::as_str)
            .unwrap_or("done")
            .to_string())
    }

    pub fn shutdown(&self) -> Result<(), String> {
        Self::check_ok(&self.post_value("/shutdown", &json!({}))?)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn audio_meter_deserializes_full_stereo_payload() {
        let meter: AudioMeter = serde_json::from_str(
            r#"{"active":true,"bands":[0.5,0.25],"wave":[0.1,-0.1],"rms":0.4,"peak":0.8,
                "wave_r":[-0.2,0.3],"rms_l":0.5,"rms_r":0.3,"peak_l":0.9,"peak_r":0.7,
                "corr":-0.25}"#,
        )
        .unwrap();
        assert!(meter.active);
        assert_eq!(meter.bands, vec![0.5, 0.25]);
        assert_eq!(meter.wave, vec![0.1, -0.1]);
        assert_eq!(meter.wave_r, vec![-0.2, 0.3]);
        assert_eq!(meter.rms_l, 0.5);
        assert_eq!(meter.rms_r, 0.3);
        assert_eq!(meter.peak_l, 0.9);
        assert_eq!(meter.peak_r, 0.7);
        assert_eq!(meter.corr, -0.25);
    }

    #[test]
    fn audio_meter_legacy_mono_payload_defaults_stereo_fields() {
        // A daemon that predates the stereo meter omits every new field:
        // corr must fall back to 1.0, the per-channel levels to 0.0, and
        // wave_r to empty — never a panic or a missing-field error.
        let meter: AudioMeter = serde_json::from_str(
            r#"{"active":true,"bands":[0.5],"wave":[0.1],"rms":0.4,"peak":0.8}"#,
        )
        .unwrap();
        assert!(meter.active);
        assert_eq!(meter.rms, 0.4);
        assert_eq!(meter.peak, 0.8);
        assert_eq!(meter.corr, 1.0);
        assert_eq!(meter.rms_l, 0.0);
        assert_eq!(meter.rms_r, 0.0);
        assert_eq!(meter.peak_l, 0.0);
        assert_eq!(meter.peak_r, 0.0);
        assert!(meter.wave_r.is_empty());
        // the manual Default agrees with the serde fallbacks
        let default = AudioMeter::default();
        assert_eq!(default.corr, 1.0);
        assert!(default.wave_r.is_empty());
        assert!(!default.active);
    }

    #[test]
    fn audio_meter_round_trips_through_serialization() {
        let meter = AudioMeter {
            active: true,
            bands: vec![0.5],
            wave: vec![0.1],
            rms: 0.4,
            peak: 0.8,
            wave_r: vec![-0.1],
            rms_l: 0.3,
            rms_r: 0.2,
            peak_l: 0.6,
            peak_r: 0.5,
            corr: 0.75,
        };
        let json = serde_json::to_string(&meter).unwrap();
        let back: AudioMeter = serde_json::from_str(&json).unwrap();
        assert_eq!(back.corr, 0.75);
        assert_eq!(back.wave_r, vec![-0.1]);
        assert_eq!(back.rms_l, 0.3);
    }

    #[test]
    fn status_deserializes_full_payload() {
        let status: Status = serde_json::from_str(
            r#"{"state":"playing","message":"playing","active_session_id":"abc","progress":0.5,
                "output_path":"/tmp/x.wav","error":null,"recent_sessions":["a b"],"chunk_index":1,
                "chunk_count":3,"backend":"mock","device":"cpu","playback":"sounddevice",
                "volume":0.8,"position_seconds":12.5,"duration_seconds":60.0,"loop":true}"#,
        )
        .unwrap();
        assert!(status.loop_enabled);
        assert_eq!(status.state, "playing");
        assert_eq!(status.recent_sessions.len(), 1);
        assert!(!status.is_generating());
    }

    #[test]
    fn status_tolerates_missing_fields() {
        let status: Status = serde_json::from_str(r#"{"state":"idle"}"#).unwrap();
        assert_eq!(status.volume, 0.0);
        assert!(!status.loop_enabled);
        assert!(status.recent_sessions.is_empty());
    }

    #[test]
    fn record_helpers() {
        let record: Record = serde_json::from_str(
            r#"{"session_id":"abcdef1234567890","preset":"classic_lofi","focus":"deep_work",
                "created_at":"2026-10-25T14:03:11","duration_seconds":2700,"audio_path":"/a.wav",
                "metadata_path":"/a.json","favorite":true,"seed":42,"tags":["lofi"]}"#,
        )
        .unwrap();
        assert_eq!(record.short_id(), "abcdef12");
        assert_eq!(record.minutes(), 45);
        assert_eq!(record.date(), "2026-10-25 14:03");
    }

    #[test]
    fn api_base_trailing_slash_trimmed() {
        let api = Api::new("http://127.0.0.1:8791/");
        assert_eq!(api.url("/health"), "http://127.0.0.1:8791/health");
    }

    #[test]
    fn skin_entry_deserializes_handoff_payload() {
        let entry: SkinEntry = serde_json::from_str(
            r##"{"id":"builtin:city_pop","name":"city_pop","source":"builtin","wsz_path":null,
                "palette":{"name":"city_pop","description":"warm amber","label":"dim",
                           "value":"#e8e2d2","desc":"#8f8a80","accent":"#d4a25c",
                           "info":"#7fa8d7","ok":"#86b57f","error":"#d46a6a",
                           "bg":null,"panel_bg":null,"selected_bg":null},
                "vis":{"bg":"#121218","peak":"#e8e2d2",
                       "spectrum":["#00ff00","#ff0000"],"scope":["#00ff00","#00e040"]}}"##,
        )
        .unwrap();
        assert_eq!(entry.id, "builtin:city_pop");
        assert_eq!(entry.source, "builtin");
        assert_eq!(entry.wsz_path, None);
        assert_eq!(entry.palette.value, "#e8e2d2");
        assert_eq!(entry.palette.accent, "#d4a25c");
        assert_eq!(entry.palette.bg, None);
        assert_eq!(entry.vis.spectrum.len(), 2);
        assert!(entry.warnings.is_empty());
    }

    #[test]
    fn skin_entry_tolerates_missing_fields() {
        let entry: SkinEntry = serde_json::from_str(r#"{"id":"wsz:abc123"}"#).unwrap();
        assert_eq!(entry.name, "");
        assert_eq!(entry.palette.accent, "");
        assert!(entry.vis.spectrum.is_empty());
        assert!(entry.warnings.is_empty());
    }

    #[test]
    fn museum_hit_deserializes_sanitized_payload() {
        let hit: MuseumHit = serde_json::from_str(
            r##"{"md5":"a1","name":"Alpha","average_color":"#ff0000",
                "screenshot_url":"https://r2.webampskins.org/s/a.png","installed":true}"##,
        )
        .unwrap();
        assert_eq!(hit.md5, "a1");
        assert_eq!(hit.name, "Alpha");
        assert_eq!(hit.average_color.as_deref(), Some("#ff0000"));
        assert!(hit.installed);
    }

    #[test]
    fn museum_hit_tolerates_missing_fields() {
        let hit: MuseumHit = serde_json::from_str(r#"{"md5":"a1"}"#).unwrap();
        assert_eq!(hit.name, "");
        assert_eq!(hit.average_color, None);
        assert!(!hit.installed);
    }

    #[test]
    fn museum_query_string_is_percent_encoded() {
        assert_eq!(encode_query("base"), "base");
        assert_eq!(encode_query("lofi beat"), "lofi+beat");
        assert_eq!(encode_query("a&b=c"), "a%26b%3Dc");
        assert_eq!(encode_query("ü"), "%C3%BC");
    }

    #[test]
    fn status_deserializes_audio_format_fields() {
        let status: Status =
            serde_json::from_str(r#"{"state":"playing","sample_rate":44100,"channels":2}"#)
                .unwrap();
        assert_eq!(status.sample_rate, Some(44100));
        assert_eq!(status.channels, Some(2));
    }

    #[test]
    fn audio_format_fields_are_optional() {
        // absent entirely
        let status: Status = serde_json::from_str(r#"{"state":"idle"}"#).unwrap();
        assert_eq!(status.sample_rate, None);
        assert_eq!(status.channels, None);
        // explicit nulls
        let status: Status = serde_json::from_str(
            r#"{"state":"idle","sample_rate":null,"channels":null}"#,
        )
        .unwrap();
        assert_eq!(status.sample_rate, None);
        assert_eq!(status.channels, None);
    }

    #[test]
    fn vis_spec_grid_defaults_to_empty() {
        let spec: VisSpec = serde_json::from_str(r##"{"grid":"#3a3f4b"}"##).unwrap();
        assert_eq!(spec.grid, "#3a3f4b");
        let spec: VisSpec = serde_json::from_str(r##"{"bg":"#121218"}"##).unwrap();
        assert_eq!(spec.grid, "");
    }

    /// Minimal one-shot HTTP/1.1 server: replies `status_line` + `body` to the
    /// first request and hands the raw request text back for assertions.
    fn spawn_responder(
        status_line: &'static str,
        body: &'static str,
    ) -> (u16, std::sync::mpsc::Receiver<String>) {
        use std::io::{Read, Write};
        let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let port = listener.local_addr().unwrap().port();
        let (tx, rx) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            let Ok((mut stream, _)) = listener.accept() else {
                return;
            };
            let mut request = Vec::new();
            let mut chunk = [0u8; 1024];
            loop {
                let Ok(read) = stream.read(&mut chunk) else {
                    break;
                };
                if read == 0 {
                    break;
                }
                request.extend_from_slice(&chunk[..read]);
                let headers_end = request
                    .windows(4)
                    .position(|window| window == b"\r\n\r\n")
                    .map(|index| index + 4);
                if let Some(end) = headers_end {
                    let head = String::from_utf8_lossy(&request[..end]).to_lowercase();
                    let length = head
                        .lines()
                        .find_map(|line| line.strip_prefix("content-length:"))
                        .and_then(|value| value.trim().parse::<usize>().ok())
                        .unwrap_or(0);
                    if request.len() >= end + length {
                        break;
                    }
                }
            }
            let _ = tx.send(String::from_utf8_lossy(&request).to_string());
            let response = format!(
                "{status_line}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                body.len()
            );
            let _ = stream.write_all(response.as_bytes());
            let _ = stream.flush();
        });
        (port, rx)
    }

    #[test]
    fn set_viz_mode_posts_the_mode_and_reports_persistence() {
        let (port, rx) = spawn_responder("HTTP/1.1 200 OK", r#"{"ok":true}"#);
        let api = Api::new(&format!("http://127.0.0.1:{port}"));
        assert_eq!(api.set_viz_mode("scope"), Ok(true));
        let request = rx.recv().unwrap();
        assert!(request.starts_with("POST /ui/viz "), "got: {request}");
        // ureq pretty-prints the JSON body; parse it rather than match text
        let body = request
            .split_once("\r\n\r\n")
            .map(|(_, body)| body)
            .unwrap_or_default();
        let parsed: Value = serde_json::from_str(body).unwrap_or_else(|e| {
            panic!("body is not JSON ({e}): {body:?}");
        });
        assert_eq!(parsed["viz_mode"], "scope", "got: {request}");
    }

    #[test]
    fn set_viz_mode_tolerates_a_missing_endpoint() {
        // An older daemon without POST /ui/viz answers 404: not an error.
        let (port, _rx) = spawn_responder("HTTP/1.1 404 Not Found", r#"{"error":"nope"}"#);
        let api = Api::new(&format!("http://127.0.0.1:{port}"));
        assert_eq!(api.set_viz_mode("scope"), Ok(false));
    }

    #[test]
    fn set_viz_mode_surfaces_real_failures() {
        let (port, _rx) = spawn_responder("HTTP/1.1 200 OK", r#"{"ok":false,"error":"bad mode"}"#);
        let api = Api::new(&format!("http://127.0.0.1:{port}"));
        let err = api.set_viz_mode("scope").unwrap_err();
        assert!(err.contains("bad mode"), "got: {err}");
    }
}
