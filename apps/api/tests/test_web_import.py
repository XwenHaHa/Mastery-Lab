from datetime import datetime, timezone

import pytest

from app.services.web_fetcher import (
    FetchResponse,
    WebImportError,
    _resolve_public_ips,
    fetch_url,
)
from app.services.web_parser import parse_web_html


def test_rejects_non_http_and_private_addresses_before_connecting(monkeypatch):
    def no_dns(*args, **kwargs):
        raise AssertionError("DNS must not run for literal private addresses")

    monkeypatch.setattr("app.services.web_fetcher.socket.getaddrinfo", no_dns)
    for url in ("file:///C:/secret.txt", "ftp://example.com/a", "http://127.0.0.1/", "http://[::1]/", "http://169.254.169.254/latest/meta-data/"):
        with pytest.raises(WebImportError):
            fetch_url(url)


def test_dns_resolution_rejects_private_or_mixed_answers(monkeypatch):
    answers = [(None, None, None, None, ("93.184.216.34", 80)), (None, None, None, None, ("10.0.0.8", 80))]
    monkeypatch.setattr("app.services.web_fetcher.socket.getaddrinfo", lambda *args, **kwargs: answers)
    with pytest.raises(WebImportError, match="公网"):
        _resolve_public_ips("docs.example", 80)


def test_redirect_revalidates_destination_before_opening_connection():
    dns_calls = []
    requests = []

    def resolver(host, port):
        dns_calls.append((host, port))
        return ["93.184.216.34"] if host == "public.example" else ["127.0.0.1"]

    def request_once(url, ip, timeout, max_bytes):
        requests.append((url, ip))
        return FetchResponse(302, {"location": "http://localhost/admin"}, b"", url)

    with pytest.raises(WebImportError):
        fetch_url("https://public.example/article", resolver=resolver, request_once=request_once)
    assert dns_calls == [("public.example", 443), ("localhost", 80)]
    assert requests == [("https://public.example/article", "93.184.216.34")]


def test_redirect_requests_connect_to_the_prevalidated_ip():
    connects = []
    hops = iter([
        FetchResponse(302, {"Location": "https://other.example/final"}, b"", "https://first.example/start"),
        FetchResponse(200, {"Content-Type": "text/html; charset=utf-8"}, b"<html>ok</html>", "https://other.example/final"),
    ])

    def resolver(host, port):
        return {"first.example": ["93.184.216.34"], "other.example": ["1.1.1.1"]}[host]

    def request_once(url, ip, timeout, max_bytes):
        connects.append((url, ip))
        return next(hops)

    response = fetch_url("https://first.example/start", resolver=resolver, request_once=request_once)
    assert response.status_code == 200
    assert connects == [
        ("https://first.example/start", "93.184.216.34"),
        ("https://other.example/final", "1.1.1.1"),
    ]


def test_parser_keeps_semantic_blocks_tables_links_images_and_page_metadata():
    html = """<!doctype html><html lang='zh-CN'><head><title>HTTP 教程</title>
      <meta name='description' content='介绍 HTTP 请求'><script>alert('xss')</script></head><body>
      <nav>不要导入导航</nav><main><h1>HTTP 教程</h1><p>请求 <a href='/guide'>指南</a></p>
      <h2>请求方法</h2><ul><li>GET</li><li>POST</li></ul>
      <pre><code class='language-python'>print('hello')</code></pre>
      <blockquote><p>保留引用文字</p></blockquote><img src='/diagram.png' alt='请求流程'>
      <table><tr><th>方法</th><th>安全</th></tr><tr><td>GET</td><td>是</td></tr></table>
      <p>公式 <math><mi>x</mi><mo>=</mo><mn>1</mn></math></p></main><footer>不要导入页脚</footer></body></html>"""
    result = parse_web_html(
        html,
        original_url="https://docs.example/start",
        final_url="https://docs.example/start",
        fetched_at=datetime(2026, 11, 30, tzinfo=timezone.utc).isoformat(),
        status_code=200,
        encoding="utf-8",
        image_fetcher=lambda url: ("image/png", b"\x89PNG\r\n\x1a\n" + b"0" * 40),
    )
    source = result.source_document
    assert source["parser_version"] == "web-v1"
    assert source["original_url"] == "https://docs.example/start"
    blocks = source["blocks"]
    assert [block["content_type"] for block in blocks] == ["heading", "paragraph", "heading", "list_item", "list_item", "code_block", "quote", "paragraph", "table", "paragraph"]
    assert "不要导入导航" not in " ".join(block["content"].get("text", "") for block in blocks)
    assert "alert('xss')" not in " ".join(block["content"].get("text", "") for block in blocks)
    assert blocks[1]["content"]["runs"][1]["href"] == "https://docs.example/guide"
    assert blocks[5]["metadata"]["language"] == "python"
    assert blocks[8]["content"]["cells"][0]["blocks"][0]["content"]["text"] == "方法"
    assert blocks[7]["content"]["runs"][0]["image_key"]
    assert "不要导入页脚" not in " ".join(point.text for chapter in result.chapters for point in chapter.points)


