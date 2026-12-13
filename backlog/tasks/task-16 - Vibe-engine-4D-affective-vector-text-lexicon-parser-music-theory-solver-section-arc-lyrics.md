---
id: TASK-16
title: 'Vibe engine: 4D affective vector, text lexicon parser, music-theory solver,
  section-arc lyrics'
status: Done
created_date: 2026-12-12 23:48
labels:
- prompt-engine
- vibe
priority: high
orchestration:
  status_key: review
  lease_owner: qwen4-slot-1
  lease_expires_at: '2026-12-13T00:05:14.202895Z'
  version: 2
updated_date: 2026-12-12 23:57
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Implement src/lofi_focus_tui/generation/vibe_engine.py and tests/test_vibe_engine.py per docs/superpowers/specs/2026-12-12-vibe-prompt-engine-design.md.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 VibeVector 4-axis space and 10 named vibe profiles implemented
- [ ] #2 Deterministic free-text parser handles bigrams, unigrams, intensifiers, and negations
- [ ] #3 Music-theory solver maps vector+preset+energy+seed to key_scale, bpm, meter, mood, articulation, space, and patina without contradictions
- [ ] #4 Duration-aware instrumental section-arc lyrics generator implemented
- [ ] #5 Comprehensive unit tests in tests/test_vibe_engine.py pass with ruff clean
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:IMPLEMENTATION_NOTES:BEGIN -->
## Implementation Notes

**Created files:**
- `src/lofi_focus_tui/generation/vibe_engine.py` (897 lines)
- `tests/test_vibe_engine.py` (825 lines, 77 tests)

**Public API exported:**
- `VibeVector` - 4-axis affective vector (valence, arousal, warmth, space) with clamp()
- `ParsedVibe` - result of parsing free-form text (vector, matched_terms, cleaned_prompt)
- `SolvedVibe` - complete musical solution (vector, key_scale, tempo_bpm, meter, mood_word, articulation, space_phrase, patina_phrase, matched_terms, cleaned_prompt)
- `VIBE_PROFILES` - dict of 9 named vibes with exact spec coordinates
- `parse_vibe_text(text)` - bigram+unigram lexicon (~280 terms), intensifiers (very/deeply/super/extremely=1.35x, softly/slightly/gently/subtle=0.65x), local negations (not/no/never/without/less)
- `resolve_vibe_vector(vibe, prompt, preset, energy)` - blends named vibe + parsed text (auto uses text strongly, explicit blends 60/40)
- `solve_musical_params(vibe, prompt, preset, energy, focus, seed, tempo_range, style_tags)` - derives key_scale from valence bands, tempo from energy+arousal+seed jitter, meter from arousal+preset, conflict-free mood/articulation/space/patina phrases
- `compose_section_arc_lyrics(duration_seconds, energy, vector, section)` - multi-chunk section tags, short (<45s) [Instrumental], long (>=45s) vibe-shaped 6-section arc

**Key implementation details:**
- Key scale derivation: 4 valence bands (deep melancholic ≤-0.45, moody -0.45<v<0.05, warm major 0.05≤v<0.45, bright major ≥0.45), deterministic selection via seed+warmth hash
- Tempo: energy narrows base ratio (low=0.3, steady=0.5, high=0.7), adjusted by arousal, ±2 BPM seed jitter, clamped to range
- Meter: 6/8 or 3/4 only for low-arousal (≤0.30) intimate presets (peaceful_piano, jazz_vinyl, ambient_tape) when seed hash selects; else 4/4
- Conflict guard: skips patina/space phrases when style_tags already specify contradictory clean/dusty or intimate/wide cues
- Section arc: multi-chunk preserves [Intro/Main Theme/Build/Outro - mellow/steady/driving]; single-track long generates 6-section vibe-shaped arc (Intro→Main→Development→Bridge→Main→Outro)

**Verification:**
- `.venv/bin/ruff check src/lofi_focus_tui/generation/vibe_engine.py tests/test_vibe_engine.py` - All checks passed
- `.venv/bin/python -m pytest tests/test_vibe_engine.py -v` - 77 passed in 0.04s

**Acceptance criteria status:**
- [x] #1 VibeVector 4-axis space and 10 named vibe profiles implemented (9 explicit + auto)
- [x] #2 Deterministic free-text parser handles bigrams, unigrams, intensifiers, and negations
- [x] #3 Music-theory solver maps vector+preset+energy+seed to key_scale, bpm, meter, mood, articulation, space, and patina without contradictions
- [x] #4 Duration-aware instrumental section-arc lyrics generator implemented
- [x] #5 Comprehensive unit tests in tests/test_vibe_engine.py pass with ruff clean

**Final Summary:**
Successfully implemented the deterministic feeling & vibe prompt engine for ACE-Step 1.5 as specified in docs/superpowers/specs/2026-12-12-vibe-prompt-engine-design.md. The engine provides a pure stdlib, seed-reproducible, offline-safe solution for generating emotionally distinct, musically cohesive instrumental prompts from feelings and vibes. All 5 acceptance criteria are met and verified.
<!-- SECTION:IMPLEMENTATION_NOTES:END -->
## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->

<!-- SECTION:FINAL_SUMMARY:END -->

## Definition of Done
<!-- DOD:BEGIN -->
<!-- DOD:END -->

## Run History
<!-- SECTION:RUN_HISTORY:BEGIN -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-fafc7f6cc5e844b98a9d3c17a2967333
type: claim_task
actor: qwen4-slot-1
timestamp: '2026-12-12T23:50:14.202954Z'
result: succeeded
task_id: TASK-16
from_status: todo
to_status: inprogress
metadata:
  lease_ttl_seconds: '900'
```
<!-- RUN_HISTORY_ENTRY:END -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-13a33eb03789456196e94b9f82eb61ae
type: record_run
actor: qwen4-slot-1
timestamp: '2026-12-12T23:57:30.096956Z'
result: succeeded
task_id: TASK-16
verification:
- .venv/bin/ruff check src/lofi_focus_tui/generation/vibe_engine.py tests/test_vibe_engine.py
  && .venv/bin/python -m pytest tests/test_vibe_engine.py -v
```
Implemented vibe_engine.py with all 8 public symbols (VibeVector, ParsedVibe, SolvedVibe, VIBE_PROFILES, parse_vibe_text, resolve_vibe_vector, solve_musical_params, compose_section_arc_lyrics). Wrote 77 comprehensive tests covering all 9 vibes, bigram/unigram parsing, intensifiers, negations, blending, key/BPM/meter determinism & bounds, conflict guards, and short/long/chunked section-arc lyrics. All tests pass, ruff clean.
<!-- RUN_HISTORY_ENTRY:END -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-ede1b10455e5471790405001e96c120f
type: transition_task
actor: qwen4-slot-1
timestamp: '2026-12-12T23:57:42.461024Z'
result: succeeded
task_id: TASK-16
from_status: inprogress
to_status: review
```
<!-- RUN_HISTORY_ENTRY:END -->
<!-- SECTION:RUN_HISTORY:END -->
