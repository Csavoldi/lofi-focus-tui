"""Tests for the Webamp Skin Museum client: search + install (Task 7).

Every HTTP interaction goes through ``httpx.MockTransport`` — the unit
suite never touches the live network. Per the locked design decision no
skin assets ship in this repository; ``.wsz`` fixtures are synthesized
in memory.
"""

from __future__ import annotations

import hashlib
import io
import json
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import httpx
import pytest

from lofi_focus_tui.audio.output import OutputManager
from lofi_focus_tui.audio.playback import PlaybackManager
from lofi_focus_tui.audio.player import NullPlayer
from lofi_focus_tui.backend.session_manager import SessionManager
from lofi_focus_tui.generation.mock import MockModelAdapter
from lofi_focus_tui.history import HistoryStore
from lofi_focus_tui.serve import create_server
from lofi_focus_tui.skins.manager import SkinManager
from lofi_focus_tui.skins.museum import (
    API_URL,
    MuseumClient,
    MuseumError,
    parse_museum_url,
)
from lofi_focus_tui.ui_state import UiStateStore

FULL_VISCOLOR = "\n".join(f"{i},{i + 1},{i + 2}" for i in range(24))
FULL_PLEDIT = "[Text]\nNormal=FFFFFF\nCurrent=#00FF00\nNormalBG=000000\n"

MD5_A = "a" * 32
MD5_B = "b" * 32
R2 = "https://r2.webampskins.org"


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


def make_manager(tmp_path: Path) -> SkinManager:
    return SkinManager(
        config_dir=tmp_path / "config",
        cache_dir=tmp_path / "cache",
        state_store=UiStateStore(tmp_path / "state.json"),
    )


def make_client(tmp_path: Path, handler, **kwargs) -> MuseumClient:
    return MuseumClient(make_manager(tmp_path), transport=httpx.MockTransport(handler), **kwargs)


def json_response(data) -> httpx.Response:
    return httpx.Response(200, json={"data": data})


def hit(md5: str, **overrides) -> dict:
    payload = {
        "md5": md5,
        "filename": "Alpha.wsz",
        "average_color": None,
        "download_url": f"{R2}/skins/{md5}.wsz",
        "screenshot_url": None,
        "nsfw": False,
    }
    payload.update(overrides)
    return payload


# --- construction ---------------------------------------------------------------


def test_client_rejects_non_allowlisted_api_url(tmp_path: Path) -> None:
    with pytest.raises(MuseumError):
        MuseumClient(make_manager(tmp_path), api_url="https://evil.example/graphql")
    with pytest.raises(MuseumError):
        MuseumClient(make_manager(tmp_path), api_url="http://api.webamp.org/graphql")


def test_construction_makes_no_network_calls(tmp_path: Path) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        raise AssertionError("network during construction")

    make_client(tmp_path, handler)
    assert calls == []


# --- search -----------------------------------------------------------------------


def test_search_queries_museum_and_parses_hits(tmp_path: Path) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert str(request.url) == API_URL
        body = json.loads(request.content)
        assert "search_classic_skins" in body["query"]
        assert body["variables"] == {"query": "base", "first": 2, "nsfw": False}
        return json_response(
            {
                "search_classic_skins": [
                    hit(MD5_A, filename="Alpha.wsz", average_color="#ff0000",
                        screenshot_url=f"{R2}/screenshots/a.png"),
                    hit(MD5_B, filename="Beta.WSZ"),
                ]
            }
        )

    client = make_client(tmp_path, handler)
    hits = client.search("base", limit=2)
    assert [item.md5 for item in hits] == [MD5_A, MD5_B]
    assert hits[0].name == "Alpha"
    assert hits[0].average_color == "#ff0000"
    assert hits[1].name == "Beta"  # stem of Beta.WSZ
    assert hits[0].to_json() == {
        "md5": MD5_A,
        "name": "Alpha",
        "average_color": "#ff0000",
        "screenshot_url": f"{R2}/screenshots/a.png",
        "installed": False,
    }


