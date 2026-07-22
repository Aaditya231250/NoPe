from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from nope.candidate.questionnaire import (
    QuestionnaireCatalog,
    QuestionnaireImporter,
    QuestionnaireImportError,
    VerificationStatus,
)
from nope.candidate.resume import ResumeIngestionError, ResumeIngestor
from nope.cli._output import emit_json, fail

candidate_app = typer.Typer(no_args_is_help=True, help="Inspect private candidate inputs locally.")
_FORCED_UNRESOLVED_QUESTION_IDS: frozenset[int] = frozenset()


class _SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


@candidate_app.command("import-resume")
def import_resume(
    source: Annotated[Path, typer.Argument(help="Approved immutable resume PDF.")],
    release_id: Annotated[str, typer.Option("--release-id")] = "candidate-v1",
    private_artifact: Annotated[
        Path | None,
        typer.Option(
            "--private-artifact",
            help="Optional new 0600 JSON metadata file; existing files are never overwritten.",
        ),
    ] = None,
) -> None:
    """Hash an approved PDF without extracting, printing, or inventing candidate facts."""

    try:
        artifact = ResumeIngestor().import_pdf(source, release_id=release_id)
        artifact_written = False
        if private_artifact is not None:
            _write_private_resume_artifact(private_artifact, artifact.model_dump(mode="json"))
            artifact_written = True
    except (OSError, ResumeIngestionError, ValidationError):
        fail("resume import was rejected; verify the PDF and selected private artifact")

    emit_json(
        {
            "artifact_kind": "immutable_resume_metadata",
            "private_artifact_written": artifact_written,
            "resume_sha256": artifact.sha256,
            "size_bytes": artifact.size_bytes,
        }
    )


@candidate_app.command("calibration-status")
def calibration_status(
    completed: Annotated[Path, typer.Argument(help="Completed UTF-8 Markdown questionnaire.")],
    catalog: Annotated[
        Path,
        typer.Option("--catalog", help="Authoritative UTF-8 Markdown question catalog."),
    ],
) -> None:
    """Report hashes and unresolved IDs, never questionnaire answers or question text."""

    try:
        completed_before = _file_identity(completed)
        catalog_before = _file_identity(catalog)
        question_catalog = QuestionnaireCatalog.from_markdown(catalog)
        imported = QuestionnaireImporter(_SystemClock()).import_markdown(
            completed,
            catalog=question_catalog,
            forced_unresolved_question_ids=_FORCED_UNRESOLVED_QUESTION_IDS,
        )
        catalog_sha256 = _sha256_file(catalog)
        if completed_before != _file_identity(completed) or catalog_before != _file_identity(
            catalog
        ):
            raise QuestionnaireImportError("questionnaire inputs changed during inspection")
    except (OSError, QuestionnaireImportError, ValidationError):
        fail("calibration inspection was rejected; verify both questionnaire files")

    counts = Counter(answer.status.value for answer in imported.answers)
    ids_by_status = {
        status.value: [answer.question_id for answer in imported.answers if answer.status is status]
        for status in VerificationStatus
    }
    payload = {
        "catalog_sha256": catalog_sha256,
        "confirmed_for_pilot": False,
        "question_count": len(imported.answers),
        "question_ids_by_status": ids_by_status,
        "source_sha256": imported.source_sha256,
        "status_counts": {status.value: counts[status.value] for status in VerificationStatus},
        "unresolved_question_ids": list(imported.unresolved_question_ids),
    }
    emit_json(payload)


def _write_private_resume_artifact(destination: Path, artifact: dict[str, object]) -> None:
    unresolved = destination.expanduser()
    parent = unresolved.parent.resolve(strict=True)
    if not parent.is_dir():
        raise OSError("private artifact parent is not a directory")
    resolved = parent / unresolved.name
    if resolved.exists():
        raise FileExistsError("private artifact already exists")

    encoded = (
        json.dumps(
            {"artifact": artifact, "artifact_kind": "immutable_resume_metadata", "version": 1},
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")
    descriptor = os.open(resolved, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(resolved, 0o600)
    except OSError:
        resolved.unlink(missing_ok=True)
        raise


def _file_identity(path: Path) -> tuple[int, int, int, int]:
    stat = path.expanduser().resolve(strict=True).stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.expanduser().resolve(strict=True).open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()
