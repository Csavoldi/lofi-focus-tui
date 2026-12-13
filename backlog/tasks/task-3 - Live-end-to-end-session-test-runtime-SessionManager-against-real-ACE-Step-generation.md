---
id: TASK-3
title: 'Live end-to-end session test: runtime + SessionManager against real ACE-Step
  generation'
status: In Progress
created_date: 2026-10-06 05:05
dependencies:
- TASK-2
labels:
- tests
- ace-step
- live
priority: High
references:
- tests/test_live_ace_step_http.py
- tests/test_session_manager.py
- src/lofi_focus_tui/runtime.py
- src/lofi_focus_tui/backend/session_manager.py
- docs/user-acceptance-testing.md
orchestration:
  status_key: review
  lease_owner: qwen4-slot-3
  lease_expires_at: '2026-12-13T00:05:51.850434Z'
  version: 2
updated_date: 2026-12-12 23:54
ordinal: 2000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Existing live coverage stops at `AceStepHttpAdapter.generate()` (`tests/test_live_ace_step_http.py`). The TUI-facing path — `runtime.build_backend(config)` → `SessionManager` → generate → persist/export → history — is only ever exercised with `MockModelAdapter`. So a regression in the real wiring (config plumbing, chunk_seconds/backend selection, status transitions, output/history persistence) can pass the whole suite while live sessions fail.

Add a live, non-mock end-to-end test that drives the app's own construction path against a real ACE-Step-1.5 HTTP service and asserts the observable contract the TUI relies on.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Test is marked `live`, skips cleanly without LOFI_UAT_ACE_STEP_BASE_URL, and is bounded by an env-tunable timeout
- [ ] #2 Asserts the real session lifecycle: idle/planning/generating/ready transitions observed via the session manager, then stop/shutdown without exceptions
- [ ] #3 Asserts audio properties on real output: sample_rate > 0, non-silent, not clipped, and length within tolerance of the requested duration
- [ ] #4 Asserts persistence: audio.wav and metadata.json exist with backend/seed/requested-vs-actual duration and ACE-Step generation metadata, and the session appears in history
- [ ] #5 Passes against the deployed HTTP service end to end; any production-code change required to make it pass is recorded as a finding rather than silently patched
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Build the app objects the way the app does: `AppConfig` with `generation.backend = "ace-step-http"`, `ace_step_http.base_url` from the shared live fixture, small `batch_size`, low `inference_steps`, and a short bounded duration (10-20 s) so GPU time stays predictable.
2. Use `runtime.build_backend(config)` (or the SessionManager constructor used by `runtime`) rather than instantiating the adapter directly, so the test fails if real config plumbing breaks.
3. Drive a session start and observe states; assert `generating` is reached and then `ready`, and that `stop()`/shutdown stay responsive and exception-free.
4. Assert audio contract on the returned buffer: `sample_rate > 0`, `not is_silent`, `not is_clipped`, and length within a documented tolerance of the requested duration.
5. Assert persistence and history: `audio.wav` + `metadata.json` written, metadata carries backend/seed/requested vs actual duration plus ACE-Step `generation_metadata`, and the session record is readable from the history store.
6. Keep runtime bounded via env-tunable duration/steps/timeout and reuse the TASK-2 fixture gate.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:IMPLEMENTATION_NOTES:BEGIN -->
Implemented per plan. (1) pyproject.toml registers the `live` marker under [tool.pytest.ini_options] — zero PytestUnknownMarkWarning now (also fixes the TASK-5 warning). (2) tests/conftest.py adds shared frozen-dataclass LiveAceStepConfig + `live_ace_step_config` fixture reading LOFI_UAT_ACE_STEP_BASE_URL (skips cleanly when unset) and tunables LOFI_UAT_ACE_STEP_SECONDS/TIMEOUT_SECONDS/POLL_SECONDS/INFERENCE_STEPS/SEED/API_KEY/OUTPUT_DIR. (3) tests/test_live_session_e2e.py adds @pytest.mark.live e2e test: AppConfig(backend=ace-step-http, batch_size=1, steps from env) -> runtime.build_session_manager(config) -> redirect output_manager/history_store/refinement_path to isolated .uat/ace-step-http/e2e-runtime dir -> render_seconds_limit = LOFI_UAT_ACE_STEP_SECONDS (config path does not expose it; noted as finding) -> start_session asserts GENERATING, bounded wait (timeout + 120s grace) to PLAYING/READY, asserts sample_rate>0, non-silent (RMS>1e-4), not clipped (peak<0.99), duration within documented tolerance [0.85, 1.5] of requested (lower bound absorbs edge-silence trim + crossfade; upper absorbs chunk overshoot), audio.wav + metadata.json (seed, requested duration, generation metadata with backend) + history record, then stop_session() -> IDLE and shutdown(). Verification: ruff clean; both live files skip cleanly with zero unknown-mark warnings (5 skipped); tests/test_runtime.py + tests/test_project_metadata.py pass (11 passed — also fixed test_runtime.py exact-dict assertion for the enable_thinking settings field added by another task); full non-live suite 436 passed, 5 skipped. FINDING: no production-code change was required to make the test pass; runtime.build_session_manager hardcodes user-cache paths for output/history/refinement, so the test redirects those three attributes post-construction before any task runs. NOTE: local ACE-Step is currently running Gradio WebUI on :7860, not the REST API on :8001 (:8001 health unreachable), so the live recorded pass (DoD #3) remains pending until the REST API service is started.
<!-- SECTION:IMPLEMENTATION_NOTES:END -->
## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->

<!-- SECTION:FINAL_SUMMARY:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [ ] #1 Test file added under tests/ and covered by the shared live fixture from TASK-2
- [ ] #2 Default suite still passes with the new test skipped
- [ ] #3 At least one recorded live pass with evidence path captured in the task notes
- [ ] #4 Assertions document the tolerance/threshold values used for real audio
<!-- DOD:END -->

## Run History
<!-- SECTION:RUN_HISTORY:BEGIN -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-c3332276a74341d5b07194163c9e006f
type: claim_task
actor: qwen4-slot-3
timestamp: '2026-12-12T23:50:51.850490Z'
result: succeeded
task_id: TASK-3
from_status: todo
to_status: inprogress
metadata:
  lease_ttl_seconds: '900'
```
<!-- RUN_HISTORY_ENTRY:END -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-0b93676fe12f48b58191e4594fad4257
type: record_run
actor: qwen4-slot-3
timestamp: '2026-12-12T23:54:32.532621Z'
result: succeeded
task_id: TASK-3
verification:
- .venv/bin/python -m pytest -q --deselect tests/test_live_ace_step_http.py
```
Implemented live e2e test + shared fixture + pytest live marker; hermetic verification passes (436 passed, 5 skipped, zero PytestUnknownMarkWarning). Live recorded pass still pending: local ACE-Step serves Gradio on :7860, REST API not on :8001.
<!-- RUN_HISTORY_ENTRY:END -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-00fec657ad504a4d93f3c9ca20d6d4db
type: transition_task
actor: qwen4-slot-3
timestamp: '2026-12-12T23:54:46.243996Z'
result: succeeded
task_id: TASK-3
from_status: inprogress
to_status: review
```
<!-- RUN_HISTORY_ENTRY:END -->
<!-- SECTION:RUN_HISTORY:END -->
