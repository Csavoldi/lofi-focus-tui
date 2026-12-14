#!/usr/bin/env python3
"""End-to-end smoke test: lofi-serve (mock backend) + lofi-ui under a pty.

The UI is driven through a real terminal emulator (pyte) because ratatui's
diff renderer writes cells out of order with cursor addressing — stripping
ANSI from the raw byte stream would scramble the text.

Verifies the header renders, the guide modal opens and closes, a generation
session reaches the "generating" state through the daemon, stop returns to
idle, and the app quits cleanly with exit code 0.

Usage: .venv/bin/python ratatui-ui/scripts/smoke_test.py
Requires: pyte in the venv (uv pip install pyte).
"""

from __future__ import annotations

import fcntl
import json
import os
import pty
import select
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time
import urllib.request
from pathlib import Path

import pyte

REPO = Path(__file__).resolve().parents[2]
BIN = REPO / "ratatui-ui" / "target" / "debug" / "lofi-ui"
PORT = int(os.environ.get("SMOKE_PORT", "8797"))
BASE = f"http://127.0.0.1:{PORT}"
ROWS, COLS = 30, 100


def wait_health(timeout: float = 15.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{BASE}/health", timeout=1) as response:
                if json.loads(response.read()).get("ok"):
                    return
        except Exception:
            time.sleep(0.1)
    raise SystemExit("lofi-serve never became healthy")


def main() -> int:
    if not BIN.is_file():
        print(f"building {BIN} ...")
        subprocess.run(["cargo", "build"], cwd=REPO / "ratatui-ui", check=True)

    with tempfile.TemporaryDirectory() as tmp_home:
        env = {
            **os.environ,
            "HOME": tmp_home,
            "LOFI_BACKEND": "mock",
            "LOFI_PLAYBACK": "none",
            "TERM": "xterm-256color",
        }
        server = subprocess.Popen(
            [str(REPO / ".venv" / "bin" / "lofi-serve"), "--port", str(PORT)],
            cwd=REPO,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            wait_health()
            pid, fd = pty.fork()
            if pid == 0:
                os.execve(str(BIN), [str(BIN), "--url", BASE, "--no-spawn"], env)
                os._exit(127)
            fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))

            screen = pyte.Screen(lines=ROWS, columns=COLS)
            stream = pyte.ByteStream(screen)

            def pump(seconds: float) -> None:
                deadline = time.time() + seconds
                while time.time() < deadline:
                    ready, _, _ = select.select([fd], [], [], 0.05)
                    if ready:
                        try:
                            chunk = os.read(fd, 65536)
                        except OSError:
                            return
                        if not chunk:
                            return
                        stream.feed(chunk)

            def display() -> str:
                return "\n".join(screen.display)

            def expect(needle: str, timeout: float) -> bool:
                deadline = time.time() + timeout
                while time.time() < deadline:
                    if needle in display():
                        return True
                    pump(0.2)
                return needle in display()

            def expect_gone(needle: str, timeout: float) -> bool:
                deadline = time.time() + timeout
                while time.time() < deadline:
                    if needle not in display():
                        return True
                    pump(0.2)
                return needle not in display()

            def send(keys: bytes) -> None:
                os.write(fd, keys)
                pump(0.3)

            failures: list[str] = []

            def check(name: str, ok: bool) -> None:
                print(f"  {'PASS' if ok else 'FAIL'}  {name}")
                if not ok:
                    failures.append(name)

            print("smoke: lofi-serve + lofi-ui (mock backend, 100x30 pty)")
            pump(2.0)
            check("header renders", "LOFI FOCUS" in display())
            check("now playing panel", "now playing" in display())
            check("key hints render", "s start" in display())

            send(b"h")
            check("guide modal opens", "option guide" in display())
            check("guide lists focus options", "sustained concentration" in display())
            send(b"\x1b")
            check("guide closes", expect_gone("option guide", 3))

            send(b"t")
            check("theme toast", "skin:" in display() or "theme:" in display())

            send(b"2")  # cycle duration
            send(b"s")  # start session (mock backend)
            check("session starts generating", expect("generating", 10))
            check("generation progress shown", expect("chunk 1/", 5))

            send(b"x")  # stop
            check("stop returns to idle", expect("mock ● idle", 8))

            # --- visualizer, chrome, and skins modal -------------------------
            # Toasts live 4s, so poll with generous timeouts after each keypress.
            send(b"w")  # cycle viz mode -> oscilloscope ("scope")
            check("w shows visualizer toast", expect("visualizer: scope", 5))

            send(b"W")  # expand the full-stage visualizer
            check(
                "shift+W expands full stage",
                expect("W collapse", 5) or expect("viz:", 5),
            )
            send(b"\x1b")  # Esc collapses back to the normal layout
            check(
                "esc collapses full stage",
                expect_gone("W collapse", 5) and expect_gone("viz:", 5),
            )
            check("session panel back after collapse", expect("session", 5))
            check("recent panel back after collapse", expect("recent", 5))

            send(b"C")  # classic chrome on
            check("shift+C enables classic chrome", expect("classic chrome: on", 5))
            send(b"C")  # classic chrome off
            check("shift+C disables classic chrome", expect("classic chrome: off", 5))

            # The keybar always renders a "k skins" pill, so assert on the modal's
            # own hint line rather than the bare word "skins".
            send(b"k")
            check("k opens skins modal", expect("enter applies", 5))
            send(b"\x1b")
            check("esc closes skins modal", expect_gone("enter applies", 5))

            send(b"q")
            done = False
            deadline = time.time() + 5
            status = 0
            while time.time() < deadline:
                exited, raw = os.waitpid(pid, os.WNOHANG)
                if exited == pid:
                    done = True
                    status = raw
                    break
                time.sleep(0.1)
            check("quits cleanly", done)
            if done:
                code = os.waitstatus_to_exitcode(status)
                check(f"exit code 0 (got {code})", code == 0)

            if failures:
                print(f"SMOKE FAILED: {failures}")
                print("--- last screen ---")
                print(display())
                return 1
            print("SMOKE PASSED")
            return 0
        finally:
            server.send_signal(signal.SIGTERM)
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()


if __name__ == "__main__":
    sys.exit(main())
