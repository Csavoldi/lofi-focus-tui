"""Integration tests for the skin endpoints on the lofi-serve daemon (Task 4).

The daemon fixture mirrors test_serve.py but injects a SkinManager rooted
under tmp_path, so no test touches the real config or cache directories.
Fixtures synthesize .wsz archives in memory — the repo ships no skins.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import threading
import urllib.error
import urllib.request
import zipfile

import pytest

from lofi_focus_tui.audio.output import OutputManager
from lofi_focus_tui.audio.playback import PlaybackManager
from lofi_focus_tui.audio.player import NullPlayer
from lofi_focus_tui.backend.session_manager import SessionManager
from lofi_focus_tui.generation.mock import MockModelAdapter
from lofi_focus_tui.history import HistoryStore
from lofi_focus_tui.serve import create_server
from lofi_focus_tui.skins.manager import SkinManager
from lofi_focus_tui.tui.themes import THEMES
from lofi_focus_tui.ui_state import UiStateStore

FULL_VISCOLOR = "\n".join(f"{i},{i + 1},{i + 2}" for i in range(24))
FULL_PLEDIT = "[Text]\nNormal=FFFFFF\nCurrent=#00FF00\nNormalBG=000000\n"


def make_wsz(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def md5_of(blob: bytes) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    digest.update(blob)
    return digest.hexdigest()


def skin_blob() -> bytes:
    return make_wsz(
        {
            "VisColor.txt": FULL_VISCOLOR.encode(),
            "Pledit.TXT": FULL_PLEDIT.encode(),
        }
    )


@pytest.fixture()
def skins_daemon(tmp_path):
    manager = SessionManager(
        model=MockModelAdapter(),
        render_seconds_limit=3,
        playback=PlaybackManager(player=NullPlayer()),
        output_manager=OutputManager(tmp_path / "outputs"),
        history_store=HistoryStore(tmp_path / "history.jsonl"),
    )
    skins = SkinManager(
        config_dir=tmp_path / "config",
        cache_dir=tmp_path / "cache",
        state_store=UiStateStore(tmp_path / "state.json"),
    )
    server = create_server(manager, port=0, skins=skins)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    host, port = server.server_address[:2]
    yield f"http://{host}:{port}", skins
    server.shutdown()
    thread.join(timeout=5)
    server.server_close()
    manager.shutdown()


def get(base: str, path: str) -> dict:
    with urllib.request.urlopen(base + path, timeout=10) as response:
        return json.loads(response.read())


def post(base: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body or {}).encode()
    request = urllib.request.Request(
        base + path, data=data, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def post_error(base: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        post(base, path, body)
    return excinfo.value.code, json.loads(excinfo.value.read())


def get_error(base: str, path: str) -> tuple[int, dict]:
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        get(base, path)
    return excinfo.value.code, json.loads(excinfo.value.read())


HEX_COLOR = re.compile(r"^#[0-9a-f]{6}$")


def test_skins_lists_builtin_themes(skins_daemon):
    base, _ = skins_daemon
    payload = get(base, "/skins")
    assert payload["ok"] is True
    assert payload["active_skin_id"] == "builtin:city_pop"
    skins = payload["skins"]
    assert len(skins) == 10
    assert all(entry["source"] == "builtin" for entry in skins)
    assert [entry["id"] for entry in skins] == [
        f"builtin:{name}" for name in THEMES
    ]
    city = next(entry for entry in skins if entry["id"] == "builtin:city_pop")
    assert city["wsz_path"] is None
    assert city["palette"]["value"] == "#e8e2d2"
    assert city["palette"]["accent"] == "#d4a25c"
    assert city["palette"]["bg"] is None
    assert len(city["vis"]["spectrum"]) == 16
    assert len(city["vis"]["scope"]) == 5
    assert city["vis"]["bg"] == "#121218"
    assert city["vis"]["peak"] == "#e8e2d2"
    # Built-in skins ship no viscolor.txt: the grid stays the classic grey.
    assert city["vis"]["grid"] == "#303030"
    # Every built-in entry exposes vis.grid as a #rrggbb hex color.
    assert all(HEX_COLOR.match(entry["vis"]["grid"]) for entry in skins)


def test_skins_select_roundtrips_over_http(skins_daemon):
    base, _ = skins_daemon
    selected = post(base, "/skins/select", {"skin_id": "builtin:neon_tokyo"})
    assert selected["ok"] is True
    assert selected["skin"]["id"] == "builtin:neon_tokyo"
    assert selected["active_skin_id"] == "builtin:neon_tokyo"
    assert get(base, "/skins")["active_skin_id"] == "builtin:neon_tokyo"


def test_skins_select_unknown_skin_returns_400(skins_daemon):
    base, _ = skins_daemon
    status, body = post_error(base, "/skins/select", {"skin_id": "wsz:deadbeef"})
    assert status == 400
    assert body["ok"] is False
    assert "unknown skin" in body["error"]


def test_skins_select_missing_skin_id_returns_400(skins_daemon):
    base, _ = skins_daemon
    status, body = post_error(base, "/skins/select", {})
    assert status == 400
    assert body["ok"] is False
    assert "skin_id" in body["error"]


def test_skins_import_then_select_over_http(skins_daemon, tmp_path):
    base, skins = skins_daemon
    blob = skin_blob()
    source = tmp_path / "downloaded.wsz"
    source.write_bytes(blob)
    imported = post(base, "/skins/import", {"path": str(source)})
    assert imported["ok"] is True
    skin_id = f"wsz:{md5_of(blob)}"
    assert imported["skin"]["id"] == skin_id
    assert imported["skin"]["source"] == "local"
    # viscolor.txt line 2 ("1,2,3") reaches the vis payload as the grid color.
    assert imported["skin"]["vis"]["grid"] == "#010203"
    assert (skins.cache_skins_dir / f"{md5_of(blob)}.wsz").is_file()

    listed = get(base, "/skins")
    assert len(listed["skins"]) == 11
    assert skin_id in {entry["id"] for entry in listed["skins"]}

    selected = post(base, "/skins/select", {"skin_id": skin_id})
    assert selected["ok"] is True
    assert get(base, "/skins")["active_skin_id"] == skin_id


def test_skins_imported_skin_exposes_grid_in_listing(skins_daemon, tmp_path):
    """GET /skins must include vis.grid (#rrggbb) for imported .wsz skins,
    parsed from viscolor.txt line 2, not just in the import response."""
    base, _ = skins_daemon
    blob = skin_blob()
    source = tmp_path / "downloaded.wsz"
    source.write_bytes(blob)
    skin_id = f"wsz:{md5_of(blob)}"
    post(base, "/skins/import", {"path": str(source)})

    entry = next(
        entry for entry in get(base, "/skins")["skins"] if entry["id"] == skin_id
    )
    assert entry["vis"]["grid"] == "#010203"
    assert HEX_COLOR.match(entry["vis"]["grid"])


def test_skins_imported_skin_without_viscolor_defaults_grid(skins_daemon, tmp_path):
    """A .wsz with no VisColor.txt still exposes a #rrggbb grid (the default)."""
    base, _ = skins_daemon
    blob = make_wsz({"Pledit.TXT": FULL_PLEDIT.encode()})
    source = tmp_path / "no_viscolor.wsz"
    source.write_bytes(blob)
    skin_id = f"wsz:{md5_of(blob)}"
    imported = post(base, "/skins/import", {"path": str(source)})
    assert imported["ok"] is True
    assert imported["skin"]["vis"]["grid"] == "#303030"

    entry = next(
        entry for entry in get(base, "/skins")["skins"] if entry["id"] == skin_id
    )
    assert entry["vis"]["grid"] == "#303030"
    assert HEX_COLOR.match(entry["vis"]["grid"])


def test_skins_import_select_activates_in_one_call(skins_daemon, tmp_path):
    """The TUI import flow applies what it imports (Task 6b UX ruling):
    ``select: true`` must activate the entry in the same call, mirroring
    the /skins/install contract."""
    base, skins = skins_daemon
    blob = skin_blob()
    source = tmp_path / "downloaded.wsz"
    source.write_bytes(blob)
    body = post(base, "/skins/import", {"path": str(source), "select": True})
    assert body["ok"] is True
    skin_id = f"wsz:{md5_of(blob)}"
    assert body["skin"]["id"] == skin_id
    assert body["active_skin_id"] == skin_id
    assert get(base, "/skins")["active_skin_id"] == skin_id
    # the choice persisted
    assert skins._state.load().skin == skin_id


def test_skins_import_without_select_keeps_active(skins_daemon, tmp_path):
    """Default (no ``select``) stays import-only: active skin unchanged,
    but the response still reports which skin is active."""
    base, skins = skins_daemon
    source = tmp_path / "downloaded.wsz"
    source.write_bytes(skin_blob())
    before = get(base, "/skins")["active_skin_id"]
    body = post(base, "/skins/import", {"path": str(source)})
    assert body["ok"] is True
    assert body["active_skin_id"] == before
    assert get(base, "/skins")["active_skin_id"] == before


def test_skins_import_rejects_bad_paths(skins_daemon, tmp_path):
    base, _ = skins_daemon
    status, body = post_error(base, "/skins/import", {"path": str(tmp_path / "missing.wsz")})
    assert status == 400
    assert body["ok"] is False

    notes = tmp_path / "notes.txt"
    notes.write_bytes(skin_blob())
    status, body = post_error(base, "/skins/import", {"path": str(notes)})
    assert status == 400
    assert ".wsz" in body["error"]

    corrupt = tmp_path / "corrupt.wsz"
    corrupt.write_bytes(b"definitely not a zip")
    status, body = post_error(base, "/skins/import", {"path": str(corrupt)})
    assert status == 400
    assert body["ok"] is False

    status, body = post_error(base, "/skins/import", {})
    assert status == 400
    assert "path" in body["error"]


def test_skins_unavailable_without_injection(tmp_path):
    manager = SessionManager(
        model=MockModelAdapter(),
        render_seconds_limit=3,
        playback=PlaybackManager(player=NullPlayer()),
        output_manager=OutputManager(tmp_path / "outputs"),
        history_store=HistoryStore(tmp_path / "history.jsonl"),
    )
    server = create_server(manager, port=0)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    host, port = server.server_address[:2]
    try:
        status, body = get_error(f"http://{host}:{port}", "/skins")
        assert status == 503
        assert body["ok"] is False
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
        manager.shutdown()