def test_search_drops_nsfw_hits_by_default(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return json_response(
            {
                "search_classic_skins": [
                    hit(MD5_A, nsfw=True),
                    hit(MD5_B, nsfw=False),
                ]
            }
        )

    client = make_client(tmp_path, handler)
    hits = client.search("anything")
    assert [item.md5 for item in hits] == [MD5_B]


def test_search_keeps_nsfw_when_explicitly_enabled(tmp_path: Path) -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content)["variables"])
        return json_response(
            {"search_classic_skins": [hit(MD5_A, nsfw=True), hit(MD5_B, nsfw=False)]}
        )

    client = make_client(tmp_path, handler, allow_nsfw=True)
    hits = client.search("anything")
    assert seen["nsfw"] is None
    assert [item.md5 for item in hits] == [MD5_A, MD5_B]


def test_search_marks_installed_skins(tmp_path: Path) -> None:
    cache_skins = tmp_path / "cache" / "skins"
    cache_skins.mkdir(parents=True)
    (cache_skins / f"{MD5_A}.wsz").write_bytes(skin_blob())

    def handler(request: httpx.Request) -> httpx.Response:
        return json_response({"search_classic_skins": [hit(MD5_A), hit(MD5_B)]})

    client = make_client(tmp_path, handler)
    hits = client.search("base")
    assert [item.installed for item in hits] == [True, False]


def test_search_raises_on_graphql_errors(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"errors": [{"message": "boom"}]})

    client = make_client(tmp_path, handler)
    with pytest.raises(MuseumError, match="boom"):
        client.search("base")


def test_api_http_error_becomes_museum_error(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    client = make_client(tmp_path, handler)
    with pytest.raises(MuseumError):
        client.search("base")


# --- install by md5 ----------------------------------------------------------------


def test_install_downloads_verifies_and_stores(tmp_path: Path) -> None:
    blob = skin_blob()
    digest = md5_of(blob)
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        if url == API_URL:
            return json_response(
                {
                    "fetch_skin_by_md5": {
                        "md5": digest,
                        "filename": "Alpha.wsz",
                        "average_color": "#123456",
                        "download_url": f"{R2}/skins/{digest}.wsz",
                        "screenshot_url": f"{R2}/screenshots/{digest}.png",
                    }
                }
            )
        assert url == f"{R2}/skins/{digest}.wsz"
        return httpx.Response(200, content=blob)

    manager = make_manager(tmp_path)
    client = MuseumClient(manager, transport=httpx.MockTransport(handler))
    entry = client.install(digest)

    assert calls == [API_URL, f"{R2}/skins/{digest}.wsz"]
    assert entry.id == f"wsz:{digest}"
    assert entry.source == "museum"
    assert entry.name == "Alpha"
    assert entry.wsz_path == manager.cache_skins_dir / f"{digest}.wsz"
    assert entry.wsz_path.read_bytes() == blob
    # the index.json sidecar survives a rescan
    rescan = manager.get(f"wsz:{digest}")
    assert rescan is not None
    assert rescan.source == "museum"
    assert rescan.name == "Alpha"


def test_install_returns_cached_skin_without_network(tmp_path: Path) -> None:
    blob = skin_blob()
    digest = md5_of(blob)
    cache_skins = tmp_path / "cache" / "skins"
    cache_skins.mkdir(parents=True)
    (cache_skins / f"{digest}.wsz").write_bytes(blob)
    (cache_skins / "index.json").write_text(
        json.dumps({digest: {"name": "Cached", "average_color": None, "screenshot_url": None}})
    )

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"network on cached install: {request.url}")

    client = make_client(tmp_path, handler)
    entry = client.install(digest)
    assert entry.id == f"wsz:{digest}"
    assert entry.source == "museum"
    assert entry.name == "Cached"


def test_install_rejects_md5_mismatch(tmp_path: Path) -> None:
    blob = skin_blob()
    digest = md5_of(blob)
    impostor = make_wsz({"VisColor.txt": b"0,1,2\n"})

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == API_URL:
            return json_response(
                {
                    "fetch_skin_by_md5": {
                        "md5": digest,
                        "filename": "Alpha.wsz",
                        "download_url": f"{R2}/skins/{digest}.wsz",
                    }
                }
            )
        return httpx.Response(200, content=impostor)

    client = make_client(tmp_path, handler)
    with pytest.raises(MuseumError, match="md5"):
        client.install(digest)
    assert not (tmp_path / "cache" / "skins" / f"{digest}.wsz").exists()


