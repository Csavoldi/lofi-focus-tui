# Design: Deterministic Feeling & Vibe Prompt Engine for ACE-Step 1.5

- **Date:** 2026-12-12
- **Status:** User-approved design
- **Goal:** Generate high-quality, emotionally distinct, musically cohesive **instrumental** ACE-Step-1.5 prompts from feelings and vibes using a pure deterministic algorithm (zero LLM latency/dependencies, seed-reproducible, offline-safe, fully unit-tested).

## 1. Core Architecture: 4-Axis Affective Vector Space

Every feeling/vibe resolves to a continuous deterministic vector `VibeVector`:

- `valence` (`float`, `-1.0` to `+1.0`): melancholic/dark/introspective (`-1.0`) ↔ bright/warm-hearted/uplifting (`+1.0`)
- `arousal` (`float`, `0.0` to `1.0`): still/meditative (`0.0`) ↔ lively/driving (`1.0`)
- `warmth` (`float`, `0.0` to `1.0`): crisp/crystalline/modern (`0.0`) ↔ dusty/analog/cozy (`1.0`)
- `space` (`float`, `0.0` to `1.0`): intimate/dry/close-mic (`0.0`) ↔ wide/reverb-washed/cosmic (`1.0`)

### 1.1 Curated Named Vibes (`VIBE_OPTIONS` in `options.py`)

| Value | Description | `(valence, arousal, warmth, space)` |
|---|---|---|
| `auto` | follows preset, energy, and free-form vibe text | derived from preset + energy |
| `warm_nostalgia` | golden-hour tape warmth, fond and unhurried | `(+0.35, 0.35, 0.85, 0.55)` |
| `rainy_melancholy` | overcast window rain, tender minor harmony | `(-0.65, 0.25, 0.70, 0.65)` |
| `midnight_flow` | focused nocturnal groove, sleek and steady | `(-0.15, 0.55, 0.55, 0.45)` |
| `sunlit_calm` | open morning light, airy major warmth | `(+0.75, 0.35, 0.55, 0.50)` |
| `dreamy_drift` | soft floating haze, wide reverbed tails | `(+0.15, 0.20, 0.65, 0.90)` |
| `cozy_hearth` | intimate close-mic room, crackly and safe | `(+0.45, 0.20, 0.95, 0.20)` |
| `neon_drive` | crisp nocturnal pulse, electric retro sheen | `(+0.10, 0.80, 0.20, 0.55)` |
| `bittersweet_dusk` | wistful twilight chords, tender resolve | `(-0.35, 0.35, 0.75, 0.60)` |
| `weightless_cosmos` | vast slow horizon, crystalline ambient expanse | `(+0.05, 0.10, 0.30, 0.98)` |

### 1.2 Deterministic Free-Text Vibe Parser (`generation/vibe_engine.py`)

`parse_vibe_text(text: str) -> ParsedVibe`:
- Tokenizes lowercase words and extracts both **bigrams** (e.g., `"late night"`, `"golden hour"`, `"rainy window"`, `"deep space"`, `"coffee shop"`, `"morning sun"`, `"neon rain"`, `"autumn dusk"`, `"quiet library"`, `"ocean mist"`) and **unigrams** (~120 affective/scene/texture descriptors).
- Handles **intensifiers** (`very`, `deeply`, `super`, `extremely` → `1.35×`; `softly`, `slightly`, `gently`, `subtle` → `0.65×`).
- Handles **local negations** (`not`, `no`, `never`, `without`, `less` before a lexicon token): inverts the token's valence/arousal/warmth/space delta and strips negative phrasing from the positive caption output.
- Blends smoothly with the selected Named Vibe (`auto` uses text vector with high weight when matches exist, falling back to preset/energy defaults; an explicit Named Vibe blends 60% vibe / 40% text delta so both contribute naturally).

## 2. Psychoacoustic Music-Theory Solver

`solve_musical_params(vector, preset, energy, focus, seed) -> SolvedVibe`:

1. **Key & Mode (`key_scale`):** Maps `(valence, warmth, seed)` to valid ACE-Step full key names (replaces hardcoded `"minor pentatonic"` → `"A Minor"`):
   - Deep melancholic (`valence <= -0.45`): `D Minor`, `F Minor`, `C Minor`, `Bb Minor`
   - Moody / bittersweet (`-0.45 < valence < 0.05`): `A Minor`, `E Minor`, `G Minor`, `B Minor`
   - Warm / wistful major (`0.05 <= valence < 0.45`): `F Major`, `Eb Major`, `Bb Major`, `Ab Major`
   - Bright / sunlit major (`valence >= 0.45`): `C Major`, `G Major`, `D Major`, `A Major`
