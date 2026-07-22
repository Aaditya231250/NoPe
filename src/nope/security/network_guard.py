from __future__ import annotations

import ipaddress
import socket
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import SplitResult, urlsplit, urlunsplit

from nope.contracts.gateway import DestinationProvenance


class UnsafeDestinationError(ValueError):
    """Raised when a URL or resolved peer violates the destination contract."""


class DestinationResolutionError(UnsafeDestinationError):
    """Raised when a destination cannot be resolved to a stable public address set."""


class HostResolver(Protocol):
    """Small injectable DNS boundary used before a transport opens a connection."""

    def resolve(self, hostname: str, port: int) -> Iterable[str]: ...


class SystemHostResolver:
    """Resolve with the system resolver without opening a network connection."""

    def resolve(self, hostname: str, port: int) -> tuple[str, ...]:
        try:
            records = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        except socket.gaierror as error:
            raise DestinationResolutionError(f"DNS resolution failed for {hostname!r}") from error
        return tuple(str(record[4][0]) for record in records)


@dataclass(frozen=True, slots=True)
class DestinationAdmission:
    """A URL admission with DNS answers pinned before transport use."""

    url: str
    hostname: str
    port: int
    resolved_ips: frozenset[str]
    provenance: DestinationProvenance
    offline: bool


def _is_loopback_host(hostname: str) -> bool:
    if hostname == "localhost" or hostname.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(hostname.strip("[]")).is_loopback
    except ValueError:
        return False


def _parse_destination(url: str) -> SplitResult:
    if any(character in url for character in ("\r", "\n", "\t", "\\")):
        raise UnsafeDestinationError("destination contains forbidden URL characters")
    parsed = urlsplit(url)
    if parsed.username is not None or parsed.password is not None:
        raise UnsafeDestinationError("credential-bearing URLs are forbidden")
    if parsed.hostname is None:
        raise UnsafeDestinationError("destination must include a hostname")
    try:
        _ = parsed.port
    except ValueError as error:
        raise UnsafeDestinationError("destination contains an invalid port") from error
    if parsed.fragment:
        parsed = parsed._replace(fragment="")
    return parsed


def _parse_address(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    try:
        return ipaddress.ip_address(value.strip("[]"))
    except ValueError as error:
        raise DestinationResolutionError(
            f"resolver returned an invalid IP address: {value!r}"
        ) from error


def _require_public_address(value: str) -> str:
    address = _parse_address(value)
    if not address.is_global:
        raise UnsafeDestinationError("destination resolved to a non-public IP address")
    return address.compressed


def _validate_literal_ip(hostname: str) -> None:
    try:
        address = ipaddress.ip_address(hostname.strip("[]"))
    except ValueError:
        return
    if not address.is_global:
        raise UnsafeDestinationError("non-public IP destinations are forbidden")


def validate_destination_url(
    url: str,
    *,
    provenance: DestinationProvenance,
    offline: bool,
) -> None:
    """Validate URL syntax and provenance without performing DNS resolution."""

    parsed = _parse_destination(url)
    hostname = parsed.hostname.lower()  # type: ignore[union-attr]

    if offline:
        if provenance.kind != "offline_fixture":
            raise UnsafeDestinationError("offline mode requires fixture provenance")
        if parsed.scheme != "http" or not _is_loopback_host(hostname):
            raise UnsafeDestinationError("offline mode permits only HTTP loopback fixtures")
        return

    if parsed.scheme != "https":
        raise UnsafeDestinationError("external destinations must use HTTPS")
    if _is_loopback_host(hostname):
        raise UnsafeDestinationError("loopback hostnames are forbidden externally")
    _validate_literal_ip(hostname)
    if provenance.kind == "offline_fixture":
        raise UnsafeDestinationError("offline fixture provenance cannot authorize external access")


def admit_destination(
    url: str,
    *,
    provenance: DestinationProvenance,
    offline: bool,
    resolver: HostResolver,
) -> DestinationAdmission:
    """Validate a destination and pin all resolved IPs.

    Every answer must be acceptable. Mixed public/private DNS answers are rejected
    instead of letting the transport choose the dangerous record.
    """

    validate_destination_url(url, provenance=provenance, offline=offline)
    parsed = _parse_destination(url)
    hostname = parsed.hostname.lower()  # type: ignore[union-attr]
    port = parsed.port or (80 if offline else 443)
    normalized_url = urlunsplit(parsed)

    if offline:
        return DestinationAdmission(
            url=normalized_url,
            hostname=hostname,
            port=port,
            resolved_ips=frozenset({"127.0.0.1", "::1"}),
            provenance=provenance,
            offline=True,
        )

    try:
        literal = ipaddress.ip_address(hostname.strip("[]"))
    except ValueError:
        resolved = tuple(resolver.resolve(hostname, port))
    else:
        resolved = (literal.compressed,)
    if not resolved:
        raise DestinationResolutionError("DNS resolution returned no addresses")
    public_addresses = frozenset(_require_public_address(value) for value in resolved)
    return DestinationAdmission(
        url=normalized_url,
        hostname=hostname,
        port=port,
        resolved_ips=public_addresses,
        provenance=provenance,
        offline=False,
    )


def revalidate_connection(
    admission: DestinationAdmission,
    *,
    resolver: HostResolver,
    peer_ip: str,
) -> None:
    """Reject DNS rebinding and transports connected outside the pinned set."""

    peer = _parse_address(peer_ip).compressed
    if admission.offline:
        if not _parse_address(peer).is_loopback:
            raise UnsafeDestinationError("offline transport connected to a non-loopback peer")
        return

    current = frozenset(
        _require_public_address(value)
        for value in resolver.resolve(admission.hostname, admission.port)
    )
    if not current:
        raise DestinationResolutionError("DNS revalidation returned no addresses")
    if current != admission.resolved_ips:
        raise UnsafeDestinationError("DNS answer changed after destination admission")
    if peer not in admission.resolved_ips:
        raise UnsafeDestinationError("connected peer is outside the admitted DNS answer set")


def admit_redirect_chain(
    initial_url: str,
    redirect_urls: Iterable[str],
    *,
    provenance: DestinationProvenance,
    offline: bool,
    resolver: HostResolver,
    maximum_redirects: int = 5,
) -> tuple[DestinationAdmission, ...]:
    """Validate and DNS-pin the initial URL and every redirect target."""

    redirects = tuple(redirect_urls)
    if len(redirects) > maximum_redirects:
        raise UnsafeDestinationError("redirect chain exceeds the configured maximum")
    return tuple(
        admit_destination(
            url,
            provenance=provenance,
            offline=offline,
            resolver=resolver,
        )
        for url in (initial_url, *redirects)
    )
