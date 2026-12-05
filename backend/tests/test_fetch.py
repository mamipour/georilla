import httpx
import pytest

from backend.app.adapters.fetch import FetchError, fetch_page, html_to_text

PUBLIC = "93.184.216.34"


def _resolver(table):
    return lambda host, port: table[host]


def _transport(handler):
    return httpx.MockTransport(handler)


def test_fetches_a_public_page_and_connects_to_the_resolved_address():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["host"] = request.headers["host"]
        seen["sni"] = request.extensions.get("sni_hostname")
        return httpx.Response(
            200, headers={"content-type": "text/html; charset=utf-8"},
            content=b"<html><head><title>Pricing</title><style>x{}</style></head>"
                    b"<body><nav>menu</nav><h1>Plans</h1><p>Starter is $9.</p><script>bad()</script></body></html>",
        )

    page = fetch_page(
        "https://example.com/pricing?a=1", resolve=_resolver({"example.com": [PUBLIC]}), transport=_transport(handler),
    )
    assert seen == {"url": f"https://{PUBLIC}/pricing?a=1", "host": "example.com", "sni": "example.com"}
    assert page.title == "Pricing"
    assert page.text == "# Plans\nStarter is $9."


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.5", "192.168.1.1", "172.16.0.1", "169.254.169.254", "100.64.0.1",
    "0.0.0.0", "::1", "fe80::1", "fc00::1", "::ffff:127.0.0.1", "224.0.0.1",
])
def test_refuses_addresses_that_are_not_public(address):
    def handler(request):
        raise AssertionError("must not connect")

    with pytest.raises(FetchError) as error:
        fetch_page("http://internal.example/", resolve=_resolver({"internal.example": [address]}), transport=_transport(handler))
    assert error.value.reason == "address_not_public"


def test_refuses_a_host_with_any_private_address():
    with pytest.raises(FetchError) as error:
        fetch_page(
            "http://mixed.example/", resolve=_resolver({"mixed.example": [PUBLIC, "10.0.0.1"]}),
            transport=_transport(lambda request: httpx.Response(200)),
        )
    assert error.value.reason == "address_not_public"


@pytest.mark.parametrize("url, reason", [
    ("ftp://example.com/x", "scheme_not_allowed"),
    ("file:///etc/passwd", "scheme_not_allowed"),
    ("http://example.com:8080/", "port_not_allowed"),
    ("https://user:pw@example.com/", "credentials_in_url"),
    ("http:///nohost", "no_host"),
])
def test_refuses_unsafe_urls(url, reason):
    with pytest.raises(FetchError) as error:
        fetch_page(url, resolve=_resolver({"example.com": [PUBLIC]}), transport=_transport(lambda r: httpx.Response(200)))
    assert error.value.reason == reason


def test_a_redirect_to_a_private_host_is_refused():
    def handler(request):
        return httpx.Response(302, headers={"location": "http://metadata.internal/latest"})

    table = {"example.com": [PUBLIC], "metadata.internal": ["169.254.169.254"]}
    with pytest.raises(FetchError) as error:
        fetch_page("https://example.com/", resolve=_resolver(table), transport=_transport(handler))
    assert error.value.reason == "address_not_public"


def test_follows_a_public_redirect_and_stops_after_too_many():
    def handler(request):
        if request.url.path == "/start":
            return httpx.Response(301, headers={"location": "/end"})
        if request.url.path == "/end":
            return httpx.Response(200, headers={"content-type": "text/plain"}, content=b"done")
        return httpx.Response(302, headers={"location": "/loop"})

    resolve = _resolver({"example.com": [PUBLIC]})
    page = fetch_page("https://example.com/start", resolve=resolve, transport=_transport(handler))
    assert page.final_url == "https://example.com/end" and page.text == "done"
    with pytest.raises(FetchError) as error:
        fetch_page("https://example.com/loop", resolve=resolve, transport=_transport(handler))
    assert error.value.reason == "too_many_redirects"


def test_refuses_large_bodies_wrong_types_and_error_statuses(monkeypatch):
    from backend.app.config import settings

    monkeypatch.setattr(settings, "fetch_max_bytes", 100)
    resolve = _resolver({"example.com": [PUBLIC]})
    cases = [
        (httpx.Response(200, headers={"content-type": "text/html"}, content=b"x" * 500), "too_large"),
        (httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF"), "not_a_text_page"),
        (httpx.Response(404, headers={"content-type": "text/html"}, content=b"nope"), "http_status"),
    ]
    for response, reason in cases:
        with pytest.raises(FetchError) as error:
            fetch_page("https://example.com/", resolve=resolve, transport=_transport(lambda request, r=response: r))
        assert error.value.reason == reason


def test_html_to_text_drops_scripts_and_keeps_structure():
    title, text = html_to_text(
        "<title> A  page </title><body><h2>Why</h2><ul><li>One</li><li>Two &amp; three</li></ul>"
        "<footer>legal</footer><p>End.</p></body>"
    )
    assert title == "A page"
    assert text == "## Why\nOne\nTwo & three\nEnd."
