"""SSRF-safe outbound HTTP/HTTPS fetching with pinned public IPs and per-hop checks."""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import threading
import time
import zlib
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import certifi

REDIRECT_STATUSES = {301, 302, 303, 307, 308}


@dataclass(frozen=True)
class FetchResponse:
    status: int
    url: str
    headers: dict[str, str]
    body: bytes


class FetchError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def is_public_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return (
        addr.is_global
        and not addr.is_private
        and not addr.is_loopback
        and not addr.is_link_local
        and not addr.is_multicast
        and not addr.is_reserved
    )


def validate_public_url(raw_url: str) -> str:
    url = (raw_url or "").strip()
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise FetchError(400, "仅支持 HTTP 或 HTTPS 地址")
    if not parts.hostname:
        raise FetchError(400, "订阅地址缺少主机名")
    if parts.username is not None or parts.password is not None:
        raise FetchError(400, "地址不能包含账号或密码")
    host = parts.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise FetchError(400, "不允许访问本机或内网地址")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        if not is_public_ip(host):
            raise FetchError(400, "地址没有指向公网")
    return url


def _getaddrinfo_bounded(host: str, port: int, timeout: float) -> list[str]:
    result: list[str] = []
    error: list[BaseException] = []

    def run():
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            ips = []
            for info in infos:
                ip = info[4][0]
                if ip not in ips:
                    ips.append(ip)
            result.extend(ips)
        except BaseException as exc:
            error.append(exc)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        raise TimeoutError(f"DNS resolution timed out for {host}")
    if error:
        raise FetchError(502, "无法解析订阅地址") from error[0]
    if not result:
        raise FetchError(502, "无法解析订阅地址")
    return result


def resolve_public_ip(
    host: str,
    port: int = 443,
    *,
    timeout: float = 3.0,
    ip_overrides: dict[str, str] | None = None,
) -> str:
    lower_host = host.rstrip(".").lower()
    if ip_overrides and lower_host in ip_overrides:
        override = ip_overrides[lower_host]
        if not is_public_ip(override):
            raise FetchError(502, "订阅地址没有解析到公网")
        return override
    try:
        ipaddress.ip_address(lower_host)
    except ValueError:
        ips = _getaddrinfo_bounded(lower_host, port, timeout)
    else:
        ips = [lower_host]
    for ip in ips:
        if not is_public_ip(ip):
            raise FetchError(502, "订阅地址没有解析到公网")
    return ips[0]


def _ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=certifi.where())
    return ctx


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, target_ip: str, port: int, timeout: float):
        super().__init__(target_ip, port=port, timeout=timeout)
        self._target_ip = target_ip

    def connect(self):
        self.sock = socket.create_connection((self._target_ip, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, target_ip: str, server_hostname: str, port: int, timeout: float):
        super().__init__(
            server_hostname, port=port, timeout=timeout, context=_ssl_context()
        )
        self._target_ip = target_ip
        self._server_hostname = server_hostname

    def connect(self):
        raw_sock = socket.create_connection((self._target_ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(
            raw_sock, server_hostname=self._server_hostname
        )


def _read_bounded(response: http.client.HTTPResponse, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = response.read(65536)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise FetchError(502, "订阅响应超出大小限制")
        chunks.append(chunk)
    return b"".join(chunks)


def _decompress_body(body: bytes, encoding: str, max_bytes: int) -> bytes:
    enc = (encoding or "").strip().lower()
    if enc not in ("gzip", "x-gzip"):
        return body
    decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        out = decompressor.decompress(body, max_bytes + 1)
        if decompressor.unconsumed_tail or len(out) > max_bytes:
            raise FetchError(502, "订阅响应超出大小限制")
        rest = decompressor.flush(max_bytes + 1 - len(out))
        if len(out) + len(rest) > max_bytes:
            raise FetchError(502, "订阅响应超出大小限制")
        return out + rest
    except FetchError:
        raise
    except zlib.error as exc:
        raise FetchError(502, "订阅响应解压失败") from exc


def safe_fetch(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 12.0,
    max_bytes: int = 2_000_000,
    max_redirects: int = 5,
    ip_overrides: dict[str, str] | None = None,
    resolver=None,
) -> FetchResponse:
    current = validate_public_url(url)
    deadline = time.monotonic() + timeout
    origin_host = (urlsplit(current).hostname or "").lower()
    req_headers = {"User-Agent": "Shiqu/0.4 (+personal-reader)"}
    if headers:
        req_headers.update(headers)

    for _ in range(max_redirects + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        parts = urlsplit(current)
        host = parts.hostname or ""
        port = parts.port or (443 if parts.scheme == "https" else 80)
        resolve_fn = resolver or (
            lambda h, p: resolve_public_ip(
                h, p, timeout=min(3.0, remaining), ip_overrides=ip_overrides
            )
        )
        target_ip = resolve_fn(host, port)
        if not is_public_ip(target_ip):
            raise FetchError(502, "订阅地址没有解析到公网")

        path = parts.path or "/"
        if parts.query:
            path = f"{path}?{parts.query}"

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        hop_headers = dict(req_headers)
        if host.lower() != origin_host:
            hop_headers.pop("If-None-Match", None)
            hop_headers.pop("If-Modified-Since", None)
        conn: http.client.HTTPConnection | None = None
        try:
            if parts.scheme == "https":
                conn = _PinnedHTTPSConnection(target_ip, host, port, remaining)
            else:
                conn = _PinnedHTTPConnection(target_ip, port, remaining)
            hop_headers["Host"] = (
                host
                if (parts.port is None or parts.port in (80, 443))
                else f"{host}:{port}"
            )
            conn.request("GET", path, headers=hop_headers)
            resp = conn.getresponse()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            if resp.status in REDIRECT_STATUSES:
                location = resp_headers.get("location")
                if not location:
                    raise FetchError(502, "跳转响应缺少目标地址")
                next_url = urljoin(current, location)
                current = validate_public_url(next_url)
                continue
            if resp.status == 304:
                return FetchResponse(304, current, resp_headers, b"")
            body = _decompress_body(
                _read_bounded(resp, max_bytes),
                resp_headers.get("content-encoding", ""),
                max_bytes,
            )
            return FetchResponse(resp.status, current, resp_headers, body)
        except FetchError:
            raise
        except TimeoutError:
            raise
        except socket.timeout as exc:
            raise TimeoutError from exc
        except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
            raise FetchError(502, "无法连接订阅地址") from exc
        finally:
            if conn is not None:
                conn.close()

    raise FetchError(502, "订阅跳转次数过多")
