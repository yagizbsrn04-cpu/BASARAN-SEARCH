"""SSRF protection, tested through real sockets where it matters."""

import asyncio
import socket
from collections.abc import AsyncIterator
from ipaddress import ip_address

import pytest
from aiohttp import web
from aiohttp.abc import AbstractResolver, ResolveResult
from aiohttp.test_utils import TestServer

from novasearch.crawler.fetch import Fetcher, FetchError, TooLargeError
from novasearch.crawler.network import BlockedAddressError, Guard, is_public


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "0.0.0.0",  # noqa: S104
        "10.0.0.1",
        "172.16.0.1",
        "192.168.1.1",
        "100.64.0.1",
        "169.254.169.254",
        "224.0.0.1",
        "255.255.255.255",
        "::1",
        "::",
        "fe80::1",
        "fc00::1",
        "ff02::1",
        "::ffff:127.0.0.1",
        "::ffff:169.254.169.254",
        "64:ff9b::7f00:1",
        "2002:7f00:1::",
    ],
)
def test_internal_addresses_are_not_public(address: str) -> None:
    assert not is_public(ip_address(address))


@pytest.mark.parametrize("address", ["1.1.1.1", "93.184.215.14", "2606:4700::1111"])
def test_public_addresses(address: str) -> None:
    assert is_public(ip_address(address))


HITS = web.AppKey("hits", list[str])
TARGET = web.AppKey("target", dict[str, str])


class FakeDns(AbstractResolver):
    """Gives the next prepared answer on every lookup and repeats the last one."""

    def __init__(self, *answers: list[str]) -> None:
        self.answers = list(answers)
        self.lookups = 0

    async def resolve(
        self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET
    ) -> list[ResolveResult]:
        self.lookups += 1
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return [
            ResolveResult(
                hostname=host, host=ip, port=port, family=socket.AF_INET, proto=0, flags=0
            )
            for ip in answer
        ]

    async def close(self) -> None:
        pass


def fetcher(dns: FakeDns, guard: Guard | None = None) -> Fetcher:
    return Fetcher(
        contact="https://example.com/bot",
        concurrency=5,
        timeout_seconds=2,
        guard=guard,
        resolver=dns,
    )


@pytest.fixture
async def server() -> AsyncIterator[TestServer]:
    hits: list[str] = []

    async def handle(request: web.Request) -> web.StreamResponse:
        hits.append(request.path)
        if request.path == "/robots.txt":
            raise web.HTTPFound(request.app[TARGET]["url"])
        if request.path == "/bomb":
            response = web.StreamResponse()
            response.enable_compression(web.ContentCoding.gzip)
            await response.prepare(request)
            try:
                for _ in range(200):
                    await response.write(b"\0" * 1_000_000)
            except ConnectionError:
                pass
            return response
        if request.path == "/slow":
            await asyncio.sleep(10)
        return web.Response(text="internal secret", headers={"Set-Cookie": "id=1"})

    app = web.Application()
    app[HITS] = hits
    app[TARGET] = {}
    app.router.add_get("/{path:.*}", handle)
    async with TestServer(app) as running:
        yield running


def local(server: TestServer) -> Guard:
    return Guard(ports=[server.port or 0], trusted_addresses=["127.0.0.1"])


async def test_name_that_resolves_to_a_private_address_is_blocked(server: TestServer) -> None:
    guard = Guard(ports=[server.port or 0])
    async with fetcher(FakeDns(["127.0.0.1"]), guard) as fetch:
        with pytest.raises(BlockedAddressError):
            await fetch.get(f"http://evil.example:{server.port}/", max_bytes=100)
    assert server.app[HITS] == []


async def test_one_private_address_among_public_ones_is_blocked(server: TestServer) -> None:
    guard = Guard(ports=[server.port or 0])
    async with fetcher(FakeDns(["1.1.1.1", "127.0.0.1"]), guard) as fetch:
        with pytest.raises(BlockedAddressError):
            await fetch.get(f"http://evil.example:{server.port}/", max_bytes=100)
    assert server.app[HITS] == []


async def test_literal_address_that_skips_dns_is_blocked(server: TestServer) -> None:
    guard = Guard(ports=[server.port or 0])
    async with fetcher(FakeDns([]), guard) as fetch:
        with pytest.raises(BlockedAddressError):
            await fetch.get(f"http://127.0.0.1:{server.port}/", max_bytes=100)
    assert server.app[HITS] == []


async def test_dns_rebinding_gets_no_second_lookup(server: TestServer) -> None:
    """The checked address is the one we connect to, so a later answer cannot replace it."""
    dns = FakeDns(["127.0.0.1"], ["10.0.0.1"])
    async with fetcher(dns, local(server)) as fetch:
        response = await fetch.get(f"http://rebind.example:{server.port}/", max_bytes=100)
    assert response.status == 200
    assert dns.lookups == 1


async def test_robots_redirect_to_a_private_name_is_blocked(server: TestServer) -> None:
    dns = FakeDns(["127.0.0.1"], ["10.0.0.5"])
    server.app[TARGET]["url"] = f"http://internal.example:{server.port}/admin"
    async with fetcher(dns, local(server)) as fetch:
        with pytest.raises(BlockedAddressError):
            await fetch.get_robots(f"http://site.example:{server.port}")
    assert server.app[HITS] == ["/robots.txt"]


async def test_other_ports_are_blocked() -> None:
    async with fetcher(FakeDns(["1.1.1.1"])) as fetch:
        with pytest.raises(BlockedAddressError, match="port 6379"):
            await fetch.get("http://example.com:6379/", max_bytes=100)


async def test_compression_bomb_stops_at_the_limit(server: TestServer) -> None:
    async with fetcher(FakeDns(["127.0.0.1"]), local(server)) as fetch:
        with pytest.raises(TooLargeError):
            await fetch.get(f"http://site.example:{server.port}/bomb", max_bytes=1_000_000)


async def test_slow_server_hits_the_time_limit(server: TestServer) -> None:
    async with fetcher(FakeDns(["127.0.0.1"]), local(server)) as fetch:
        with pytest.raises(FetchError, match="Timeout"):
            await fetch.get(f"http://site.example:{server.port}/slow", max_bytes=100)
