"""SSRF guard: the crawler may connect to public addresses only.

Strangers choose the URLs we fetch, so a hostname may point at our own database or at a cloud
metadata service. Checking a name before the request is not enough, because the name can resolve
differently a moment later. The check here runs on the address that the socket connects to.
"""

import socket
from collections.abc import Iterable
from ipaddress import IPv4Address, IPv6Address, IPv6Network, ip_address

import aiohttp
from aiohttp.abc import AbstractResolver, ResolveResult

_NAT64 = IPv6Network("64:ff9b::/96")


class BlockedAddressError(Exception):
    """The destination is not a public web address."""


def is_public(address: IPv4Address | IPv6Address) -> bool:
    if isinstance(address, IPv6Address):
        # These forms carry an IPv4 address, which decides where the traffic ends up.
        if address.ipv4_mapped:
            return is_public(address.ipv4_mapped)
        if address in _NAT64:
            return is_public(IPv4Address(int(address) & 0xFFFFFFFF))
        if address.sixtofour or address.teredo:
            return False
    return address.is_global and not address.is_multicast and not address.is_reserved


class Guard:
    """Decides which destinations are allowed.

    The arguments exist for tests that crawl a local server. They are not settings on purpose, so
    that no environment variable can switch the protection off.
    """

    def __init__(
        self, *, ports: Iterable[int] = (80, 443), trusted_addresses: Iterable[str] = ()
    ) -> None:
        self._ports = frozenset(ports)
        self._trusted = frozenset(ip_address(address) for address in trusted_addresses)

    def check(self, host: str, port: int) -> None:
        if port not in self._ports:
            raise BlockedAddressError(f"port {port} is not allowed")
        address = ip_address(host.partition("%")[0])
        if address not in self._trusted and not is_public(address):
            raise BlockedAddressError("the address is not public")


class GuardedResolver(AbstractResolver):
    """Refuses a name if any of its addresses is forbidden."""

    def __init__(self, guard: Guard, inner: AbstractResolver) -> None:
        self._guard = guard
        self._inner = inner

    async def resolve(
        self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET
    ) -> list[ResolveResult]:
        results = await self._inner.resolve(host, port, family)
        for result in results:
            self._guard.check(result["host"], port)
        return results

    async def close(self) -> None:
        await self._inner.close()


def guarded_connector(
    guard: Guard, *, limit: int, resolver: AbstractResolver | None = None
) -> aiohttp.TCPConnector:
    """A connector that checks names when they resolve, and every address before it connects.

    The second check also covers URLs that contain an address and so skip the resolver.
    """

    def open_socket(info: aiohttp.AddrInfoType) -> socket.socket:
        family, kind, protocol, _, address = info
        guard.check(str(address[0]), int(address[1]))
        return socket.socket(family, kind, protocol)

    return aiohttp.TCPConnector(
        limit=limit,
        resolver=GuardedResolver(guard, resolver or aiohttp.ThreadedResolver()),
        socket_factory=open_socket,
        ttl_dns_cache=300,
    )
