# AGENTS.md

This file provides comprehensive guidance to AI coding agents (Codex, Claude Code, Hermes, Antigravity, etc.) when working in this repository.

## Project Overview

**lofi-focus-tui** — Single-process, session-first terminal UI built with Textual for local and remote AI-generated focus music. The app owns prompt planning, ACE-Step-1.5 integration, chunked continuity checks, audio playback, session history/export/replay, and an optional AudioBox Aesthetics quality feedback loop in one process. An optional Rust/ratatui client (`ratatui-ui/`) renders the same session through the opt-in `lofi-serve` loopback daemon.

**Tech Stack**: Python ≥3.10 (`pyproject.toml`; dev venv on Python 3.14), Textual (`>=0.80`, dev venv 8.x), Rich (15.x), Pydantic v2, NumPy, soundfile, httpx
**Optional Extras**: `playback` (`sounddevice`), `ace-step` (embedded pipeline), `runpod`, `dev` (`pytest`, `pytest-asyncio`, `ruff`), plus optional `audiobox_aesthetics` for quality scoring.

## Quick Commands

```bash
# Setup
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -e ".[dev,playback]"

# Run (normal remote/local ACE-Step-1.5 HTTP mode)
lofi

# Run offline without ACE-Step
LOFI_BACKEND=mock lofi

# Environment & service diagnostics
lofi-doctor

# Lint (always use the project venv, not system python)
.venv/bin/ruff check src tests

# Test (targeted by default; exclude live GPU test locally)
.venv/bin/python -m pytest tests/test_tui_app.py -q
.venv/bin/python -m pytest -q --deselect tests/test_live_ace_step_http.py

# Live ACE-Step-1.5 GPU gate (only when remote/local GPU API is running)
LOFI_UAT_ACE_STEP_BASE_URL=http://192.168.1.100:8001 \
LOFI_UAT_ACE_STEP_SECONDS=30 \
.venv/bin/python -m pytest tests/test_live_ace_step_http.py -v

# Ratatui client (optional; needs cargo) — builds ratatui-ui/target/{debug,release}/lofi-ui
cd ratatui-ui && cargo build && cd ..
# Daemon + UI (lofi-ui auto-spawns lofi-serve unless --no-spawn; override binary via LOFI_SERVE_CMD)
.venv/bin/lofi-serve --port 8791
ratatui-ui/target/debug/lofi-ui --url http://127.0.0.1:8791
# End-to-end smoke test: daemon (mock backend) + UI under a pty, pyte-based screen asserts
.venv/bin/python ratatui-ui/scripts/smoke_test.py
```

## Architecture

### Core Structure (`src/lofi_focus_tui/`)

- **`cli.py`** — Main entry (`lofi`), loads config, builds `SessionManager`, runs `LofiFocusApp`
- **`runtime.py`** — Wires config into `ModelAdapter`, `PlaybackManager`, `OutputManager`, `HistoryStore`, `AudioboxAnalyzer`, `RefinementPolicy`, and `SessionManager`
- **`config.py`** — Pydantic config models + TOML loader (`config.toml` → `~/.config/lofi-focus-tui/config.toml` → defaults) + env overrides (`LOFI_BACKEND`, `ACESTEP_CHECKPOINT_PATH`)
- **`domain.py`** — Canonical Pydantic models & enums (`SessionRequest`, `SessionPlan`, `CompositionBlueprint`, `BackendState`, `BackendStatus`, `EnergyLevel`, `SessionPhase`, `ExportRequest`, `ExportResponse`)
- **`options.py`** — Single source of truth for `FOCUS_OPTIONS`, `PRESET_OPTIONS` (9 presets × 10 seed-selected variants), `ENERGY_OPTIONS`, `STYLE_OPTIONS`
- **`presets.py`** / **`composition.py`** — Expand `SessionRequest` → `SessionPlan` → `CompositionBlueprint` (and per-chunk blueprints with continuation constraints)
- **`prompt_safety.py`** — Sanitizes/maps style tags before prompt composition
- **`devices.py`** — Compute device detection and selection (`auto` / `cuda` / `mps` / `cpu`)
- **`diagnostics.py`** — `lofi-doctor` CLI: validates Python, config, optional deps, turbo generation settings, cache/output writability, remote ACE-Step `/health` + `/openapi.json` (`/release_task` check), plaintext remote transport with secrets, and `config.toml` file permissions
- **`history.py`** — Atomic JSONL `HistoryStore` (`~/.cache/lofi-focus-tui/history.jsonl`) and `SessionRecord` with legacy focus-as-preset migration

