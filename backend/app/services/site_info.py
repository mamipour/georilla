"""A project site's title and icon, for showing beside the project's name.

Read from the site's home page through the public-web fetcher, and kept in memory
for a day (an hour when the site could not be read), so the list stays fast and
the site is not asked on every page load. The icon is returned as a data URL:
the browser then never contacts the site itself.
"""
from __future__ import annotations

import base64
import threading
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin

from backend.app.adapters import fetch as fetch_adapter
from backend.app.adapters.fetch import FetchError
from backend.app.config import settings

_OK_FOR = 24 * 3600
_FAILED_FOR = 3600
_HTML = ("text/html", "application/xhtml+xml")
_HEAD_BYTES = 512_000
_ICON_BYTES = 100_000
_IMAGES = (
    "image/png", "image/x-icon", "image/vnd.microsoft.icon", "image/svg+xml",
    "image/jpeg", "image/gif", "image/webp",
)


@dataclass(frozen=True)
class SiteInfo:
    title: str | None
    icon: str | None


_cache: dict[str, tuple[float, SiteInfo]] = {}
_lock = threading.Lock()


def home_url(website: str) -> str:
    url = website.strip()
    return url if "://" in url else f"https://{url}"


class _Head(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: list[str] = []
        self.site_name = ""
        self.icons: list[tuple[str, str]] = []  # (rel, href)
        self._in_title = False
        self._done = False

    def handle_starttag(self, tag, attrs):
        if self._done:
            return
        values = {name: (value or "") for name, value in attrs}
        if tag == "title":
            self._in_title = True
        elif tag == "link" and "icon" in values.get("rel", "").lower().split() and values.get("href"):
            self.icons.append((values["rel"].lower(), values["href"]))
        elif tag == "meta" and values.get("property", "").lower() == "og:site_name":
            self.site_name = values.get("content", "").strip()
        elif tag == "body":
            self._done = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title and not self._done:
            self.title.append(data)


def _icon_candidates(page_url: str, head: _Head) -> list[str]:
    # A plain "icon" before "apple-touch-icon": smaller, and drawn for small sizes.
    ranked = sorted(head.icons, key=lambda icon: "apple" in icon[0])
    urls = [urljoin(page_url, href) for _, href in ranked if not href.startswith("data:")]
    urls.append(urljoin(page_url, "/favicon.ico"))
    return list(dict.fromkeys(urls))


def _read(website: str) -> SiteInfo:
    url = home_url(website)
    try:
        page = fetch_adapter.fetch_raw(url, allowed_types=_HTML, accept="text/html", max_bytes=_HEAD_BYTES)
    except FetchError:
        page = None
    head = _Head()
    if page is not None:
        head.feed(page.body.decode(page.encoding or "utf-8", errors="replace"))
        head.close()
    title = " ".join("".join(head.title).split()) or head.site_name or None
    icon = None
    for candidate in _icon_candidates(page.final_url if page else url, head):
        try:
            image = fetch_adapter.fetch_raw(candidate, allowed_types=_IMAGES, accept="image/*", max_bytes=_ICON_BYTES)
        except FetchError:
            continue
        if image.body:
            icon = f"data:{image.content_type};base64,{base64.b64encode(image.body).decode()}"
            break
    return SiteInfo(title=title[:200] if title else None, icon=icon)


def site_info(website: str) -> SiteInfo:
    # The fixture stack and the tests never reach the internet.
    if settings.fixture_mode:
        return SiteInfo(title=None, icon=None)
    key = home_url(website)
    now = time.monotonic()
    with _lock:
        cached = _cache.get(key)
    if cached and cached[0] > now:
        return cached[1]
    info = _read(website)
    found = info.title is not None or info.icon is not None
    with _lock:
        _cache[key] = (now + (_OK_FOR if found else _FAILED_FOR), info)
    return info
