import httpcore
import httpx
import pytest
from atlas_core.net import (
    BlockedRequest,
    GuardedClient,
    PinnedBackend,
    UpstreamError,
    check_url,
    is_public_ip,
)

ALLOWED = {"api.example.com", "shared.example.com/ours/"}


@pytest.mark.parametrize("url", [
    "http://api.example.com/x", "ftp://api.example.com/", "file:///etc/passwd", "https://evil.com/", "https://api.example.com.evil.com/",
    "https://user:pw@api.example.com/", "https://api.example.com@evil.com/", "https://api.example.com:8443/", "https://127.0.0.1/", "https://[::1]/",
    "https://api.example.com\\@evil.com/", "https://api.example.com/\r\nHost: evil", "https://169.254.169.254/latest/meta-data", "https:///x", "//api.example.com/",
    "https://shared.example.com/theirs/a", "https://shared.example.com/ours/../theirs/a", "https://shared.example.com/ours/%2e%2e/theirs", "https://api.example.com:99999/"])
def test_rejects(url):
    with pytest.raises(BlockedRequest):
        check_url(url, ALLOWED)


@pytest.mark.parametrize("url", ["https://api.example.com/a?b=c", "https://API.Example.com./a", "https://api.example.com:443/", "https://shared.example.com/ours/a.jpg"])
def test_accepts(url):
    check_url(url, ALLOWED)


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.1", "172.16.3.4", "192.168.1.1", "169.254.169.254", "0.0.0.0", "100.64.0.1", "224.0.0.1", "::1", "fe80::1", "fc00::1",
                                "::ffff:127.0.0.1", "::ffff:10.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::", "::"])
def test_private_addresses(ip):
    assert not is_public_ip(ip)


def test_public_addresses():
    assert is_public_ip("8.8.8.8") and is_public_ip("2606:4700:4700::1111")


async def test_dns_pointing_inside_is_blocked(monkeypatch):
    import asyncio

    async def lookup(*a, **k):
        return [(2, 1, 6, "", ("93.184.216.34", 443)), (2, 1, 6, "", ("10.0.0.5", 443))]  # one bad answer is enough
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", lookup)
    with pytest.raises(BlockedRequest):
        await PinnedBackend().connect_tcp("api.example.com", 443)


async def test_connects_to_the_address_it_checked(monkeypatch):
    import asyncio
    seen = []

    async def lookup(*a, **k):
        return [(2, 1, 6, "", ("93.184.216.34", 443))]

    async def connect(self, host, *a, **k):
        seen.append(host)
        raise httpcore.ConnectError("stop")
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", lookup)
    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", connect)
    with pytest.raises(httpcore.ConnectError):
        await PinnedBackend().connect_tcp("api.example.com", 443)
    assert seen == ["93.184.216.34"]


def client(handler):
    return GuardedClient(transport=httpx.MockTransport(handler))


async def test_redirect_off_the_allowlist_is_blocked():
    with pytest.raises(BlockedRequest):
        await client(lambda r: httpx.Response(302, headers={"location": "https://169.254.169.254/"})).request("https://api.example.com/", ALLOWED)


async def test_credentials_do_not_follow_a_redirect():
    seen = {}

    def handler(r):
        seen[r.url.host] = r.headers.get("authorization")
        return httpx.Response(302, headers={"location": "https://shared.example.com/ours/a"}) if r.url.host == "api.example.com" else httpx.Response(200, content=b"ok")
    await client(handler).request("https://api.example.com/", ALLOWED, headers={"Authorization": "Bearer secret"})
    assert seen == {"api.example.com": "Bearer secret", "shared.example.com": None}


async def test_size_limit_and_status():
    with pytest.raises(UpstreamError, match="exceeds"):
        await client(lambda r: httpx.Response(200, content=b"x" * 5000)).request("https://api.example.com/", ALLOWED, max_bytes=1000)
    with pytest.raises(UpstreamError) as e:
        await client(lambda r: httpx.Response(429, headers={"retry-after": "120"})).request("https://api.example.com/", ALLOWED)
    assert e.value.status == 429 and e.value.retry_after == 120


async def test_redirect_loop_ends():
    with pytest.raises(UpstreamError, match="redirects"):
        await client(lambda r: httpx.Response(302, headers={"location": "/again"})).request("https://api.example.com/", ALLOWED)