### UI Layer (`src/lofi_focus_tui/tui/`)

- **`app.py`** — `LofiFocusApp` + `ModalScreen` subclasses:
  - `OptionGuideScreen` (`h`, scrollable `VerticalScroll`)
  - `ExportScreen` (`e`, runs export off-thread via `asyncio.to_thread`)
  - `PlayHistoryScreen` (`o`, loads and plays saved WAV from disk via `run_worker` + `asyncio.to_thread`)
  - `RerunHistoryScreen` + `RerunDurationScreen` (`y`, regenerates a saved session at a new duration with a fresh seed)
- **`widgets.py`** — Pure `rich.text.Text` renderers (`render_status`, `render_session`, `render_controls`, `render_history`, `render_option_guide`, `render_play_history_menu`, `render_rerun_menu`, `render_rerun_duration_menu`) and option helpers (`DURATIONS`, `cycle_value`, `next_longer_duration`, `parse_style_tags`, `prompt_summary`)
- **`themes.py`** — Immutable `Theme` dataclass and 10 minimalist palettes (`DEFAULT_THEME = "city_pop"`), with semantic `state_styles` covering every `BackendState`

### Backend & Orchestration (`src/lofi_focus_tui/backend/`)

- **`session_manager.py`** — Thread-safe single-process orchestrator (`SessionManager`):
  - Single-worker `ThreadPoolExecutor` (`lofi-generation`) for non-blocking generation
  - Asymptotic progress ticker during remote waits (`_live_generation_fields_locked`)
  - Chunked generation, per-chunk transient retries (fresh seed), edge-silence trimming, boundary continuity checks + severe-boundary retry, and crossfade stitching
  - Pre-playback auto-refinement loop (`_refine_until_accepted`) and post-playback quality analysis (`_analyze_quality` / `_record_quality_report`)
  - Playback controls (`pause_session`, `resume_session`, `stop_session`, `adjust_volume`, `seek_playback`, `restart_playback`, `toggle_loop`, `toggle_favorite`, `play_history`, `export_current`, `build_rerun_request`)
  - Transactional output/history commit with rollback on cancellation or error
- **`tasks.py`** — `GenerationTask` state container and `threading.Event` cancel flag
- **`status.py`** — Re-exports `BackendStatus`

### Generation Layer (`src/lofi_focus_tui/generation/`)

- **`base.py`** — `ModelAdapter` protocol, `GenerationResult`, `GenerationCancelledError`
- **`http_ace_step.py`** — Default `AceStepHttpAdapter`: `/format_input` LM caption enrichment → `/release_task` → `/query_result` polling → origin-pinned, size-capped streamed `/v1/audio` WAV download
- **`prompt_engine.py`** — ACE-Step-1.5 caption & lyrics composer (`compose_local_prompt`, `compose_enriched_prompt`, `compose_instrumental_lyrics`, `key_scale_for_metadata`, `MAX_PROMPT_LENGTH = 1024`)
- **`refiner.py`** — `RefinementPolicy` and `PromptRefiner` (escalates prompt phrasing across repeated quality misses, ranks candidates)
- **`ace_step.py`** — Optional lazy-loaded embedded ACE-Step adapter
- **`runpod.py`** — Optional remote RunPod-backed HTTP adapter
- **`mock.py`** — Deterministic offline `MockModelAdapter` for development and tests
- **`settings.py`** — `GenerationSettings` Pydantic model (turbo defaults: `inference_steps = 8`, `guidance_scale = 7.0`)

### Audio Layer (`src/lofi_focus_tui/audio/`)

- **`player.py`** — `Player` protocol, `NullPlayer` fallback, and `SoundDevicePlayer` (PortAudio `OutputStream` callback with gapless looping)
- **`playback.py`** — `PlaybackManager` (fade-in/out on load, volume/seek/restart/loop state, `finished` detection, automatic fallback to `NullPlayer` on audio device failure)
- **`continuity.py`** — Chunk/boundary loudness, clipping, silence, and spectral-jump analyzers (`analyze_chunk`, `analyze_boundary`, `continuation_notes`)
- **`normalization.py`** — `ensure_stereo`, `apply_fade`, `crossfade`, `trim_edge_silence`
- **`wav.py`** — `read_wav_file` / `read_wav_bytes` (stdlib PCM `wave` with `soundfile` fallback)
- **`output.py`** — `OutputManager` saves `audio.wav` + `metadata.json` and copies on export
- **`cache.py`** — Default paths under `~/.cache/lofi-focus-tui/` (`outputs/`, `history.jsonl`, `refinement.json`)

