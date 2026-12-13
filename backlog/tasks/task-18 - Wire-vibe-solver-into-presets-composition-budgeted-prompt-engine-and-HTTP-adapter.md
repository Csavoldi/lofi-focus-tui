---
id: TASK-18
title: Wire vibe solver into presets, composition, budgeted prompt_engine, and HTTP
  adapter
status: Done
created_date: 2026-12-12 23:48
labels:
- prompt-engine
- vibe
priority: high
dependencies:
- TASK-16
- TASK-17
updated_date: 2026-12-13 00:03
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Integrate vibe_engine into presets.py, composition.py, prompt_engine.py (budgeted <=12-tag caption + section-arc instrumental lyrics), and http_ace_step.py (enable_thinking + duration-aware lyrics) per docs/superpowers/specs/2026-12-12-vibe-prompt-engine-design.md.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 composition.py derives real key_center, tempo_bpm, meter, and vibe descriptors from vibe_engine
- [ ] #2 prompt_engine.py enforces <=12 substantive tags with conflict guards while preserving smoothness pad bed and positive wording
- [ ] #3 http_ace_step.py honors enable_thinking and passes duration_seconds into instrumental lyrics
- [ ] #4 All existing and new composition, prompt_engine, presets, and http_ace_step tests pass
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
