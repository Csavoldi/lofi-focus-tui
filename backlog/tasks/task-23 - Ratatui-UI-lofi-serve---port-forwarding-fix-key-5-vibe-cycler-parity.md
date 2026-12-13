---
id: TASK-23
title: 'Ratatui UI: lofi-serve --port forwarding fix + key 5 vibe cycler parity'
status: Done
created_date: 2026-12-13 00:14
labels:
- ratatui
- ui
priority: high
orchestration:
  status_key: review
  lease_owner: qwen4-slot-3
  lease_expires_at: '2026-12-13T00:33:31.143793Z'
  version: 2
updated_date: 2026-12-13 00:26
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Fix auto-spawn --port/--host forwarding in ratatui-ui/src/main.rs, expose vibe options and /session/start vibe support in serve.py, and add key 5 vibe cycler + display in ratatui-ui.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 ratatui-ui/src/main.rs parses port/host from --url and passes --port/--host when spawning lofi-serve
- [ ] #2 serve.py options_payload and /session/start support vibe
- [ ] #3 ratatui-ui supports key 5 vibe cycling, cargo build succeeds, test_serve.py and smoke_test.py pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:IMPLEMENTATION_NOTES:BEGIN -->
## Implementation Notes

- `ratatui-ui/src/main.rs`: added `parse_host_port(url) -> (Option<String>, Option<u16>)` (handles scheme, bare authority, path/query, userinfo, empty host, invalid port fallback) with 6 `#[cfg(test)]` unit tests. `ensure_daemon` now passes `--host`/`--port` from `args.url` to the spawned `lofi-serve` when present. `DEFAULT_PORT=8791` untouched.
- `src/lofi_focus_tui/serve.py`: imported `VIBE_OPTIONS`; `options_payload()` now emits `"vibe": [{value, description}, ...]` (10 entries, `auto` first). `/session/start` accepts/forwards `vibe` — `SessionRequest.vibe` already defaults to `"auto"` and rejects unknown values with a 400 via `normalize_vibe`.
- `ratatui-ui/src/api.rs`: `OptionsPayload` gained `vibe: Vec<OptionItem>` with `#[serde(default)]` + struct-level `Default` for old-daemon compat.
- `ratatui-ui/src/app.rs`: `Selection.vibe` (index into catalog, default resolves to `"auto"`), `KeyCode::Char('5')` cycles vibe, `start_payload()` sends `vibe`, `apply_rerun_request` preserves `vibe` from the echoed rerun request. Tests: default selection, start payload, rerun sync, key-5 cycling.
- `ratatui-ui/src/ui.rs`: vibe row in session panel, `vibe (5 cycles)` section in the option guide, `("5", "vibe")` hint in KEYBAR_SETUP (now 11 pairs).
- `tests/test_serve.py`: vibe assertions in the options catalog test; new `test_start_accepts_vibe_and_invalid_vibe_rejected`; `start_payload` helper includes `vibe: "auto"`.

### Verification (2026-12-12)
- `.venv/bin/ruff check src/lofi_focus_tui/serve.py tests/test_serve.py` — clean.
- `.venv/bin/python -m pytest tests/test_serve.py -v` — 10 passed.
- `cargo test` — 31 passed; `cargo build` ok.
- Spawn forwarding proven with a fake serve command: child args were `--host 127.0.0.1 --port 8799`.
- `.venv/bin/python ratatui-ui/scripts/smoke_test.py` — 12/12 PASS, exit 0.
- Full non-live suite: 601 passed, 5 skipped, 1 deselected.

## Final Summary

TASK-23 complete: auto-spawn now honors the --url host/port (fixes handoff §4.1 defect), the daemon exposes the vibe catalog and accepts vibe on start, and the ratatui UI gained key-5 vibe cycling with session-panel/guide/key-hint display plus rerun preservation. All acceptance criteria met and verified.
<!-- SECTION:IMPLEMENTATION_NOTES:END -->
## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
TASK-23 complete and verified. (1) main.rs: parse_host_port() helper (6 unit tests) + ensure_daemon forwards --host/--port from --url to spawned lofi-serve; proven end-to-end (child received '--host 127.0.0.1 --port 8799'); DEFAULT_PORT untouched. (2) serve.py: options_payload() emits vibe catalog (10 entries, auto first); /session/start accepts/forwards vibe (default 'auto', invalid -> 400). (3) Rust client: OptionsPayload.vibe (serde default), Selection.vibe, key 5 cycles vibe, session-panel row + guide section + '5 vibe' key hint, vibe preserved on rerun. Verification: ruff clean; pytest tests/test_serve.py 10 passed; cargo test 31 passed; cargo build ok; smoke_test.py 12/12 exit 0; full non-live suite 601 passed, 5 skipped.
<!-- SECTION:FINAL_SUMMARY:END -->
## Definition of Done
<!-- DOD:BEGIN -->
<!-- DOD:END -->

## Run History
<!-- SECTION:RUN_HISTORY:BEGIN -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-c3e7a2c08f6f4a49a494fcd9c2d3c3ec
type: claim_task
actor: qwen4-slot-3
timestamp: '2026-12-13T00:18:31.143830Z'
result: succeeded
task_id: TASK-23
from_status: todo
to_status: inprogress
metadata:
  lease_ttl_seconds: '900'
```
<!-- RUN_HISTORY_ENTRY:END -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-5470c6daf77c4953a49e88375fa16c25
type: record_run
actor: qwen4-slot-3
timestamp: '2026-12-13T00:26:36.530727Z'
result: succeeded
task_id: TASK-23
verification:
- .venv/bin/python ratatui-ui/scripts/smoke_test.py
```
Implemented TASK-23: (1) main.rs parse_host_port() helper + 6 unit tests; ensure_daemon now forwards --host/--port from args.url to the spawned lofi-serve (verified end-to-end with a fake serve cmd: child received '--host 127.0.0.1 --port 8799'). (2) serve.py options_payload() now includes the vibe catalog (VIBE_OPTIONS, 10 entries, auto first); /session/start accepts/forwards vibe via SessionRequest (default 'auto', invalid values 400). (3) Rust client: OptionsPayload.vibe (#[serde(default)]), Selection.vibe (default 'auto'), key 5 cycles vibe, vibe row in session panel, vibe section in guide, '5 vibe' key hint, vibe preserved on rerun via apply_rerun_request. Verification: ruff clean; pytest tests/test_serve.py 10 passed (incl. new vibe tests); cargo test 31 passed; cargo build ok; smoke_test.py 12/12 PASS exit 0; full non-live suite 601 passed, 5 skipped.
<!-- RUN_HISTORY_ENTRY:END -->
<!-- RUN_HISTORY_ENTRY:BEGIN -->
```yaml
event_id: run-dd7995d616b041e5b4af27c86aa0933f
type: transition_task
actor: qwen4-slot-3
timestamp: '2026-12-13T00:27:00.380059Z'
result: succeeded
task_id: TASK-23
from_status: inprogress
to_status: review
```
<!-- RUN_HISTORY_ENTRY:END -->
<!-- SECTION:RUN_HISTORY:END -->