### Quality Loop & Offline Scripts

- **`quality.py`** — `AudioboxAnalyzer` (lazy optional `audiobox_aesthetics` + `torch`), dependency-free `mir_profile` (`dip_ratio`, `sustained_fraction`), `QualityReport`, `suggest_adjustments`, `build_report`
- **`scripts/tune_prompts.py`** — Runs the refinement engine offline against the live backend and logs to `.uat/prompt-tuning/results.jsonl`
- **`scripts/listen.py`** — CLI A/B audio comparison player for saved takes

### Ratatui Client & Control Daemon (`serve.py`, `ratatui-ui/`)

- **`serve.py`** — `lofi-serve`: opt-in, loopback-only (binds `127.0.0.1` by default) stdlib `http.server` daemon wrapping the existing `SessionManager`/runtime. JSON endpoints: `/health`, `/state`, `/start`, `/pause`, `/resume`, `/stop`, `/restart`, `/volume`, `/seek`, `/loop`, `/favorite`, `/export`, `/history`, `/rerun`. Zero new Python dependencies. The Textual `lofi` app still never opens a port; this daemon runs only when started explicitly or spawned by `lofi-ui`.
- **`ratatui-ui/`** — optional Rust/ratatui client (binary `lofi-ui`, Rust edition 2021, crates: ratatui 0.29, crossterm 0.29, ureq 3, serde): `src/main.rs` (event loop + daemon spawn via `--serve-cmd`/`LOFI_SERVE_CMD`, `--url`, `--no-spawn`), `src/app.rs` (state, keymap, toasts), `src/ui.rs` (panels: now-playing with animated equalizer, session, recent, key hints, modals), `src/api.rs` (HTTP client), `src/theme.rs` (10 palettes mirroring `tui/themes.py`, `t` cycles).
- **`ratatui-ui/scripts/smoke_test.py`** — end-to-end test: starts `lofi-serve` (mock backend) + `lofi-ui` under a pty, drives keys, asserts screen state through `pyte` terminal emulation (`uv pip install pyte` into the venv). Exit 0 = all checks pass.

### Key Patterns

**Rich `Text` Widget Rendering** (plain text stays stable for tests, styles are bare Rich tokens — never CSS):
```python
def _field_line(label: str, value: str, value_style: str) -> Text:
    line = Text()
    line.append(f"{label}: ", style="dim")
    line.append(value, style=value_style)  # Bare hex like "#d4a25c", NEVER "color:#d4a25c"
    return line
```

**Offloading Blocking I/O in Textual Modals/Actions**:
```python
async def _load_and_play_history(self, record: SessionRecord) -> None:
    try:
        self.status = await asyncio.to_thread(
            self.session_manager.play_history, record.session_id
        )
    except Exception as exc:
        self.notify(escape(f"could not play session: {exc}"), severity="error")
        return
    self._refresh_display()
```

**SessionManager Locking Order**:
Always acquire `_playback_lock` before `_lock` when both are needed. Never hold `_commit_lock` while calling `history_store.append()` or `playback.load()` (tested explicitly in `tests/test_session_manager.py`).

**Atomic Persistence**:
`HistoryStore._write_records` writes to a temp file in the same directory, calls `flush()` + `os.fsync()`, then `os.replace()`. Follow this pattern for any persistent JSON/JSONL state.

## Development Guidelines

### Adding Features

**New Music Preset or Focus Option**:
1. Add the enum value and catalog entry in `src/lofi_focus_tui/options.py` (presets require `genre_tags`, `tempo_range`, and 10 `PresetVariant` entries; never duplicate option lists in `tui/`).
2. Add caption/section phrasing in `src/lofi_focus_tui/generation/prompt_engine.py` if adding a focus value.
3. Verify `tests/test_options.py`, `tests/test_presets.py`, `tests/test_prompt_engine.py`, and `tests/test_tui_app.py`.

