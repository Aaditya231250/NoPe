from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer
from pydantic import TypeAdapter, ValidationError

from nope.cli._output import emit_json, fail
from nope.contracts.enums import ATSKind
from nope.discovery.sources import load_fixture_snapshot, manual_url_seeds
from nope.parsing import parser_for

discovery_app = typer.Typer(
    no_args_is_help=True,
    help="Inspect deterministic discovery inputs without fetching public URLs.",
)
_AWARE_DATETIME = TypeAdapter(datetime)


@discovery_app.command("manual-seeds")
def inspect_manual_seeds(
    urls: Annotated[list[str], typer.Argument(help="Operator-provided public job URLs.")],
    ats_kind: Annotated[ATSKind, typer.Option("--ats-kind")] = ATSKind.UNKNOWN,
) -> None:
    """Canonicalize and deduplicate operator seeds; this command never opens them."""

    try:
        seeds = manual_url_seeds(urls, ats_hint=ats_kind)
    except (ValueError, ValidationError):
        fail("one or more manual discovery URLs were rejected")
    emit_json(
        {
            "network_accessed": False,
            "seed_count": len(seeds),
            "seeds": [
                {
                    "ats_kind": seed.ats_hint.value,
                    "provenance_kind": seed.provenance.kind,
                    "seed_id": seed.seed_id,
                    "url": seed.url,
                }
                for seed in seeds
            ],
        }
    )


@discovery_app.command("fixture-parse")
def inspect_fixture_parse(
    fixture: Annotated[Path, typer.Argument(help="Local UTF-8 fixture file.")],
    source_url: Annotated[str, typer.Option("--source-url")],
    ats_kind: Annotated[ATSKind, typer.Option("--ats-kind")],
    retrieved_at: Annotated[
        str,
        typer.Option(
            "--retrieved-at",
            help="Timezone-aware ISO-8601 timestamp used for deterministic snapshot identity.",
        ),
    ],
    company_hint: Annotated[str | None, typer.Option("--company-hint")] = None,
) -> None:
    """Parse an already-local fixture through the frozen ATS parser registry."""

    try:
        timestamp = _AWARE_DATETIME.validate_python(retrieved_at)
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("retrieved_at must be timezone-aware")
        snapshot = load_fixture_snapshot(
            fixture,
            source_url=source_url,
            ats_hint=ats_kind,
            retrieved_at=timestamp,
        )
        result = parser_for(ats_kind).parse(snapshot, company_hint=company_hint)
    except (OSError, UnicodeError, ValueError, ValidationError):
        fail("fixture parsing was rejected; verify the fixture, URL, ATS kind, and timestamp")

    job = result.job
    emit_json(
        {
            "network_accessed": False,
            "parse": {
                "ats_kind": result.ats_kind.value,
                "blocking_issue_codes": sorted(
                    issue.code for issue in result.issues if issue.blocking
                ),
                "extraction_source": (
                    result.extraction_source.value if result.extraction_source else None
                ),
                "issue_codes": sorted(issue.code for issue in result.issues),
                "parser_name": result.parser_name,
                "parser_version": result.parser_version,
                "success": job is not None,
            },
            "job": (
                None
                if job is None
                else {
                    "application_url": job.application_url,
                    "ats_kind": job.ats_kind.value,
                    "canonical_url": job.canonical_url,
                    "company_id": job.company_id,
                    "company_name": job.company_name,
                    "fingerprint": job.fingerprint,
                    "job_id": job.job_id,
                    "level": job.level,
                    "parser_confidence": job.parser_confidence,
                    "role_family": job.role_family,
                    "title": job.title,
                }
            ),
            "snapshot": {
                "content_sha256": snapshot.content_sha256,
                "content_type": snapshot.content_type,
                "snapshot_id": snapshot.snapshot_id,
            },
        }
    )
    if job is None:
        fail("fixture did not contain a safely parseable job", code=2)
