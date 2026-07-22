from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from nope.contracts.enums import ATSKind
from nope.discovery.models import RawJobSnapshot
from nope.parsing.base import (
    ExtractionSource,
    ParseIssue,
    ParseResult,
    RawJobFields,
    build_parse_result,
)
from nope.parsing.extract import (
    embedded_json_mappings,
    fields_from_deterministic_text,
    fields_from_json_ld,
    fields_from_semantic_html,
    json_ld_job_postings,
    parse_json_mapping,
    probe_html,
)

type NativeExtractor = Callable[[Mapping[str, Any], str | None], RawJobFields | None]


def parse_with_priority(
    *,
    parser_name: str,
    parser_version: str,
    ats_kind: ATSKind,
    snapshot: RawJobSnapshot,
    company_hint: str | None,
    native_extractor: NativeExtractor | None,
    native_source: ExtractionSource = ExtractionSource.ATS_STRUCTURED,
) -> ParseResult:
    """Apply the frozen extraction priority without invoking a model or network client."""

    issues: list[ParseIssue] = []
    direct_mapping = parse_json_mapping(snapshot.raw_content)
    if direct_mapping is not None:
        if native_extractor is not None:
            native_fields = native_extractor(direct_mapping, company_hint)
            if native_fields is not None:
                return build_parse_result(
                    parser_name=parser_name,
                    parser_version=parser_version,
                    ats_kind=ats_kind,
                    snapshot=snapshot,
                    extraction_source=native_source,
                    fields=native_fields,
                )
        if _is_job_posting(direct_mapping):
            return build_parse_result(
                parser_name=parser_name,
                parser_version=parser_version,
                ats_kind=ats_kind,
                snapshot=snapshot,
                extraction_source=ExtractionSource.JSON_LD,
                fields=fields_from_json_ld(direct_mapping, company_hint=company_hint),
            )
        issues.append(
            ParseIssue(
                code="unsupported_structured_shape",
                field=None,
                detail="The JSON payload did not match the selected ATS or JobPosting schema.",
                blocking=False,
            )
        )

    probe = probe_html(snapshot.raw_content)
    if native_extractor is not None:
        for mapping in embedded_json_mappings(probe):
            native_fields = native_extractor(mapping, company_hint)
            if native_fields is not None:
                return build_parse_result(
                    parser_name=parser_name,
                    parser_version=parser_version,
                    ats_kind=ats_kind,
                    snapshot=snapshot,
                    extraction_source=native_source,
                    fields=native_fields,
                    issues=tuple(issues),
                )

    json_ld_postings = json_ld_job_postings(probe)
    if json_ld_postings:
        if len(json_ld_postings) > 1:
            issues.append(
                ParseIssue(
                    code="multiple_job_postings",
                    field=None,
                    detail="Multiple JobPosting records were present; the first was selected.",
                    blocking=False,
                )
            )
        return build_parse_result(
            parser_name=parser_name,
            parser_version=parser_version,
            ats_kind=ats_kind,
            snapshot=snapshot,
            extraction_source=ExtractionSource.JSON_LD,
            fields=fields_from_json_ld(json_ld_postings[0], company_hint=company_hint),
            issues=tuple(issues),
        )

    semantic_fields = fields_from_semantic_html(
        probe, company_hint=company_hint, source_url=snapshot.source_url
    )
    if semantic_fields is not None:
        return build_parse_result(
            parser_name=parser_name,
            parser_version=parser_version,
            ats_kind=ats_kind,
            snapshot=snapshot,
            extraction_source=ExtractionSource.SEMANTIC_HTML,
            fields=semantic_fields,
            issues=tuple(issues),
        )

    deterministic_fields = fields_from_deterministic_text(
        probe.visible_text or snapshot.raw_content,
        company_hint=company_hint,
        source_url=snapshot.source_url,
    )
    if deterministic_fields is not None:
        return build_parse_result(
            parser_name=parser_name,
            parser_version=parser_version,
            ats_kind=ats_kind,
            snapshot=snapshot,
            extraction_source=ExtractionSource.DETERMINISTIC_TEXT,
            fields=deterministic_fields,
            issues=tuple(issues),
        )

    issues.append(
        ParseIssue(
            code="no_parseable_job_data",
            field=None,
            detail="No supported structured or semantic job data was found.",
            blocking=True,
        )
    )
    return build_parse_result(
        parser_name=parser_name,
        parser_version=parser_version,
        ats_kind=ats_kind,
        snapshot=snapshot,
        extraction_source=None,
        fields=None,
        issues=tuple(issues),
    )


def _is_job_posting(payload: Mapping[str, Any]) -> bool:
    type_value = payload.get("@type")
    if isinstance(type_value, str):
        return type_value == "JobPosting"
    return isinstance(type_value, list) and "JobPosting" in type_value