**New Theme**:
1. Add a `Theme` entry to `THEMES` in `src/lofi_focus_tui/tui/themes.py` (key must equal `theme.name`; all 7 style strings must parse via `rich.style.Style.parse`).
2. Verify `tests/test_themes.py` and `tests/test_tui_app.py`.

**New Generation Backend**:
1. Implement `ModelAdapter` in `src/lofi_focus_tui/generation/` (accept optional `cancel_event: Event | None = None`, implement `close()` if holding resources).
2. Add the backend literal to `GenerationConfig.backend` in `config.py` and wire it in `runtime.py:build_model`.
3. Add diagnostic coverage in `diagnostics.py` if it requires external services or credentials.

**New TUI Keybinding or Modal**:
1. Add the binding to `LofiFocusApp.BINDINGS` in `tui/app.py`, the hint pair to `render_controls` in `tui/widgets.py`, and document it in `README.md`.
2. Update `test_tui_registers_main_and_help_bindings` in `tests/test_tui_app.py` (it asserts the exact key set).
3. Ensure modal content stays `width: 64` and centered, `escape` cancels cleanly, and dynamic text/errors are markup-safe (`Text(...)` or `rich.markup.escape(...)`).

### Security & Privacy Requirements

- **Never commit secrets or LAN IPs**: `config.toml` and `UAT*.md` contain local network addresses/keys and must stay untracked. Use generic examples (`192.168.1.100`, `http://ace.test`, `http://gpu.test:8001`) in docs and tests.
- **Keep placeholder API keys out of literal assignments in tests/docs** (pre-commit / secret-scanner hygiene; see commit `150e12c`).
- **Pin audio downloads to the configured service origin**: `AceStepHttpAdapter.download_audio` must only fetch from `self.base_url`'s `(scheme, netloc)` and enforce `MAX_AUDIO_BYTES` (200 MB). Never follow redirects in `diagnostics.py:_probe_http_service`.
- **Escape dynamic strings in Textual/Rich**: Use `Text(str(exc))` for `Static.update()` and `rich.markup.escape(...)` for `self.notify(...)` whenever displaying backend/server/OS error strings.
- **Audit transport & config permissions in `lofi-doctor`**: Plaintext remote `http://` with a non-empty `api_key` and group/world-readable `config.toml` holding secrets must emit `warn` checks without crashing `lofi-doctor`.

### Performance & Responsiveness Rules

- Never block the Textual event loop with disk/WAV I/O, export copies, or network calls — use `asyncio.to_thread` or `run_worker(..., exclusive=True)`.
- Keep `SoundDevicePlayer._write_audio` callback fast and allocation-minimal (numpy slicing/scaling only; no I/O or locks that wait on generation).
- Check `cancel_event` before every network poll, chunk start, and refinement retry so `x` (stop) and `q` (quit) stay responsive.
- Generation runs on a single-worker `ThreadPoolExecutor`; starting a new session cancels any queued/active task first.

### Configuration

Priority: **environment overrides (`LOFI_BACKEND`, `ACESTEP_CHECKPOINT_PATH`) → `./config.toml` → `~/.config/lofi-focus-tui/config.toml` → Pydantic defaults**.

Key sections (see `config.example.toml` and `docs/configuration.md`):
- Top-level: `theme = "city_pop"`
- `[generation]`: `backend` (`"ace-step-http"` default), `inference_steps` (`8`), `guidance_scale` (`7.0`), `batch_size` (`1`), `chunk_seconds` (`600`), `checkpoint_path`
- `[playback]`: `volume` (`0.8`), `fade_seconds` (`1.5`)
- `[ace_step_http]`: `base_url` (`"http://127.0.0.1:8001"`), `api_key`, `timeout_seconds` (`1800.0`)
- `[runpod]`: `api_key`, `gpu_type`, `template_id`, `volume_id`, `auto_destroy`
- `[quality]`: `backend` (`"none"` or `"audiobox"`), `excerpt_seconds` (`60.0`), `auto_refine` (`true`), `max_refinement_attempts` (`2`)

### Testing

