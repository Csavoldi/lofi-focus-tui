"""Headless control daemon for frontend clients (e.g. the ratatui UI).

Runs the same :class:`SessionManager` as the Textual app and exposes it over
a small JSON HTTP API bound to localhost, so any frontend can drive prompt
planning, generation, playback, history, and export without importing Python
internals.

The API is unauthenticated: keep it on ``127.0.0.1`` (the default) and never
expose it beyond the local machine.

Endpoints
---------
GET  /health             liveness probe
GET  /status             current ``BackendStatus``
GET  /options            option catalogs, durations, themes, and viz_mode
GET  /history?limit=N    recent session records, newest first
GET  /meter              live playback FFT spectrum & oscilloscope trace
GET  /skins              available skins and the active skin id
POST /ui/viz             body: ``{"viz_mode": "spectrum|scope|vu|mirror|off"}``
POST /skins/select       body: ``{"skin_id": str}``
POST /skins/import       body: ``{"path": str}`` — archive a user-supplied .wsz
GET  /skins/museum       museum search: ``?q=<query>&limit=20`` (NSFW hidden by default)
POST /skins/install      body: ``{"md5": str}`` or ``{"url": str}``, optional ``"select": true``
POST /session/start      body: ``SessionRequest`` fields (queues next if playing)
POST /session/next       promote queued session to immediate playback
POST /session/pause      pause playback
POST /session/resume     resume playback
POST /session/stop       stop the session
POST /session/restart    restart playback
POST /session/favorite   toggle favorite on the active session
POST /generation/cancel  cancel in-flight background generation / clear queue
POST /playback/volume    body: ``{"delta": float}``
POST /playback/seek      body: ``{"seconds": float}``
POST /playback/loop      toggle looping
POST /history/play       body: ``{"session_id": str}``
POST /history/rerun      body: ``{"session_id": str, "duration_minutes": int}``
POST /history/extend     body: ``{"session_id": str, "duration_minutes": int}``
POST /export             body: ``{"directory": str}``
POST /shutdown           graceful daemon shutdown

Responses are ``{"ok": true, ...}`` or ``{"ok": false, "error": "..."}``.

Usage::

    lofi-serve [--host 127.0.0.1] [--port 8791] [--config PATH]
"""

from __future__ import annotations

import argparse
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from pydantic import ValidationError

from lofi_focus_tui.audio.mastering import MASTERING_OPTION_DESCRIPTIONS
from lofi_focus_tui.audio.player import inactive_meter
from lofi_focus_tui.config import load_config
from lofi_focus_tui.domain import SessionRequest
from lofi_focus_tui.options import (
    ENERGY_OPTIONS,
    FOCUS_OPTIONS,
    PRESET_OPTIONS,
    STYLE_OPTIONS,
    VIBE_OPTIONS,
)
from lofi_focus_tui.runtime import build_session_manager
from lofi_focus_tui.skins.manager import SkinError, SkinManager
from lofi_focus_tui.skins.museum import (
    MD5_RE,
    MuseumClient,
    MuseumError,
    parse_museum_url,
)
from lofi_focus_tui.tui.themes import DEFAULT_THEME, THEMES
from lofi_focus_tui.tui.widgets import DURATIONS
from lofi_focus_tui.ui_state import VIZ_MODES, UiStateStore

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8791

# Serializes load-modify-save cycles on the shared UI state file: the daemon
# is threaded, and a skin selection racing a /ui/viz write could otherwise
# drop one of the two updates.
_UI_STATE_LOCK = threading.Lock()


