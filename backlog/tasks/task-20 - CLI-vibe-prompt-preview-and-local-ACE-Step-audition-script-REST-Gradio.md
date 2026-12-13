---
id: TASK-20
title: CLI vibe prompt preview and local ACE-Step audition script (REST + Gradio)
status: Done
created_date: 2026-12-12 23:48
labels:
- scripts
- vibe
priority: medium
dependencies:
- TASK-16
- TASK-17
updated_date: 2026-12-13 00:03
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Create scripts/vibe_prompt.py and tests/test_vibe_prompt_cli.py supporting dry-run inspection (--json) and live --generate against REST API (:8001) or Gradio UI (:7860) with MIR/AudioBox scoring.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 scripts/vibe_prompt.py prints resolved 4D vector, key, BPM, meter, caption, and section-arc lyrics in dry-run and --json modes
- [ ] #2 Live --generate supports both --api-url (REST) and --gradio-url (Gradio 7860) and saves wav+metadata
- [ ] #3 tests/test_vibe_prompt_cli.py passes hermetically with ruff clean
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
