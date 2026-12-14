"""Webamp Skin Museum search and install (Phase 2).

Offline by default: nothing in this module touches the network unless
:meth:`MuseumClient.search` or :meth:`MuseumClient.install` is called.
Every request goes to an HTTPS URL on the explicit allow-list
(:data:`ALLOWED_HOSTS`), downloads are capped at 5 MB while streaming,
and a skin is only written to the cache after its MD5 matches the
requested digest.

The museum's GraphQL API (``https://api.webamp.org/graphql``) hands out
download URLs on ``r2.webampskins.org`` — the live CDN behind
``skins.webamp.org``. The handoff's allow-list also named
``mirror.webampskins.org``, which no longer resolves; it stays allowed
for spec fidelity, and ``skins.webamp.org`` page URLs remain a supported
input pattern (their md5 is resolved back through the API).

Installed skins are cached content-addressed as ``<md5>.wsz`` under the
manager's cache skins directory; ``index.json`` beside them records the
museum metadata so a rescan keeps tagging the entry ``source: museum``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from lofi_focus_tui.skins.manager import SkinEntry, SkinError, SkinManager

__all__ = [
    "ALLOWED_HOSTS",
    "API_URL",
    "MAX_DOWNLOAD_BYTES",
    "MuseumClient",
    "MuseumError",
    "MuseumHit",
    "parse_museum_url",
]

API_URL = "https://api.webamp.org/graphql"
ALLOWED_HOSTS = frozenset(
    {
        "api.webamp.org",
        "skins.webamp.org",
        "mirror.webampskins.org",
        "r2.webampskins.org",
    }
)
MAX_DOWNLOAD_BYTES = 5 * 1024 * 1024  # streaming cap per the handoff
MAX_REDIRECTS = 3
INDEX_FILENAME = "index.json"
R2_SKINS_URL = "https://r2.webampskins.org/skins"

MD5_RE = re.compile(r"[0-9a-f]{32}")
_PAGE_URL_RE = re.compile(r"^https://skins\.webamp\.org/skin/([0-9a-f]{32})/[^/]*$")
_FILE_URL_RE = re.compile(
    r"^https://(?:mirror\.webampskins\.org/skins|r2\.webampskins\.org/skins)"
    r"/([0-9a-f]{32})\.wsz$"
)

SEARCH_QUERY = """query SearchClassicSkins($query: String!, $first: Int!, $nsfw: Boolean) {
  search_classic_skins(query: $query, first: $first, nsfw: $nsfw) {
    md5
    filename
    average_color
    download_url
    screenshot_url
    nsfw
  }
}"""

FETCH_QUERY = """query FetchSkinByMd5($md5: String!) {
  fetch_skin_by_md5(md5: $md5) {
    md5
    filename
    average_color
    download_url
    screenshot_url
  }
}"""


class MuseumError(Exception):
    """Raised for disallowed URLs, bad digests, and oversized/mismatched downloads."""


@dataclass(frozen=True)
class MuseumHit:
    """One sanitized museum search result (never exposes the download URL)."""

    md5: str
    name: str
    average_color: str | None
    download_url: str
    screenshot_url: str | None
    installed: bool = False

    def to_json(self) -> dict[str, Any]:
        return {
            "md5": self.md5,
            "name": self.name,
            "average_color": self.average_color,
            "screenshot_url": self.screenshot_url,
            "installed": self.installed,
        }


def parse_museum_url(url: str) -> tuple[str, str | None]:
    """Return ``(md5, direct_download_url_or_None)`` for a museum URL.

    Accepts museum page URLs (``skins.webamp.org/skin/<md5>/<name>.wsz``,
    which must be resolved through the API) and direct file URLs on the
    mirror or the CDN. Anything else raises :class:`MuseumError`.
    """
    text = url.strip()
    page = _PAGE_URL_RE.match(text)
    if page:
        return page.group(1), None
    direct = _FILE_URL_RE.match(text)
    if direct:
        return direct.group(1), text
    raise MuseumError(f"unsupported museum URL: {url!r}")


def _display_name(filename: str, md5: str) -> str:
    stem = Path(filename).stem.strip() if filename else ""
    if not stem or stem.lower() == md5:
        return f"skin-{md5[:8]}"
    return stem


class MuseumClient:
    """Search and install skins from the Webamp Skin Museum.

    The transport is injectable so tests run against ``httpx.MockTransport``
    and never touch the live network; production leaves it ``None``.
    """

    def __init__(
        self,
        manager: SkinManager,
        *,
        transport: httpx.BaseTransport | None = None,
        api_url: str = API_URL,
        allow_nsfw: bool = False,
        timeout: float = 20.0,
    ) -> None:
        _check_endpoint(api_url, "API")
        self._manager = manager
        self._api_url = api_url
        self._allow_nsfw = allow_nsfw
        self._client = httpx.Client(
            transport=transport, timeout=timeout, follow_redirects=False
        )

    # -- lifecycle -----------------------------------------------------------

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "MuseumClient":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # -- search -----------------------------------------------------------------

    def search(self, query: str, limit: int = 20) -> list[MuseumHit]:
        """Search classic skins; NSFW hits are dropped unless explicitly enabled."""
        limit = max(1, min(limit, 100))
        data = self._graphql(
            SEARCH_QUERY,
            {"query": query, "first": limit, "nsfw": None if self._allow_nsfw else False},
        )
        hits: list[MuseumHit] = []
        for item in data.get("search_classic_skins") or []:
            if not isinstance(item, dict):
                continue
            if not self._allow_nsfw and item.get("nsfw"):
                continue  # client-side belt-and-braces over the server filter
            md5 = str(item.get("md5") or "").strip().lower()
            if not MD5_RE.fullmatch(md5):
                continue
            hits.append(
                MuseumHit(
                    md5=md5,
                    name=_display_name(str(item.get("filename") or ""), md5),
                    average_color=item.get("average_color"),
                    download_url=str(item.get("download_url") or ""),
                    screenshot_url=item.get("screenshot_url"),
                    installed=self._is_installed(md5),
                )
            )
        return hits

    # -- install -------------------------------------------------------------------

    def install(self, md5: str) -> SkinEntry:
        """Download, verify, and cache the skin with ``md5``; return its entry.

        A skin already in the cache returns without any network call — the
        museum is reachable only on a genuine cache miss.
        """
        digest = md5.strip().lower()
        if not MD5_RE.fullmatch(digest):
            raise MuseumError(f"invalid skin md5: {md5!r}")
        if (self._manager.cache_skins_dir / f"{digest}.wsz").is_file():
            entry = self._manager.get(f"wsz:{digest}")
            if entry is not None:
                return entry  # offline cache hit
        data = self._graphql(FETCH_QUERY, {"md5": digest})
        item = data.get("fetch_skin_by_md5")
        if not isinstance(item, dict) or not item:
            raise MuseumError(f"skin not found in museum: {md5}")
        url = str(item.get("download_url") or "") or f"{R2_SKINS_URL}/{digest}.wsz"
        payload = self._download(url, digest)
        return self._store(
            digest,
            payload,
            name=_display_name(str(item.get("filename") or ""), digest),
            average_color=item.get("average_color"),
            screenshot_url=item.get("screenshot_url"),
        )

    def install_url(self, url: str) -> SkinEntry:
        """Install from a museum page URL or a direct mirror/CDN file URL."""
        digest, direct = parse_museum_url(url)
        if direct is None:
            return self.install(digest)  # page URL: resolve the file through the API
        payload = self._download(direct, digest)
        return self._store(
            digest,
            payload,
            name=_display_name(Path(urlparse(direct).path).name, digest),
            average_color=None,
            screenshot_url=None,
        )

    # -- internals -------------------------------------------------------------------

    def _store(
        self,
        digest: str,
        payload: bytes,
        *,
        name: str,
        average_color: str | None,
        screenshot_url: str | None,
    ) -> SkinEntry:
        with tempfile.TemporaryDirectory(prefix="lofi-museum-") as tmp:
            staged = Path(tmp) / f"{digest}.wsz"
            staged.write_bytes(payload)
            try:
                self._manager.import_wsz(staged)
            except SkinError as exc:
                raise MuseumError(f"invalid skin archive: {exc}") from exc
        self._update_index(
            digest,
            {"name": name, "average_color": average_color, "screenshot_url": screenshot_url},
        )
        entry = self._manager.get(f"wsz:{digest}")
        if entry is None:  # import_wsz just succeeded; only a race can break this
            raise MuseumError("skin disappeared after import")
        return entry

    def _is_installed(self, md5: str) -> bool:
        for directory in (self._manager.cache_skins_dir, self._manager.config_skins_dir):
            if (directory / f"{md5}.wsz").is_file():
                return True
        return False

    def _update_index(self, digest: str, meta: dict[str, Any]) -> None:
        path = self._manager.cache_skins_dir / INDEX_FILENAME
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            raw = json.loads(path.read_text()) if path.is_file() else {}
            if not isinstance(raw, dict):
                raw = {}
        except (OSError, ValueError):
            raw = {}
        raw[digest] = meta
        temporary = path.with_name(f".{INDEX_FILENAME}.{os.getpid()}.tmp")
        temporary.write_text(json.dumps(raw, indent=2, sort_keys=True))
        os.replace(temporary, path)

    def _graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        try:
            response = self._client.post(
                self._api_url, json={"query": query, "variables": variables}
            )
        except httpx.HTTPError as exc:
            raise MuseumError(f"museum API request failed: {exc}") from exc
        if response.status_code != 200:
            raise MuseumError(f"museum API returned HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise MuseumError("museum API returned invalid JSON") from exc
        if not isinstance(payload, dict):
            raise MuseumError("museum API returned invalid JSON")
        errors = payload.get("errors")
        if errors:
            first = errors[0]
            message = (
                first.get("message", "unknown error")
                if isinstance(first, dict)
                else str(first)
            )
            raise MuseumError(f"museum API error: {message}")
        data = payload.get("data")
        if not isinstance(data, dict):
            raise MuseumError("museum API returned no data")
        return data

    def _download(self, url: str, expected_md5: str) -> bytes:
        """Stream ``url`` under the size cap, re-validating every redirect hop."""
        current = url
        payload = bytearray()
        for _ in range(MAX_REDIRECTS + 1):
            _check_endpoint(current, "download")
            try:
                with self._client.stream("GET", current) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        location = response.headers.get("location")
                        if not location:
                            raise MuseumError("redirect without a Location header")
                        current = urljoin(current, location)
                        continue
                    if response.status_code != 200:
                        raise MuseumError(
                            f"download failed with HTTP {response.status_code}"
                        )
                    for chunk in response.iter_bytes(65536):
                        payload.extend(chunk)
                        if len(payload) > MAX_DOWNLOAD_BYTES:
                            raise MuseumError("download exceeds the 5 MB limit")
                    digest = hashlib.md5(bytes(payload), usedforsecurity=False).hexdigest()
                    if digest != expected_md5:
                        raise MuseumError(
                            f"md5 mismatch: expected {expected_md5}, got {digest}"
                        )
                    return bytes(payload)
            except httpx.HTTPError as exc:
                raise MuseumError(f"download failed: {exc}") from exc
        raise MuseumError("too many redirects")


def _check_endpoint(url: str, what: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or (parsed.hostname or "") not in ALLOWED_HOSTS:
        raise MuseumError(f"refusing non-allow-listed {what.lower()} URL: {url!r}")