def test_parser_rejects_pages_without_meaningful_body():
    with pytest.raises(WebImportError, match="正文"):
        parse_web_html(
            "<html><head><title>Only title</title></head><body><nav>menu</nav><script>code</script></body></html>",
            original_url="https://docs.example/empty",
            final_url="https://docs.example/empty",
            fetched_at="2026-11-30T00:00:00+00:00",
            status_code=200,
            encoding="utf-8",
        )


def test_web_import_api_creates_draft_and_keeps_source_context(client, monkeypatch):
    import base64
    from app.db import SessionLocal
    from app.db.models import Course, KnowledgePoint
    from app.services.source_document import source_context
    from app.services.web_fetcher import FetchResponse

    html = b"<html lang='en'><head><title>Functions Guide</title><meta name='description' content='Python functions'></head><body><main><h1>Functions Guide</h1><h2>Define a function</h2><p>Use <code>def</code> to define a reusable function.</p><pre><code class='language-python'>def add(a, b):\n    return a + b</code></pre></main></body></html>"
    monkeypatch.setattr("app.api.v1.courses.fetch_url", lambda url: FetchResponse(200, {"content-type": "text/html; charset=utf-8"}, html, "https://docs.example/final"))
    response = client.post("/api/v1/courses/import-url", json={"url": "https://docs.example/start"})
    assert response.status_code == 201, response.text
    draft = response.json()["data"]
    assert draft["status"] == "draft"
    assert draft["sourceType"] == "web"
    assert draft["title"] == "Functions Guide"
    preview = client.get(f"/api/v1/courses/{draft['id']}/source-document").json()["data"]
    assert preview["originalUrl"] == "https://docs.example/start"
    assert preview["finalUrl"] == "https://docs.example/final"
    assert preview["fetchedAt"]
    assert any(block["content_type"] == "code_block" for block in preview["blocks"])
    with SessionLocal() as db:
        course = db.get(Course, draft["id"])
        point = db.query(KnowledgePoint).filter_by(chapter_id=course.chapters[0].id).order_by(KnowledgePoint.id.desc()).first()
        assert "Use def to define" in point.content
        assert "https://docs.example/final" in source_context(course, point)
        assert "https://docs.example/start" in source_context(course, point)
    confirmed = client.post(f"/api/v1/courses/{draft['id']}/confirm")
    assert confirmed.status_code == 200
    assert confirmed.json()["data"]["status"] == "active"


def test_web_import_api_rejects_unsafe_url_before_network(client):
    for url in ("file:///etc/passwd", "http://127.0.0.1/", "http://10.0.0.2/"):
        response = client.post("/api/v1/courses/import-url", json={"url": url})
        assert response.status_code == 422, response.text


