---
id: TASK-21
title: 'TASK-12 options: TEXTURE_OPTIONS, PresetOption default_texture, pin/texture
  domain fields, model & audio_request_format config'
status: Done
created_date: 2026-12-13 00:14
labels:
- task-12
- options
priority: high
orchestration:
  status_key: review
  lease_owner: qwen4-slot-1
  lease_expires_at: '2026-12-13T01:24:11.508341Z'
  version: 2
updated_date: 2026-12-13 00:24
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Add TextureValue/TEXTURE_OPTIONS and default_texture to options.py, texture/keys_choice/drums_choice/bass_choice to SessionRequest/SessionPlan/CompositionBlueprint in domain.py, and model + audio_request_format to GenerationConfig/GenerationSettings.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 TextureValue and TEXTURE_OPTIONS (6 textures) + PresetOption.default_texture exported in options.py
- [ ] #2 SessionRequest/SessionPlan/CompositionBlueprint support texture, keys_choice, drums_choice, bass_choice
- [ ] #3 GenerationConfig/GenerationSettings support model and audio_request_format (default wav)
- [ ] #4 Unit tests pass with ruff clean
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:IMPLEMENTATION_NOTES:BEGIN -->
## Implementation Notes

### Changed files
- src/lofi_focus_tui/options.py: Added TextureValue(StrEnum) with 6 values (clean, vinyl_crackle, tape_saturation, warm_analog, cassette, room_air); TextureOption dataclass (value, description, caption_phrase); TEXTURE_OPTIONS catalog; PresetOption.default_texture field (default 'clean') set per preset: classic_lofi=vinyl_crackle, neo_soul=warm_analog, ambient_tape=tape_saturation, jazz_vinyl=vinyl_crackle, lofi_house=tape_saturation, synthwave=clean, city_pop=clean, boom_bap=vinyl_crackle, peaceful_piano=room_air. Exported TextureOption/TextureValue/TEXTURE_OPTIONS in __all__.
- src/lofi_focus_tui/domain.py: SessionRequest gains texture/keys_choice/drums_choice/bass_choice (str|None=None); texture validated against TEXTURE_OPTIONS (blank/whitespace->None, unknown->ValueError). SessionPlan and CompositionBlueprint gain the same 4 fields for pin threading. 100% backwards compatible.
- src/lofi_focus_tui/generation/settings.py: GenerationSettings gains model (str|None=None, blank normalizes to None) and audio_request_format (Literal[wav,wav32]='wav32').
- src/lofi_focus_tui/config.py: GenerationConfig gains model (str|None=None) and audio_request_format (Literal[wav,wav32]='wav32'); to_settings() passes both through.
- tests/test_options.py, tests/test_config.py, tests/test_generation_settings.py: New tests for texture catalog, preset defaults, SessionRequest texture validation, model/audio_request_format config+settings.
- tests/test_runtime.py: Updated model_dump() exact-dict check with new 'model' and 'audio_request_format' keys.

### Verification
- .venv/bin/ruff check (owned files): All checks passed
- .venv/bin/python -m pytest tests/test_options.py tests/test_config.py tests/test_generation_settings.py tests/test_runtime.py tests/test_presets.py tests/test_composition.py tests/test_prompt_engine.py tests/test_tui_app.py tests/test_serve.py -q: 255 passed
- .venv/bin/python -m pytest -q --deselect tests/test_live_ace_step_http.py: 601 passed, 5 skipped, 1 deselected

### Decisions
- audio_request_format defaults to 'wav32' per spec Section 2 (delivery-grade float32 transport); 'wav' available as escape hatch for older servers.
- TextureValue default_texture stored as str (not enum) to keep PresetOption dataclass serialization simple; validated at domain boundary.
- texture validation uses lazy import of TEXTURE_OPTIONS to avoid circular imports (same pattern as focus/preset/vibe validators).
- clean texture caption_phrase set to 'clean studio clarity' (spec allows empty or this phrasing).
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
event_id: run-99a2a114d2ac4de5b4ffad5171561352
type: claim_task
actor: qwen4-slot-1
timestamp: '2026-12-13T00:24:11.508413Z'
result: succeeded
task_id: TASK-21
from_status: todo
to_status: inprogress
metadata:
  lease_ttl_seconds: '3600'
```
<!-- RUN_HISTORY_ENTRY:END -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-86cf5f26b28e44eea47b56763940bca5
type: record_run
actor: qwen4-slot-1
timestamp: '2026-12-13T00:24:25.266639Z'
result: succeeded
task_id: TASK-21
files:
- src/lofi_focus_tui/options.py
- src/lofi_focus_tui/domain.py
- src/lofi_focus_tui/config.py
- src/lofi_focus_tui/generation/settings.py
- tests/test_options.py
- tests/test_config.py
- tests/test_generation_settings.py
- tests/test_runtime.py
verification:
- .venv/bin/ruff check src/lofi_focus_tui/options.py src/lofi_focus_tui/domain.py
  src/lofi_focus_tui/config.py src/lofi_focus_tui/generation/settings.py tests/test_options.py
  tests/test_config.py tests/test_generation_settings.py tests/test_runtime.py
- .venv/bin/python -m pytest tests/test_options.py tests/test_config.py tests/test_generation_settings.py
  tests/test_runtime.py tests/test_presets.py tests/test_composition.py tests/test_prompt_engine.py
  tests/test_tui_app.py tests/test_serve.py -q
- .venv/bin/python -m pytest -q --deselect tests/test_live_ace_step_http.py
```
Added TextureValue/TextureOption/TEXTURE_OPTIONS catalog and PresetOption.default_texture to options.py; texture/keys_choice/drums_choice/bass_choice fields to SessionRequest/SessionPlan/CompositionBlueprint in domain.py with texture validation; model + audio_request_format (wav32 default) to GenerationSettings/GenerationConfig with to_settings passthrough; unit tests added/updated in test_options.py, test_config.py, test_generation_settings.py, test_runtime.py.
<!-- RUN_HISTORY_ENTRY:END -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-73dd8405cd0f4b3aa5d19ef18ae02c09
type: transition_task
actor: qwen4-slot-1
timestamp: '2026-12-13T00:24:28.072017Z'
result: succeeded
task_id: TASK-21
from_status: inprogress
to_status: review
```
<!-- RUN_HISTORY_ENTRY:END -->
<!-- SECTION:RUN_HISTORY:END -->
