# Handoff: ratatui UI implementation — lofi-focus-tui

**Date:** 2026-12-12 (PST)
**From:** Hermes (Nous Research agent session)
**For:** Antigravity (or any agent continuing this work)
**Repo:** `~/Documents/Development/Projects/lofi-focus-tui` (base commit `36b76dc`)
**Status:** ✅ Implemented, fully verified (smoke 12/12, pytest 425 passed, ruff clean). Nothing committed. One design decision awaiting user review (see §4).

---

## TL;DR

The user asked for a **ratatui** rewrite surface for this Textual app: "implement ratatui … and work out more visually appealing part of the ui." Delivered:

- **`ratatui-ui/`** — a Rust/ratatui 0.29 client binary (`lofi-ui`) with a polished dashboard UI.
- **`lofi-serve`** (`src/lofi_focus_tui/serve.py`) — an opt-in, loopback-only control daemon bridging the Rust client to the existing Python `SessionManager`. Zero new Python dependencies.
- The Textual `lofi` app is **untouched and still the default** entry point.

All of it passes an end-to-end smoke test (daemon + UI under a pty, real key drives, screen assertions via `pyte`), the full pytest suite, and ruff.

---

## 1. Architecture

```
┌─────────────────┐  HTTP/JSON (127.0.0.1)  ┌──────────────────────────────┐
│  lofi-ui (Rust) │ ◄──────────────────────► │ lofi-serve (Python daemon)   │
│  ratatui/crossterm│   /health /state       │ stdlib http.server           │
│  ureq           │   /start /stop …         │ wraps SessionManager/runtime │
└─────────────────┘                          └──────────────┬───────────────┘
                                                            │ same process
                                                 ACE-Step / mock backends,
                                                 playback, history, quality loop
```

- The Rust client never imports Python; it talks JSON over loopback HTTP.
- `lofi-ui` auto-spawns `lofi-serve` if `/health` fails (unless `--no-spawn`); spawn binary configurable via `LOFI_SERVE_CMD` or `--serve-cmd`; URL via `--url` or `LOFI_UI_URL`. **Default port both sides: 8791** (see §4 — collides on this machine).
- `lofi-serve` binds `127.0.0.1` by default, loads the same `config.toml` as the Textual app, reuses `build_session_manager` from `runtime.py`. Endpoints: `/health`, `/state`, `/start`, `/pause`, `/resume`, `/stop`, `/restart`, `/volume`, `/seek`, `/loop`, `/favorite`, `/export`, `/history`, `/rerun`.
- Env overrides respected: `LOFI_BACKEND` (e.g. `mock`), `LOFI_PLAYBACK=none` (new override added to `runtime.py:build_playback` for headless testing).

### Files added by this task

| File | Purpose |
|---|---|
| `ratatui-ui/Cargo.toml`, `Cargo.lock` | Rust crate (ratatui 0.29, crossterm 0.29, ureq 3, serde). Commit the lockfile (binary crate). |
| `ratatui-ui/src/main.rs` | CLI args, daemon spawn/wait, event loop (50 ms poll + tick), terminal raw-mode lifecycle |
| `ratatui-ui/src/app.rs` | UI state, keymap (full parity with Textual app), toasts, option cycling |
| `ratatui-ui/src/ui.rs` | Rendering: header, now-playing panel w/ animated equalizer, progress/volume bars, session panel, recent panel, key hints, modals (guide/export/history/rerun), prompt editor |
| `ratatui-ui/src/api.rs` | ureq HTTP client for the daemon |
| `ratatui-ui/src/theme.rs` | 10 palettes mirroring `tui/themes.py`; `t` cycles, toast confirms |
| `ratatui-ui/scripts/smoke_test.py` | E2E test: daemon (mock) + UI under pty, pyte screen asserts, exit-code check |
| `src/lofi_focus_tui/serve.py` | The daemon (`lofi-serve`) |
| `tests/test_serve.py` | Daemon integration tests (13 tests w/ metadata file) |

### Files modified by this task

| File | Change |
|---|---|
| `pyproject.toml` | + console script `lofi-serve = lofi_focus_tui.serve:main` |
| `src/lofi_focus_tui/runtime.py` | + `LOFI_PLAYBACK` env override in `build_playback` (headless/test mode) |
| `.gitignore` | + `/ratatui-ui/target/` |
| `tests/test_project_metadata.py` | guard test now allows `lofi-serve` in the console-script set (**flagged for user review — §4.2**) |
| `AGENTS.md` | new "Ratatui Client & Control Daemon" section, quick commands, gotcha #10, file reference |

### NOT part of this task (pre-existing uncommitted work — do not touch/revert)