def test_install_enforces_download_cap(tmp_path: Path) -> None:
    oversized = b"x" * (5 * 1024 * 1024 + 1)

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == API_URL:
            return json_response(
                {
                    "fetch_skin_by_md5": {
                        "md5": MD5_A,
                        "download_url": f"{R2}/skins/{MD5_A}.wsz",
                    }
                }
            )
        return httpx.Response(200, content=oversized)

    client = make_client(tmp_path, handler)
    with pytest.raises(MuseumError, match="5 MB"):
        client.install(MD5_A)


def test_install_rejects_disallowed_download_hosts(tmp_path: Path) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if str(request.url) == API_URL:
            return json_response(
                {
                    "fetch_skin_by_md5": {
                        "md5": MD5_A,
                        "download_url": "https://evil.example/skin.wsz",
                    }
                }
            )
        raise AssertionError("download to disallowed host")

    client = make_client(tmp_path, handler)
    with pytest.raises(MuseumError):
        client.install(MD5_A)
    assert calls == [API_URL]

    # plain-http URLs are rejected even on an allow-listed host
    def http_handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if str(request.url) == API_URL:
            return json_response(
                {
                    "fetch_skin_by_md5": {
                        "md5": MD5_B,
                        "download_url": f"http://r2.webampskins.org/skins/{MD5_B}.wsz",
                    }
                }
            )
        raise AssertionError("download over plain http")

    client2 = make_client(tmp_path, http_handler)
    with pytest.raises(MuseumError):
        client2.install(MD5_B)