def test_fetcher_rejects_http_error_non_html_and_excessive_redirects():
    cases = [
        (FetchResponse(404, {}, b"", "https://public.example/missing"), "404"),
        (FetchResponse(403, {}, b"", "https://public.example/blocked"), "\u767b\u5f55"),
        (FetchResponse(200, {"content-type": "application/pdf"}, b"%PDF", "https://public.example/file"), "\u5185\u5bb9\u7c7b\u578b"),
    ]
    for response, message in cases:
        with pytest.raises(WebImportError, match=message):
            fetch_url("https://public.example/start", resolver=lambda host, port: ["93.184.216.34"], request_once=lambda *args: response)
    with pytest.raises(WebImportError, match="重定向"):
        fetch_url("https://public.example/start", resolver=lambda host, port: ["93.184.216.34"], request_once=lambda url, *args: FetchResponse(302, {"location": "/again"}, b"", url), max_redirects=1)


def test_image_fetcher_uses_content_type_allowlist_and_magic_bytes(monkeypatch):
    from app.services import web_fetcher

    monkeypatch.setattr(web_fetcher, "fetch_url", lambda *args, **kwargs: FetchResponse(200, {"content-type": "image/png"}, b"not png", "https://img.example/a.png"))
    with pytest.raises(WebImportError, match="格式"):
        web_fetcher.fetch_image("https://img.example/a.png")


def test_fetcher_normalizes_dns_timeout_and_response_size_failures(monkeypatch):
    from app.services import web_fetcher

    monkeypatch.setattr(web_fetcher.socket, "getaddrinfo", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("dns unavailable")))
    with pytest.raises(WebImportError, match="\u57df\u540d\u89e3\u6790\u5931\u8d25"):
        web_fetcher._resolve_public_ips("docs.example", 443)

    class TimeoutSocket:
        def settimeout(self, value):
            pass

        def connect(self, address):
            raise TimeoutError("timed out")

        def close(self):
            pass

    monkeypatch.setattr(web_fetcher.socket, "socket", lambda *args, **kwargs: TimeoutSocket())
    with pytest.raises(WebImportError, match="\u8d85\u65f6"):
        web_fetcher._request_pinned("http://docs.example/", "93.184.216.34", 1, 10)

    class FakeResponse:
        status = 200

        def __init__(self, sock):
            pass

        def begin(self):
            pass

        def getheaders(self):
            return [("Content-Length", "11")]

    monkeypatch.setattr(web_fetcher, "HTTPResponse", FakeResponse)
    monkeypatch.setattr(web_fetcher.socket, "socket", lambda *args, **kwargs: type("Socket", (), {
        "settimeout": lambda self, value: None,
        "connect": lambda self, address: None,
        "sendall": lambda self, value: None,
        "close": lambda self: None,
    })())
    with pytest.raises(WebImportError, match="\u8d85\u8fc7"):
        web_fetcher._request_pinned("http://docs.example/", "93.184.216.34", 1, 10)


def test_image_fetcher_rejects_private_network_destinations(monkeypatch):
    from app.services.web_fetcher import fetch_image

    def no_dns(*args, **kwargs):
        raise AssertionError("private image URLs must be rejected before DNS")

    monkeypatch.setattr("app.services.web_fetcher.socket.getaddrinfo", no_dns)
    with pytest.raises(WebImportError):
        fetch_image("http://127.0.0.1/private.png")


def test_repeated_url_has_stable_source_document_identity():
    html = "<html><head><title>Repeat</title></head><body><main><p>Same page</p></main></body></html>"
    parsed = [parse_web_html(
        html,
        original_url="https://docs.example/repeat",
        final_url="https://docs.example/repeat",
        fetched_at="2026-12-01T00:00:00+00:00",
        status_code=200,
    ) for _ in range(2)]
    assert parsed[0].source_document["document_id"] == parsed[1].source_document["document_id"]


def test_parser_rejects_login_form_and_excessively_nested_html():
    with pytest.raises(WebImportError, match="登录"):
        parse_web_html("<html><body><form><input type='password'></form></body></html>", original_url="https://docs.example/login", final_url="https://docs.example/login", fetched_at="x", status_code=200)
    nested = "<div>" * 140 + "text" + "</div>" * 140
    with pytest.raises(WebImportError, match="解析上限"):
        parse_web_html(nested, original_url="https://docs.example/deep", final_url="https://docs.example/deep", fetched_at="x", status_code=200)
