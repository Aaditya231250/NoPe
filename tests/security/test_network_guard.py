from __future__ import annotations

import pytest

from nope.contracts.gateway import DestinationProvenance
from nope.security.network_guard import (
    DestinationResolutionError,
    UnsafeDestinationError,
    admit_destination,
    admit_redirect_chain,
    revalidate_connection,
    validate_destination_url,
)

pytestmark = pytest.mark.offline


def provenance(kind: str = "canonical_job") -> DestinationProvenance:
    return DestinationProvenance(kind=kind, source_id="source-1")  # type: ignore[arg-type]


class Resolver:
    def __init__(self, *answers: tuple[str, ...]) -> None:
        self._answers = list(answers)
        self.calls: list[tuple[str, int]] = []

    def resolve(self, hostname: str, port: int) -> tuple[str, ...]:
        self.calls.append((hostname, port))
        if not self._answers:
            raise AssertionError("unexpected DNS call")
        return self._answers.pop(0)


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
        "https://example.com:99999/apply",
        "https://example.com\\@127.0.0.1/apply",
        "https://example.com/apply\nX-Injected: value",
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


def test_public_dns_answers_are_pinned() -> None:
    resolver = Resolver(("8.8.8.8", "2001:4860:4860::8888"))

    admission = admit_destination(
        "https://careers.example.com/job/1#apply",
        provenance=provenance(),
        offline=False,
        resolver=resolver,
    )

    assert admission.url == "https://careers.example.com/job/1"
    assert admission.resolved_ips == frozenset({"8.8.8.8", "2001:4860:4860::8888"})
    assert resolver.calls == [("careers.example.com", 443)]


@pytest.mark.parametrize(
    "answers",
    [
        ("127.0.0.1",),
        ("169.254.169.254",),
        ("10.0.0.1",),
        ("192.0.2.1",),
        ("fc00::1",),
        ("8.8.8.8", "127.0.0.1"),
    ],
)
def test_private_reserved_or_mixed_dns_answers_are_rejected(
    answers: tuple[str, ...],
) -> None:
    with pytest.raises(UnsafeDestinationError, match="non-public"):
        admit_destination(
            "https://careers.example.com/job/1",
            provenance=provenance(),
            offline=False,
            resolver=Resolver(answers),
        )


def test_empty_dns_answer_is_rejected() -> None:
    with pytest.raises(DestinationResolutionError, match="no addresses"):
        admit_destination(
            "https://careers.example.com/job/1",
            provenance=provenance(),
            offline=False,
            resolver=Resolver(()),
        )


def test_every_redirect_hop_is_resolved_and_validated() -> None:
    resolver = Resolver(("8.8.8.8",), ("1.1.1.1",), ("9.9.9.9",))

    admissions = admit_redirect_chain(
        "https://jobs.example.com/start",
        ("https://ats.example.com/job", "https://forms.example.com/apply"),
        provenance=provenance("ats_redirect"),
        offline=False,
        resolver=resolver,
    )

    assert [admission.hostname for admission in admissions] == [
        "jobs.example.com",
        "ats.example.com",
        "forms.example.com",
    ]
    assert len(resolver.calls) == 3


def test_private_redirect_target_is_rejected() -> None:
    resolver = Resolver(("8.8.8.8",), ("127.0.0.1",))
    with pytest.raises(UnsafeDestinationError, match="non-public"):
        admit_redirect_chain(
            "https://jobs.example.com/start",
            ("https://evil.example.com/internal",),
            provenance=provenance("ats_redirect"),
            offline=False,
            resolver=resolver,
        )


def test_dns_rebinding_is_rejected_before_response_acceptance() -> None:
    resolver = Resolver(("8.8.8.8",), ("127.0.0.1",))
    admission = admit_destination(
        "https://jobs.example.com/start",
        provenance=provenance(),
        offline=False,
        resolver=resolver,
    )

    with pytest.raises(UnsafeDestinationError, match="non-public"):
        revalidate_connection(admission, resolver=resolver, peer_ip="8.8.8.8")


def test_changed_public_dns_answer_and_unpinned_peer_are_rejected() -> None:
    changed = Resolver(("8.8.8.8",), ("1.1.1.1",))
    admission = admit_destination(
        "https://jobs.example.com/start",
        provenance=provenance(),
        offline=False,
        resolver=changed,
    )
    with pytest.raises(UnsafeDestinationError, match="DNS answer changed"):
        revalidate_connection(admission, resolver=changed, peer_ip="8.8.8.8")

    outside_peer = Resolver(("8.8.8.8",), ("8.8.8.8",))
    admission = admit_destination(
        "https://jobs.example.com/start",
        provenance=provenance(),
        offline=False,
        resolver=outside_peer,
    )
    with pytest.raises(UnsafeDestinationError, match="outside"):
        revalidate_connection(admission, resolver=outside_peer, peer_ip="1.1.1.1")


def test_redirect_limit_is_fail_closed_before_dns() -> None:
    resolver = Resolver(("8.8.8.8",))
    with pytest.raises(UnsafeDestinationError, match="maximum"):
        admit_redirect_chain(
            "https://jobs.example.com/start",
            ("https://one.example.com", "https://two.example.com"),
            provenance=provenance(),
            offline=False,
            resolver=resolver,
            maximum_redirects=1,
        )
    assert resolver.calls == []
