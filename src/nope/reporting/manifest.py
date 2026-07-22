from __future__ import annotations

import hashlib
import json
import mimetypes
import os
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as artifact:
        for chunk in iter(lambda: artifact.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_artifact_manifest(
    manifest_path: Path,
    *,
    artifacts: Sequence[Path],
    generated_at: datetime,
    metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Write a stable manifest for already-created report artifacts."""

    base = manifest_path.parent.resolve()
    entries: list[dict[str, Any]] = []
    for artifact in sorted(artifacts, key=lambda item: item.name):
        resolved = artifact.resolve()
        try:
            relative = resolved.relative_to(base)
        except ValueError as error:
            raise ValueError("manifest artifacts must be inside the manifest directory") from error
        entries.append(
            {
                "path": relative.as_posix(),
                "sha256": file_sha256(resolved),
                "size_bytes": resolved.stat().st_size,
                "media_type": mimetypes.guess_type(resolved.name)[0]
                or "application/octet-stream",
            }
        )
    payload = {
        "schema_version": 1,
        "generated_at": generated_at.isoformat(),
        "artifacts": entries,
        "metadata": dict(metadata or {}),
    }
    manifest_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.chmod(manifest_path, 0o600)
    return payload

