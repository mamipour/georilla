"""Fetching a public web page for the open_page tool.

The URL comes from the model, which read it in untrusted content, so the fetch
must not be usable to reach anything but the public web:

- http and https only, on their default ports;
- the host is resolved first, every resolved address must be public, and the
  connection is made to that address (so a second DNS answer cannot differ);
- redirects are followed by hand, each hop checked the same way;
- the body is read as a stream and cut off at a size and time limit.
"""
from __future__ import annotations

import ipaddress
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

from backend.app.config import settings

MAX_REDIRECTS = 5
_ALLOWED_TYPES = ("text/html", "application/xhtml+xml", "text/plain")
_USER_AGENT = "GeoRilla-research-fetcher/1.0"


class FetchError(Exception):
    """The page could not be fetched. `reason` is a short machine-readable word."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(detail or reason)
        self.reason = reason


@dataclass
class Page:
    url: str            # the URL that was asked for
    final_url: str      # after redirects
    title: str
    text: str


Resolver = Callable[[str, int], list[str]]


def _resolve(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise FetchError("dns_failed", str(exc)) from exc
    return [info[4][0] for info in infos]


def _public_address(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def _checked_target(url: str, resolve: Resolver) -> tuple[str, str, str]:
    """Return (address, host, scheme) for a URL that may be fetched, or raise."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise FetchError("scheme_not_allowed", parts.scheme)
    if parts.username or parts.password:
        raise FetchError("credentials_in_url")
    host = parts.hostname or ""
    if not host:
        raise FetchError("no_host")
    default_port = 443 if parts.scheme == "https" else 80
    try:
        port = parts.port or default_port
    except ValueError as exc:
        raise FetchError("bad_port") from exc
    if port != default_port:
        raise FetchError("port_not_allowed", str(port))
    addresses = resolve(host, port)
    if not addresses:
        raise FetchError("dns_failed")
    if not all(_public_address(address) for address in addresses):
        raise FetchError("address_not_public", host)
    return addresses[0], host, parts.scheme


@dataclass
class Fetched:
    final_url: str
    content_type: str
    body: bytes
    encoding: str | None


def fetch_raw(
    url: str, *, allowed_types: tuple[str, ...], accept: str, max_bytes: int | None = None,
    resolve: Resolver = _resolve, transport: httpx.BaseTransport | None = None,
) -> Fetched:
    """GET a public URL under the rules above and return its body, if its type is allowed."""
    deadline = time.monotonic() + settings.fetch_timeout_seconds
    limit = max_bytes or settings.fetch_max_bytes
    current = url.strip()
    with httpx.Client(transport=transport, follow_redirects=False, timeout=settings.fetch_timeout_seconds) as client:
        for _ in range(MAX_REDIRECTS + 1):
            address, host, scheme = _checked_target(current, resolve)
            parts = urlsplit(current)
            literal = f"[{address}]" if ":" in address else address
            target = f"{scheme}://{literal}{parts.path or '/'}" + (f"?{parts.query}" if parts.query else "")
            request = client.build_request(
                "GET", target,
                headers={"Host": host, "User-Agent": _USER_AGENT, "Accept": accept},
                extensions={"sni_hostname": host},
            )
            try:
                response = client.send(request, stream=True)
            except httpx.HTTPError as exc:
                raise FetchError("unreachable", type(exc).__name__) from exc
            try:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("location")
                    if not location:
                        raise FetchError("bad_redirect")
                    current = urljoin(current, location)
                    continue
                if response.status_code != 200:
                    raise FetchError("http_status", str(response.status_code))
                content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                if content_type not in allowed_types:
                    raise FetchError("not_a_text_page", content_type)
                body = _read_limited(response, deadline, limit)
                return Fetched(current, content_type, body, response.encoding)
            finally:
                response.close()
    raise FetchError("too_many_redirects")


def fetch_page(
    url: str, *, resolve: Resolver = _resolve, transport: httpx.BaseTransport | None = None,
) -> Page:
    got = fetch_raw(
        url, allowed_types=_ALLOWED_TYPES, accept="text/html,text/plain;q=0.9", resolve=resolve, transport=transport,
    )
    raw = got.body.decode(got.encoding or "utf-8", errors="replace")
    if got.content_type == "text/plain":
        return Page(url=url, final_url=got.final_url, title="", text=raw.strip())
    title, text = html_to_text(raw)
    return Page(url=url, final_url=got.final_url, title=title, text=text)


def _read_limited(response: httpx.Response, deadline: float, limit: int) -> bytes:
    chunks: list[bytes] = []
    size = 0
    try:
        for chunk in response.iter_bytes():
            size += len(chunk)
            if size > limit:
                raise FetchError("too_large")
            if time.monotonic() > deadline:
                raise FetchError("timeout")
            chunks.append(chunk)
    except httpx.HTTPError as exc:
        raise FetchError("unreachable", type(exc).__name__) from exc
    return b"".join(chunks)


# ── HTML to text ──────────────────────────────────────────────────────────────

_SKIP = frozenset({"script", "style", "noscript", "template", "svg", "head", "iframe", "nav", "footer", "form"})
_BLOCK = frozenset({
    "p", "div", "section", "article", "main", "header", "li", "ul", "ol", "tr", "table", "br",
    "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "dt", "dd",
})


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title_parts: list[str] = []
        self._skip_depth = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        if tag in _SKIP and tag != "head":
            self._skip_depth += 1
        elif tag in _BLOCK:
            self.parts.append("\n")
        if tag in ("h1", "h2", "h3"):
            self.parts.append("#" * int(tag[1]) + " ")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag in _SKIP and tag != "head":
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title_parts.append(data)
        elif self._skip_depth == 0:
            self.parts.append(data)


def html_to_text(html: str) -> tuple[str, str]:
    """Return (title, readable text) from an HTML document."""
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    lines = [" ".join(line.split()) for line in "".join(parser.parts).splitlines()]
    text = "\n".join(line for line in lines if line)
    return " ".join("".join(parser.title_parts).split()), text