`README.md`, `.omp/mcp.json`, `audio/playback.py`, `audio/player.py`, `backend/session_manager.py`, `diagnostics.py`, `domain.py`, `generation/http_ace_step.py`, `tui/app.py`, `tui/widgets.py`, `tests/test_diagnostics.py`, `tests/test_http_ace_step.py`, `tests/test_playback.py`, `tests/test_session_manager.py`, `tests/test_tui_app.py`, untracked `scripts/mcp_*.py`. The working tree was already dirty when this task started; ~1,680 insertions total across the tree, only the tables above belong to the ratatui work.

---

## 2. Build / run / test

```bash
cd ~/Documents/Development/Projects/lofi-focus-tui

# Rust UI (first build ~1-2 min; incremental after)
cd ratatui-ui && cargo build && cd ..          # binary: ratatui-ui/target/debug/lofi-ui

# Python side — venv is uv-managed (NO pip binary inside):
uv pip install -e . --python .venv/bin/python  # re-register after pyproject changes
# extra dev deps installed this session: uv pip install pyte pillow --python .venv/bin/python

# Run daemon + UI (two terminals)
.venv/bin/lofi-serve --port 8793               # pick a FREE port, see §4.1
./ratatui-ui/target/debug/lofi-ui --url http://127.0.0.1:8793 --no-spawn

# Offline UI without a real backend (safe first try)
LOFI_BACKEND=mock LOFI_PLAYBACK=none .venv/bin/lofi-serve --port 8793

# Verification
.venv/bin/python ratatui-ui/scripts/smoke_test.py        # e2e, expects exit 0
.venv/bin/python -m pytest -q --deselect tests/test_live_ace_step_http.py   # 425 passed
.venv/bin/ruff check src tests                            # clean
```

Never run `tests/test_live_ace_step_http.py` without a live ACE-Step API (GPU gate, per AGENTS.md).

---

## 3. Verification evidence (2026-12-12)

- **Smoke test 12/12 PASS**: header/panels/key-hints render · guide modal opens (`option guide` + guide-only text `sustained concentration`) and closes (`expect_gone`) · theme toast · `s` → `generating` → `chunk 1/` progress via mock daemon · `x` → `mock ● idle` · `q` → exit code 0.
- **pytest: 425 passed, 1 deselected** (live GPU gate), after the guard-test update.
- **ruff: all checks passed.**
- **Visual check**: live tmux captures rendered to PNG (main screen + guide modal) inspected — panels align, no glyph garbage, colors correct. Screenshots were shown to the user in chat.

---

## 4. Open items / decisions awaiting the user

### 4.1 Port collision + auto-spawn bug (the one real defect found)

