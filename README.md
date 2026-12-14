# Lofi Focus TUI

Session-first terminal UI for AI-generated focus and electronic music.

![TUI playing a generated focus session](docs/lofi-ui-preview.png)

Lofi Focus TUI plans instrumental prompts, talks to ACE-Step over HTTP (with mock and embedded Python backends also available), manages seamless long-session chunking, runs studio mastering and audio quality checks, and plays audio with real-time visualization. You can run either the Rust Ratatui interface (`lofi-ui` over `lofi-serve`, which adds the 5-mode visualizer, Winamp `.wsz` skins, mouse navigation, background queuing, and clip extension) or the single-process Python Textual TUI (`lofi`).

## Install and run

The standard setup connects to an ACE-Step-1.5 HTTP server on your machine or LAN (default `127.0.0.1:8001`, or whichever host and port you set in `config.toml`). Do not expose the ACE-Step API directly to the public internet.

You need Python 3.10+, Git, and Cargo / Rust if you want to build the `lofi-ui` terminal frontend. [`uv`](https://docs.astral.sh/uv/) is optional if you manage the ACE-Step service on the same host.

### 1. Install the Python package and backend

```bash
cd ~/Documents
git clone https://github.com/Csavoldi/lofi-focus-tui.git
cd lofi-focus-tui
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[playback]"
```

If you already cloned the repository, change into it and activate `.venv`.

### 2. Configure the ACE-Step service

Create a local, git-ignored configuration file:

```bash
cd ~/Documents/lofi-focus-tui
source .venv/bin/activate
cp config.example.toml config.toml
```

Point `[ace_step_http]` at your ACE-Step-1.5 server in `config.toml`:

```toml
[generation]
backend = "ace-step-http"
inference_steps = 8
guidance_scale = 7.0
batch_size = 1
chunk_seconds = 600

[ace_step_http]
base_url = "http://192.168.1.100:8001"
api_key = ""
timeout_seconds = 1800.0
```

Check that the service responds before launching the app:

```bash
curl http://192.168.1.100:8001/health
curl http://192.168.1.100:8001/v1/models
```

### 3. Build and start the UI

The Rust Ratatui client (`lofi-ui`) talks to the local `lofi-serve` control daemon over HTTP and auto-spawns `lofi-serve` when needed:

```bash
cd ~/Documents/lofi-focus-tui/ratatui-ui
cargo build
cd ..
.venv/bin/lofi-serve --host 127.0.0.1 --port 8791 &
ratatui-ui/target/debug/lofi-ui --url http://127.0.0.1:8791 --no-spawn
```

You can also let `lofi-ui` spawn the daemon itself by setting `LOFI_SERVE_CMD=$PWD/.venv/bin/lofi-serve` and running `ratatui-ui/target/debug/lofi-ui`. If you prefer the original single-process Python Textual interface instead, run `lofi` with `.venv` activated.

When the app shows `ace-step-http` and `idle`, press `2` until the duration reads `5 minutes`, then press `s` to generate and play your first clip. Generated audio is stored under `~/.cache/lofi-focus-tui/outputs`. Press `e` after generation to export both WAV and metadata to `~/Music/lofi-focus-tui`.

## Controls and mouse navigation

Shared session and playback keys work across both interfaces (`lofi-ui` and `lofi`):

```text
i       edit the free-form prompt
v       toggle instrumental or vocal mode
s       start a session (queues next take if one is already playing)
space   pause or resume
x       stop playback
r       refresh status and history
1       cycle focus mode
p       cycle music preset
2       cycle duration (5, 25, 30, 45, 60, or 90 minutes)
3       cycle energy level
4       cycle style tags
5       cycle vibe
t       cycle built-in themes and skins
[ / ]   lower or raise volume by 10%
, / .   rewind or seek forward 10 seconds
0       restart current track from the beginning
n       switch to the queued next track when ready
l       toggle gapless loop playback
f       star or unstar the active session
e       export audio and metadata to disk
o       play a saved session from history without regenerating
y       rerun a saved session at another duration with a fresh seed
h       open the option and control guide
Escape  close modal, collapse full-stage visualizer, or cancel prompt edit
q       quit
```

In `lofi-ui`, `6` cycles the mastering profile, `c` cancels an in-flight background generation, `g` extends a saved session into a longer take using the original clip as reference audio, `w` cycles the visualizer (`spectrum`, `scope`, `vu`, `mirror`, `off`), `W` expands the visualizer to the full middle stage (`Esc` collapses it), `k` opens the Winamp skins browser and Museum search, and `C` toggles classic transport chrome. You can also click or scroll directly on session settings, volume and seek bars, recent history rows, the visualizer area, and modal items.

In the Python Textual TUI (`lofi`), keys `6`, `7`, and `8` pin the active preset's lead motif, drum feel, and bass behavior, while `9` cycles production texture (`clean`, `vinyl_crackle`, `tape_saturation`, `warm_analog`, `cassette`, `room_air`).

## Background queue and extending clips

Pressing `s` while a track is already playing starts generating the next session in the background without interrupting playback. Once the queued track is ready, press `n` to promote it or `c` to discard it.

Pressing `g` in `lofi-ui` opens the extend dialog for a saved clip. Pick a longer target duration (for example turning a 5-minute clip you liked into a 45- or 90-minute session) and the backend feeds your existing WAV as reference audio into ACE-Step so the longer render continues the same motif and sound world.

## Audio-reactive visualizer and Winamp skins

The `now playing` panel and full-stage view (`W`) render real-time FFT and waveform telemetry from `lofi-serve` across five modes (`w` cycles them, left-clicking cycles forward, right-clicking cycles backward):

- `spectrum` draws multi-row frequency bars colored by the skin gradient with floating gravity peak caps and a subtle background grid.
- `scope` draws a high-resolution Braille oscilloscope across stacked rows, adding a second hue for stereo side separation when left and right channels diverge.
- `vu` displays separate left and right RMS meters with peak-hold markers above a `-1` to `+1` phase correlation gauge.
- `mirror` reflects spectrum bars outward symmetrically from the vertical center.
- `off` hides the visualizer and pauses `/meter` HTTP polling to save CPU.

Press `k` to browse built-in skins (`city_pop`, `neon_tokyo`, `vhs`, `sakura`, `midnight`, `cassette`, `arcade`, `rain`, plus additional bundled presets), import local Winamp `.wsz` archives, or search and install skins directly from the [Winamp Skin Museum](https://skins.webamp.org/). Importing or selecting a `.wsz` archive parses its `viscolor.txt`, `pledit.txt`, and `main.bmp` colors, applies the visualizer palette, and switches on classic transport chrome (`C` toggles chrome manually at any time).

## Sound presets, focus modes, and vibes

All choices combine cleanly in the deterministic prompt engine and persist between sessions:

- Focus modes (10): `deep_work`, `reading`, `coding`, `wind_down`, `creative_flow`, `study`, `sprint`, `late_night`, `meditation`, and `workout`.
- Energy tiers (6): `ambient`, `low`, `chill`, `steady`, `high`, and `peak`, scaling tempo and rhythmic density within each preset's BPM window.
- Style pairs (18): two-tag texture modifiers such as `lofi, neo_soul`, `rainy, mellow`, `neon, retro`, `dub, reverb`, `liquid, atmospheric`, `dark, warehouse`, and `organic, acoustic`.
- Music presets (31): spanning lo-fi and acoustic (`classic_lofi`, `neo_soul`, `ambient_tape`, `jazz_vinyl`, `chillhop`, `bossa_nova`, `trip_hop`, `acoustic_folk`, `downtempo`, `dark_ambient`, `peaceful_piano`, `boom_bap`, `vaporwave`) plus electronic, club, and heavy bass (`lofi_house`, `synthwave`, `city_pop`, `experimental_bass`, `deep_dubstep`, `bass_house`, `uk_garage`, `liquid_dnb`, `melodic_techno`, `deep_house`, `afro_house`, `breakbeat`, `neurofunk`, `riddim`, `jungle`, `phonk`, `tech_house`, `psytrance`). Each preset carries 10 distinct lead, drum, and bass variants.
- Vibes (39): `auto` (derives key, tempo, meter, and instrumentation from free-form text), 18 mood and atmospheric vibes (`warm_nostalgia`, `rainy_melancholy`, `hypnotic`, `ethereal`, `euphoric`, `spooky`, `lush`, `dusty`, `hazy`, `misty`, `tranquil`, and more), and 20 club/bass synthesis vibes (`glorpy`, `wonky`, `wobbly`, `froggy`, `stanky`, `scrunchy`, `sludge`, `bouncy`, `bubbly`, `donky`, `rolling`, `acidic`, `gritty`, `crunchy`, `crispy`, `tribal`, `gnarly`, `filthy`, `chunky`, `murky`) that expand colloquial descriptors into synthesis cues ACE-Step handles well.

See [`docs/usage.md`](docs/usage.md) for the complete option tables.

## Studio mastering and the quality loop

Every finished track passes through an optional post-processing chain before playback and export (`[mastering]` in `config.toml`), using `pedalboard` when installed or a pure-NumPy IIR/compressor fallback. The seven profiles are `auto` (picks `warm_tape`, `lofi_vinyl`, `punchy`, or `clean` from the preset and texture), `studio`, `warm_tape`, `lofi_vinyl`, `punchy`, `clean`, and `off`.

A local producer loop also inspects finished audio:

- Envelope metrics (`dip_ratio` and `sustained_fraction`) run on every track, and optional [AudioBox Aesthetics](https://github.com/facebookresearch/audiobox-aesthetics) scoring rates production quality (PQ/CE/CU/PC, 1 to 10). Playback displays the active score when available (`playing · quality PQ 8.2`).
- Takes that fall below CE/CU/PQ thresholds (`6.0`) or cross envelope bounds regenerate automatically with tightened prompt constraints before playback, keeping the best attempt.
- Report findings carry forward as prompt adjustments on subsequent sessions.

Enable AudioBox scoring in `config.toml` and install the optional scorer with `uv pip install --python .venv/bin/python audiobox_aesthetics requests` (`config.example.toml` defaults to `backend = "none"`, which keeps local envelope checks enabled without requiring AudioBox). Read [`docs/quality-loop.md`](docs/quality-loop.md) for tuning and calibration details.

## Troubleshooting

- ACE-Step health check fails: confirm the service is running at the address in `[ace_step_http]` and that TCP port `8001` (or your configured port) is reachable from this machine.
- Another process answers on the port: `lofi-doctor` checks both `/health` and `/release_task` to tell an unrelated HTTP server apart from ACE-Step.
- Wrong backend shown: inspect `config.toml`, or pass `LOFI_BACKEND=ace-step-http` for a one-off override.
- No audio output: the WAV still saves to disk; verify your local audio output device and confirm you installed `.[playback]`.
- Request timeout on long tracks: keep `timeout_seconds = 1800.0` in `[ace_step_http]` because multi-minute renders can take several minutes depending on GPU load.

See [`docs/configuration.md`](docs/configuration.md), [`docs/ace-step.md`](docs/ace-step.md), and [`docs/usage.md`](docs/usage.md) for full configuration and diagnostics.

## Development

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev,playback]"
```

Configuration loads from `config.toml` in the repository root first, then `~/.config/lofi-focus-tui/config.toml`. Run the full local test and smoke suite:

```bash
ruff check src tests scripts/vibe_prompt.py scripts/master_wav.py ratatui-ui/scripts/smoke_test.py
pytest -q --deselect tests/test_live_ace_step_http.py
(cd ratatui-ui && cargo test && cargo build)
.venv/bin/python ratatui-ui/scripts/smoke_test.py
```

### Mock mode and live UAT

Mock mode runs without an ACE-Step server:

```bash
LOFI_BACKEND=mock lofi
```

Run `lofi-doctor` for environment diagnostics. Sessions save under `~/.cache/lofi-focus-tui/outputs` and history lives at `~/.cache/lofi-focus-tui/history.jsonl`.

When a live ACE-Step-1.5 server is running, verify end-to-end 5-minute generation with:

```bash
LOFI_UAT_ACE_STEP_BASE_URL=http://192.168.1.100:8001 \
LOFI_UAT_ACE_STEP_SECONDS=300 \
pytest tests/test_live_ace_step_http.py -v
```

Additional references:

- [Usage](docs/usage.md)
- [Configuration](docs/configuration.md)
- [Quality loop](docs/quality-loop.md)
- [ACE-Step modes](docs/ace-step.md)
- [User acceptance testing](docs/user-acceptance-testing.md)
