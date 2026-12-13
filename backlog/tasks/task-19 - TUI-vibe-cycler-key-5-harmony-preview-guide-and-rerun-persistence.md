---
id: TASK-19
title: TUI vibe cycler (key 5), harmony preview, guide, and rerun persistence
status: Done
created_date: 2026-12-12 23:48
labels:
- tui
- vibe
priority: medium
dependencies:
- TASK-16
- TASK-17
updated_date: 2026-12-13 00:03
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Add key 5 vibe cycler, session harmony preview, OptionGuideScreen vibe section, and SessionManager.build_rerun_request vibe persistence per docs/superpowers/specs/2026-12-12-vibe-prompt-engine-design.md.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Key 5 cycles VIBE_OPTIONS in LofiFocusApp and updates session/guide/controls
- [ ] #2 SessionRequest and rerun history preserve vibe cleanly
- [ ] #3 README.md documents vibe control; test_tui_app.py and test_session_manager.py pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:IMPLEMENTATION_NOTES:BEGIN -->
Verified in integrated suite: ruff check src tests scripts/vibe_prompt.py passed; pytest -q --deselect tests/test_live_ace_step_http.py -> 568 passed, 5 skipped.
<!-- SECTION:IMPLEMENTATION_NOTES:END -->
## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->

<!-- SECTION:FINAL_SUMMARY:END -->

## Definition of Done
<!-- DOD:BEGIN -->
<!-- DOD:END -->
