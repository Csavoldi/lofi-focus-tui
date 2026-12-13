---
id: TASK-26
title: TUI keys 6-9 pin/texture cyclers + UiStateStore load/save integration
status: Done
created_date: 2026-12-13 00:14
labels:
- task-12
- tui
priority: medium
dependencies:
- TASK-21
- TASK-22
updated_date: 2026-12-13 00:33
orchestration:
  status_key: review
  lease_owner: qwen4-slot-2
  lease_expires_at: '2026-12-13T00:40:50.085581Z'
  version: 2
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Add keys 6/7/8/9 (keys, drums, bass, texture) to LofiFocusApp, render_session, OptionGuideScreen, rerun restore, and optional UiStateStore wiring in cli.py/app.py.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Keys 6/7/8/9 cycle keys/drums/bass/texture; preset change resets invalid pins and updates unset texture
- [ ] #2 UiStateStore wired in cli.py (default None in LofiFocusApp for hermetic tests) and saves on option changes
- [ ] #3 README.md, test_tui_app.py, and test_session_manager.py updated and passing
- [ ] #4 {"1":true,"2":true,"3":true}
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:IMPLEMENTATION_NOTES:BEGIN -->
Implemented TASK-26 (keys 6-9 cyclers + UiStateStore wiring).

Changes:
- tui/widgets.py: import TEXTURE_OPTIONS; render_session gained optional theme/vibe/texture/keys_choice/drums_choice/bass_choice params (backwards compatible); shows texture (auto when None) and keys/drums/bass (auto when None); render_option_guide gained ("texture", TEXTURE_OPTIONS); render_controls gained 6/7/8/9 pairs; new cycle_optional_choice(pool, current) helper (None -> pool[0] -> ... -> pool[-1] -> None).
- tui/app.py: imports TEXTURE_OPTIONS, UiState, UiStateStore; LofiFocusApp gained ui_state_store=None (hermetic default); loads/validates UiState on init when store present; _persist_ui_state saves on cycles, v, blur/submit, start_session, _start_rerun; BINDINGS 6/7/8/9 (cycle_keys/cycle_drums/cycle_bass/cycle_texture); action_cycle_preset resets pins not in new preset pool; _start_rerun restores texture/pins; SessionRequest carries texture/keys_choice/drums_choice/bass_choice.
- cli.py: passes ui_state_store=UiStateStore().
- backend/session_manager.py: build_rerun_request restores texture (validated vs TEXTURE_OPTIONS) and keys/drums/bass pins (validated vs preset variant pools) from saved metadata; helpers _saved_choice/_variant_pool.
- README.md: documents keys 5-9 and pin/texture behavior.
- tests: bindings set updated; texture catalog guide test; pin/texture cycling test; preset-change pin reset test; UiStateStore round-trip + validation-fallback tests; rerun restore tests (tui + session_manager); test_runtime FakeApp accepts ui_state_store.

Verification:
- .venv/bin/ruff check src tests — passed
- .venv/bin/python -m pytest -q --deselect tests/test_live_ace_step_http.py — 629 passed, 5 skipped, 1 deselected
<!-- SECTION:IMPLEMENTATION_NOTES:END -->
## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Keys 6/7/8/9 cycle keys/drums/bass/texture pins (auto at index 0); preset change resets pins invalid in the new preset's variant pools; UiStateStore wired in cli.py with a hermetic None default in LofiFocusApp, saving on every option change; rerun restores texture and pins from saved metadata (validated); README documents the new keys. Tests updated across test_tui_app.py, test_session_manager.py, test_runtime.py. Full non-live suite: 629 passed, 5 skipped, 1 deselected; ruff clean.
<!-- SECTION:FINAL_SUMMARY:END -->
## Definition of Done
<!-- DOD:BEGIN -->
<!-- DOD:END -->

## Run History
<!-- SECTION:RUN_HISTORY:BEGIN -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-025aeb45ce88463bbf02f749605ee474
type: claim_task
actor: qwen4-slot-2
timestamp: '2026-12-13T00:25:50.085635Z'
result: succeeded
task_id: TASK-26
from_status: todo
to_status: inprogress
metadata:
  lease_ttl_seconds: '900'
```
<!-- RUN_HISTORY_ENTRY:END -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-924f5d6fec6f406396591891316a5a4f
type: record_run
actor: qwen4-slot-2
timestamp: '2026-12-13T00:33:20.232236Z'
result: succeeded
task_id: TASK-26
files:
- src/lofi_focus_tui/tui/widgets.py
- src/lofi_focus_tui/tui/app.py
- src/lofi_focus_tui/cli.py
- src/lofi_focus_tui/backend/session_manager.py
- README.md
- tests/test_tui_app.py
- tests/test_session_manager.py
- tests/test_runtime.py
verification:
- .venv/bin/ruff check src tests
- .venv/bin/python -m pytest -q --deselect tests/test_live_ace_step_http.py
```
Keys 6/7/8/9 cycle keys/drums/bass/texture pins; UiStateStore load/save wired in cli.py and app.py; rerun restores pins/texture; preset change resets invalid pins. Full suite 629 passed.
<!-- RUN_HISTORY_ENTRY:END -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-240626a5a9a5426b96a8967b6e8f998b
type: transition_task
actor: qwen4-slot-2
timestamp: '2026-12-13T00:33:43.268465Z'
result: succeeded
task_id: TASK-26
from_status: inprogress
to_status: review
```
<!-- RUN_HISTORY_ENTRY:END -->
<!-- SECTION:RUN_HISTORY:END -->
