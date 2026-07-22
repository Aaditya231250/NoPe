from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Protocol

from pydantic import AwareDatetime, Field, model_validator

from nope.contracts.base import Confidence, ContractModel, JsonPayload, Sha256
from nope.contracts.enums import ATSKind, OpportunityKind
from nope.contracts.evidence import EvidenceBoundValue, SourceEvidence
from nope.contracts.jobs import CanonicalJob, SalaryRange
from nope.discovery.canonical import (
    canonicalize_url,
    make_company,
    normalize_locations,
    normalize_text,
    stable_job_fingerprint,
    stable_job_id,
)
from nope.discovery.models import RawJobSnapshot
from nope.runtime.hashing import sha256_contract


class ExtractionSource(StrEnum):
    ATS_STRUCTURED = "ats_structured"
    JSON_LD = "json_ld"
    SEMANTIC_HTML = "semantic_html"
    DETERMINISTIC_TEXT = "deterministic_text"


_SOURCE_CONFIDENCE: Mapping[ExtractionSource, float] = {
    ExtractionSource.ATS_STRUCTURED: 0.98,
    ExtractionSource.JSON_LD: 0.94,
    ExtractionSource.SEMANTIC_HTML: 0.82,
    ExtractionSource.DETERMINISTIC_TEXT: 0.65,
}


class ParseIssue(ContractModel):
    code: str
    field: str | None
    detail: str
    blocking: bool


class ParserCapability(ContractModel):
    ats_kind: ATSKind
    discovery_supported: bool
    parsing_supported: bool
    submission_supported: bool


class RawJobFields(ContractModel):
    title: str | None = None
    company_name: str | None = None
    source_external_id: str | None = None
    application_url: str | None = None
    employment_type: str | None = None
    locations: tuple[str, ...] = ()
    remote_policy: str | None = None
    requested_experience_years: Decimal | None = Field(default=None, ge=0)
    graduation_window: str | None = None
    required_skills: tuple[str, ...] = ()
    preferred_skills: tuple[str, ...] = ()
    responsibilities: tuple[str, ...] = ()
    authorization_text: str | None = None
    sponsorship: str | None = None
    salary: SalaryRange | None = None
    posted_at: AwareDatetime | None = None
    closes_at: AwareDatetime | None = None
    status: str | None = None
    description_text: str = ""
    evidenced_fields: frozenset[str] = frozenset()
    source_payload: JsonPayload | None = None


class ParseResult(ContractModel):
    parser_name: str
    parser_version: str
    ats_kind: ATSKind
    snapshot_id: Sha256
    content_sha256: Sha256
    extraction_source: ExtractionSource | None
    job: CanonicalJob | None
    evidence: tuple[SourceEvidence, ...]
    issues: tuple[ParseIssue, ...]
    parsed_payload: JsonPayload | None

    @model_validator(mode="after")
    def require_blocking_issue_for_failed_parse(self) -> ParseResult:
        if self.job is None and not any(issue.blocking for issue in self.issues):
            raise ValueError("a parse without a canonical job requires a blocking issue")
        return self


class JobParser(Protocol):
    ats_kind: ATSKind
    name: str
    version: str

    def parse(
        self,
        snapshot: RawJobSnapshot,
        *,
        company_hint: str | None = None,
    ) -> ParseResult: ...


def parser_capability(ats_kind: ATSKind) -> ParserCapability:
    submit_supported = ats_kind in {ATSKind.ASHBY, ATSKind.GREENHOUSE, ATSKind.LEVER}
    return ParserCapability(
        ats_kind=ats_kind,
        discovery_supported=True,
        parsing_supported=True,
        submission_supported=submit_supported,
    )


