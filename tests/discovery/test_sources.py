from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from nope.contracts.enums import ATSKind
from nope.discovery.sources import (
    ingest_manual_content,
    load_fixture_snapshot,
    manual_url_seeds,
)

pytestmark = pytest.mark.offline


def test_manual_ingestion_is_deduplicated_and_never_fetches() -> None:
    seeds = manual_url_seeds(
        (
            "https://Jobs.Example.com/roles/42/?utm_source=test",
            "https://jobs.example.com/roles/42",
        ),
        ats_hint=ATSKind.ASHBY,
    )

    assert len(seeds) == 1
    seed = seeds[0]
    assert seed.url == "https://jobs.example.com/roles/42"
    assert seed.provenance.kind == "operator_seed"
    assert seed.ats_hint is ATSKind.ASHBY

    snapshot = ingest_manual_content(
        seed,
        raw_content='{"title":"Engineer"}',
        content_type="application/json",
        retrieved_at=datetime(2026, 7, 22, tzinfo=UTC),
        http_metadata={"ETag": "fixture-etag"},
    )
    assert snapshot.source_url == seed.url
    assert snapshot.http_metadata == (("etag", "fixture-etag"),)
    assert len(snapshot.content_sha256) == 64


def test_snapshot_identity_is_deterministic_and_validated() -> None:
    seed = manual_url_seeds(("https://jobs.example.com/1",))[0]
    timestamp = datetime(2026, 7, 22, tzinfo=UTC)
    first = ingest_manual_content(
        seed,
        raw_content="same bytes",
        content_type="text/plain",
        retrieved_at=timestamp,
    )
    second = ingest_manual_content(
        seed,
        raw_content="same bytes",
        content_type="text/plain",
        retrieved_at=timestamp,
    )

    assert first.snapshot_id == second.snapshot_id
    assert first.content_sha256 == second.content_sha256

    with pytest.raises(ValidationError, match="content_sha256"):
        first.__class__(**(first.model_dump() | {"raw_content": "mutated"}))


def test_fixture_loader_preserves_artifact_and_raw_hash(tmp_path: Path) -> None:
    fixture = tmp_path / "job.json"
    fixture.write_text('{"id":"fixture-1"}\n', encoding="utf-8")

    snapshot = load_fixture_snapshot(
        fixture,
        source_url="https://jobs.example.com/fixture-1",
        ats_hint=ATSKind.GENERIC,
        retrieved_at=datetime(2026, 7, 22, tzinfo=UTC),
    )

    assert snapshot.raw_content == '{"id":"fixture-1"}\n'
    assert snapshot.artifact_path == str(fixture.resolve())
    assert snapshot.content_type == "application/json"