def test_install_rejects_invalid_md5(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("network for invalid md5")

    client = make_client(tmp_path, handler)
    with pytest.raises(MuseumError):
        client.install("../../etc/passwd")
    with pytest.raises(MuseumError):
        client.install("not-an-md5")


def test_install_falls_back_to_r2_when_api_has_no_url(tmp_path: Path) -> None:
    blob = skin_blob()
    digest = md5_of(blob)

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == API_URL:
            return json_response(
                {"fetch_skin_by_md5": {"md5": digest, "filename": "Alpha.wsz"}}
            )
        assert str(request.url) == f"{R2}/skins/{digest}.wsz"
        return httpx.Response(200, content=blob)

    client = make_client(tmp_path, handler)
    entry = client.install(digest)
    assert entry.id == f"wsz:{digest}"


# --- install by url -----------------------------------------------------------------


def test_parse_museum_url_accepts_supported_patterns() -> None:
    assert parse_museum_url(f"https://skins.webamp.org/skin/{MD5_A}/Alpha.wsz") == (
        MD5_A,
        None,
    )
    assert parse_museum_url(f"{R2}/skins/{MD5_B}.wsz") == (MD5_B, f"{R2}/skins/{MD5_B}.wsz")
    assert parse_museum_url(
        f"https://mirror.webampskins.org/skins/{MD5_A}.wsz"
    ) == (MD5_A, f"https://mirror.webampskins.org/skins/{MD5_A}.wsz")

    for bad in (
        "https://evil.example/x.wsz",
        f"https://skins.webamp.org/skin/not-an-md5/x.wsz",
        f"http://r2.webampskins.org/skins/{MD5_A}.wsz",
        f"https://r2.webampskins.org/skins/{MD5_A}.zip",
    ):
        with pytest.raises(MuseumError):
            parse_museum_url(bad)


def test_install_url_downloads_direct_file_urls(tmp_path: Path) -> None:
    blob = skin_blob()
    digest = md5_of(blob)
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        assert str(request.url) == f"{R2}/skins/{digest}.wsz"
        return httpx.Response(200, content=blob)

    client = make_client(tmp_path, handler)
    entry = client.install_url(f"{R2}/skins/{digest}.wsz")
    assert entry.id == f"wsz:{digest}"
    assert calls == [f"{R2}/skins/{digest}.wsz"]  # no API round-trip


def test_install_url_resolves_museum_pages_via_api(tmp_path: Path) -> None:
    blob = skin_blob()
    digest = md5_of(blob)

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == API_URL:
            return json_response(
                {
                    "fetch_skin_by_md5": {
                        "md5": digest,
                        "filename": "Alpha.wsz",
                        "download_url": f"{R2}/skins/{digest}.wsz",
                    }
                }
            )
        assert str(request.url) == f"{R2}/skins/{digest}.wsz"
        return httpx.Response(200, content=blob)

    client = make_client(tmp_path, handler)
    entry = client.install_url(f"https://skins.webamp.org/skin/{digest}/Alpha.wsz")
    assert entry.id == f"wsz:{digest}"
    assert entry.name == "Alpha"


# --- redirects ------------------------------------------------------------------------


def test_download_follows_https_redirect_within_allowlist(tmp_path: Path) -> None:
    blob = skin_blob()
    digest = md5_of(blob)
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        if url == API_URL:
            return json_response(
                {
                    "fetch_skin_by_md5": {
                        "md5": digest,
                        "download_url": f"{R2}/old/{digest}.wsz",
                    }
                }
            )
        if url == f"{R2}/old/{digest}.wsz":
            return httpx.Response(301, headers={"location": f"{R2}/skins/{digest}.wsz"})
        assert url == f"{R2}/skins/{digest}.wsz"
        return httpx.Response(200, content=blob)

    client = make_client(tmp_path, handler)
    entry = client.install(digest)
    assert entry.id == f"wsz:{digest}"
    assert calls == [API_URL, f"{R2}/old/{digest}.wsz", f"{R2}/skins/{digest}.wsz"]


def test_download_refuses_redirects_outside_the_rules(tmp_path: Path) -> None:
    digest = MD5_A

    def run(location: str) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if url == API_URL:
                return json_response(
                    {
                        "fetch_skin_by_md5": {
                            "md5": digest,
                            "download_url": f"{R2}/old/{digest}.wsz",
                        }
                    }
                )
            if url == f"{R2}/old/{digest}.wsz":
                return httpx.Response(302, headers={"location": location})
            raise AssertionError(f"request after redirect: {url}")

        client = make_client(tmp_path, handler)
        with pytest.raises(MuseumError):
            client.install(digest)

    run("https://evil.example/x.wsz")  # off allow-list
    run(f"http://r2.webampskins.org/skins/{digest}.wsz")  # scheme downgrade

# --- serve endpoints (Task 8) -----------------------------------------------------


@pytest.fixture()
def museum_daemon(tmp_path):
    """Start a real lofi-serve daemon wired to a MockTransport museum client."""
    running = []

    def start(handler, **client_kwargs):
        session_manager = SessionManager(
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
        museum = MuseumClient(
            skins, transport=httpx.MockTransport(handler), **client_kwargs
        )
        server = create_server(session_manager, port=0, skins=skins, museum=museum)
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        thread.start()
        host, port = server.server_address[:2]
        running.append((server, thread, session_manager))
        return f"http://{host}:{port}", skins

    yield start
    for server, thread, session_manager in running:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
        session_manager.shutdown()


def http_get(base: str, path: str) -> tuple[int, dict]:
    try:
        with urllib.request.urlopen(base + path, timeout=10) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def http_post(base: str, path: str, body: dict) -> tuple[int, dict]:
    data = json.dumps(body).encode()
    request = urllib.request.Request(
        base + path, data=data, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def _install_handler(blob: bytes, digest: str, filename: str = "Alpha.wsz"):
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == API_URL:
            return json_response(
                {
                    "fetch_skin_by_md5": {
                        "md5": digest,
                        "filename": filename,
                        "average_color": "#123456",
                        "download_url": f"{R2}/skins/{digest}.wsz",
                        "screenshot_url": f"{R2}/screenshots/{digest}.png",
                    }
                }
            )
        assert str(request.url) == f"{R2}/skins/{digest}.wsz"
        return httpx.Response(200, content=blob)

    return handler


def test_museum_search_endpoint_returns_sanitized_items(tmp_path, museum_daemon):
    def handler(request):
        body = json.loads(request.content)
        assert body["variables"] == {"query": "base", "first": 2, "nsfw": False}
        return json_response(
            {"search_classic_skins": [hit(MD5_A, average_color="#aabbcc"), hit(MD5_B, nsfw=True)]}
        )

    base, _skins = museum_daemon(handler)
    status, payload = http_get(base, "/skins/museum?q=base&limit=2")
    assert status == 200
    assert payload["ok"] is True
    assert [item["md5"] for item in payload["items"]] == [MD5_A]  # nsfw dropped
    assert set(payload["items"][0]) == {
        "md5",
        "name",
        "average_color",
        "screenshot_url",
        "installed",
    }
    assert payload["items"][0]["name"] == "Alpha"
    assert payload["items"][0]["installed"] is False


def test_museum_search_endpoint_requires_query(tmp_path, museum_daemon):
    def handler(request):
        raise AssertionError("no network call when q is missing")

    base, _skins = museum_daemon(handler)
    status, payload = http_get(base, "/skins/museum")
    assert status == 400
    assert payload["ok"] is False
    assert "q" in payload["error"]


def test_museum_install_endpoint_by_md5(tmp_path, museum_daemon):
    blob = skin_blob()
    digest = md5_of(blob)
    base, skins = museum_daemon(_install_handler(blob, digest))

    status, payload = http_post(base, "/skins/install", {"md5": digest})
    assert status == 200
    assert payload["ok"] is True
    assert payload["skin"]["id"] == f"wsz:{digest}"
    assert payload["skin"]["source"] == "museum"
    assert (skins.cache_skins_dir / f"{digest}.wsz").read_bytes() == blob

    _, listing = http_get(base, "/skins")
    assert f"wsz:{digest}" in [item["id"] for item in listing["skins"]]


def test_museum_install_endpoint_selects_when_asked(tmp_path, museum_daemon):
    blob = skin_blob()
    digest = md5_of(blob)
    base, skins = museum_daemon(_install_handler(blob, digest))

    status, payload = http_post(base, "/skins/install", {"md5": digest, "select": True})
    assert status == 200
    assert payload["active_skin_id"] == f"wsz:{digest}"
    assert skins.active_skin_id == f"wsz:{digest}"


def test_museum_install_endpoint_by_url(tmp_path, museum_daemon):
    blob = skin_blob()
    digest = md5_of(blob)
    base, _skins = museum_daemon(_install_handler(blob, digest))

    status, payload = http_post(
        base, "/skins/install", {"url": f"https://skins.webamp.org/skin/{digest}/Alpha.wsz"}
    )
    assert status == 200
    assert payload["skin"]["id"] == f"wsz:{digest}"


def test_museum_install_endpoint_error_mapping(tmp_path, museum_daemon):
    impostor = make_wsz({"VisColor.txt": b"0,1,2\n"})

    def handler(request):
        if str(request.url) == API_URL:
            return json_response(
                {
                    "fetch_skin_by_md5": {
                        "md5": MD5_A,
                        "filename": "X.wsz",
                        "download_url": f"{R2}/skins/{MD5_A}.wsz",
                    }
                }
            )
        return httpx.Response(200, content=impostor)

    base, _skins = museum_daemon(handler)

    status, _payload = http_post(base, "/skins/install", {})
    assert status == 400  # neither md5 nor url
    status, _payload = http_post(base, "/skins/install", {"md5": "nope"})
    assert status == 400  # malformed md5, rejected before any network call
    status, _payload = http_post(base, "/skins/install", {"url": "https://evil.example/x.wsz"})
    assert status == 400  # off allow-list
    status, payload = http_post(base, "/skins/install", {"md5": MD5_A})
    assert status == 502  # downloaded, but md5 did not verify
    assert payload["ok"] is False


def test_museum_endpoints_require_wired_client(tmp_path):
    session_manager = SessionManager(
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
    server = create_server(session_manager, port=0, skins=skins)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    host, port = server.server_address[:2]
    base = f"http://{host}:{port}"
    try:
        status, payload = http_get(base, "/skins/museum?q=x")
        assert status == 503
        assert payload["ok"] is False
        status, _payload = http_post(base, "/skins/install", {"md5": MD5_A})
        assert status == 503
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
        session_manager.shutdown()
