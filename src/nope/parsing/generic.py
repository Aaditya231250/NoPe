from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from nope.contracts.enums import ATSKind
from nope.discovery.models import RawJobSnapshot
from nope.parsing.base import ExtractionSource, ParseResult, RawJobFields, parse_datetime
from nope.parsing.common import parse_with_priority
from nope.parsing.extract import (
    as_mapping,
    as_string,
    enrich_from_description,
    html_to_text,
    salary_from_mapping,
    split_values,
)


class GenericParser:
    """Discovery-only parser for non-validated ATS and career pages."""

    ats_kind = ATSKind.GENERIC
    name = "generic"
    version = "1.0.0"
    submission_supported = False

    def parse(
        self,
        snapshot: RawJobSnapshot,
        *,
        company_hint: str | None = None,
    ) -> ParseResult:
        return parse_with_priority(
            parser_name=self.name,
            parser_version=self.version,
            ats_kind=self.ats_kind,
            snapshot=snapshot,
            company_hint=company_hint,
            native_extractor=_extract_explicit_generic_mapping,
            native_source=ExtractionSource.DETERMINISTIC_TEXT,
        )


def _extract_explicit_generic_mapping(
    payload: Mapping[str, Any], company_hint: str | None
) -> RawJobFields | None:
    type_value = payload.get("@type")
    if type_value == "JobPosting" or (isinstance(type_value, list) and "JobPosting" in type_value):
        return None
    title = as_string(payload.get("title") or payload.get("jobTitle"))
    if title is None:
        return None
    company_value = payload.get("company") or payload.get("companyName")
    company_mapping = as_mapping(company_value)
    source_company = (
        as_string(company_mapping.get("name")) if company_mapping else as_string(company_value)
    )
    description = html_to_text(
        as_string(payload.get("description") or payload.get("descriptionHtml")) or ""
    )
    salary = salary_from_mapping(payload.get("salary") or payload.get("compensation"))
    locations = split_values(payload.get("locations") or payload.get("location"))
    fields = RawJobFields(
        title=title,
        company_name=source_company or company_hint,
        source_external_id=as_string(payload.get("id") or payload.get("jobId")),
        application_url=as_string(payload.get("applicationUrl") or payload.get("url")),
        employment_type=as_string(payload.get("employmentType")),
        locations=locations,
        required_skills=split_values(payload.get("requiredSkills")),
        preferred_skills=split_values(payload.get("preferredSkills")),
        responsibilities=split_values(payload.get("responsibilities")),
        salary=salary,
        posted_at=parse_datetime(payload.get("postedAt") or payload.get("datePosted")),
        closes_at=parse_datetime(payload.get("closesAt") or payload.get("validThrough")),
        status=as_string(payload.get("status")),
        description_text=description,
        evidenced_fields=frozenset(
            key
            for key, present in {
                "title": True,
                "company_name": source_company is not None,
                "source_external_id": payload.get("id") is not None
                or payload.get("jobId") is not None,
                "application_url": payload.get("applicationUrl") is not None
                or payload.get("url") is not None,
                "employment_type": payload.get("employmentType") is not None,
                "locations": bool(locations),
                "required_skills": payload.get("requiredSkills") is not None,
                "preferred_skills": payload.get("preferredSkills") is not None,
                "responsibilities": payload.get("responsibilities") is not None,
                "salary": salary is not None,
                "posted_at": parse_datetime(payload.get("postedAt") or payload.get("datePosted"))
                is not None,
                "closes_at": parse_datetime(payload.get("closesAt") or payload.get("validThrough"))
                is not None,
                "status": payload.get("status") is not None,
            }.items()
            if present
        ),
        source_payload=dict(payload),
    )
    return enrich_from_description(fields)
