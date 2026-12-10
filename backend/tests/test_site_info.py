import base64

import pytest

from backend.app.adapters import fetch as fetch_adapter
from backend.app.adapters.fetch import Fetched, FetchError
from backend.app.config import settings
from backend.app.services import site_info
from backend.tests.helpers import Workspace

PNG = b"\x89PNG\r\n\x1a\nfake"
# The real reader; every other test file runs with a stub in its place.
READ = site_info._read


@pytest.fixture(autouse=True)
def _live(monkeypatch):
    monkeypatch.setattr(settings, "fixture_mode", False)
    monkeypatch.setattr(site_info, "_read", READ)
    site_info._cache.clear()
    yield
    site_info._cache.clear()


def _serve(monkeypatch, pages: dict[str, tuple[str, bytes]]) -> list[str]:
    asked: list[str] = []

    def fake(url, *, allowed_types, accept, max_bytes=None, **_):
        asked.append(url)
        if url not in pages:
            raise FetchError("http_status", "404")
        kind, body = pages[url]
        if kind not in allowed_types:
            raise FetchError("not_a_text_page", kind)
        return Fetched(url, kind, body, "utf-8")

    monkeypatch.setattr(fetch_adapter, "fetch_raw", fake)
    return asked


def test_reads_the_title_and_the_declared_icon(monkeypatch):
    _serve(monkeypatch, {
        "https://acme.com": ("text/html", b"<html><head><title> Acme \n Shop </title>"
                                          b"<link rel='apple-touch-icon' href='/big.png'>"
                                          b"<link rel='shortcut icon' href='/i/fav.png'></head><body><title>x</title></body>"),
        "https://acme.com/i/fav.png": ("image/png", PNG),
    })
    info = site_info.site_info("acme.com")
    assert info.title == "Acme Shop"
    assert info.icon == "data:image/png;base64," + base64.b64encode(PNG).decode()


def test_falls_back_to_favicon_ico_and_to_the_site_name(monkeypatch):
    _serve(monkeypatch, {
        "https://acme.com": ("text/html", b"<head><meta property='og:site_name' content='Acme'></head>"),
        "https://acme.com/favicon.ico": ("image/x-icon", b"ico"),
    })
    info = site_info.site_info("https://acme.com")
    assert info.title == "Acme"
    assert info.icon and info.icon.startswith("data:image/x-icon;base64,")


def test_an_unreachable_site_gives_nothing_and_is_not_asked_again(monkeypatch):
    asked = _serve(monkeypatch, {})
    assert site_info.site_info("acme.com") == site_info.SiteInfo(title=None, icon=None)
    count = len(asked)
    site_info.site_info("acme.com")
    assert len(asked) == count


def test_an_icon_that_is_not_an_image_is_skipped(monkeypatch):
    _serve(monkeypatch, {
        "https://acme.com": ("text/html", b"<title>Acme</title><link rel=icon href=/x>"),
        "https://acme.com/x": ("text/html", b"<html>"),
    })
    assert site_info.site_info("acme.com").icon is None


def test_fixture_mode_never_fetches(monkeypatch):
    asked = _serve(monkeypatch, {})
    monkeypatch.setattr(settings, "fixture_mode", True)
    assert site_info.site_info("acme.com").title is None
    assert asked == []


def test_the_endpoint_returns_the_site_of_an_owned_project(client, monkeypatch):
    _serve(monkeypatch, {"https://acme.com": ("text/html", b"<title>Acme</title>")})
    ws = Workspace(client)
    body = client.get(f"/api/v1/projects/{ws.project_id}/site").json()
    assert body == {"title": "Acme", "icon": None}


def test_fetch_raw_refuses_a_type_it_was_not_asked_for():
    import httpx

    transport = httpx.MockTransport(lambda request: httpx.Response(200, headers={"content-type": "text/html"}, content=b"x"))
    with pytest.raises(FetchError):
        fetch_adapter.fetch_raw(
            "https://example.com/favicon.ico", allowed_types=("image/png",), accept="image/*",
            resolve=lambda host, port: ["93.184.216.34"], transport=transport,
        )


def test_a_new_project_without_a_description_takes_the_page_title(client, monkeypatch):
    _serve(monkeypatch, {"https://acme.com": ("text/html", b"<title>Acme: CRM for small teams</title>")})
    made = client.post("/api/v1/projects", json={"name": "Acme", "website_url": "acme.com"}).json()
    assert made["description"] == "Acme: CRM for small teams"
    kept = client.post("/api/v1/projects", json={"name": "Acme 2", "website_url": "acme.com", "description": "Ours"}).json()
    assert kept["description"] == "Ours"
