# Configuration

`lofi-focus-tui` loads settings from `config.toml` in the current working directory first, then from `~/.config/lofi-focus-tui/config.toml`. Missing files fall back to built-in defaults.

The default backend is `ace-step-http` pointing at `http://127.0.0.1:8001`. Copy `config.example.toml` to `config.toml` and edit it for your machine (`config.toml` is git-ignored). For an offline run without ACE-Step, set `LOFI_BACKEND=mock`.

At the API and session layer, `focus` and `preset` are separate fields, and no TOML keys changed when they were split. When `focus` is omitted or `null`, an older focus-named preset migrates to the matching `focus` plus `classic_lofi`, while any valid music preset defaults `focus` to `deep_work`. Passing both a non-null `focus` and a legacy focus-valued preset is rejected as invalid.

The Python Textual app (`lofi`) runs the UI and generation backend in a single process without opening a port. When using the Rust Ratatui UI (`lofi-ui`), the backend runs in `lofi-serve` on localhost HTTP (default port `8791`).

## Generation

```toml
[generation]
backend = "ace-step-http"
output_format = "wav"
# ACE-Step-1.5 turbo defaults: 8 steps, no CFG. Base/sft models want 32-50
# steps with guidance_scale near 7.0.
inference_steps = 8
guidance_scale = 7.0
batch_size = 1
chunk_seconds = 600
checkpoint_path = ""
```

Backends:

- `ace-step-http`: local or remote ACE-Step-1.5 HTTP server (default).
- `ace-step`: embedded ACE-Step Python pipeline in the same process.
- `runpod`: RunPod-style remote adapter over an HTTP ACE-Step endpoint.
- `mock`: deterministic local tone generator for testing without a GPU model.

`chunk_seconds` sets the maximum chunk length from 10 to 600 seconds (default 600, or 10 minutes). A 5-minute request uses one 300-second chunk, and longer sessions split into chunks up to `chunk_seconds` with a shorter final remainder. Every chunk is checked for loudness, clipping, silence, boundary clicks, and spectral shifts. Minor warnings produce continuation hints for the next chunk, severe boundary issues retry once, and accepted chunks join with a crossfade. `batch_size` passes through to the ACE-Step backend.

## Playback

```toml
[playback]
volume = 0.8
fade_seconds = 1.5
```

Audio output uses `sounddevice` when available and falls back to a null player in headless environments. `fade_seconds` applies playback fades in memory without modifying the saved WAV on disk.

## Studio mastering

```toml
[mastering]
enabled = true
profile = "auto"
backend = "auto"
target_lufs = -14.0
true_peak_db = -1.0
```

When enabled, finished tracks pass through EQ, mid/side bass mono centering, gentle bus compression, tape warmth saturation, and true-peak limiting before playback and export. Valid `profile` values are `auto` (selects `lofi_vinyl`, `warm_tape`, `punchy`, or `clean` from the preset and texture), `studio`, `warm_tape`, `lofi_vinyl`, `punchy`, `clean`, and `off`.

Setting `backend = "auto"` uses optional `pedalboard` (C++/JUCE DSP) when installed and falls back to the pure-NumPy IIR/compressor chain when absent.

## Quality loop

```toml
[quality]
backend = "none"
excerpt_seconds = 60.0
auto_refine = true
max_refinement_attempts = 2
```

Envelope checks (`dip_ratio` and `sustained_fraction`) always run locally on generated audio. Setting `backend = "audiobox"` adds AudioBox Aesthetics ratings (PQ, CE, CU, PC) over the first `excerpt_seconds` when `audiobox_aesthetics` is installed in the environment, and missing packages fall back to envelope-only reports. When `auto_refine` is true, takes that miss the quality floor retry up to `max_refinement_attempts` total takes before playback, keeping the highest-scoring render.

## ACE-Step-1.5 HTTP

Start the external ACE-Step-1.5 API service before running `lofi` or `lofi-serve` in `ace-step-http` mode.

```toml
[ace_step_http]
base_url = "http://127.0.0.1:8001"
api_key = ""
timeout_seconds = 1800.0
```

The adapter submits tasks to `/release_task`, polls `/query_result` with `task_id_list`, and downloads the generated WAV from `/v1/audio?path=...`. `timeout_seconds` governs both individual HTTP calls and the overall task deadline.

## RunPod

```toml
[runpod]
api_key = ""
gpu_type = "NVIDIA GeForce RTX 4090"
template_id = ""
volume_id = ""
auto_destroy = true
```

RunPod support targets a remote ACE-Step HTTP endpoint configured in `[ace_step_http]` and `[runpod]`. Automated pod provisioning is an extension point.

## Environment overrides

- `LOFI_BACKEND`: overrides `generation.backend`.
- `ACESTEP_CHECKPOINT_PATH`: overrides `generation.checkpoint_path`.
- `LOFI_SERVE_PORT`: default port used by `lofi-ui` when `--url` is omitted (default `8791`).
- `LOFI_UI_URL`: full daemon URL for `lofi-ui` (for example `http://127.0.0.1:8793`).
- `LOFI_SERVE_CMD`: executable path `lofi-ui` invokes when auto-spawning `lofi-serve`.