2. **Tempo (`bpm`):** Combines preset `tempo_range`, `energy`, and `vector.arousal` (plus small deterministic seed jitter `±2 BPM`, clamped to `tempo_range`).
3. **Meter (`time_signature`):** Selects `6/8` or `3/4` for low-arousal (`arousal <= 0.30`) intimate/dreamy acoustic presets (`peaceful_piano`, `jazz_vinyl`, `ambient_tape`) when deterministic hash selects compound/triple feel; otherwise `4/4`.
4. **Articulation, Acoustic Space & Patina (Conflict-Free):**
   - `mood_word`: affective mood phrase from `(valence, arousal)` (e.g., `"tender melancholic"`, `"warm nostalgic"`, `"sleek nocturnal"`, `"sunlit peaceful"`, `"weightless dreamy"`).
   - `articulation`: derived from `arousal` + `warmth` (e.g., `"delicate unhurried phrasing"`, `"laid-back pocketed phrasing"`, `"crisp forward articulation"`).
   - `space_phrase`: derived from `space` (`< 0.35` → `"intimate close-mic room"`, `0.35–0.70` → `"warm balanced stereo space"`, `> 0.70` → `"wide lush ambient reverb"`).
   - `patina_phrase`: derived from `warmth` (`< 0.35` → `"clean polished studio sheen"`, `0.35–0.70` → `"soft analog warmth"`, `> 0.70` → `"warm tape saturation and subtle vinyl dust"`).
   - **Conflict guard:** never emits contradictory clean/dusty or dry/cavernous pairs when style tags already specify a patina/space.

## 3. Budgeted ACE-Step Caption & Instrumental Section-Arc Lyrics

### 3.1 Budgeted Caption (`prompt_engine.py`)
Assembles in ACE-Step-1.5's validated slot order, capping the core comma-tag block at **12 substantive tags** (dropping lowest-priority patina/space/auxiliary tags first; never dropping primary genre, mood/instrumental anchor, preset lead/drum/bass, or qualitative tempo), followed by the energy-scaled smoothness pad bed (preserving the measured anti-dip fix), cleaned positive user atmosphere text, focus phrase, and positively rewritten continuity constraints (capped at `MAX_PROMPT_LENGTH = 1024`).

### 3.2 Instrumental Section-Arc `lyrics`
- For multi-chunk sessions (`blueprint.section` set), preserves section-boundary tags (`[Intro - ...]`, `[Main Theme - ...]`, `[Build - ...]`, `[Outro - ...]`) so crossfades remain seamless.
- For single-track instrumental sessions:
  - Short (`< 45 s`): `[Instrumental]` (or `[Intro - ...]\n\n[Main Theme - ...]`)
  - Medium/Long (`>= 45 s`): generates a vibe-shaped multi-section instrumental script (e.g. `[Intro - sparse, atmospheric]`, `[Main Theme - ...]`, `[Development - ...]`, `[Bridge - ...]`, `[Main Theme - ...]`, `[Outro - ...]`) so ACE-Step's 5Hz LM + DiT builds a real musical arc instead of a stagnant loop.

### 3.3 ACE-Step 5Hz LM Thinking Mode
- `GenerationConfig` and `GenerationSettings` gain `enable_thinking: bool = True`.
- `AceStepHttpAdapter.submit_task` passes `"thinking": settings.enable_thinking` (default `True` so instrumental sessions benefit from the 5Hz LM planner).

## 4. TUI, Persistence & Local Audition CLI

- **`SessionRequest` / `SessionPlan` / `CompositionBlueprint`:** Gain `vibe: str = "auto"` (validated against `VIBE_OPTIONS`). Existing callers omitting `vibe` default to `"auto"`.
- **TUI (`app.py`, `widgets.py`):** Key `5` cycles `vibe`; `render_session` displays `vibe: <name> — <description>` plus a compact resolved harmony hint (e.g. `feel: D Minor · 76 BPM · 4/4`); `OptionGuideScreen` lists `VIBE_OPTIONS`; `SessionManager.build_rerun_request` preserves `vibe`.
- **CLI Audition Tool (`scripts/vibe_prompt.py`):**
  - Dry-run prints the 4D vector, key, BPM, meter, budgeted caption, and instrumental section-arc lyrics (plus `--json`).
  - `--generate` runs live generation against either REST API (`--api-url http://127.0.0.1:8001`) or Gradio UI (`--gradio-url http://127.0.0.1:7860`) and saves + scores the audio with local MIR / AudioBox.