def build_parse_result(
    *,
    parser_name: str,
    parser_version: str,
    ats_kind: ATSKind,
    snapshot: RawJobSnapshot,
    extraction_source: ExtractionSource | None,
    fields: RawJobFields | None,
    issues: tuple[ParseIssue, ...] = (),
) -> ParseResult:
    if fields is None or extraction_source is None:
        parse_issues = issues or (
            ParseIssue(
                code="no_parseable_job_data",
                field=None,
                detail="No supported structured or semantic job data was found.",
                blocking=True,
            ),
        )
        return ParseResult(
            parser_name=parser_name,
            parser_version=parser_version,
            ats_kind=ats_kind,
            snapshot_id=snapshot.snapshot_id,
            content_sha256=snapshot.content_sha256,
            extraction_source=None,
            job=None,
            evidence=(),
            issues=parse_issues,
            parsed_payload=None,
        )

    mutable_issues = list(issues)
    title = normalize_text(fields.title or "")
    company_name = normalize_text(fields.company_name or "")
    if not title:
        mutable_issues.append(
            ParseIssue(
                code="missing_required_identity",
                field="title",
                detail="The parser did not find an explicit job title.",
                blocking=True,
            )
        )
    if not company_name:
        mutable_issues.append(
            ParseIssue(
                code="missing_required_identity",
                field="company_name",
                detail="The source omitted company identity and no operator hint was supplied.",
                blocking=True,
            )
        )
    if any(issue.blocking for issue in mutable_issues):
        return ParseResult(
            parser_name=parser_name,
            parser_version=parser_version,
            ats_kind=ats_kind,
            snapshot_id=snapshot.snapshot_id,
            content_sha256=snapshot.content_sha256,
            extraction_source=extraction_source,
            job=None,
            evidence=(),
            issues=tuple(mutable_issues),
            parsed_payload=fields.source_payload,
        )

    confidence = _SOURCE_CONFIDENCE[extraction_source]
    evidence = _make_evidence(snapshot, parser_name, extraction_source, fields, confidence)
    evidence_by_field = {item.supports.removeprefix("job."): item.evidence_id for item in evidence}

    canonical_url = canonicalize_url(snapshot.source_url)
    application_url: str | None = None
    if fields.application_url:
        try:
            application_url = canonicalize_url(fields.application_url)
        except ValueError:
            mutable_issues.append(
                ParseIssue(
                    code="invalid_optional_url",
                    field="application_url",
                    detail="The extracted application URL was not an absolute HTTP(S) URL.",
                    blocking=False,
                )
            )
    locations = normalize_locations(fields.locations)
    source_external_id = (
        normalize_text(fields.source_external_id) if fields.source_external_id else None
    )
    fingerprint = stable_job_fingerprint(
        company_name=company_name,
        title=title,
        locations=locations,
        ats_kind=ats_kind,
        source_external_id=source_external_id,
        canonical_url=canonical_url,
    )
    opportunity_kind = OpportunityKind.JOB
    company = make_company(company_name)
    job = CanonicalJob(
        job_id=stable_job_id(fingerprint, opportunity_kind),
        fingerprint=fingerprint,
        opportunity_kind=opportunity_kind,
        ats_kind=ats_kind,
        source_external_id=source_external_id,
        application_url=application_url,
        canonical_url=canonical_url,
        company_id=company.company_id,
        company_name=company.canonical_name,
        title=title,
        role_family=_classify_role_family(title),
        level=_extract_level(title),
        employment_type=(
            normalize_text(fields.employment_type) if fields.employment_type else None
        ),
        locations=locations,
        remote_policy=_bound_value(
            "remote_policy", fields.remote_policy, evidence_by_field, confidence, snapshot
        ),
        requested_experience_years=_bound_value(
            "requested_experience_years",
            fields.requested_experience_years,
            evidence_by_field,
            confidence,
            snapshot,
        ),
        graduation_window=_bound_value(
            "graduation_window", fields.graduation_window, evidence_by_field, confidence, snapshot
        ),
        required_skills=tuple(normalize_text(skill) for skill in fields.required_skills),
        preferred_skills=tuple(normalize_text(skill) for skill in fields.preferred_skills),
        responsibilities=tuple(
            normalize_text(responsibility) for responsibility in fields.responsibilities
        ),
        authorization_text=_bound_value(
            "authorization_text", fields.authorization_text, evidence_by_field, confidence, snapshot
        ),
        sponsorship=_bound_value(
            "sponsorship", fields.sponsorship, evidence_by_field, confidence, snapshot
        ),
        salary=_bound_value("salary", fields.salary, evidence_by_field, confidence, snapshot),
        posted_at=_bound_value(
            "posted_at", fields.posted_at, evidence_by_field, confidence, snapshot
        ),
        closes_at=_bound_value(
            "closes_at", fields.closes_at, evidence_by_field, confidence, snapshot
        ),
        status=_bound_value("status", fields.status, evidence_by_field, confidence, snapshot),
        parser_confidence=confidence,
        source_evidence_ids=tuple(item.evidence_id for item in evidence),
    )
    return ParseResult(
        parser_name=parser_name,
        parser_version=parser_version,
        ats_kind=ats_kind,
        snapshot_id=snapshot.snapshot_id,
        content_sha256=snapshot.content_sha256,
        extraction_source=extraction_source,
        job=job,
        evidence=evidence,
        issues=tuple(mutable_issues),
        parsed_payload=fields.source_payload,
    )


