from __future__ import annotations

from datetime import UTC, datetime

import pytest

from nope.candidate.github import (
    GitHubRepositoryIngestor,
    RepositoryArtifactRequest,
    RepositoryIngestionError,
)
from nope.contracts.enums import RuntimeMode
from nope.contracts.gateway import WebFetchRequest, WebFetchResult, WebSearchRequest
from nope.contracts.runtime import RuntimeCapabilities

pytestmark = pytest.mark.offline

SHA = "c" * 64


class FakeWebGateway:
    def __init__(self, *, final_url: str, status_code: int = 200) -> None:
        self.final_url = final_url
        self.status_code = status_code
        self.fetches: list[WebFetchRequest] = []

    async def fetch(self, request: WebFetchRequest) -> WebFetchResult:
        self.fetches.append(request)
        return WebFetchResult(
            request_id=request.request_id,
            final_url=self.final_url,
            status_code=self.status_code,
            body_text="synthetic repository artifact",
            content_sha256=SHA,
            retrieved_at=datetime(2026, 7, 22, tzinfo=UTC),
        )

    async def search(self, request: WebSearchRequest) -> object:
        raise AssertionError(f"repository ingestion must not search: {request}")


def _capabilities() -> RuntimeCapabilities:
    return RuntimeCapabilities(
        run_id="offline-run",
        mode=RuntimeMode.OFFLINE_FIXTURE,
        release_id=None,
        external_network_allowed=False,
        paid_ai_allowed=False,
        submission_allowed=False,
        attended=False,
    )


@pytest.mark.asyncio
async def test_repository_ingestion_uses_gateway_and_marks_hypothesis_only() -> None:
    url = "https://github.com/example/fixture/blob/main/README.md"
    gateway = FakeWebGateway(final_url=url)
    ingestor = GitHubRepositoryIngestor(
        gateway,  # type: ignore[arg-type]
        allowlisted_repositories=frozenset({"example/fixture"}),
    )

    artifacts = await ingestor.ingest(
        RepositoryArtifactRequest(
            repository_id="example/fixture",
            artifact_urls=(url,),
        ),
        capabilities=_capabilities(),
        request_prefix="repo",
    )

    assert len(gateway.fetches) == 1
    assert gateway.fetches[0].provenance.kind == "operator_seed"
    assert artifacts[0].verification_scope == "repository_hypothesis_only"
    assert "does not verify ownership" in artifacts[0].source_evidence.supports


@pytest.mark.asyncio
async def test_repository_ingestion_rejects_non_allowlisted_repository_before_fetch() -> None:
    gateway = FakeWebGateway(
        final_url="https://github.com/example/fixture/blob/main/README.md"
    )
    ingestor = GitHubRepositoryIngestor(
        gateway,  # type: ignore[arg-type]
        allowlisted_repositories=frozenset(),
    )

    with pytest.raises(RepositoryIngestionError, match="not explicitly allowlisted"):
        await ingestor.ingest(
            RepositoryArtifactRequest(
                repository_id="example/fixture",
                artifact_urls=("https://github.com/example/fixture/blob/main/README.md",),
            ),
            capabilities=_capabilities(),
            request_prefix="repo",
        )
    assert gateway.fetches == []


@pytest.mark.asyncio
async def test_repository_ingestion_revalidates_redirect_repository() -> None:
    gateway = FakeWebGateway(
        final_url="https://github.com/attacker/other/blob/main/README.md"
    )
    ingestor = GitHubRepositoryIngestor(
        gateway,  # type: ignore[arg-type]
        allowlisted_repositories=frozenset({"example/fixture"}),
    )

    with pytest.raises(RepositoryIngestionError, match="does not match"):
        await ingestor.ingest(
            RepositoryArtifactRequest(
                repository_id="example/fixture",
                artifact_urls=("https://github.com/example/fixture/blob/main/README.md",),
            ),
            capabilities=_capabilities(),
            request_prefix="repo",
        )


@pytest.mark.asyncio
async def test_repository_ingestion_rejects_direct_non_github_url() -> None:
    gateway = FakeWebGateway(final_url="https://example.test/file")
    ingestor = GitHubRepositoryIngestor(
        gateway,  # type: ignore[arg-type]
        allowlisted_repositories=frozenset({"example/fixture"}),
    )

    with pytest.raises(RepositoryIngestionError, match="unsupported host"):
        await ingestor.ingest(
            RepositoryArtifactRequest(
                repository_id="example/fixture",
                artifact_urls=("https://example.test/file",),
            ),
            capabilities=_capabilities(),
            request_prefix="repo",
        )
    assert gateway.fetches == []


@pytest.mark.asyncio
async def test_repository_ingestion_rejects_failed_fetch() -> None:
    url = "https://github.com/example/fixture/blob/main/README.md"
    gateway = FakeWebGateway(final_url=url, status_code=404)
    ingestor = GitHubRepositoryIngestor(
        gateway,  # type: ignore[arg-type]
        allowlisted_repositories=frozenset({"example/fixture"}),
    )

    with pytest.raises(RepositoryIngestionError, match="status 404"):
        await ingestor.ingest(
            RepositoryArtifactRequest(
                repository_id="example/fixture",
                artifact_urls=(url,),
            ),
            capabilities=_capabilities(),
            request_prefix="repo",
        )