- Always run tests via `.venv/bin/python -m pytest` (system Python lacks the editable package and pinned deps).
- During development, run targeted test modules first; run the full non-live suite (`.venv/bin/python -m pytest -q --deselect tests/test_live_ace_step_http.py`) and `.venv/bin/ruff check src tests` before finishing a task or committing.
- Never run `tests/test_live_ace_step_http.py` unless explicitly performing live GPU UAT against a running ACE-Step-1.5 API.
- Use `httpx.MockTransport` for HTTP adapter tests, `MockModelAdapter` / fake adapters for `SessionManager` tests, and `async with app.run_test(...) as pilot:` for Textual UI tests.
- Release readiness requires all 5 UAT gates in `docs/user-acceptance-testing.md` (fresh install/doctor, mock mode, live short generation, live chunked generation, error UX).

## Special Systems

### ACE-Step-1.5 HTTP Contract & Prompting

- **Single process**: `lofi` never opens an HTTP port (the sole exception is the opt-in `lofi-serve` loopback daemon for the ratatui client — see Ratatui Client & Control Daemon). Port `8001` belongs solely to the external `acestep-api` service (`uv run acestep-api`). Gradio WebUI on `:7860` is **not** the API (`/release_task` 404s there).
- **Request flow**: `POST /format_input` (optional LM caption enrichment, 30s timeout, falls back cleanly on error) → `POST /release_task` → poll `POST /query_result` → stream `GET /v1/audio?path=...`.
- **Caption rules (`prompt_engine.py`)**: Slot order is genre/style tags first → preset motif/drum/bass → qualitative tempo phrase → user prompt → focus intent → chunk section. Numeric `bpm`, `key_scale`, `time_signature`, and `audio_duration` go strictly in metadata fields, never raw in the caption. Constraints are phrased positively.
- **Turbo defaults**: `inference_steps = 8`, `guidance_scale = 7.0`. `lofi-doctor` warns when values drift far above turbo recommendations.

### Chunked Generation & Continuity

- Requests longer than `chunk_seconds` split into sequential chunks with section tags (`[Intro - ...]`, `[Main Theme - ...]`, `[Outro - ...]`).
- Transient backend errors (e.g., fp16 NaN latents on older GPUs) retry up to `max_chunk_attempts` with a deterministic fresh seed; cancellation is never retried.
- Internal chunk fades are trimmed (`trim_edge_silence`), boundaries are analyzed (`analyze_boundary`), severe discontinuities retry once with `continuation_notes`, and chunks join with `crossfade`.

### Quality Feedback Loop & Auto-Refinement

- **Never fails a session**: If `audiobox_aesthetics` / `torch` is missing or errors at runtime, `AudioboxAnalyzer.last_error` records the reason and reports degrade to local `mir_profile` (`dip_ratio`, `sustained_fraction`).
- With `auto_refine = true` and `backend = "audiobox"`, weak takes (CE/CU/PQ < 6.0 or dip/bed floors missed) regenerate with escalated `PromptRefiner` adjustments before playback, keeping the highest-ranked attempt.
- Reports persist to each session's `metadata.json` under `"quality"` and carry next-session adjustments via `~/.cache/lofi-focus-tui/refinement.json`.

### History, Rerun & Instant Replay

- Every completed session writes `audio.wav` + `metadata.json` under `~/.cache/lofi-focus-tui/outputs/<session_id>_<slug>/` and appends a `SessionRecord` to `history.jsonl`.
- Legacy history records where `focus` was stored in `preset` migrate automatically in `SessionRecord.migrate_legacy_preset` (and `SessionRequest.normalize_focus`).
- `o` plays any saved session directly from disk (works offline); `y` rebuilds a `SessionRequest` from saved metadata with a longer duration and fresh seed; `f` toggles `favorite` (`*`).

## Project-Specific Gotchas

1. **Never name an App attribute `theme`** — Textual's `App` base class defines `theme: Reactive[str]`. Always use `self.active_theme`.
2. **Rich 14/15 API & style syntax** — `Text.join_lines()` does not exist (use `_join_lines` in `widgets.py`). Rich style strings take bare hex (`"#d4a25c"`), not CSS (`"color:#d4a25c"`), which fails at Textual mount/render time rather than import time.
3. **Hard test contracts in `tests/test_tui_app.py` and `tests/test_diagnostics.py`**:
   - `#prompt` resting border must stay `round #666666` (`test_prompt_input_border_is_styled_and_visible`).
   - Modal content (`#option-guide`, `#export-directory`) must stay `width: 64` and centered at 110 cols (`test_tui_modal_screens_center_their_content_at_110_columns`) — if wrapping in `VerticalScroll`, set `scrollbar-size-vertical: 0` so the scrollbar doesn't shift `region.x`.
   - `LofiFocusApp.BINDINGS` keys are asserted as an exact set (`test_tui_registers_main_and_help_bindings`).
   - `app.py` and `widgets.py` must import option dicts directly from `options.py` (`test_tui_uses_shared_option_catalogs_without_duplicate_lists`).
   - `test_run_diagnostics_reports_core_checks` asserts exact check names on default/keyless config (note `load_config(missing_path)` falls back to repo `config.toml` if present).
