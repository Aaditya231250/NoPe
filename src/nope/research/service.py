from __future__ import annotations

import hashlib

from pydantic import Field

from nope.contracts.base import Confidence, ContractModel
from nope.contracts.gateway import (
    DestinationProvenance,
    WebFetchRequest,
    WebSearchHit,
    WebSearchRequest,
)
from nope.contracts.research import ResearchEvidence
from nope.contracts.runtime import RuntimeCapabilities
from nope.ports.web import WebGateway


class ResearchEvidenceError(ValueError):
    """Raised when fetched material does not support the requested evidence."""


class ResearchBoundExceededError(ValueError):
    """Raised before gateway use when a configured research bound is exceeded."""


class ResearchTarget(ContractModel):
    company_id: str
    job_id: str | None = None
    topic: str
    claim: str
    source_url: str
    expected_support_text: str = Field(min_length=1)
    provenance: DestinationProvenance
    confidence: Confidence


class ResearchSearch(ContractModel):
    query: str = Field(min_length=1)
    purpose: str = Field(min_length=1)
    maximum_results: int = Field(gt=0, le=20)


class BoundedResearchService:
    """Evidence capture that has only a WebGateway side-effect seam."""

    def __init__(
        self,
        gateway: WebGateway,
        *,
        maximum_sources_per_batch: int = 8,
        maximum_body_characters: int = 500_000,
        maximum_support_characters: int = 4_000,
    ) -> None:
        if maximum_sources_per_batch <= 0:
            raise ValueError("maximum_sources_per_batch must be positive")
        if maximum_body_characters <= 0 or maximum_support_characters <= 0:
            raise ValueError("research text bounds must be positive")
        self._gateway = gateway
        self._maximum_sources = maximum_sources_per_batch
        self._maximum_body_characters = maximum_body_characters
        self._maximum_support_characters = maximum_support_characters

    async def search(
        self,
        search: ResearchSearch,
        *,
        capabilities: RuntimeCapabilities,
    ) -> tuple[WebSearchHit, ...]:
        maximum_results = min(search.maximum_results, self._maximum_sources)
        request_id = _stable_id("research-search", search.query, search.purpose)
        result = await self._gateway.search(
            WebSearchRequest(
                request_id=request_id,
                query=search.query,
                purpose=search.purpose,
                capabilities=capabilities,
                maximum_results=maximum_results,
            )
        )
        return result.hits

    async def capture_one(
        self,
        target: ResearchTarget,
        *,
        capabilities: RuntimeCapabilities,
    ) -> ResearchEvidence:
        if len(target.expected_support_text) > self._maximum_support_characters:
            raise ResearchBoundExceededError("expected support text exceeds the configured bound")
        request_id = _stable_id("research-fetch", target.company_id, target.source_url)
        result = await self._gateway.fetch(
            WebFetchRequest(
                request_id=request_id,
                url=target.source_url,
                purpose=f"research:{target.topic}",
                provenance=target.provenance,
                capabilities=capabilities,
            )
        )
        if len(result.body_text) > self._maximum_body_characters:
            raise ResearchBoundExceededError("fetched body exceeds the configured research bound")
        if result.status_code < 200 or result.status_code >= 300:
            raise ResearchEvidenceError(f"research fetch returned HTTP {result.status_code}")
        if target.expected_support_text not in result.body_text:
            raise ResearchEvidenceError("expected support text is absent from fetched source")
        evidence_id = _stable_id(
            "research-evidence",
            target.company_id,
            target.job_id or "",
            target.topic,
            target.claim,
            result.content_sha256,
        )
        return ResearchEvidence(
            evidence_id=evidence_id,
            company_id=target.company_id,
            job_id=target.job_id,
            topic=target.topic,
            claim=target.claim,
            source_url=result.final_url,
            source_sha256=result.content_sha256,
            retrieved_at=result.retrieved_at,
            support_text=target.expected_support_text,
            confidence=target.confidence,
        )

    async def capture_batch(
        self,
        targets: tuple[ResearchTarget, ...],
        *,
        capabilities: RuntimeCapabilities,
    ) -> tuple[ResearchEvidence, ...]:
        if len(targets) > self._maximum_sources:
            raise ResearchBoundExceededError("research batch exceeds maximum source count")
        evidence: list[ResearchEvidence] = []
        for target in targets:
            evidence.append(await self.capture_one(target, capabilities=capabilities))
        return tuple(evidence)


def _stable_id(namespace: str, *parts: str) -> str:
    material = "\0".join((namespace, *parts))
    return hashlib.sha256(material.encode()).hexdigest()

