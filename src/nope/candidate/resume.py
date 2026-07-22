from __future__ import annotations

import os
from pathlib import Path

from nope.candidate._hashing import sha256_file
from nope.contracts.candidate import ResumeArtifact


class ResumeIngestionError(ValueError):
    """Raised when the selected resume cannot be recorded without ambiguity."""


class ResumeIngestor:
    """Record immutable resume metadata without extracting or inventing candidate facts."""

    _PDF_MAGIC = b"%PDF-"

    def import_pdf(self, source: str | Path, *, release_id: str) -> ResumeArtifact:
        if not release_id.strip():
            raise ResumeIngestionError("release_id must not be empty")

        unresolved = Path(source).expanduser()
        if not unresolved.exists():
            raise ResumeIngestionError(f"resume does not exist: {unresolved}")
        if not unresolved.is_file():
            raise ResumeIngestionError(f"resume is not a regular file: {unresolved}")

        resolved = unresolved.resolve(strict=True)
        before = resolved.stat()
        if before.st_size <= 0:
            raise ResumeIngestionError("resume must not be empty")

        with resolved.open("rb") as stream:
            if stream.read(len(self._PDF_MAGIC)) != self._PDF_MAGIC:
                raise ResumeIngestionError("resume must be a PDF with a valid PDF header")

        content_sha256 = sha256_file(resolved)
        after = resolved.stat()
        if _identity(before) != _identity(after):
            raise ResumeIngestionError("resume changed while it was being hashed")

        return ResumeArtifact(
            absolute_path=os.fspath(resolved),
            sha256=content_sha256,
            size_bytes=after.st_size,
            release_id=release_id,
        )

    def assert_unchanged(self, artifact: ResumeArtifact) -> None:
        path = Path(artifact.absolute_path)
        if not path.is_absolute():
            raise ResumeIngestionError("recorded resume path is not absolute")
        if not path.is_file():
            raise ResumeIngestionError("recorded resume is unavailable")
        stat = path.stat()
        if stat.st_size != artifact.size_bytes or sha256_file(path) != artifact.sha256:
            raise ResumeIngestionError("recorded resume no longer matches its frozen metadata")


def _identity(stat: os.stat_result) -> tuple[int, int, int, int]:
    return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)