4. **Optional dependencies must degrade gracefully** — Never require `sounddevice`, `acestep`, `runpod`, or `audiobox_aesthetics` at import time.
5. **WAV read downmixes to mono** — `audio/wav.py` averages stereo channels to mono on read before `SessionManager` calls `ensure_stereo`; keep this in mind when working on stereo or perceptual audio metrics.
6. **PlaybackManager without loaded audio** — `tests/test_playback.py` explicitly asserts that `adjust_volume`, `seek`, and `restart` return `False` with zero player calls when `current is None`.
7. **SVG screenshots don't expose text** — Textual's `app.export_screenshot()` renders glyphs as clip-path masks. Verify text via `str(renderable)` in pytest and verify styling via `rich.console.Console(record=True).export_html()`.
8. **Python 3.10 compatibility** — Keep the `StrEnum` fallback (`domain.py`, `options.py`) and `tomllib`/`tomli` fallback (`config.py`) intact.
9. **Keep `AGENTS.md` and `CLAUDE.md` aligned** — Both files are tracked in git; update both when changing repo-wide agent guidance.
10. **Ratatui smoke tests must emulate the terminal** — ratatui's diff renderer writes cells out of order with cursor addressing, so stripping ANSI from raw pty bytes scrambles text and produces false failures. `ratatui-ui/scripts/smoke_test.py` drives the UI through `pyte`; keep using it for any screen-level assertion on `lofi-ui`.

## File Reference

Critical files for common tasks:
- **Entry & Wiring**: `src/lofi_focus_tui/cli.py`, `runtime.py`, `config.py`, `diagnostics.py`
- **Ratatui Client**: `src/lofi_focus_tui/serve.py`, `ratatui-ui/src/main.rs`, `ratatui-ui/src/app.rs`, `ratatui-ui/src/ui.rs`, `ratatui-ui/scripts/smoke_test.py`
- **Domain & Options**: `src/lofi_focus_tui/domain.py`, `options.py`, `presets.py`, `composition.py`
- **TUI**: `src/lofi_focus_tui/tui/app.py`, `widgets.py`, `themes.py`
- **Session Orchestration**: `src/lofi_focus_tui/backend/session_manager.py`, `tasks.py`, `history.py`
- **Generation & Quality**: `src/lofi_focus_tui/generation/http_ace_step.py`, `prompt_engine.py`, `refiner.py`, `src/lofi_focus_tui/quality.py`
- **Audio & Playback**: `src/lofi_focus_tui/audio/player.py`, `playback.py`, `continuity.py`, `normalization.py`, `wav.py`, `output.py`
- **Docs & Specs**: `README.md`, `docs/usage.md`, `docs/configuration.md`, `docs/ace-step.md`, `docs/quality-loop.md`, `docs/user-acceptance-testing.md`, `docs/superpowers/plans/`

## Design & TUI Style Rules

`lofi-focus-tui` is intentionally minimalist and calm — do not add noisy chrome, dashboards, or gratuitous borders.

- **Palette discipline**: Each `Theme` in `tui/themes.py` uses 3–4 muted tones (`label`, `value`, `desc`, `accent`) plus semantic state colors (`ok`, `info`, `error`). Never hardcode ad-hoc colors in `widgets.py`; read from `theme`.
- **Layout**: Centered 64-column vertical flow (`#status`, `#session`, `#prompt`, `#controls`, `#history`). Modals stay 64 columns wide and centered.
- **Indicators**: Compact 10-character `█`/`░` bars (`_bar`) for volume, playback position, and generation progress; `MM:SS / MM:SS` clocks for playback time.
- **Plain-text stability**: Render functions return `rich.text.Text` so `str(renderable)` remains clean, predictable plain text for tests and screen readers.

## Code Style

