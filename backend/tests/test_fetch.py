import httpx
import pytest

from backend.app.adapters.fetch import FetchError, fetch_document, fetch_page, html_to_text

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


# ── PDFs ──────────────────────────────────────────────────────────────────────

def make_pdf(pages: list[str], title: str | None = None) -> bytes:
    """A small, valid PDF with one line of text per "\\n" in each page."""
    count = len(pages)
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(count))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {count} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, text in enumerate(pages):
        lines = " ".join(f"({line}) Tj T*" for line in text.split("\n"))
        stream = f"BT /F1 12 Tf 14 TL 72 720 Td {lines} ET"
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {5 + 2 * i} 0 R >>".encode()
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream".encode())
    if title is not None:
        objects.append(f"<< /Title ({title}) >>".encode())
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode() + b"0000000000 65535 f \n"
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    info = f" /Info {len(objects)} 0 R" if title is not None else ""
    return out + f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R{info} >>\nstartxref\n{start}\n%%EOF\n".encode()


def _serve(body: bytes, content_type: str = "application/pdf"):
    return _transport(lambda request: httpx.Response(200, headers={"content-type": content_type}, content=body))


def test_a_pdf_is_read_as_text_from_the_page_its_address_names():
    resolve = _resolver({"example.com": [PUBLIC]})
    pdf = make_pdf(["Cover page of the guide", "Sharing is learned\nby taking turns.", "Kindness grows with practice."], title="A guide to sharing")

    whole = fetch_document("https://example.com/guide.pdf", resolve=resolve, transport=_serve(pdf))
    assert whole.title == "A guide to sharing"
    assert whole.text.startswith("Cover page of the guide") and "Kindness grows with practice." in whole.text
    # Lines the page broke are one paragraph again.
    assert "Sharing is learned by taking turns." in whole.text

    later = fetch_document("https://example.com/guide.pdf#page=2", resolve=resolve, transport=_serve(pdf))
    assert later.text.startswith("Sharing is learned") and "Cover page" not in later.text
    # A page the file does not have means the whole file.
    assert fetch_document("https://example.com/guide.pdf#page=40", resolve=resolve, transport=_serve(pdf)).text == whole.text

    # A title that is only the file's name gives way to the first line.
    named = make_pdf(["Helping siblings share"], title="Microsoft Word - final_v3.docx")
    assert fetch_document("https://example.com/a.pdf", resolve=resolve, transport=_serve(named)).title == "Helping siblings share"
    # The page reader still refuses a PDF: a home page or a page to rewrite is never one.
    with pytest.raises(FetchError) as error:
        fetch_page("https://example.com/guide.pdf", resolve=resolve, transport=_serve(pdf))
    assert error.value.reason == "not_a_text_page"


def test_a_long_pdf_is_read_up_to_a_budget_and_a_broken_one_is_refused(monkeypatch):
    from backend.app.adapters import fetch
    from backend.app.config import settings

    resolve = _resolver({"example.com": [PUBLIC]})
    monkeypatch.setattr(fetch, "PDF_TEXT_BUDGET", 60)
    long = make_pdf([f"Page {n} says a little about taking turns." for n in range(1, 9)])
    read = fetch_document("https://example.com/long.pdf", resolve=resolve, transport=_serve(long))
    assert "Page 2 says" in read.text and "Page 3 says" not in read.text

    for broken in (b"%PDF-1.4\nnot really a pdf", b""):
        with pytest.raises(FetchError) as error:
            fetch_document("https://example.com/x.pdf", resolve=resolve, transport=_serve(broken))
        assert error.value.reason == "unreadable_pdf"

    # A PDF may be larger than a web page, and a web page may not use the PDF's allowance.
    monkeypatch.setattr(settings, "fetch_max_bytes", 300)
    assert len(long) > 300
    assert fetch_document("https://example.com/long.pdf", resolve=resolve, transport=_serve(long)).text
    with pytest.raises(FetchError) as error:
        fetch_document("https://example.com/", resolve=resolve, transport=_serve(b"<p>" + b"x" * 500, "text/html"))
    assert error.value.reason == "too_large"
    monkeypatch.setattr(settings, "fetch_pdf_max_bytes", 400)
    with pytest.raises(FetchError) as error:
        fetch_document("https://example.com/long.pdf", resolve=resolve, transport=_serve(long))
    assert error.value.reason == "too_large"