class ServeError(Exception):
    """Client-facing error that maps to a 4xx response."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def options_payload() -> dict[str, Any]:
    """Option catalogs, durations, and themes so frontends never duplicate this data."""
    return {
        "focus": [
            {"value": option.value.value, "description": option.description}
            for option in FOCUS_OPTIONS.values()
        ],
        "preset": [
            {
                "value": option.value.value,
                "description": option.description,
                "genre_tags": option.genre_tags,
                "tempo_range": list(option.tempo_range),
            }
            for option in PRESET_OPTIONS.values()
        ],
        "energy": [
            {"value": option.value.value, "description": option.description}
            for option in ENERGY_OPTIONS.values()
        ],
        "style": [
            {"value": option.value.value, "description": option.description}
            for option in STYLE_OPTIONS.values()
        ],
        "vibe": [
            {"value": option.value.value, "description": option.description}
            for option in VIBE_OPTIONS.values()
        ],
        "master": [
            {"value": name, "description": desc}
            for name, desc in MASTERING_OPTION_DESCRIPTIONS.items()
        ],
        "durations": list(DURATIONS),
        "themes": [
            {
                "name": theme.name,
                "description": theme.description,
                "label": theme.label,
                "value": theme.value,
                "desc": theme.desc,
                "accent": theme.accent,
                "info": theme.info,
                "ok": theme.ok,
                "error": theme.error,
            }
            for theme in THEMES.values()
        ],
        "default_theme": DEFAULT_THEME,
    }


class ServeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "lofi-serve/0.1"
    manager: Any = None  # injected by create_server
    skins: SkinManager | None = None  # injected by create_server
    museum: MuseumClient | None = None  # injected by create_server
    ui_state: UiStateStore | None = None  # injected by create_server

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        if os.environ.get("LOFI_SERVE_DEBUG"):
            super().log_message(format, *args)

    def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _ok(self, **fields: Any) -> None:
        self._send_json({"ok": True, **fields})

    def _status_response(self, status: Any) -> None:
        self._send_json({"ok": True, "status": status.model_dump(mode="json")})

    def _body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ServeError("invalid Content-Length")
        if length <= 0:
            self._body_consumed = True
            return {}
        raw = self.rfile.read(length)
        self._body_consumed = True
        try:
            parsed = json.loads(raw)
        except (ValueError, UnicodeDecodeError) as exc:
            raise ServeError(f"invalid JSON body: {exc}")
        if not isinstance(parsed, dict):
            raise ServeError("JSON body must be an object")
        return parsed

    def _drain_body(self) -> None:
        """Consume any unread request body so keep-alive socket reuse stays clean."""
        if getattr(self, "_body_consumed", False):
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self.close_connection = True
            return
        if length > 1_048_576 or length < 0:
            self.close_connection = True
            return
        if length > 0:
            try:
                self.rfile.read(length)
            except OSError:
                self.close_connection = True
        self._body_consumed = True

    def do_GET(self) -> None:
        try:
            url = urlparse(self.path)
            if url.path == "/health":
                self._ok()
            elif url.path == "/status":
                self._status_response(self.manager.health())
            elif url.path == "/meter":
                query = parse_qs(url.query)
                bands = _clamp_int(query.get("bands", ["32"])[0], 8, 96, 32)
                wave = _clamp_int(query.get("wave", ["64"])[0], 16, 128, 64)
                meter = (
                    self.manager.audio_meter(bands=bands, wave_points=wave)
                    if hasattr(self.manager, "audio_meter")
                    else inactive_meter()
                )
                self._ok(meter=meter)
            elif url.path == "/skins":
                self._skins()
            elif url.path == "/skins/museum":
                self._skins_museum(parse_qs(url.query))
            elif url.path == "/options":
                self._ok(
                    options={
                        **options_payload(),
                        "viz_mode": self._ui_state().load().viz_mode,
                    }
                )
            elif url.path == "/history":
                query = parse_qs(url.query)
                limit = _clamp_limit(query.get("limit", ["9"])[0])
                records = [
                    record.model_dump(mode="json")
                    for record in self.manager.recent_records(limit=limit)
                ]
                self._ok(records=records)
            else:
                raise ServeError(f"unknown path: {url.path}", 404)
        except ServeError as exc:
            self._send_json({"ok": False, "error": exc.message}, exc.status)
        except ValidationError as exc:
            self._send_json({"ok": False, "error": str(exc)}, 400)
        except Exception as exc:  # pragma: no cover - defensive
            self._send_json({"ok": False, "error": str(exc)}, 500)

    def do_POST(self) -> None:
        self._body_consumed = False
        try:
            url = urlparse(self.path)
            routes = {
                "/session/start": self._start,
                "/session/next": self._next,
                "/session/pause": self._pause,
                "/session/resume": self._resume,
                "/session/stop": self._stop,
                "/session/restart": self._restart,
                "/session/favorite": self._favorite,
                "/generation/cancel": self._cancel_generation,
                "/playback/volume": self._volume,
                "/playback/seek": self._seek,
                "/playback/loop": self._toggle_loop,
                "/history/play": self._play_history,
                "/history/rerun": self._rerun,
                "/history/extend": self._extend,
                "/export": self._export,
                "/skins/select": self._skins_select,
                "/skins/import": self._skins_import,
                "/skins/install": self._skins_install,
                "/ui/viz": self._ui_viz,
                "/shutdown": self._shutdown,
            }
            route = routes.get(url.path)
            if route is None:
                raise ServeError(f"unknown path: {url.path}", 404)
            route()
        except ServeError as exc:
            self._send_json({"ok": False, "error": exc.message}, exc.status)
        except ValidationError as exc:
            self._send_json({"ok": False, "error": str(exc)}, 400)
        except Exception as exc:  # pragma: no cover - defensive
            self._send_json({"ok": False, "error": str(exc)}, 500)
        finally:
            self._drain_body()

    def _start(self) -> None:
        request = SessionRequest.model_validate(self._body())
        self._status_response(self.manager.start_session(request))

    def _next(self) -> None:
        try:
            status = self.manager.play_next()
        except ValueError as exc:
            raise ServeError(str(exc), 409)
        self._status_response(status)

    def _cancel_generation(self) -> None:
        self._status_response(self.manager.cancel_generation())

    def _pause(self) -> None:
        self._status_response(self.manager.pause_session())

    def _resume(self) -> None:
        self._status_response(self.manager.resume_session())

    def _stop(self) -> None:
        self._status_response(self.manager.stop_session())

    def _restart(self) -> None:
        self._status_response(self.manager.restart_playback())

    def _favorite(self) -> None:
        favorite, status = self.manager.toggle_favorite()
        self._send_json(
            {"ok": True, "favorite": favorite, "status": status.model_dump(mode="json")}
        )

    def _volume(self) -> None:
        delta = float(self._body().get("delta", 0.0))
        self._status_response(self.manager.adjust_volume(delta))

    def _seek(self) -> None:
        seconds = float(self._body().get("seconds", 0.0))
        self._status_response(self.manager.seek_playback(seconds))

    def _toggle_loop(self) -> None:
        self._status_response(self.manager.toggle_loop())

    def _play_history(self) -> None:
        session_id = str(self._body().get("session_id", "")).strip()
        if not session_id:
            raise ServeError("session_id is required")
        self._status_response(self.manager.play_history(session_id))

    def _rerun(self) -> None:
        body = self._body()
        session_id = str(body.get("session_id", "")).strip()
        if not session_id:
            raise ServeError("session_id is required")
        try:
            minutes = int(body.get("duration_minutes", 0))
        except (TypeError, ValueError):
            raise ServeError("duration_minutes must be an integer")
        request = self.manager.build_rerun_request(session_id, minutes)
        status = self.manager.start_session(request)
        self._send_json(
            {
                "ok": True,
                "status": status.model_dump(mode="json"),
                "request": request.model_dump(mode="json"),
            }
        )

    def _extend(self) -> None:
        body = self._body()
        session_id = str(body.get("session_id", "")).strip()
        if not session_id:
            raise ServeError("session_id is required")
        try:
            minutes = int(body.get("duration_minutes", 0))
        except (TypeError, ValueError):
            raise ServeError("duration_minutes must be an integer")
        if minutes < 5 or minutes > 240:
            raise ServeError("duration_minutes must be between 5 and 240")
        try:
            status, request = self.manager.extend_session(session_id, minutes)
        except (ValueError, FileNotFoundError) as exc:
            raise ServeError(str(exc), 400)
        self._send_json(
            {
                "ok": True,
                "status": status.model_dump(mode="json"),
                "request": request.model_dump(mode="json"),
            }
        )

    def _export(self) -> None:
        directory = str(self._body().get("directory", "")).strip()
        if not directory:
            raise ServeError("directory is required")
        response = self.manager.export_current(directory)
        self._send_json(
            {
                "ok": True,
                "message": response.message,
                "audio_path": response.audio_path,
                "metadata_path": response.metadata_path,
            }
        )

    def _skins(self) -> None:
        skins = self._require_skins()
        self._ok(
            skins=[entry.to_json() for entry in skins.skins()],
            active_skin_id=skins.active_skin_id,
        )

    def _skins_select(self) -> None:
        skins = self._require_skins()
        skin_id = str(self._body().get("skin_id", "")).strip()
        if not skin_id:
            raise ServeError("skin_id is required")
        try:
            entry = skins.select(skin_id)
        except SkinError as exc:
            raise ServeError(str(exc))
        self._send_json({"ok": True, "skin": entry.to_json(), "active_skin_id": skin_id})

    def _skins_import(self) -> None:
        skins = self._require_skins()
        body = self._body()
        path = str(body.get("path", "")).strip()
        if not path:
            raise ServeError("path is required")
        select = bool(body.get("select", False))
        try:
            entry = skins.import_wsz(path)
            if select:
                entry = skins.select(entry.id)
        except SkinError as exc:
            raise ServeError(str(exc))
        active = entry.id if select else skins.active_skin_id
        self._send_json(
            {"ok": True, "skin": entry.to_json(), "active_skin_id": active}
        )

    def _skins_museum(self, query: dict[str, list[str]]) -> None:
        museum = self._require_museum()
        search = str((query.get("q") or [""])[0]).strip()
        if not search:
            raise ServeError("q is required")
        limit = _clamp_int(str((query.get("limit") or ["20"])[0]), 1, 100, 20)
        try:
            hits = museum.search(search, limit=limit)
        except MuseumError as exc:
            raise ServeError(str(exc), 502) from exc
        self._ok(items=[hit.to_json() for hit in hits])

    def _skins_install(self) -> None:
        museum = self._require_museum()
        skins = self._require_skins()
        body = self._body()
        md5 = str(body.get("md5", "")).strip()
        url = str(body.get("url", "")).strip()
        if not md5 and not url:
            raise ServeError("md5 or url is required")
        if md5 and not MD5_RE.fullmatch(md5):
            raise ServeError("md5 must be 32 hexadecimal characters")
        if url:
            try:
                parse_museum_url(url)
            except MuseumError as exc:
                raise ServeError(str(exc)) from exc
        try:
            entry = museum.install(md5) if md5 else museum.install_url(url)
        except MuseumError as exc:
            raise ServeError(str(exc), 502) from exc
        if body.get("select"):
            entry = skins.select(entry.id)
        self._send_json(
            {"ok": True, "skin": entry.to_json(), "active_skin_id": skins.active_skin_id}
        )

    def _require_museum(self) -> MuseumClient:
        if self.museum is None:
            raise ServeError("museum is not available", 503)
        return self.museum

    def _require_skins(self) -> SkinManager:
        if self.skins is None:
            raise ServeError("skins are not available", 503)
        return self.skins

    def _ui_state(self) -> UiStateStore:
        return self.ui_state if self.ui_state is not None else UiStateStore()

    def _ui_viz(self) -> None:
        body = self._body()
        raw_mode = body.get("viz_mode")
        if not isinstance(raw_mode, str) or raw_mode.strip().lower() not in VIZ_MODES:
            raise ServeError(f"viz_mode must be one of: {', '.join(VIZ_MODES)}")
        mode = raw_mode.strip().lower()
        store = self._ui_state()
        with _UI_STATE_LOCK:
            # Validated against VIZ_MODES above, so it always matches the field.
            state = store.load().model_copy(update={"viz_mode": mode})
            store.save(state)
        self._ok(viz_mode=mode)

    def _shutdown(self) -> None:
        self._ok()
        threading.Thread(target=self.server.shutdown, daemon=True).start()


def _clamp_limit(raw: str) -> int:
    return _clamp_int(raw, 1, 50, 9)


def _clamp_int(raw: str, low: int, high: int, default: int) -> int:
    try:
        return max(low, min(int(raw), high))
    except ValueError:
        return default


def create_server(
    manager: Any,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    skins: SkinManager | None = None,
    museum: MuseumClient | None = None,
    ui_state: UiStateStore | None = None,
) -> ThreadingHTTPServer:
    handler = type(
        "BoundServeHandler",
        (ServeHandler,),
        {
            "manager": manager,
            "skins": skins,
            "museum": museum,
            "ui_state": ui_state,
        },
    )
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lofi-serve",
        description="Headless control daemon for lofi frontends (ratatui UI).",
    )
    parser.add_argument(
        "--host", default=os.environ.get("LOFI_SERVE_HOST", DEFAULT_HOST)
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("LOFI_SERVE_PORT", DEFAULT_PORT)),
    )
    parser.add_argument(
        "--config", type=Path, default=None, help="path to config.toml"
    )
    args = parser.parse_args(argv)

    config = load_config(args.config)
    manager = build_session_manager(config)
    # One shared UI-state document for skin selection and viz mode.
    ui_state = UiStateStore()
    skins = SkinManager(theme_name=config.theme, state_store=ui_state)
    museum = MuseumClient(skins, allow_nsfw=config.ui.show_nsfw)
    try:
        server = create_server(
            manager,
            args.host,
            args.port,
            skins=skins,
            museum=museum,
            ui_state=ui_state,
        )
    except OSError as exc:
        print(f"lofi-serve: cannot bind {args.host}:{args.port}: {exc}", flush=True)
        return 1
    host, port = server.server_address[:2]
    print(
        f"lofi-serve listening on http://{host}:{port} "
        f"(backend: {config.generation.backend})",
        flush=True,
    )
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        manager.shutdown()
        server.server_close()
        museum.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
