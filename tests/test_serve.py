"""Integration tests for the lofi-serve control daemon."""

from __future__ import annotations

import http.client
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from lofi_focus_tui.audio.output import OutputManager
from lofi_focus_tui.audio.playback import PlaybackManager
from lofi_focus_tui.audio.player import NullPlayer
from lofi_focus_tui.backend.session_manager import SessionManager
from lofi_focus_tui.generation.mock import MockModelAdapter
from lofi_focus_tui.history import HistoryStore
from lofi_focus_tui.serve import create_server
from lofi_focus_tui.ui_state import VIZ_MODES, UiStateStore


@pytest.fixture()
def daemon(tmp_path):
    manager = SessionManager(
        model=MockModelAdapter(),
        render_seconds_limit=3,
        playback=PlaybackManager(player=NullPlayer()),
        output_manager=OutputManager(tmp_path / "outputs"),
        history_store=HistoryStore(tmp_path / "history.jsonl"),
    )
    # Inject a tmp-rooted UI state store so /ui/viz never touches the real
    # cache directory during tests.
    server = create_server(
        manager, port=0, ui_state=UiStateStore(tmp_path / "ui_state.json")
    )
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    host, port = server.server_address[:2]
    yield f"http://{host}:{port}", manager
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


def wait_state(base: str, states: set[str], timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    last: dict = {}
    while time.monotonic() < deadline:
        last = get(base, "/status")["status"]
        if last["state"] in states:
            return last
        time.sleep(0.05)
    raise AssertionError(f"state never reached {states}; last={last}")


def start_payload(**overrides) -> dict:
    payload = {
        "focus": "deep_work",
        "preset": "classic_lofi",
        "duration_minutes": 5,
        "energy": "steady",
        "style_tags": ["lofi", "neo_soul"],
        "avoid_tags": ["vocals"],
        "prompt": "",
        "vocal_mode": "instrumental",
        "vibe": "auto",
    }
    payload.update(overrides)
    return payload


def test_health_and_idle_status(daemon):
    base, _ = daemon
    assert get(base, "/health") == {"ok": True}
    status = get(base, "/status")["status"]
    assert status["state"] == "idle"
    assert status["backend"] == "mock"
    # Nothing loaded: the playback format fields stay absent/None.
    assert status["sample_rate"] is None
    assert status["channels"] is None


def test_status_reports_playback_format(daemon):
    base, _ = daemon
    post(base, "/session/start", start_payload())
    playing = wait_state(base, {"playing"})
    # MockModelAdapter generates 44.1 kHz mono; the backend stereo-izes it.
    assert playing["sample_rate"] == 44100
    assert playing["channels"] == 2

    # A paused session still has audio loaded: the format fields persist.
    paused = post(base, "/session/pause")["status"]
    assert paused["state"] == "paused"
    assert paused["sample_rate"] == 44100
    assert paused["channels"] == 2
    post(base, "/session/resume")

    post(base, "/session/stop")
    stopped = wait_state(base, {"idle"})
    assert stopped["sample_rate"] is None
    assert stopped["channels"] is None


def test_options_catalog_matches_python_sources(daemon):
    base, _ = daemon
    options = get(base, "/options")["options"]
    assert [item["value"] for item in options["focus"]] == [
        "deep_work",
        "reading",
        "coding",
        "wind_down",
        "creative_flow",
        "study",
        "sprint",
        "late_night",
        "meditation",
        "workout",
    ]
    assert len(options["preset"]) == 31
    assert all(item["genre_tags"] and item["tempo_range"] for item in options["preset"])
    preset_values = {item["value"] for item in options["preset"]}
    assert {
        "experimental_bass",
        "deep_dubstep",
        "bass_house",
        "uk_garage",
        "liquid_dnb",
        "chillhop",
        "neurofunk",
        "psytrance",
    } <= preset_values
    assert [item["value"] for item in options["energy"]] == [
        "ambient",
        "low",
        "chill",
        "steady",
        "high",
        "peak",
    ]
    assert len(options["style"]) == 18
    assert options["durations"] == [5, 25, 30, 45, 60, 90]
    assert len(options["themes"]) == 10
    vibe_values = [item["value"] for item in options["vibe"]]
    assert vibe_values[0] == "auto"
    assert len(vibe_values) == 39
    assert "rainy_melancholy" in vibe_values
    assert {"glorpy", "froggy", "donky", "bouncy"} <= set(vibe_values)
    assert {"hypnotic", "euphoric", "gnarly", "filthy"} <= set(vibe_values)
    master_values = [item["value"] for item in options["master"]]
    assert master_values == [
        "auto",
        "studio",
        "warm_tape",
        "lofi_vinyl",
        "punchy",
        "clean",
        "off",
    ]
    assert options["default_theme"] == "city_pop"
    city = next(theme for theme in options["themes"] if theme["name"] == "city_pop")
    assert city["accent"] == "#d4a25c"


def test_session_lifecycle_over_http(daemon):
    base, _ = daemon
    started = post(base, "/session/start", start_payload())
    assert started["ok"] is True
    status = wait_state(base, {"playing"})
    session_id = status["active_session_id"]
    assert session_id

    assert post(base, "/session/pause")["status"]["state"] == "paused"
    assert post(base, "/session/resume")["status"]["state"] == "playing"

    quieter = post(base, "/playback/volume", {"delta": -0.25})["status"]
    assert abs(quieter["volume"] - 0.55) < 1e-6
    seeked = post(base, "/playback/seek", {"seconds": 1.0})["status"]
    assert seeked["position_seconds"] >= 0.9

    assert post(base, "/playback/loop")["status"]["loop"] is True

    favored = post(base, "/session/favorite")
    assert favored["favorite"] is True

    records = get(base, "/history?limit=5")["records"]
    assert len(records) == 1
    assert records[0]["session_id"] == session_id
    assert records[0]["favorite"] is True
    assert records[0]["preset"] == "classic_lofi"

    replayed = post(base, "/history/play", {"session_id": session_id})["status"]
    assert replayed["state"] == "playing"

    assert post(base, "/session/stop")["status"]["state"] == "idle"


def test_meter_endpoint_idle_and_playing(daemon):
    base, _ = daemon
    idle = get(base, "/meter?bands=24&wave=48")
    assert idle["ok"] is True
    assert idle["meter"]["active"] is False
    assert idle["meter"]["bands"] == []
    assert idle["meter"]["wave"] == []
    # Stereo contract fields ride along even when inactive.
    assert idle["meter"]["wave_r"] == []
    assert idle["meter"]["corr"] == 1.0
    assert idle["meter"]["rms_l"] == 0.0
    assert idle["meter"]["peak_r"] == 0.0

    post(base, "/session/start", start_payload())
    wait_state(base, {"playing"})
    live = get(base, "/meter?bands=24&wave=48")
    assert live["ok"] is True
    assert live["meter"]["active"] is True
    assert len(live["meter"]["bands"]) == 24
    assert len(live["meter"]["wave"]) == 48
    # Legacy keys preserved, stereo fields added.
    assert set(live["meter"]) >= {
        "active",
        "bands",
        "wave",
        "rms",
        "peak",
        "wave_r",
        "rms_l",
        "rms_r",
        "peak_l",
        "peak_r",
        "corr",
    }
    assert len(live["meter"]["wave_r"]) == 48
    assert -1.0 <= live["meter"]["corr"] <= 1.0
    post(base, "/session/stop")

    # Stopping unloads playback: the meter falls back to inactive defaults.
    stopped = get(base, "/meter?bands=24&wave=48")["meter"]
    assert stopped["active"] is False
    assert stopped["bands"] == []
    assert stopped["wave"] == []
    assert stopped["wave_r"] == []
    assert stopped["corr"] == 1.0
    assert stopped["rms_l"] == 0.0
    assert stopped["rms_r"] == 0.0
    assert stopped["peak_l"] == 0.0
    assert stopped["peak_r"] == 0.0


def test_options_reports_viz_mode(daemon):
    base, _ = daemon
    assert get(base, "/options")["options"]["viz_mode"] == "spectrum"


def test_ui_viz_persists_mode(daemon, tmp_path):
    base, _ = daemon
    result = post(base, "/ui/viz", {"viz_mode": "mirror"})
    assert result["ok"] is True
    assert result["viz_mode"] == "mirror"
    assert get(base, "/options")["options"]["viz_mode"] == "mirror"
    persisted = json.loads((tmp_path / "ui_state.json").read_text(encoding="utf-8"))
    assert persisted["viz_mode"] == "mirror"
    # Case and surrounding whitespace are normalized.
    assert post(base, "/ui/viz", {"viz_mode": " SCOPE "})["viz_mode"] == "scope"
    assert get(base, "/options")["options"]["viz_mode"] == "scope"


@pytest.mark.parametrize("mode", VIZ_MODES)
def test_ui_viz_accepts_every_mode_and_persists(daemon, tmp_path, mode):
    base, _ = daemon
    result = post(base, "/ui/viz", {"viz_mode": mode})
    assert result["ok"] is True
    assert result["viz_mode"] == mode
    # /options reflects the mode from the persisted store.
    assert get(base, "/options")["options"]["viz_mode"] == mode
    # A brand-new store reading the same file survives the update.
    assert UiStateStore(tmp_path / "ui_state.json").load().viz_mode == mode


def test_ui_viz_rejects_invalid_mode(daemon):
    base, _ = daemon
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        post(base, "/ui/viz", {"viz_mode": "karaoke"})
    assert excinfo.value.code == 400
    body = json.loads(excinfo.value.read())
    assert body["ok"] is False
    assert "viz_mode" in body["error"]

    with pytest.raises(urllib.error.HTTPError) as excinfo:
        post(base, "/ui/viz", {})
    assert excinfo.value.code == 400
    # The rejected request left the persisted mode untouched.
    assert get(base, "/options")["options"]["viz_mode"] == "spectrum"


def test_start_accepts_vibe_and_invalid_vibe_rejected(daemon):
    base, _ = daemon
    started = post(base, "/session/start", start_payload(vibe="rainy_melancholy"))
    assert started["ok"] is True
    assert started["status"]["state"] in {"planning", "generating", "ready", "playing"}
    post(base, "/session/stop")
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        post(base, "/session/start", start_payload(vibe="not_a_vibe"))
    assert excinfo.value.code == 400
    body = json.loads(excinfo.value.read())
    assert body["ok"] is False
    assert "vibe" in body["error"].lower()


def test_start_accepts_club_preset_and_slang_vibe(daemon):
    base, _ = daemon
    res = post(
        base,
        "/session/start",
        start_payload(preset="experimental_bass", vibe="glorpy", prompt="with froggy yoinks"),
    )
    assert res["ok"] is True
    wait_state(base, {"playing"})
    post(base, "/session/stop")


def test_start_accepts_master_profile_and_rejects_invalid(daemon):
    base, _ = daemon
    res = post(base, "/session/start", start_payload(master_profile="warm_tape"))
    assert res["ok"] is True
    wait_state(base, {"playing"})
    post(base, "/session/stop")

    with pytest.raises(urllib.error.HTTPError) as excinfo:
        post(base, "/session/start", start_payload(master_profile="not_a_master"))
    assert excinfo.value.code == 400
    body = json.loads(excinfo.value.read())
    assert body["ok"] is False
    assert "master" in body["error"].lower()


def test_export_writes_files(daemon, tmp_path):
    base, _ = daemon
    post(base, "/session/start", start_payload())
    wait_state(base, {"playing"})

    export_dir = tmp_path / "exported"
    result = post(base, "/export", {"directory": str(export_dir)})
    assert result["ok"] is True
    assert Path(result["audio_path"]).is_file()
    assert Path(result["metadata_path"]).is_file()


def test_rerun_echoes_request_and_starts_session(daemon):
    base, _ = daemon
    post(base, "/session/start", start_payload())
    status = wait_state(base, {"playing"})
    session_id = status["active_session_id"]

    result = post(
        base,
        "/history/rerun",
        {"session_id": session_id, "duration_minutes": 25},
    )
    assert result["ok"] is True
    assert result["request"]["duration_minutes"] == 25
    assert result["status"]["state"] == "playing"
    assert result["status"]["generating"] is True
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        records = get(base, "/history")["records"]
        if len(records) == 2 and not get(base, "/status")["status"]["generating"]:
            break
        time.sleep(0.05)
    assert len(get(base, "/history")["records"]) == 2


def test_background_generate_and_play_next_and_cancel_endpoints(daemon):
    base, _ = daemon
    post(base, "/session/start", start_payload())
    first = wait_state(base, {"playing"})
    first_id = first["active_session_id"]

    # Starting another session while playing keeps playback active and queues the next track.
    started = post(base, "/session/start", start_payload(preset="neo_soul"))
    assert started["ok"] is True
    assert started["status"]["state"] == "playing"
    assert started["status"]["active_session_id"] == first_id

    deadline = time.monotonic() + 10
    queued_id = None
    while time.monotonic() < deadline:
        st = get(base, "/status")["status"]
        if not st["generating"] and st["queued_session_id"]:
            queued_id = st["queued_session_id"]
            assert st["queued_preset"] == "neo_soul"
            break
        time.sleep(0.05)
    assert queued_id and queued_id != first_id

    promoted = post(base, "/session/next")
    assert promoted["ok"] is True
    assert promoted["status"]["state"] == "playing"
    assert promoted["status"]["active_session_id"] == queued_id
    assert promoted["status"]["queued_session_id"] is None

    # Starting and cancelling background generation keeps current playback untouched.
    post(base, "/session/start", start_payload(preset="jazz_vinyl"))
    cancelled = post(base, "/generation/cancel")
    assert cancelled["ok"] is True
    assert cancelled["status"]["state"] == "playing"
    assert cancelled["status"]["active_session_id"] == queued_id
    assert cancelled["status"]["generating"] is False
    assert cancelled["status"]["queued_session_id"] is None


def test_invalid_start_returns_400(daemon):
    base, _ = daemon
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        post(
            base,
            "/session/start",
            {"focus": "nope", "preset": "classic_lofi", "energy": "steady"},
        )
    assert excinfo.value.code == 400
    body = json.loads(excinfo.value.read())
    assert body["ok"] is False
    assert body["error"]


def test_rerun_missing_fields_returns_400(daemon):
    base, _ = daemon
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        post(base, "/history/rerun", {"session_id": ""})
    assert excinfo.value.code == 400


def test_unknown_paths_return_404(daemon):
    base, _ = daemon
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        get(base, "/nope")
    assert excinfo.value.code == 404
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        post(base, "/nope")
    assert excinfo.value.code == 404


def test_shutdown_endpoint(daemon):
    base, _ = daemon
    assert post(base, "/shutdown") == {"ok": True}


def test_extend_endpoint_validates_and_extends_saved_clip(tmp_path):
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
    base = f"http://{host}:{port}"
    try:
        post(base, "/session/start", start_payload(duration_minutes=5))
        status = wait_state(base, {"playing"})
        session_id = status["active_session_id"]

        # Same render_seconds_limit=3 means target is not longer -> 400
        with pytest.raises(urllib.error.HTTPError) as exc_same:
            post(base, "/history/extend", {"session_id": session_id, "duration_minutes": 10})
        assert exc_same.value.code == 400

        with pytest.raises(urllib.error.HTTPError) as exc_bad_mins:
            post(base, "/history/extend", {"session_id": session_id, "duration_minutes": 2})
        assert exc_bad_mins.value.code == 400

        with pytest.raises(urllib.error.HTTPError) as exc_missing:
            post(base, "/history/extend", {"session_id": ""})
        assert exc_missing.value.code == 400

        manager.render_seconds_limit = 8
        res = post(base, "/history/extend", {"session_id": session_id, "duration_minutes": 15})
        assert res["ok"] is True
        assert res["request"]["duration_minutes"] == 15

        deadline = time.monotonic() + 10.0
        queued_id = None
        while time.monotonic() < deadline:
            cur = get(base, "/status")["status"]
            if not cur["generating"] and cur["queued_session_id"]:
                queued_id = cur["queued_session_id"]
                break
            time.sleep(0.05)
        assert queued_id is not None
        assert queued_id != session_id
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
        manager.shutdown()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            get(base, "/health")
        except (urllib.error.URLError, ConnectionError, OSError):
            return
        time.sleep(0.1)
    pytest.fail("server did not shut down")


def test_post_empty_json_keeps_http11_connection_clean(tmp_path: Path):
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
    conn = http.client.HTTPConnection(str(host), int(port), timeout=5)
    try:
        conn.request(
            "POST",
            "/session/stop",
            body=b"{}",
            headers={"Content-Type": "application/json", "Content-Length": "2"},
        )
        resp1 = conn.getresponse()
        assert resp1.status == 200
        resp1.read()
        # Reuse the SAME keep-alive connection; an undrained body would desync it.
        conn.request("GET", "/status")
        resp2 = conn.getresponse()
        assert resp2.status == 200
        assert json.loads(resp2.read())["ok"] is True
    finally:
        conn.close()
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
        manager.shutdown()
