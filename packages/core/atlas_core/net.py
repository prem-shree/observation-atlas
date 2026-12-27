"""Outbound HTTP for provider feeds and the media proxy.

Every request passes the same gate:
  * https on port 443 only, no credentials in the URL
  * host must be on the calling source's exact allowlist, and is re-checked on every redirect
  * the resolved address must be public; the connection is made to the address that was
    checked, so a DNS answer cannot change between the check and the connect
  * response size and time are bounded
"""

import asyncio
import ipaddress
import os
import socket
import ssl
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx

from .config import get_settings


class BlockedRequest(Exception):
    """The URL is not one this application may fetch."""


class UpstreamError(Exception):
    def __init__(self, message: str, status: int | None = None, retry_after: float | None = None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


def is_public_ip(value: str) -> bool:
    ip = ipaddress.ip_address(value)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip.sixtofour:
            return is_public_ip(str(ip.sixtofour))
        elif ip in ipaddress.ip_network("64:ff9b::/96"):  # NAT64
            return is_public_ip(str(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)))
    return ip.is_global and not ip.is_multicast


def check_url(url: str, allowed_hosts: set[str] | frozenset[str]) -> str:
    """Return the normalised host, or raise BlockedRequest."""
    if any(ord(c) < 0x21 or c == "\\" for c in url):
        raise BlockedRequest("illegal character in URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise BlockedRequest("malformed URL") from exc
    if parts.scheme != "https":
        raise BlockedRequest("only https is allowed")
    if parts.username or parts.password:
        raise BlockedRequest("credentials in URL are not allowed")
    if port not in (None, 443):
        raise BlockedRequest("only port 443 is allowed")
    host = (parts.hostname or "").rstrip(".").lower()
    path = parts.path or "/"
    # An entry is a host, or "host/prefix/" for shared hosts such as S3 and GitHub raw.
    for entry in allowed_hosts:
        name, _, prefix = entry.partition("/")
        if host == name and (not prefix or path.startswith("/" + prefix)):
            if prefix and any(seg in path.lower() for seg in ("/..", "/./", "%2e", "%2f", "%5c")):
                break
            return host
    raise BlockedRequest(f"host not on allowlist: {host or '(none)'}")


class PinnedBackend(httpcore.AsyncNetworkBackend):
    """Resolve, verify every answer is public, then connect to a verified address."""

    def __init__(self, exempt_hosts: frozenset[str] = frozenset()):
        self._inner = httpcore.AnyIOBackend()
        self._exempt = exempt_hosts  # only the operator's own egress proxy

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        target = host
        if host not in self._exempt:
            try:
                infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
            except socket.gaierror as exc:
                raise httpcore.ConnectError(f"cannot resolve {host}") from exc
            addresses = [i[4][0] for i in infos]
            if not addresses or not all(is_public_ip(a) for a in addresses):
                raise BlockedRequest(f"{host} resolves to a non-public address")
            target = addresses[0]
        return await self._inner.connect_tcp(target, port, timeout, local_address, socket_options)

    async def connect_unix_socket(self, *a, **kw):
        raise BlockedRequest("unix sockets are not allowed")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


def _transport() -> httpx.AsyncHTTPTransport:
    proxy = get_settings().https_proxy or os.environ.get("HTTPS_PROXY", "")
    ctx = ssl.create_default_context()
    transport = httpx.AsyncHTTPTransport(verify=ctx)
    limits = {"max_connections": 40, "max_keepalive_connections": 10, "keepalive_expiry": 30, "ssl_context": ctx}
    if proxy:
        # With an egress proxy, DNS happens at the proxy: the host allowlist and the proxy's policy apply.
        proxy_host = urlsplit(proxy).hostname or ""
        transport._pool = httpcore.AsyncHTTPProxy(
            proxy_url=proxy, network_backend=PinnedBackend(frozenset({proxy_host})), **limits)
    else:
        transport._pool = httpcore.AsyncConnectionPool(network_backend=PinnedBackend(), **limits)
    return transport


@dataclass
class Fetched:
    status: int
    body: bytes
    headers: httpx.Headers
    url: str
    elapsed_ms: float
    not_modified: bool = field(default=False)


class GuardedClient:
    """`limiter(host)` is awaited before every request, including redirects."""

    def __init__(self, limiter=None, transport: httpx.AsyncBaseTransport | None = None):
        self._limiter = limiter
        self._client = httpx.AsyncClient(
            transport=transport or _transport(), trust_env=False, follow_redirects=False,
            timeout=httpx.Timeout(30, connect=10),
            headers={"User-Agent": get_settings().user_agent, "Accept-Encoding": "gzip"},
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def request(
        self, url: str, allowed_hosts, *, method: str = "GET", headers: dict | None = None, data=None,
        max_bytes: int = 64 * 1024 * 1024, timeout: float | None = None, max_redirects: int = 3,
    ) -> Fetched:
        allowed = frozenset(allowed_hosts)
        started = time.monotonic()
        origin = None
        try:
            async with asyncio.timeout(timeout or 90):
                for _ in range(max_redirects + 1):
                    host = check_url(url, allowed)
                    origin = origin or host
                    if self._limiter:
                        await self._limiter(host)
                    # Credentials and custom headers never follow a redirect to another host.
                    send = headers if host == origin else None
                    async with self._client.stream(method, url, headers=send, data=data) as resp:
                        if resp.is_redirect and "location" in resp.headers:
                            url = urljoin(url, resp.headers["location"])
                            method, data = "GET", None
                            continue
                        if resp.status_code == 304:
                            return Fetched(304, b"", resp.headers, url, (time.monotonic() - started) * 1000, True)
                        if resp.status_code >= 400:
                            retry = resp.headers.get("retry-after", "")
                            raise UpstreamError(
                                f"{host} returned HTTP {resp.status_code}", resp.status_code,
                                float(retry) if retry.isdigit() else None)
                        chunks, size = [], 0
                        async for chunk in resp.aiter_bytes():
                            size += len(chunk)
                            if size > max_bytes:
                                raise UpstreamError(f"{host} response exceeds {max_bytes} bytes")
                            chunks.append(chunk)
                        return Fetched(resp.status_code, b"".join(chunks), resp.headers, url,
                                       (time.monotonic() - started) * 1000)
                raise UpstreamError("too many redirects")
        except TimeoutError as exc:
            raise UpstreamError(f"{origin} timed out") from exc
        except (httpx.HTTPError, httpcore.NetworkError, httpcore.TimeoutException, httpcore.ProtocolError) as exc:
            raise UpstreamError(f"{origin}: {type(exc).__name__}") from exc
