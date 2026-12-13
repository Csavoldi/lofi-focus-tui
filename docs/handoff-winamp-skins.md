# Implementation Plan & Handoff: Winamp Classic (`.wsz`) Skins for `lofi-focus-tui`

**Date:** 2026-12-12  
**Inspiration:** [Webamp Winamp Skin Museum](https://skins.webamp.org/)  
**Repo:** `/home/dogda/Documents/Development/Projects/lofi-focus-tui`  
**Base Commit:** `b2510b6` on `main` (ahead of release tag `v000.2` at `7fe4e36`)  
**Status:** Design locked 2026-12-12 — decisions recorded under "Decisions (locked 2026-12-12)" below; Phase 1+2 execution underway on branch `winamp-skins`.

---

## Executive Summary

Add authentic **Winamp Classic (`.wsz`) skin support** to `lofi-focus-tui` (`lofi-serve` + `ratatui-ui`), enabling users to load classic `.wsz` archives from disk or browse and install from the **Webamp Skin Museum** (`https://skins.webamp.org/`).

Because `lofi-ui` already runs cleanly inside **Kitty** (which supports the native **Kitty Graphics Protocol**) while remaining testable under standard terminals and headless PTYs (`pyte`), the recommended architecture splits delivery into **three incremental phases**:

1. **Phase 1 — `.wsz` Parser, Truecolor Palette & Viscolor Engine + Classic Deck Mode (Universal Terminal):** Works over plain ANSI/Truecolor in any terminal (`pyte`, SSH, tmux, Kitty) by parsing `pledit.txt`, `viscolor.txt`, and fallback bitmap color swatches into `ratatui-ui`, adding real Winamp 16-stop gradient spectrum bars with peak hold, clickable classic deck chrome, and a `k` Skin Switcher modal.
2. **Phase 2 — Webamp Skin Museum Search & One-Click Install:** Integrates `https://api.webamp.org/graphql` and `https://mirror.webampskins.org/skins/{md5}.wsz` into `lofi-serve` + `lofi-ui` with NSFW filtering, strict host allow-listing, size/MD5 verification, and local offline caching.
3. **Phase 3 — Pixel-Accurate Graphical Winamp Deck (`ratatui-image 11.1`):** Composites the full `275×116` Winamp Main Window RGBA framebuffer directly from `.wsz` bitmap sprites (`main.bmp`, `cbuttons.bmp`, `posbar.bmp`, `volume.bmp`, `numbers.bmp`, `text.bmp`, `shufrep.bmp`, `titlebar.bmp`) inside Kitty/Sixel/iTerm2 terminals with pixel-accurate mouse hit-testing, keeping the Session & History panels crisp Ratatui text underneath.

---

## Baseline & Architecture

- **Verified Baseline at `b2510b6`:** `676 passed, 5 skipped` pytest, `39 passed` Rust `cargo test`, `12/12` [smoke_test.py](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/ratatui-ui/scripts/smoke_test.py), `.venv/bin/ruff check` clean.
- **Rust Client ([Cargo.toml](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/ratatui-ui/Cargo.toml)):** `ratatui = "0.30"`, `crossterm = "0.29"`, `ureq = "3"`, `serde`. Compatible image crate: **`ratatui-image` `11.1`** (requires `ratatui ^0.30.1`).
- **Python Environment:** Python 3.14 `.venv` managed via `uv`; `Pillow` is already importable in `.venv`. Guard tests in [test_project_metadata.py](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/tests/test_project_metadata.py) pin core `[project.dependencies]` and `[project.scripts]` — keep any new Python package (if declared) in `[project.optional-dependencies]`.

```mermaid
flowchart LR
    Local["Local .wsz Files"] --> SkinMgr["Python SkinManager"]
    Museum["Webamp Museum API & Mirror"] --> SkinMgr
    SkinMgr -->|"Extracted palettes, viscolor & .wsz paths"| Serve["lofi-serve HTTP Daemon"]
    Serve -->|"/skins & /skins/museum JSON"| UI["lofi-ui (ratatui 0.30)"]
    UI -->|"Phase 1: Any Terminal"| TermDeck["Truecolor Palette, Gradient EQ + Peak Hold"]
    UI -->|"Phase 3: Kitty / Sixel / iTerm2"| GfxDeck["275x116 Sprite Compositor (ratatui-image 11.1)"]
```

---

## Phased Implementation Plan

### Phase 1: `.wsz` Parser, Truecolor Palette & Viscolor Engine (Universal Terminal)

Delivers usable Winamp skinning everywhere — zero pixel-protocol lock-in and full `smoke_test.py` compatibility.

1. **Create Python Package `src/lofi_focus_tui/skins/`:**
   - `parser.py` — Hardened `.wsz` ZIP archive reader:
     - Case-insensitive member resolution (`.wsz` files from 1998–2005 mix `MAIN.BMP`, `VisColor.txt`, `Pledit.TXT`, and sometimes wrap everything inside one nested top-level folder).
     - Path-traversal (`..` / absolute paths) rejection, strict uncompressed size cap (`20 MB`), compressed cap (`5 MB`), file count cap (`256`), and extension allow-list (`.bmp`, `.png`, `.txt`, `.ini`, `.cur`, `.wsz` excluded inside zip).
     - `viscolor.txt` parser: parses 24 comma-separated RGB triplets, strips `//` / `;` inline comments and trailing whitespace, pads missing lines with classic green-to-red defaults. **Important:** classic `viscolor.txt` orders the 16 analyzer gradient stops **top-to-bottom** (index `2` = peak/top color, index `17` = bottom base color) — reverse `2..=17` when mapping low-to-high EQ bar levels!
     - `pledit.txt` INI parser: parses `[Text]` keys (`Normal`, `Current`, `NormalBG`, `SelectedBG`, `MbFG`, `MbBG`, `Font`), normalizing legacy CRLF endings and hex values missing a leading `#`.
     - Optional color-extraction fallback via `Pillow` (`try: from PIL import Image`) sampling `main.bmp` borders/display regions and `cbuttons.bmp` highlights if a skin omits `pledit.txt` or `viscolor.txt`.
   - `palette.py` — Maps parsed skin colors to `ThemeSpec` + extended `SkinVisuals`, applying a **WCAG relative-luminance contrast check (`>= 4.5:1`)** between foreground text (`value`, `accent`, `info`) and background (`normal_bg`) so ultra-dark or neon skins never become illegible in `lofi-ui`.
   - `manager.py` — Scans `~/.config/lofi-focus-tui/skins/` and `~/.cache/lofi-focus-tui/skins/`, merges built-in palettes from [themes.py](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/src/lofi_focus_tui/tui/themes.py) with `.wsz` entries, handles local `.wsz` import, and persists active `skin_id` to [ui_state.py](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/src/lofi_focus_tui/ui_state.py) / [config.py](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/src/lofi_focus_tui/config.py).

2. **Add Skin Endpoints to [serve.py](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/src/lofi_focus_tui/serve.py):**
   - `GET /skins` — Returns `{ok, active_skin_id, skins: [...]}` including `id`, `name`, `source` (`builtin` | `local` | `museum`), `wsz_path`, `palette` (matching [theme.rs](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/ratatui-ui/src/theme.rs)), and `vis` (`bg`, `peak`, `spectrum[16]`, `scope[5]`).
   - `POST /skins/select` — Body `{"skin_id": "<id>"}` validates skin, persists selection, returns resolved skin payload.
   - `POST /skins/import` — Body `{"path": "/path/to/skin.wsz"}` validates archive, copies into `~/.cache/lofi-focus-tui/skins/`, and returns new `skin` entry.

3. **Upgrade [theme.rs](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/ratatui-ui/src/theme.rs), [api.rs](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/ratatui-ui/src/api.rs), [app.rs](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/ratatui-ui/src/app.rs), [ui.rs](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/ratatui-ui/src/ui.rs):**
   - Extend `Palette` with optional background colors (`bg`, `panel_bg`, `selected_bg`) + `VisPalette` (`bg`, `peak`, `spectrum: Vec<Color>`, `scope: Vec<Color>`).
   - Add per-band peak hold (`eq_peaks: [f64; EQ_BARS]`) with classic Winamp gravity decay in `tick_visualizer()`.
   - Render `eq_line()` using bottom-to-top height-mapped `vis.spectrum` stops and `vis.peak` top caps, and `scope_line()` using `vis.scope` colors against `vis.bg`.
   - Add **Winamp Classic Chrome** layout toggle (or automatic mode when a `.wsz` skin is selected): classic header bar, segmented MM:SS timer, scrolling title marquee, `48 kHz / STEREO` pills, and a clickable Winamp transport strip `[ |< ] [ > ] [ || ] [ [] ] [ >| ] [ ^ ]` wired to `Restart`, `Resume`/`Start`, `Pause`, `Stop`, `PlayNext`, `Export`.
   - Add `Modal::Skins` (bound to `k` or clicking the skin name in the header) to browse and live-switch installed `.wsz` skins and built-in themes.

---

### Phase 2: Webamp Skin Museum Integration (`https://skins.webamp.org/`)

Lets users browse, search, preview, and install from 80,000+ community `.wsz` skins directly from inside `lofi-ui`.

1. **Create `src/lofi_focus_tui/skins/museum.py`:**
   - Query the public Webamp Skin Museum GraphQL endpoint `https://api.webamp.org/graphql` using `httpx` (already a core dependency).
   - Search query fields: `md5`, `filename`, `average_color`, `download_url`, `screenshot_url`, `nsfw`. **Filter out `nsfw == true` strictly** unless explicitly enabled in `[ui]` config.
   - Support direct URL input as well: accept either `https://skins.webamp.org/skin/<32-hex-md5>/<name>.wsz/` or `https://mirror.webampskins.org/skins/<32-hex-md5>.wsz`.
   - Enforce an explicit host allow-list (`api.webamp.org`, `skins.webamp.org`, `mirror.webampskins.org`), HTTPS-only redirects, a streaming `5 MB` download limit, and MD5 verification before saving to `~/.cache/lofi-focus-tui/skins/<md5>.wsz` + updating `index.json`.
   - Keep `lofi-serve` **offline-by-default**: zero network calls to Webamp happen unless the user opens the Museum search tab or runs a search/install command.

2. **Add Museum Endpoints to [serve.py](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/src/lofi_focus_tui/serve.py):**
   - `GET /skins/museum?q=<query>&limit=20` — Returns sanitized search hits (`md5`, `name`, `average_color`, `installed: bool`).
   - `POST /skins/install` — Body `{"md5": str}` or `{"url": str}` downloads, validates `.wsz`, caches offline, optionally selects immediately, and returns the Phase 1 skin payload.

3. **UI Wiring in `ratatui-ui`:**
   - Add a **Local / Museum Search** tab toggle inside `Modal::Skins`, keyboard query input + clickable result rows + download toast feedback.

---

### Phase 3: Pixel-Accurate Graphical Winamp Deck in Kitty (`ratatui-image 11.1`)

Since `lofi-ui` already runs in **Kitty** on this workstation, Phase 3 renders the actual `275×116` pixel art from any `.wsz` archive right inside the top panel of the terminal UI while keeping Session Controls & Recent Sessions below it as sharp Ratatui widgets.

1. **Rust Crates (`ratatui-ui/Cargo.toml`):**
   - `ratatui-image = "11.1"` (built for `ratatui 0.30`; auto-selects Kitty Graphics Protocol, Sixel, iTerm2, or half-block fallback)
   - `image = { version = "0.25", default-features = false, features = ["bmp", "png"] }`
   - `zip = { version = "2", default-features = false, features = ["deflate"] }`

2. **Create `ratatui-ui/src/winamp_gfx.rs`:**
   - **Startup Terminal Probe:** Run `Picker::from_query_stdio()` once before entering the event loop (with `--no-gfx` CLI flag & non-Kitty fallback to keep `smoke_test.py` under `pyte` 100% deterministic).
   - **Direct Local `.wsz` Reading:** Read the `.wsz` path provided by `GET /skins` directly from `~/.cache/lofi-focus-tui/skins/` (no base64 image payloads over HTTP).
   - **RGBA Compositor (`275×116` native canvas, optional `2×` nearest-neighbor integer upscale to `550×232`):**
     - Blit `main.bmp` base deck (`275×116`)
     - Blit `titlebar.bmp` active bar at `(0, 0)` + `monoster.bmp` (`48 kHz` / `STEREO`) + `playpaus.bmp`
     - Blit `numbers.bmp` MM:SS time digits at `(48, 26), (60, 26), (78, 26), (90, 26)`
     - Blit scrolling `text.bmp` (`5×6` font glyphs) track/preset marquee inside `(111, 27, 154×6)`
     - Blit `posbar.bmp` track + normal/pressed thumb inside `(16, 72, 248×10)` mapped to `position_seconds / duration_seconds`
     - Blit `volume.bmp` 28-frame track slice + thumb at `(107, 57)` mapped to `status.volume`
     - Blit `cbuttons.bmp` normal (`y=0`) or pressed (`y=18`) sprites at `(16..136, 88)`: Prev (`Restart`), Play (`Resume`/`Start`), Pause (`Pause`), Stop (`Stop`), Next (`PlayNext`), Eject (`Export` modal)
     - Blit `shufrep.bmp` `Repeat` (`loop_enabled`) at `(210, 89)` and `Shuffle` at `(164, 89)` (cycles preset or opens Queue)
     - **Render Live Pixel Visualizer:** Directly plot 19-band spectrum bars + peak dots OR oscilloscope trace inside `(24, 43, 76×16)` using `viscolor.txt` colors from `/meter`.
   - **Throttle Uploads:** Re-composite and encode only on dirty state or animation tick (~15–20 FPS while playing, idle on static screens) so Kitty's graphics protocol stays snappy.
   - **Pixel-Exact Mouse Hit-Testing:** Transform terminal `(col, row)` inside the `StatefulImage` `Rect` into `(px_x, px_y)` within `0..275 × 0..116`, mapping clicks onto the exact `cbuttons`, `posbar`, `volume`, `shufrep`, and `vis` boxes (and showing pressed frames during mouse down!).

---

## Classic `.wsz` Technical Reference

### Core Bitmap & Config Files

| File | Typical Dimensions | Role & Sub-Sprite Layout | Destination in `275×116` Main Window |
| :--- | :--- | :--- | :--- |
| `main.bmp` | `275×116` | Static Main Window canvas backdrop | `(0, 0, 275×116)` |
| `titlebar.bmp` | `344×87` (varies) | Active bar `(27, 0, 275×14)`, Inactive `(27, 15, 275×14)` | `(0, 0, 275×14)` |
| `cbuttons.bmp` | `136×36` | `y=0` unpressed, `y=18` pressed; 5× `23×18` (Prev/Play/Pause/Stop/Next) + `22×16` Eject (`x=115`) | `y=88` (`x=16, 39, 62, 85, 108`), Eject `(136, 89)` |
| `posbar.bmp` | `307×10` | Track `(0, 0, 248×10)`; Thumb normal `(248, 0, 29×10)`, pressed `(278, 0, 29×10)` | `(16, 72, 248×10)` |
| `volume.bmp` | `65–68×433` | 28 stacked frames (`15px` step height) from 0% to 100% + bottom slider thumb states | `(107, 57, 68×13)` |
| `numbers.bmp` | `99×13` | `0–9` + blank slot (`9×13` each; `nums_ex.bmp` adds `-` minus glyph) | `(48,26), (60,26), (78,26), (90,26)` |
| `text.bmp` | `155×18` | 3 rows × `6px` height, `5×6` glyph cells (`A–Z`, `0–9`, punctuation); top-right pixel = bg | Marquee `(111, 27, 154×6)` |
| `shufrep.bmp` | `92×85` | Repeat `(28×15)`, Shuffle `(47×15)`, `EQ`/`PL` (`23×12`) across normal/pressed/active states | Shuffle `(164, 89)`, Repeat `(210, 89)` |
| `monoster.bmp` | `58×24` | `STEREO` `(0,0..24)` & `MONO` `(29,0..24)` active/inactive | `(212, 41)` & `(239, 41)` |
| `playpaus.bmp` | `42×9` | Playing `(0,0,9×9)`, Paused `(9,0,9×9)`, Stopped `(18,0,9×9)` | `(26, 28)` |
| `viscolor.txt` | Text (24 lines) | Comma-separated RGB `0–255` palette for visualizer | Vis window `(24, 43, 76×16)` |
| `pledit.txt` | Text INI | `[Text]` keys `Normal`, `Current`, `NormalBG`, `SelectedBG`, `MbFG`, `MbBG`, `Font` | Ratatui theme & list styling |

### `viscolor.txt` Index Mapping

| Line (0-based) | Winamp Role | How `lofi-ui` Maps It |
| :--- | :--- | :--- |
| `0` | Analyzer background | `VisPalette.bg` |
| `1` | Grid / background dots | Subtle separator / grid dot color |
| `2 .. 17` | 16 spectrum bar gradient colors (**top → bottom**) | Reverse to `17 → 2` for bottom-to-top bar height levels `0..15` |
| `18 .. 22` | 5 oscilloscope waveform colors | Amplitude/slope trace gradient in `Oscilloscope` mode |
| `23` | Spectrum analyzer peak-hold cap | Floating `eq_peaks` dot/pixel color |

### `pledit.txt` → `lofi-ui` `Palette` Mapping

| `pledit.txt` Key | `Palette` Field | Fallback Strategy |
| :--- | :--- | :--- |
| `Normal` | `desc` / `label` | Contrast-adjusted against `NormalBG` |
| `Current` | `accent` / active `ok` | Highlight for active session / playing indicator |
| `NormalBG` | `bg` / `panel_bg` | Optional terminal panel background tint |
| `SelectedBG` | `selected_bg` | Highlighted row in Session / History / Skins modals |
| `MbFG` / `MbBG` | Secondary panel hints | Sampled from `main.bmp` dark bezel if absent |

---

## `lofi-serve` API Additions

### `GET /skins`
```json
{
  "ok": true,
  "active_skin_id": "wsz:4f3c8b21...",
  "skins": [
    {
      "id": "builtin:city_pop",
      "name": "city_pop",
      "source": "builtin",
      "wsz_path": null,
      "palette": {
        "name": "city_pop",
        "description": "warm amber, dusty keys and round bass",
        "label": "dim",
        "value": "#e8e2d2",
        "desc": "#8f8a80",
        "accent": "#d4a25c",
        "info": "#7fa8d7",
        "ok": "#86b57f",
        "error": "#d46a6a",
        "bg": null,
        "selected_bg": null
      },
      "vis": {
        "bg": "#121218",
        "peak": "#e8e2d2",
        "spectrum": ["#86b57f", "..."],
        "scope": ["#7fa8d7", "..."]
      }
    }
  ]
}
```

### Additional Endpoints
- `POST /skins/select` (`{"skin_id": "wsz:4f3c8b21..."}`) → validates, saves choice, returns `{ok, active_skin_id, skin}`.
- `POST /skins/import` (`{"path": "~/Downloads/example.wsz"}`) → safely copies local archive to `~/.cache/lofi-focus-tui/skins/`.
- `GET /skins/museum?q=cyberpunk&limit=20` *(Phase 2)* → returns `{ok, items: [{md5, name, average_color, screenshot_url, installed}]}`.
- `POST /skins/install` *(Phase 2)* → `{"md5": "..."}` or `{"url": "https://skins.webamp.org/skin/..."}` → downloads, verifies MD5, caches, returns `{ok, skin}`.

---

## File-by-File Change Map

### Phase 1
- **New Python:** `src/lofi_focus_tui/skins/__init__.py`, `parser.py`, `palette.py`, `manager.py`
- **Modified Python:** [serve.py](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/src/lofi_focus_tui/serve.py), [ui_state.py](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/src/lofi_focus_tui/ui_state.py), [config.py](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/src/lofi_focus_tui/config.py), [pyproject.toml](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/pyproject.toml) *(optional `skins = ["pillow>=10"]` extra)*
- **Modified Rust:** [api.rs](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/ratatui-ui/src/api.rs), [theme.rs](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/ratatui-ui/src/theme.rs), [app.rs](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/ratatui-ui/src/app.rs), [ui.rs](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/ratatui-ui/src/ui.rs)
- **New Tests:** `tests/test_skins.py` (synthetic in-memory `.wsz` zip fixtures + contrast + security tests), expanded `tests/test_serve.py` and `ratatui-ui` unit tests.

### Phase 2
- **New Python:** `src/lofi_focus_tui/skins/museum.py`
- **Modified Python & Rust:** `serve.py`, `api.rs`, `app.rs`, `ui.rs`, `tests/test_skin_museum.py` *(mocked `httpx.MockTransport` GraphQL & mirror `.wsz` download tests — never hits live network in unit tests)*.

### Phase 3
- **New Rust:** `ratatui-ui/src/winamp_gfx.rs`
- **Modified Rust:** [Cargo.toml](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/ratatui-ui/Cargo.toml), [main.rs](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/ratatui-ui/src/main.rs), [app.rs](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/ratatui-ui/src/app.rs), [ui.rs](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/ratatui-ui/src/ui.rs)

---

## Known Edge Cases & Guardrails

1. **Quirky Classic `.wsz` Archives:** Expect mixed-case names, extra subdirectory nesting inside ZIPs, BMP formats from 1-bit/4-bit/8-bit palette/RLE to 24-bit RGB, missing `pledit.txt` or `viscolor.txt`, truncated `viscolor.txt`, and missing `#` prefixes. Always fall back gracefully — a broken skin must surface a toast and never crash `lofi-serve` or `lofi-ui`.
2. **Readability Protection:** Contrast normalization in `palette.py` guarantees readable foreground/background pairs for all text UI panels (`Settings`, `Recent`, modals) even when novelty skins use neon-on-light or dark-on-dark palettes.
3. **Archive & Network Safety:** Reject zip-slip paths and oversized `.wsz` bombs; restrict Museum HTTP requests strictly to `api.webamp.org`, `skins.webamp.org`, and `mirror.webampskins.org`, verify MD5 checksums, and keep `nsfw == true` excluded by default.
4. **Terminal Compatibility (`pyte` / Non-Kitty):** Gate Kitty Graphics initialization behind `--no-gfx` and terminal protocol probing (`Picker::from_query_stdio()` fallback), ensuring [smoke_test.py](file:///home/dogda/Documents/Development/Projects/lofi-focus-tui/ratatui-ui/scripts/smoke_test.py) stays 100% reliable without Kitty graphics escape sequences confusing `pyte`.
5. **Startup & Bandwidth:** Throttle Kitty RGBA image pushes to ~15–20 FPS only when pixels change, and load `.wsz` bitmaps directly from disk in Rust rather than base64-encoding images over HTTP.

---

## Verification Commands

```bash
cd /home/dogda/Documents/Development/Projects/lofi-focus-tui

.venv/bin/ruff check src tests
.venv/bin/python -m pytest -q --deselect tests/test_live_ace_step_http.py
cd ratatui-ui && cargo test && cargo build && cd ..
.venv/bin/python ratatui-ui/scripts/smoke_test.py
```

---

## Decisions (locked 2026-12-12)

1. **Target Scope:** **Phase 1 + Phase 2 first** — truecolor `.wsz` palettes, Winamp gradient EQ + peak hold, classic deck mode, and Webamp Museum downloader. **Phase 3** (pixel-accurate `275×116` Kitty Graphics Deck) is deferred to a separate push once the skin pipeline is proven.
2. **Starter Skin: none packaged.** No `.wsz` assets ship in the repo — not bundled, not synthesized-in-repo. Users acquire skins through the app: **Museum search/install (Phase 2) is the primary acquisition path**, with local `.wsz` import / drop folder (`~/.config/lofi-focus-tui/skins/`) as the secondary path. Built-in `themes.py` palettes remain the default look. The skin system must handle an **empty skin set gracefully**: fresh install = built-in theme active, Skins modal shows Museum search + import entry points, no Winamp chrome until a `.wsz` is selected. All test fixtures synthesize `.wsz` archives in-memory / `tmp_path` — never committed as repo assets.
3. **Classic Mode UX:** Winamp Classic header/transport strip is **toggleable** — auto-on when a `.wsz` skin is active, manual toggle via shortcut. Textual (`lofi`) app is **out of scope**; `ratatui-ui` only.
