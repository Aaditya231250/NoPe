from __future__ import annotations

import pytest

from nope.contracts.gateway import DestinationProvenance
from nope.security.network_guard import UnsafeDestinationError, validate_destination_url

pytestmark = pytest.mark.offline


def provenance(kind: str = "canonical_job") -> DestinationProvenance:
    return DestinationProvenance(kind=kind, source_id="source-1")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1/apply",
        "https://169.254.169.254/latest/meta-data",
        "https://[::1]/apply",
        "https://localhost/apply",
        "https://fixture.localhost/apply",
        "file:///etc/passwd",
        "https://user:password@example.com/apply",
        "http://example.com/apply",
    ],
)
def test_unsafe_external_destinations_are_rejected(url: str) -> None:
    with pytest.raises(UnsafeDestinationError):
        validate_destination_url(url, provenance=provenance(), offline=False)


def test_dynamic_public_https_destination_is_allowed_with_provenance() -> None:
    validate_destination_url(
        "https://careers.example.com/jobs/1",
        provenance=provenance(),
        offline=False,
    )


def test_offline_mode_only_allows_local_fixture() -> None:
    validate_destination_url(
        "http://localhost:8123/forms/fixture",
        provenance=provenance("offline_fixture"),
        offline=True,
    )
    with pytest.raises(UnsafeDestinationError, match="loopback"):
        validate_destination_url(
            "https://careers.example.com/jobs/1",
            provenance=provenance("offline_fixture"),
            offline=True,
        )


@pytest.mark.parametrize("host", ["127.0.0.1", "[::1]", "fixture.localhost"])
def test_offline_fixture_accepts_loopback_variants(host: str) -> None:
    validate_destination_url(
        f"http://{host}:8123/forms/fixture",
        provenance=provenance("offline_fixture"),
        offline=True,
    )


def test_offline_loopback_requires_fixture_provenance() -> None:
    with pytest.raises(UnsafeDestinationError, match="fixture provenance"):
        validate_destination_url(
            "http://localhost:8123/forms/fixture",
            provenance=provenance("canonical_job"),
            offline=True,
        )
