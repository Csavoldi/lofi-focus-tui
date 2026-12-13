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
}

#[derive(Debug, Clone, Deserialize, Serialize, Default)]
#[serde(default)]
pub struct AudioMeter {
    pub active: bool,
    pub bands: Vec<f64>,
    pub wave: Vec<f64>,
    pub rms: f64,
    pub peak: f64,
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

/// Visualizer block of a `/skins` entry: panel background, peak cap, ramps.
#[derive(Debug, Clone, Deserialize, Default)]
#[serde(default)]
pub struct VisSpec {
    pub bg: String,
    pub peak: String,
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
}