def _make_evidence(
    snapshot: RawJobSnapshot,
    parser_name: str,
    source: ExtractionSource,
    fields: RawJobFields,
    confidence: Confidence,
) -> tuple[SourceEvidence, ...]:
    evidence: list[SourceEvidence] = []
    for field_name in sorted(fields.evidenced_fields):
        supports = f"job.{field_name}"
        evidence_hash = sha256_contract({"snapshot": snapshot.snapshot_id, "supports": supports})
        evidence_id = f"evidence_{evidence_hash[:24]}"
        evidence.append(
            SourceEvidence(
                evidence_id=evidence_id,
                source_kind=f"{parser_name}:{source.value}",
                source_locator=snapshot.source_url,
                retrieved_at=snapshot.retrieved_at,
                content_sha256=snapshot.content_sha256,
                supports=supports,
                confidence=confidence,
                artifact_path=snapshot.artifact_path,
            )
        )
    return tuple(evidence)


def _bound_value[T](
    field_name: str,
    value: T | None,
    evidence_by_field: Mapping[str, str],
    confidence: Confidence,
    snapshot: RawJobSnapshot,
) -> EvidenceBoundValue[T]:
    evidence_id = evidence_by_field.get(field_name)
    return EvidenceBoundValue[T](
        value=value,
        evidence_ids=(evidence_id,) if value is not None and evidence_id else (),
        confidence=confidence if value is not None and evidence_id else 0.0,
        observed_at=snapshot.retrieved_at,
    )


def _classify_role_family(title: str) -> str:
    normalized = title.casefold()
    if any(token in normalized for token in ("data scientist", "machine learning", " ai ")):
        return "machine_learning"
    if any(token in normalized for token in ("security", "cyber")):
        return "security_engineering"
    if any(token in normalized for token in ("product manager", "program manager")):
        return "product_management"
    if any(token in normalized for token in ("software", "developer", "backend", "frontend")):
        return "software_engineering"
    return "unknown"


def _extract_level(title: str) -> str | None:
    normalized = title.casefold()
    levels = (
        ("intern", "intern"),
        ("new grad", "new_grad"),
        ("graduate", "graduate"),
        ("junior", "junior"),
        ("senior", "senior"),
        ("staff", "staff"),
        ("principal", "principal"),
        ("manager", "manager"),
        ("director", "director"),
    )
    return next((level for marker, level in levels if marker in normalized), None)


def parse_datetime(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else None
    if isinstance(value, int | float) and not isinstance(value, bool):
        timestamp = float(value) / 1000.0 if float(value) > 10_000_000_000 else float(value)
        try:
            return datetime.fromtimestamp(timestamp, tz=UTC)
        except (OSError, OverflowError, ValueError):
            return None
    if not isinstance(value, str) or not value.strip():
        return None
    candidate = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None
