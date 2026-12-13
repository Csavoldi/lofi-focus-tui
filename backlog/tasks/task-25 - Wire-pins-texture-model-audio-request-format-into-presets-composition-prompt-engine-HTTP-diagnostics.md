---
id: TASK-25
title: Wire pins, texture, model, audio_request_format into presets, composition,
  prompt_engine, HTTP, diagnostics
status: Done
created_date: 2026-12-13 00:14
labels:
- task-12
- prompt-engine
priority: high
dependencies:
- TASK-21
updated_date: 2026-12-13 00:29
orchestration:
  status_key: inprogress
  lease_owner: qwen4-slot-1
  lease_expires_at: '2026-12-13T00:40:25.077678Z'
  version: 1
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Thread texture and instrument pins through presets.py -> composition.py -> prompt_engine.py, pass audio_request_format and model in http_ace_step.py, and note disabled enable_thinking in diagnostics.py.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 composition.py validates pins against active preset variants and resolves effective texture
- [ ] #2 prompt_engine.py integrates resolved texture phrase within 12-tag budget and conflict guard
- [ ] #3 http_ace_step.py passes audio_request_format and optional model
- [ ] #4 diagnostics.py reports when enable_thinking is disabled without breaking core check set
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:IMPLEMENTATION_NOTES:BEGIN -->
## Implementation Notes

### Changes Made

**presets.py**:
- Threaded `texture`, `keys_choice`, `drums_choice`, `bass_choice` from `SessionRequest` to `SessionPlan`
- Seed hash payload unchanged (pins don't affect seed derivation)

**composition.py**:
- Added `_resolve_pin()` to validate pins against preset variant pool; invalid pins fall back to seed pick with warning log
- Added `_resolve_texture()` to resolve effective texture: request -> preset default -> 'clean'
- `create_blueprint()` now validates pins and resolves texture before building blueprint
- Blueprint includes `texture`, `keys_choice`, `drums_choice`, `bass_choice` fields

**prompt_engine.py**:
- Imported `TEXTURE_OPTIONS` from options.py
- Added texture caption phrase integration in `_budget_core_tags()`: resolves `TEXTURE_OPTIONS[blueprint.texture].caption_phrase` and adds to droppables before patina
- Conflict guard: patina suppressed when texture already covers similar cues (vinyl/tape/dust/crackle/analog/saturation)
- Added 'texture' to drop_order priority (drops after patina/space, before aux/articulation/pad_bed)

**http_ace_step.py**:
- Changed `audio_format` from `settings.output_format` to `settings.audio_request_format` (defaults to 'wav32')
- Added `model` passthrough: included in payload only when `settings.model` is non-empty

**diagnostics.py**:
- Added warning when `enable_thinking=False`: appends '5Hz LM planning disabled' to summary and returns warn status
- Preserved exact check name 'generation settings' and existing drift detection logic

### Tests Added

**test_presets.py**:
- `test_expand_preset_threads_texture_and_pins_to_plan`: verifies all fields propagate
- `test_expand_preset_defaults_texture_and_pins_to_none`: verifies None defaults

**test_composition.py**:
- `test_blueprint_validates_pins_against_preset_variant_pool`: valid pins used instead of seed pick
- `test_blueprint_falls_back_to_seed_pick_for_invalid_pins`: invalid pins fall back to seed pick
- `test_blueprint_resolves_texture_from_request_to_preset_default_to_clean`: texture resolution chain

**test_prompt_engine.py**:
- `test_compose_local_prompt_includes_texture_caption_phrase`: texture phrase appears in caption
- `test_compose_local_prompt_texture_conflict_suppresses_patina`: patina suppressed when texture covers cues
- `test_compose_local_prompt_texture_respects_12_tag_budget`: texture included within budget

**test_http_ace_step.py**:
- `test_http_adapter_uses_audio_request_format_wav32`: default wav32 format
- `test_http_adapter_uses_audio_request_format_wav_fallback`: explicit wav fallback
- `test_http_adapter_includes_model_when_set`: model passthrough
- `test_http_adapter_omits_model_when_empty`: model omitted when None
- Updated `test_http_adapter_generates_audio_from_remote_task` to expect 'wav32'

**test_diagnostics.py**:
- `test_run_diagnostics_warns_on_disabled_enable_thinking`: warning when thinking disabled
- `test_run_diagnostics_ok_with_enable_thinking_true`: ok status when thinking enabled

### Verification

```
.venv/bin/ruff check src/lofi_focus_tui/presets.py src/lofi_focus_tui/composition.py src/lofi_focus_tui/generation/prompt_engine.py src/lofi_focus_tui/generation/http_ace_step.py src/lofi_focus_tui/diagnostics.py tests/test_presets.py tests/test_composition.py tests/test_prompt_engine.py tests/test_http_ace_step.py tests/test_diagnostics.py
# All checks passed!

.venv/bin/python -m pytest tests/test_presets.py tests/test_composition.py tests/test_prompt_engine.py tests/test_http_ace_step.py tests/test_diagnostics.py tests/test_ace_step_adapter.py -q
# 174 passed in 0.94s
```

### Acceptance Criteria Met

- [x] composition.py validates pins against active preset variants and resolves effective texture
- [x] prompt_engine.py integrates resolved texture phrase within 12-tag budget and conflict guard
- [x] http_ace_step.py passes audio_request_format and optional model
- [x] diagnostics.py reports when enable_thinking is disabled without breaking core check set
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
event_id: run-c40c3ef9e2484c3d9995d80e8736f279
type: claim_task
actor: qwen4-slot-1
timestamp: '2026-12-13T00:25:25.077716Z'
result: succeeded
task_id: TASK-25
from_status: todo
to_status: inprogress
metadata:
  lease_ttl_seconds: '900'
```
<!-- RUN_HISTORY_ENTRY:END -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-b964963d5e534fe2acb7588542a64a2b
type: record_run
actor: qwen4-slot-1
timestamp: '2026-12-13T00:29:34.595569Z'
result: succeeded
task_id: TASK-25
files:
- src/lofi_focus_tui/presets.py
- src/lofi_focus_tui/composition.py
- src/lofi_focus_tui/generation/prompt_engine.py
- src/lofi_focus_tui/generation/http_ace_step.py
- src/lofi_focus_tui/diagnostics.py
- tests/test_presets.py
- tests/test_composition.py
- tests/test_prompt_engine.py
- tests/test_http_ace_step.py
- tests/test_diagnostics.py
verification:
- .venv/bin/ruff check src/lofi_focus_tui/presets.py src/lofi_focus_tui/composition.py
  src/lofi_focus_tui/generation/prompt_engine.py src/lofi_focus_tui/generation/http_ace_step.py
  src/lofi_focus_tui/diagnostics.py tests/test_presets.py tests/test_composition.py
  tests/test_prompt_engine.py tests/test_http_ace_step.py tests/test_diagnostics.py
  && .venv/bin/python -m pytest tests/test_presets.py tests/test_composition.py tests/test_prompt_engine.py
  tests/test_http_ace_step.py tests/test_diagnostics.py tests/test_ace_step_adapter.py
  -q
```
Implemented TASK-25: threaded texture and instrument pins through presets.py -> composition.py -> prompt_engine.py; added audio_request_format and model passthrough in http_ace_step.py; added enable_thinking warning in diagnostics.py. All 174 tests pass (owned files + ace_step_adapter). Ruff clean.
<!-- RUN_HISTORY_ENTRY:END -->
<!-- SECTION:RUN_HISTORY:END -->
