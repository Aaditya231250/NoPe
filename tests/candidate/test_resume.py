from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from nope.candidate.resume import ResumeIngestionError, ResumeIngestor

pytestmark = pytest.mark.offline


def test_import_pdf_records_exact_absolute_metadata(tmp_path: Path) -> None:
    content = b"%PDF-1.7\nsynthetic fixture only\n%%EOF\n"
    resume = tmp_path / "candidate.pdf"
    resume.write_bytes(content)

    artifact = ResumeIngestor().import_pdf(resume, release_id="candidate-v1")

    assert artifact.absolute_path == str(resume.resolve())
    assert artifact.sha256 == hashlib.sha256(content).hexdigest()
    assert artifact.size_bytes == len(content)
    assert artifact.release_id == "candidate-v1"


def test_resume_integrity_check_detects_later_change(tmp_path: Path) -> None:
    resume = tmp_path / "candidate.pdf"
    resume.write_bytes(b"%PDF-1.7\nfirst\n")
    ingestor = ResumeIngestor()
    artifact = ingestor.import_pdf(resume, release_id="candidate-v1")
    resume.write_bytes(b"%PDF-1.7\nsecond\n")

    with pytest.raises(ResumeIngestionError, match="no longer matches"):
        ingestor.assert_unchanged(artifact)


@pytest.mark.parametrize(
    ("content", "message"),
    [(b"", "must not be empty"), (b"not a PDF", "valid PDF header")],
)
def test_import_rejects_empty_or_mislabeled_file(
    tmp_path: Path,
    content: bytes,
    message: str,
) -> None:
    resume = tmp_path / "candidate.pdf"
    resume.write_bytes(content)

    with pytest.raises(ResumeIngestionError, match=message):
        ResumeIngestor().import_pdf(resume, release_id="candidate-v1")


def test_import_rejects_missing_resume_and_empty_release(tmp_path: Path) -> None:
    with pytest.raises(ResumeIngestionError, match="release_id"):
        ResumeIngestor().import_pdf(tmp_path / "missing.pdf", release_id=" ")
    with pytest.raises(ResumeIngestionError, match="does not exist"):
        ResumeIngestor().import_pdf(tmp_path / "missing.pdf", release_id="candidate-v1")
