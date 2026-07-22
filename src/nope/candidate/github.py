from __future__ import annotations

from datetime import datetime
from urllib.parse import urlparse

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from nope.contracts.base import Sha256
from nope.contracts.evidence import SourceEvidence
from nope.contracts.gateway import DestinationProvenance, WebFetchRequest
from nope.contracts.runtime import RuntimeCapabilities
from nope.ports.web import WebGateway


class RepositoryIngestionError(ValueError):
    """Raised for repositories or artifacts outside the explicit operator allowlist."""


class RepositoryArtifactRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    repository_id: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
    artifact_urls: tuple[str, ...] = Field(min_length=1)


class RepositoryArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    repository_id: str
    url: str
    final_url: str
    content_sha256: Sha256
    retrieved_at: AwareDatetime
    source_evidence: SourceEvidence
    verification_scope: str = "repository_hypothesis_only"


class GitHubRepositoryIngestor:
    """Fetch explicitly selected public artifacts through WebGateway, never directly."""

    def __init__(self, gateway: WebGateway, *, allowlisted_repositories: frozenset[str]) -> None:
        self._gateway = gateway
        self._allowlist = allowlisted_repositories

    async def ingest(
        self,
        request: RepositoryArtifactRequest,
        *,
        capabilities: RuntimeCapabilities,
        request_prefix: str,
    ) -> tuple[RepositoryArtifact, ...]:
        if request.repository_id not in self._allowlist:
            raise RepositoryIngestionError(
                f"repository is not explicitly allowlisted: {request.repository_id}"
            )
        artifacts: list[RepositoryArtifact] = []
        for index, url in enumerate(request.artifact_urls):
            _validate_github_url(url, request.repository_id)
            result = await self._gateway.fetch(
                WebFetchRequest(
                    request_id=f"{request_prefix}-{index}",
                    url=url,
                    purpose="candidate_repository_artifact",
                    provenance=DestinationProvenance(
                        kind="operator_seed",
                        source_id=request.repository_id,
                    ),
                    capabilities=capabilities,
                )
            )
            if not 200 <= result.status_code < 300:
                raise RepositoryIngestionError(
                    f"GitHub artifact fetch failed with status {result.status_code}"
                )
            _validate_github_url(result.final_url, request.repository_id)
            evidence_id = f"github:{request.repository_id}:{index}:{result.content_sha256[:12]}"
            artifacts.append(
                RepositoryArtifact(
                    repository_id=request.repository_id,
                    url=url,
                    final_url=result.final_url,
                    content_sha256=result.content_sha256,
                    retrieved_at=result.retrieved_at,
                    source_evidence=SourceEvidence(
                        evidence_id=evidence_id,
                        source_kind="github_repository_artifact",
                        source_locator=result.final_url,
                        retrieved_at=result.retrieved_at,
                        content_sha256=result.content_sha256,
                        supports=(
                            "repository-derived hypothesis only; does not verify ownership, "
                            "production use, metrics, team size, or business impact"
                        ),
                        confidence=0.5,
                    ),
                )
            )
        return tuple(artifacts)


def _validate_github_url(url: str, repository_id: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.username is not None or parsed.password is not None:
        raise RepositoryIngestionError("GitHub artifact URL must be credential-free HTTPS")
    allowed_hosts = {"github.com", "raw.githubusercontent.com"}
    if (parsed.hostname or "").lower() not in allowed_hosts:
        raise RepositoryIngestionError("GitHub artifact URL uses an unsupported host")
    owner, repository = repository_id.split("/", maxsplit=1)
    path_segments = tuple(segment for segment in parsed.path.split("/") if segment)
    if len(path_segments) < 2 or tuple(segment.lower() for segment in path_segments[:2]) != (
        owner.lower(),
        repository.lower(),
    ):
        raise RepositoryIngestionError(
            "GitHub artifact URL does not match the allowlisted repository"
        )


def _require_aware(value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise RepositoryIngestionError("gateway returned a timezone-naive timestamp")