- **Linter**: `ruff check src tests` (rules `E`, `F`, `I`, `W`; target `py310`; line length `100`).
- **Typing & validation**: Type hints on public APIs; Pydantic v2 models at config/request/status/history boundaries; frozen dataclasses for immutable value objects (`Theme`, `QualityReport`, `DiagnosticCheck`, option descriptors).
- **Imports**: stdlib → third-party → local (`ruff` enforces `I`).
- **Control flow**: Prefer early returns, small focused helpers, and context managers for locks/files/HTTP streams.
- **Tests**: Descriptive `test_<behavior>` names; deterministic synthetic audio (no GPU/network in unit tests).

<!-- BACKLOG_MD_INSTRUCTIONS_START -->
## Backlog.md Workflow

This project uses Backlog.md task tracking for lofi-focus-tui.

### Search before creating tasks

- Use `backlog-py --cwd <repo> search "query" --plain`, `backlog-py --cwd <repo> task list --plain`, or the MCP `task_search` / `task_list` tools to find related work first.
- Create a new task only when no existing task covers the same reviewable unit: `backlog-py --cwd <repo> task create "Title" --plain`.

### Task lifecycle

- Before editing project files, link the work to a Backlog.md task.
- Keep task status current: move it to `In Progress` when work starts and mark the task Done only after verification is recorded.
- During execution, append implementation notes with important decisions, blockers, changed files, and verification commands.
- Before completion, check all relevant Acceptance Criteria and Definition of Done items, then add a Final Summary explaining what changed and why.

### Project lessons

- If `backlog/docs/lessons-*.md` files exist, list them with `backlog-py --cwd <repo> doc list lessons` and read the relevant themed file with `backlog-py --cwd <repo> doc view <path>` before starting.
- Before completing a task, if it exposed a reusable trap, costly wrong assumption, or verification constraint, record the guidance in the relevant themed lesson through the normal document workflow. Record a concise claim, the actual incident that proves it, and the resulting action, only when the guidance is reusable and evidence-backed. Most tasks produce no lesson; do not invent one to satisfy this hook.

### MCP and CLI fallback

- MCP agents should read `backlog://workflow/overview` and `backlog://docs/task-workflow`; if project discovery fails, read `backlog://init-required`.
- Prefer explicit project paths for automation: pass the MCP `project` argument, set `BACKLOG_CWD`, or use CLI `--cwd <repo>`.
- If MCP is unavailable, use the CLI fallback. For example, `backlog-py --cwd <repo> task edit <id> --status "In Progress" --plain`.
- Do not manually edit files under `backlog/` unless MCP and CLI paths are unavailable and the human explicitly approves the exception.

### Multi-agent guidance

- In multi-agent environments, prefer one shared daemon: `backlog-py daemon ensure` and verify it with `backlog-py daemon status --json`.
- Use the MCP `project_status` tool for a cheap coordination check before write-heavy work.

### Orchestration coordination

- When orchestration metadata exists, check `project_status`, `orchestration_status`, and `orchestration_eligible` before choosing work. CLI fallback: `backlog-py --cwd <repo> orchestration status --plain` and `backlog-py --cwd <repo> orchestration eligible --plain`.
- Always claim before editing with `orchestration_claim_task` and the latest expected version: `backlog-py --cwd <repo> orchestration claim <id> --actor <agent> --expected-version <version> --plain`.
- Always record files and verification commands with `orchestration_record_run` before handing off or completing work: `backlog-py --cwd <repo> orchestration record-run <id> --actor <agent> --result succeeded --summary "..." --file <path> --verification "pytest ..." --plain`.
- After verification, use `orchestration_transition_task` to transition to `review` or `triage`; do not jump directly to terminal states unless project policy allows it. CLI fallback: `backlog-py --cwd <repo> orchestration transition <id> review --actor <agent> --expected-version <version> --plain`.
- Release blocked or paused work with `orchestration_release_task`, then document the reason in run history.
- Troubleshoot stale leases with `orchestration_stale_leases`; fix version conflicts by refreshing queue/status and retrying with the latest expected version; fix malformed run history before recording new events; handle MCP discovery with an explicit `project` argument, `BACKLOG_CWD`, or CLI `--cwd`; check daemon health with `backlog-py daemon status --json`.
<!-- BACKLOG_MD_INSTRUCTIONS_END -->
