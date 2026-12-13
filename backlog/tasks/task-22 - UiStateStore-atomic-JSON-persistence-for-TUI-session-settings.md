---
id: TASK-22
title: 'UiStateStore: atomic JSON persistence for TUI session settings'
status: Done
created_date: 2026-12-13 00:14
labels:
- task-12
- persistence
priority: high
orchestration:
  status_key: review
  lease_owner: qwen4-slot-2
  lease_expires_at: '2026-12-13T00:33:12.357306Z'
  version: 2
updated_date: 2026-12-13 00:22
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Create src/lofi_focus_tui/ui_state.py and tests/test_ui_state.py implementing UiState Pydantic model and atomic UiStateStore (~/.cache/lofi-focus-tui/ui_state.json).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 UiState covers focus, preset, vibe, duration_minutes, energy, style_tags, texture, keys_choice, drums_choice, bass_choice, vocal_mode
- [ ] #2 UiStateStore.load degrades gracefully on missing/corrupt/stale JSON; save is atomic via temp file + fsync + os.replace
- [ ] #3 tests/test_ui_state.py passes with ruff clean
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:IMPLEMENTATION_NOTES:BEGIN -->
Done. Added src/lofi_focus_tui/ui_state.py (UiState model mirroring LofiFocusApp defaults; UiStateStore with atomic tempfile+fsync+os.replace writes mirroring HistoryStore; load() never raises - missing/unreadable/corrupt/invalid-schema all degrade to UiState()). Added tests/test_ui_state.py: 14 tests covering round-trip, missing file, corrupt JSON, wrong-shape JSON, unreadable path, invalid field values, extra keys ignored, parent-dir creation, no temp leftovers on success and on failed os.replace (monkeypatched ENOSPC), overwrite. ruff clean; 14/14 pass. Full non-live suite: 581 passed, 5 skipped; 1 unrelated pre-existing failure in test_serve.py::test_options_catalog_matches_python_sources (KeyError 'style', file owned by another workstream, untouched).
<!-- SECTION:IMPLEMENTATION_NOTES:END -->
## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Implemented UiState (Pydantic model mirroring LofiFocusApp defaults) and UiStateStore (atomic JSON persistence at ~/.cache/lofi-focus-tui/ui_state.json, mirroring HistoryStore's tempfile+fsync+os.replace pattern with temp cleanup on failure). load() degrades to defaults on missing/unreadable/corrupt/invalid-schema files so app startup never crashes. All 3 acceptance criteria met: field coverage complete, graceful load + atomic save verified, tests/test_ui_state.py passes ruff-clean with 14/14 tests. Full non-live suite: 581 passed / 5 skipped; one unrelated pre-existing failure in test_serve.py (another workstream's file, untouched).
<!-- SECTION:FINAL_SUMMARY:END -->
## Definition of Done
<!-- DOD:BEGIN -->
<!-- DOD:END -->

## Run History
<!-- SECTION:RUN_HISTORY:BEGIN -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-ec7cb329b8234664a42c9f7848cb38f4
type: claim_task
actor: qwen4-slot-2
timestamp: '2026-12-13T00:18:12.357362Z'
result: succeeded
task_id: TASK-22
from_status: todo
to_status: inprogress
metadata:
  lease_ttl_seconds: '900'
```
<!-- RUN_HISTORY_ENTRY:END -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-d6d7239e897c40aab87761d8246b59e4
type: record_run
actor: qwen4-slot-2
timestamp: '2026-12-13T00:21:23.043185Z'
result: succeeded
task_id: TASK-22
files:
- src/lofi_focus_tui/ui_state.py
- tests/test_ui_state.py
verification:
- .venv/bin/ruff check src/lofi_focus_tui/ui_state.py tests/test_ui_state.py; .venv/bin/python
  -m pytest tests/test_ui_state.py -v
```
Implemented UiState Pydantic model + atomic UiStateStore (tempfile+fsync+os.replace, graceful fallback to defaults on missing/corrupt/invalid files). Created src/lofi_focus_tui/ui_state.py and tests/test_ui_state.py; ruff clean; 14/14 new tests pass; full non-live suite 581 passed with 1 pre-existing unrelated failure (test_serve.py KeyError 'style', untracked file from another workstream).
<!-- RUN_HISTORY_ENTRY:END -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-be99474075a1439faa9feae5cc39ff36
type: record_run
actor: qwen4-slot-2
timestamp: '2026-12-13T00:21:32.512950Z'
result: succeeded
task_id: TASK-22
files:
- src/lofi_focus_tui/ui_state.py
- tests/test_ui_state.py
verification:
- .venv/bin/ruff check src/lofi_focus_tui/ui_state.py tests/test_ui_state.py
- .venv/bin/python -m pytest tests/test_ui_state.py -v
```
Implemented UiState Pydantic model + atomic UiStateStore (tempfile+fsync+os.replace; graceful fallback to defaults on missing/corrupt/invalid files). Created src/lofi_focus_tui/ui_state.py and tests/test_ui_state.py; ruff clean; 14/14 new tests pass; full non-live suite 581 passed with 1 pre-existing unrelated failure (test_serve.py KeyError 'style', untracked file from another workstream).
<!-- RUN_HISTORY_ENTRY:END -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-269f7ed0620e4308ab7e195653b9e3f6
type: transition_task
actor: qwen4-slot-2
timestamp: '2026-12-13T00:21:50.139770Z'
result: succeeded
task_id: TASK-22
from_status: inprogress
to_status: review
```
<!-- RUN_HISTORY_ENTRY:END -->
<!-- SECTION:RUN_HISTORY:END -->
