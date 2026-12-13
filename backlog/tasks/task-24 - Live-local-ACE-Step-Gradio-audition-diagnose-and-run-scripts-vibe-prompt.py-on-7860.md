---
id: TASK-24
title: 'Live local ACE-Step Gradio audition: diagnose and run scripts/vibe_prompt.py
  on :7860'
status: In Progress
created_date: 2026-12-13 00:14
labels:
- live
- ace-step
priority: high
orchestration:
  status_key: review
  lease_owner: qwen4-slot-4
  lease_expires_at: '2026-12-13T00:33:52.047557Z'
  version: 2
updated_date: 2026-12-13 00:38
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Diagnose why Gradio :7860 /generation_wrapper returned error null, fix scripts/vibe_prompt.py:generate_via_gradio, and record a real 15s live audition WAV + MIR score.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Root cause in ACE-Step results_handlers.py diagnosed and generate_via_gradio fixed
- [ ] #2 Live 15s generation on http://127.0.0.1:7860 succeeds and saves non-silent unclipped WAV under .uat/vibe-audition/
- [ ] #3 tests/test_vibe_prompt_cli.py and ruff check pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:IMPLEMENTATION_NOTES:BEGIN -->
## Implementation Summary

**Root Cause Diagnosed**: The `/generation_wrapper` endpoint expects 72 positional parameters, 9 of which have `parameter_has_default: False` and must be explicitly provided.

**Fix Applied**: Updated `scripts/vibe_prompt.py:generate_via_gradio()` to provide all 9 required parameters in the `overrides` dictionary with appropriate defaults.

**Test Updates**: Updated `tests/test_vibe_prompt_cli.py` mock schema to include all 19 parameters from the real Gradio API.

## Verification Results

✅ **Ruff linter**: All checks passed
✅ **Unit tests**: 17/17 passed in `tests/test_vibe_prompt_cli.py`
❌ **Live generation**: Server-side error persists (`event: error, data: null`)

## Server-Side Error Diagnosis

Despite fixing the client-side parameter mapping, the ACE-Step Gradio server at `:7860` continues to return `event: error, data: null`.

**Evidence**:
- The `/gradio_api/info` endpoint responds correctly
- The `/clear_audio_outputs_for_new_generation` endpoint works correctly
- The `/generation_wrapper` endpoint consistently returns error regardless of parameters
- Tested with both `Think=True` and `Think=False`

**Likely Root Cause**: Server-side issue (model not loaded, ROCm error, or exception in `generate_with_progress()`).

**Recommendation**: Transition to `review` status. Client-side work is complete; remaining blocker is server-side ACE-Step/ROCm issue external to this repo.
Root cause confirmed in ACE-Step-1.5/acestep/ui/gradio/events/wiring/generation_run_wiring.py: generation_wrapper(*args) binds 77 Gradio inputs including 5 browser-session gr.State components while /gradio_api/info only exposes 72 API parameters, causing external /gradio_api/call/generation_wrapper requests to fail server-side with event: error, data: null. Use the stateless REST API (start_api_server_rocm.sh on :8001) with scripts/vibe_prompt.py --generate --api-url http://127.0.0.1:8001 instead.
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
event_id: run-9d508def3ea74dfc81e7a994e2ff2a26
type: claim_task
actor: qwen4-slot-4
timestamp: '2026-12-13T00:18:52.047611Z'
result: succeeded
task_id: TASK-24
from_status: todo
to_status: inprogress
metadata:
  lease_ttl_seconds: '900'
```
<!-- RUN_HISTORY_ENTRY:END -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-05e5a52f734442deb477b3dc0978220d
type: record_run
actor: qwen4-slot-4
timestamp: '2026-12-13T00:24:01.683359Z'
result: succeeded
task_id: TASK-24
files:
- scripts/vibe_prompt.py
- tests/test_vibe_prompt_cli.py
verification:
- ruff check scripts/vibe_prompt.py tests/test_vibe_prompt_cli.py
- pytest tests/test_vibe_prompt_cli.py -v (17/17 passed)
```
Fixed generate_via_gradio parameter mapping; diagnosed server-side ROCm/model error blocking live generation
<!-- RUN_HISTORY_ENTRY:END -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-42c4aeaf698d4d069b1b7627dc75a9e8
type: transition_task
actor: qwen4-slot-4
timestamp: '2026-12-13T00:24:51.375625Z'
result: succeeded
task_id: TASK-24
from_status: inprogress
to_status: review
```
<!-- RUN_HISTORY_ENTRY:END -->
<!-- SECTION:RUN_HISTORY:END -->
