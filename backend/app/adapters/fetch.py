"""Fetching a public web page, or a PDF, for the open_page tool and for search results.

The URL comes from the model, which read it in untrusted content, so the fetch
must not be usable to reach anything but the public web:

- http and https only, on their default ports;
- the host is resolved first, every resolved address must be public, and the
  connection is made to that address (so a second DNS answer cannot differ);
- redirects are followed by hand, each hop checked the same way;
- the body is read as a stream and cut off at a size and time limit.
"""
from __future__ import annotations

import io
import ipaddress
import logging
import re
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
_PDF = "application/pdf"
PDF_TEXT_BUDGET = 60_000        # characters read from a PDF, starting at the page its address names

logging.getLogger("pypdf").setLevel(logging.ERROR)      # it warns about every oddity in a file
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
    return _page(url, got)


def fetch_document(
    url: str, *, resolve: Resolver = _resolve, transport: httpx.BaseTransport | None = None,
) -> Page:
    """A web page as fetch_page reads it, or the text of a PDF.

    Real engines read PDFs, and their searches list many. An address ending in "#page=12"
    is read from that page on, which is how a search points into a long document.
    """
    got = fetch_raw(
        url, allowed_types=(*_ALLOWED_TYPES, _PDF), accept="text/html,application/pdf;q=0.9,text/plain;q=0.8",
        max_bytes=max(settings.fetch_max_bytes, settings.fetch_pdf_max_bytes), resolve=resolve, transport=transport,
    )
    if got.content_type != _PDF:
        if len(got.body) > settings.fetch_max_bytes:
            raise FetchError("too_large")
        return _page(url, got)
    hint = re.search(r"(?:^|&)page=(\d{1,5})(?:&|$)", urlsplit(url).fragment)
    title, text = pdf_to_text(got.body, int(hint.group(1)) if hint else 1)
    return Page(url=url, final_url=got.final_url, title=title, text=text)


def _page(url: str, got: Fetched) -> Page:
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


# ── PDF to text ───────────────────────────────────────────────────────────────

_FILE_NAME = re.compile(r"^microsoft word|\.(docx?|pdf|indd|pptx?|pages|qxd)$", re.IGNORECASE)


def _reflow(text: str) -> str:
    """One line per paragraph: a PDF breaks lines where the page was narrow, not where a thought ends."""
    paragraphs = []
    for block in re.split(r"\n\s*\n", text):
        block = re.sub(r"(\w)-\n(\w)", r"\1\2", block)        # a word split across two lines
        line = " ".join(block.split())
        if line:
            paragraphs.append(line)
    return "\n".join(paragraphs)


def pdf_to_text(body: bytes, start_page: int = 1) -> tuple[str, str]:
    """Return (title, text) of a PDF, read from `start_page` until the budget or the time is spent."""
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(body))
        if reader.is_encrypted and not reader.decrypt(""):
            raise FetchError("unreadable_pdf", "encrypted")
        count = len(reader.pages)
        first = start_page - 1 if 1 <= start_page <= count else 0
        deadline = time.monotonic() + settings.fetch_timeout_seconds
        parts: list[str] = []
        size = 0
        for index in range(first, count):
            text = _reflow(reader.pages[index].extract_text() or "")
            if text:
                parts.append(text)
                size += len(text)
            if size >= PDF_TEXT_BUDGET or time.monotonic() > deadline:
                break
        title = " ".join(str((reader.metadata.title if reader.metadata else "") or "").split())
    except FetchError:
        raise
    except Exception as exc:  # a damaged file fails in many ways, none of them worth telling apart
        raise FetchError("unreadable_pdf", type(exc).__name__) from exc
    text = "\n".join(parts)
    if not title or _FILE_NAME.search(title):
        title = text.split("\n", 1)[0][:120]        # the file's own name says less than its first line
    return title, text
