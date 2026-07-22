from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from nope.reporting.manifest import file_sha256, write_artifact_manifest

pytestmark = pytest.mark.offline


def test_manifest_records_stable_hash_size_and_relative_path(tmp_path: Path) -> None:
    artifact = tmp_path / "report.json"
    artifact.write_text('{"safe":true}\n', encoding="utf-8")
    manifest_path = tmp_path / "manifest.json"

    payload = write_artifact_manifest(
        manifest_path,
        artifacts=(artifact,),
        generated_at=datetime(2026, 7, 22, tzinfo=UTC),
        metadata={"release_sha256": "a" * 64},
    )

    assert payload["artifacts"] == [
        {
            "path": "report.json",
            "sha256": file_sha256(artifact),
            "size_bytes": artifact.stat().st_size,
            "media_type": "application/json",
        }
    ]
    assert manifest_path.stat().st_mode & 0o777 == 0o600
