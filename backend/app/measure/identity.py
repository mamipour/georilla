"""Deciding whether a URL or a piece of text belongs to the project."""
from __future__ import annotations

import re
from urllib.parse import urlsplit, urlunsplit


def host_of(url: str) -> str:
    """Lower-case host without a leading ``www.``. Accepts bare domains."""
    candidate = url.strip()
    if "://" not in candidate:
        candidate = "//" + candidate
    return (urlsplit(candidate).hostname or "").lower().removeprefix("www.")


def host_matches(host: str, domain: str) -> bool:
    """Exact host or a subdomain: ex.com matches docs.ex.com, not notex.com."""
    domain = host_of(domain)
    return bool(domain) and (host == domain or host.endswith("." + domain))


def is_project_url(url: str, domains: list[str]) -> bool:
    host = host_of(url)
    return bool(host) and any(host_matches(host, domain) for domain in domains)


def normalize_url(url: str) -> str:
    """Scheme and host lower-cased, no fragment, no trailing slash on the path."""
    parts = urlsplit(url.strip())
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, parts.query, ""))


def normalize_query(query: str) -> str:
    return " ".join(query.lower().split())


def mentions(text: str, names: list[str]) -> bool:
    """Whole-word, case-insensitive match of any brand name or alias."""
    for name in names:
        name = name.strip()
        if name and re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", text, re.IGNORECASE):
            return True
    return False