- **This machine**: `workerd` (the user's "Hunt" app) holds **8791 and 8792** — the daemon's default port. First interactive launch failed: UI probed 8791, got Hunt's HTML, spawned `lofi-serve`, which couldn't bind.
- **Code defect**: `main.rs` spawns the daemon via `Command::new(&args.serve_cmd)` **without forwarding `--port`** — so any custom `--url` port is ignored by the auto-spawned daemon. Proposed fix: parse the port from `args.url` and pass `.arg("--port").arg(port)` to the child. **Not yet implemented** (user was asked; no answer yet).
- Optionally change `DEFAULT_PORT` in `serve.py` (and the UI default) off 8791.
- **Current workaround in use**: daemon manually on **8793** (was running as a Hermes background process, pid 421314, healthy at handoff time; it dies with the Hermes session). The UI window the user was trying was closed/exited before handoff.

### 4.2 Guard-test change to review

`tests/test_project_metadata.py::test_console_scripts_expose_only_process_local_commands` pins the console-script set exactly. It was updated to include `lofi-serve` (with a comment: loopback-only, stdlib, no new deps). The user was explicitly told this and can reject it; the alternative is dropping the script and exposing `lofi serve` as a CLI subcommand instead (more invasive — `cli.py` has no subcommand structure).

### 4.3 Other

- **Nothing is committed.** User reviews before committing (asked for a commit? they didn't take it up — don't commit unilaterally).
- **Daemon persistence**: currently an ad-hoc process. A systemd user service (or `lofi-serve` self-daemonizing) is a possible follow-up if the user wants the UI always-on.
- **Backlog.md**: this repo uses Backlog.md task tracking (see AGENTS.md §Backlog). `backlog-py` is NOT on PATH; it lives at `~/Documents/backlog-md-py/.venv/bin/backlog-py` (editable install, v2.1.0). The user asked to see the **Backlog.md web UI** (`backlog-py browser`, `defaultPort: 6420` per `backlog/config.yml`) right before requesting this handoff — unfinished; likely their next ask.
- Do **not** manually edit files under `backlog/` (project rule; CLI/MCP only).

---

## 5. Machine environment quirks (matters for launching/verifying)

- **Host**: Fedora 44, GNOME on Wayland (session via GDM autologin), user `dogda`.
- **Agent shells are headless** (no DISPLAY/WAYLAND_DISPLAY). To open a GUI window in the user's session: read env from a live desktop process (`tr '\0' '\n' < /proc/<gnome-shell-pid>/environ | grep -E '^(DISPLAY|WAYLAND_DISPLAY|XDG_SESSION_TYPE)='` → `DISPLAY=:0`, `WAYLAND_DISPLAY=wayland-0`, `XDG_SESSION_TYPE=wayland`), add `XDG_RUNTIME_DIR=/run/user/1000 XDG_CURRENT_DESKTOP=GNOME`.
- **kitty client-mode hangs** from the agent shell (blocks the call, no durable window). **Use alacritty** — it owns its window process. Launch GUI apps with `background=true` so a call timeout doesn't kill the window; end window shells with `read` so crashes stay visible:
  ```bash
  env DISPLAY=:0 WAYLAND_DISPLAY=wayland-0 XDG_SESSION_TYPE=wayland \
      XDG_RUNTIME_DIR=/run/user/1000 XDG_CURRENT_DESKTOP=GNOME \
    alacritty --title "lofi-ui" -e bash -c \
      'cd ~/Documents/Development/Projects/lofi-focus-tui && \
       ./ratatui-ui/target/debug/lofi-ui --url http://127.0.0.1:8793 --no-spawn; \
       code=$?; printf "\nexited (%s) — press Enter\n" "$code"; read'
  ```
- **Check ports before binding**: `ss -tln | grep :87xx` — workerd occupies 8791/8792 here.
- The venv is **uv-managed**: no `pip` binary inside; use `uv pip install <pkg> --python .venv/bin/python`.

---

## 6. Repo conventions & hard-won pitfalls

1. **Never assert TUI screens by stripping ANSI from raw pty bytes.** ratatui's diff renderer writes only changed cells with cursor addressing, out of visual order — the stripped stream is scrambled and gives false failures (this burned the first smoke-test run: "guide modal opens" failed while the modal demonstrably worked). Feed pty bytes through **`pyte`** (`pyte.Screen(lines=..., columns=...)` — lines first!) and assert on `"\n".join(screen.display)`.
2. **Assert state-unique strings.** Substrings present on the base screen (panel titles, option names like `deep_work`) pass even when the state never happened. Use guide-only text; assert modal closure with an "is gone" check.
3. **`AGENTS.md` and `CLAUDE.md` must stay aligned** (both tracked). Currently CLAUDE.md carries only the Backlog.md workflow block — project guidance lives in AGENTS.md.
4. **Security**: never commit secrets or LAN IPs; `config.toml` (contains the user's ACE-Step LAN URL) is untracked and must stay that way. Use generic examples (`http://gpu.test:8001`) in docs/tests.
5. **Python 3.10 compat**: keep `StrEnum`/`tomllib` fallbacks intact.
6. **Lints/tests**: `.venv/bin/ruff check src tests` + full pytest before finishing; targeted modules first during development.
7. **Textual app untouched**: the ratatui client is additive. Don't refactor `tui/` while working on `ratatui-ui/` — the pre-existing uncommitted diffs there belong to other work (§1).
8. **Graceful degradation**: optional deps (`sounddevice`, `acestep`, `runpod`, `audiobox_aesthetics`) must never be import-time requirements; `lofi-serve` must keep working with `LOFI_BACKEND=mock` and no audio device.

---

## 7. Suggested next steps (in priority order)

1. Get the user's answer on §4.1/§4.2, then: patch `main.rs` to forward `--port` to the spawned daemon (+ test), rebuild, re-run smoke.
2. Relaunch the UI for the user (alacritty recipe above) if they want to keep trying it.
3. Finish the interrupted ask: Backlog.md web UI (`~/Documents/backlog-md-py/.venv/bin/backlog-py --cwd <repo> browser`, port 6420) — verify it serves, then show/screenshot it.
4. Offer a commit of the ratatui work (user-approved only), including `Cargo.lock`.
5. Optional polish: release build (`cargo build --release`), systemd user unit for `lofi-serve`, parity check of `4` keybinding and rerun/export modals against the Textual app.

---

*Questions about this handoff: the session that produced it is recoverable via Hermes session history (session `local-031947e7631a538c1bf0a7f927f4e420727e6543bd0a79e3f345f6327d0a126e`).*
