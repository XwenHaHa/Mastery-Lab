from __future__ import annotations

import ipaddress
import socket
import ssl
import time
from dataclasses import dataclass
from http.client import HTTPResponse
from urllib.parse import quote, urljoin, urlsplit

from .web_parser import WebImportError

MAX_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 5
FETCH_TIMEOUT_SECONDS = 12
USER_AGENT = "MasteryLabLocalImporter/1.0 (+public-page-only)"


@dataclass
class FetchResponse:
    status_code: int
    headers: dict[str, str]
    content: bytes
    url: str


def _validate_url(url: str) -> tuple[str, str, int, str]:
    if not isinstance(url, str) or len(url) > 2048 or any(ord(ch) < 33 or ord(ch) == 127 for ch in url):
        raise WebImportError("URL 格式无效或超过 2048 字符")
    try:
        parsed = urlsplit(url)
        scheme = parsed.scheme.lower()
        host = parsed.hostname
        port = parsed.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise WebImportError("URL 格式无效") from exc
    if scheme not in {"http", "https"}:
        raise WebImportError("仅支持 HTTP 或 HTTPS 网页地址")
    if not host or parsed.username is not None or parsed.password is not None:
        raise WebImportError("URL 必须包含公开主机名，且不能包含用户名或密码")
    if port not in (80, 443):
        raise WebImportError("为降低内网访问风险，仅允许 HTTP/HTTPS 默认端口")
    host = host.rstrip(".").encode("idna").decode("ascii").lower()
    request_path = quote(parsed.path or "/", safe="/%:@!$&()*+,;=-._~")
    if parsed.query:
        request_path += "?" + quote(parsed.query, safe="/%:@!$&()*+,;=-._~?=")
    return scheme, host, port, request_path


def _public_ip(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_unspecified)


def _resolve_public_ips(host: str, port: int) -> list[str]:
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not _public_ip(str(literal)):
            raise WebImportError("禁止访问本机、内网或保留 IP 地址")
        return [str(literal)]
    try:
        answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise WebImportError("网页域名解析失败") from exc
    addresses = list(dict.fromkeys(answer[4][0].split("%", 1)[0] for answer in answers))
    if not addresses:
        raise WebImportError("网页域名没有可用地址")
    if any(not _public_ip(address) for address in addresses):
        raise WebImportError("网页域名解析到非公网地址，已拒绝连接")
    return addresses


def _request_pinned(url: str, address: str, timeout: float, max_bytes: int) -> FetchResponse:
    scheme, host, port, request_path = _validate_url(url)
    ip = ipaddress.ip_address(address)
    family = socket.AF_INET6 if ip.version == 6 else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        destination = (address, port, 0, 0) if family == socket.AF_INET6 else (address, port)
        sock.connect(destination)
        if scheme == "https":
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
            sock.settimeout(timeout)
        host_header = f"[{host}]" if ":" in host else host
        if port != (443 if scheme == "https" else 80):
            host_header += f":{port}"
        request = (
            f"GET {request_path} HTTP/1.1\r\nHost: {host_header}\r\n"
            f"User-Agent: {USER_AGENT}\r\nAccept: text/html,application/xhtml+xml;q=0.9\r\n"
            f"Accept-Encoding: identity\r\nConnection: close\r\n\r\n"
        ).encode("ascii")
        sock.sendall(request)
        response = HTTPResponse(sock)
        response.begin()
        headers = {key.lower(): value for key, value in response.getheaders()}
        content_length = headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > max_bytes:
                    raise WebImportError("网页响应超过 5 MB 上限")
            except ValueError:
                raise WebImportError("网页响应长度无效")
        body = response.read(max_bytes + 1)
        if len(body) > max_bytes:
            raise WebImportError("网页响应超过 5 MB 上限")
        return FetchResponse(response.status, headers, body, url)
    except WebImportError:
        raise
    except (OSError, ssl.SSLError, TimeoutError) as exc:
        raise WebImportError("网页连接失败或请求超时") from exc
    finally:
        sock.close()


def fetch_url(
    url: str,
    *,
    resolver=_resolve_public_ips,
    request_once=_request_pinned,
    timeout: float = FETCH_TIMEOUT_SECONDS,
    max_bytes: int = MAX_RESPONSE_BYTES,
    max_redirects: int = MAX_REDIRECTS,
    expected_content_types: set[str] | None = None,
) -> FetchResponse:
    current = url
    deadline = time.monotonic() + timeout
    for redirect in range(max_redirects + 1):
        scheme, host, port, _ = _validate_url(current)
        addresses = resolver(host, port)
        if not addresses or any(not _public_ip(address) for address in addresses):
            raise WebImportError("网页域名解析到非公网地址，已拒绝连接")
        response = request_once(current, addresses[0], max(0.1, deadline - time.monotonic()), max_bytes)
        if response.status_code in {301, 302, 303, 307, 308}:
            headers = {key.lower(): value for key, value in response.headers.items()}
            location = headers.get("location")
            if not location:
                raise WebImportError("网页重定向响应缺少目标地址")
            if redirect >= max_redirects:
                raise WebImportError("网页重定向次数超过限制")
            current = urljoin(current, location)
            continue
        if response.status_code in (401, 403):
            raise WebImportError("网页需要登录或拒绝访问；不会尝试绕过访问限制", status_code=response.status_code)
        if response.status_code == 404:
            raise WebImportError("网页不存在（404）", status_code=404)
        if not 200 <= response.status_code < 300:
            raise WebImportError(f"网页服务器返回 HTTP {response.status_code}", status_code=response.status_code)
        headers = {key.lower(): value for key, value in response.headers.items()}
        content_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
        allowed_types = expected_content_types or {"text/html", "application/xhtml+xml"}
        if content_type not in allowed_types:
            raise WebImportError("目标不是所需内容类型")
        return FetchResponse(response.status_code, response.headers, response.content, current)
    raise WebImportError("网页重定向次数超过限制")


def fetch_image(url: str, *, max_bytes: int = 8 * 1024 * 1024) -> tuple[str, bytes]:
    response = fetch_url(url, max_bytes=max_bytes, expected_content_types={"image/png", "image/jpeg", "image/gif", "image/webp"})
    mime = response.headers.get("content-type", "").split(";", 1)[0].lower()
    signatures = {
        "image/png": response.content.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/jpeg": response.content.startswith(b"\xff\xd8\xff"),
        "image/gif": response.content.startswith((b"GIF87a", b"GIF89a")),
        "image/webp": len(response.content) > 12 and response.content[:4] == b"RIFF" and response.content[8:12] == b"WEBP",
    }
    if mime not in signatures or not signatures[mime]:
        raise WebImportError("图片下载失败：文件格式与图片类型不匹配")
    return mime, response.content





