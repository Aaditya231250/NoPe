from __future__ import annotations

import hashlib
from datetime import UTC, datetime

import pytest

from nope.contracts.enums import RuntimeMode
from nope.contracts.gateway import DestinationProvenance
from nope.contracts.runtime import RuntimeCapabilities
from nope.providers.web.fixture import FixtureFetch, FixtureWebGateway
from nope.research.service import (
    BoundedResearchService,
    ResearchBoundExceededError,
    ResearchEvidenceError,
    ResearchTarget,
)

pytestmark = pytest.mark.offline

URL = "http://localhost:8123/company"
BODY = "NoPe FixtureCo builds a verified low-latency systems product."


class NoDnsResolver:
    def resolve(self, hostname: str, port: int) -> tuple[str, ...]:
        raise AssertionError(f"unexpected DNS call for {hostname}:{port}")


def capabilities() -> RuntimeCapabilities:
    return RuntimeCapabilities(
        run_id="run-1",
        mode=RuntimeMode.OFFLINE_FIXTURE,
        release_id=None,
        external_network_allowed=False,
        paid_ai_allowed=False,
        submission_allowed=False,
        attended=False,
    )


def target(*, support: str = "low-latency systems") -> ResearchTarget:
    return ResearchTarget(
        company_id="company-1",
        job_id="job-1",
        topic="technical_difficulty",
        claim="FixtureCo works on low-latency systems.",
        source_url=URL,
        expected_support_text=support,
        provenance=DestinationProvenance(
            kind="offline_fixture", source_id="fixture-company"
        ),
        confidence=0.95,
    )


def gateway() -> FixtureWebGateway:
    return FixtureWebGateway(
        fetches={
            URL: FixtureFetch(
                body_text=BODY,
                status_code=200,
                retrieved_at=datetime(2026, 7, 22, tzinfo=UTC),
            )
        },
        searches={},
        resolver=NoDnsResolver(),
    )


@pytest.mark.asyncio
async def test_research_captures_exact_bounded_evidence_through_gateway() -> None:
    web = gateway()
    service = BoundedResearchService(web)

    evidence = await service.capture_one(target(), capabilities=capabilities())

    assert evidence.support_text == "low-latency systems"
    assert evidence.source_sha256 == hashlib.sha256(BODY.encode()).hexdigest()
    assert evidence.source_url == URL
    assert web.counters.snapshot().fixture_calls == 1
    assert web.counters.snapshot().external_calls == 0


@pytest.mark.asyncio
async def test_research_rejects_absent_support_without_inventing_evidence() -> None:
    service = BoundedResearchService(gateway())

    with pytest.raises(ResearchEvidenceError, match="absent"):
        await service.capture_one(
            target(support="unverified funding claim"), capabilities=capabilities()
        )


@pytest.mark.asyncio
async def test_research_rejects_batch_before_gateway_when_bound_exceeded() -> None:
    web = gateway()
    service = BoundedResearchService(web, maximum_sources_per_batch=1)

    with pytest.raises(ResearchBoundExceededError, match="source count"):
        await service.capture_batch((target(), target()), capabilities=capabilities())
    assert web.counters.snapshot().requests == 0


@pytest.mark.asyncio
async def test_research_rejects_oversized_body() -> None:
    web = gateway()
    service = BoundedResearchService(web, maximum_body_characters=10)

    with pytest.raises(ResearchBoundExceededError, match="body"):
        await service.capture_one(target(), capabilities=capabilities())

