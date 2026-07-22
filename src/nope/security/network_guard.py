from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from nope.contracts.gateway import DestinationProvenance


class UnsafeDestinationError(ValueError):
    """Raised when a URL violates the destination-safety contract."""


def _is_localhost(hostname: str) -> bool:
    return hostname == "localhost" or hostname.endswith(".localhost")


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
    parsed = urlsplit(url)
    if parsed.username is not None or parsed.password is not None:
        raise UnsafeDestinationError("credential-bearing URLs are forbidden")
    if parsed.hostname is None:
        raise UnsafeDestinationError("destination must include a hostname")
    hostname = parsed.hostname.lower()

    if offline:
        if parsed.scheme != "http" or not _is_localhost(hostname):
            raise UnsafeDestinationError("offline mode permits only HTTP loopback fixtures")
        return

    if parsed.scheme != "https":
        raise UnsafeDestinationError("external destinations must use HTTPS")
    _validate_literal_ip(hostname)
    if provenance.kind == "offline_fixture":
        raise UnsafeDestinationError("offline fixture provenance cannot authorize external access")
