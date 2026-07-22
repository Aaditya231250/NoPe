from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from nope.contracts.enums import ATSKind
from nope.discovery.models import RawJobSnapshot
from nope.parsing.base import ParseResult, RawJobFields, parse_datetime
from nope.parsing.common import parse_with_priority
from nope.parsing.extract import (
    as_mapping,
    as_string,
    enrich_from_description,
    html_to_text,
    salary_from_mapping,
    split_values,
)


class LeverParser:
    ats_kind = ATSKind.LEVER
    name = "lever"
    version = "1.0.0"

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
            native_extractor=_extract_lever,
        )


def _extract_lever(payload: Mapping[str, Any], company_hint: str | None) -> RawJobFields | None:
    job = as_mapping(payload.get("posting")) or payload
    title = as_string(job.get("text") or job.get("title"))
    external_id = as_string(job.get("id"))
    if title is None and external_id is None:
        return None
    categories = as_mapping(job.get("categories")) or {}
    source_company = as_string(job.get("company") or job.get("companyName"))
    description_parts = [
        as_string(job.get("descriptionPlain") or job.get("description")) or "",
        as_string(job.get("additionalPlain") or job.get("additional")) or "",
    ]
    responsibilities: list[str] = []
    raw_lists = job.get("lists")
    if isinstance(raw_lists, list):
        for section_value in raw_lists:
            section = as_mapping(section_value)
            if not section:
                continue
            label = (as_string(section.get("text")) or "").casefold()
            content = html_to_text(as_string(section.get("content")) or "")
            description_parts.append(content)
            if "responsibil" in label or "what you'll do" in label:
                responsibilities.extend(split_values(content))
    description = html_to_text(" ".join(description_parts))
    location_value = categories.get("location") or job.get("workplaceType")
    status = as_string(job.get("state") or job.get("status"))
    if job.get("active") is True and status is None:
        status = "open"
    fields = RawJobFields(
        title=title,
        company_name=source_company or company_hint,
        source_external_id=external_id,
        application_url=as_string(job.get("applyUrl") or job.get("hostedUrl")),
        employment_type=as_string(categories.get("commitment") or job.get("commitment")),
        locations=split_values(location_value),
        required_skills=split_values(job.get("requiredSkills")),
        preferred_skills=split_values(job.get("preferredSkills")),
        responsibilities=tuple(responsibilities),
        salary=salary_from_mapping(job.get("salaryRange") or job.get("salary")),
        posted_at=parse_datetime(job.get("createdAt")),
        closes_at=parse_datetime(job.get("expiresAt")),
        status=status,
        description_text=description,
        evidenced_fields=frozenset(
            key
            for key, present in {
                "title": title is not None,
                "company_name": source_company is not None,
                "source_external_id": external_id is not None,
                "application_url": job.get("applyUrl") is not None
                or job.get("hostedUrl") is not None,
                "employment_type": categories.get("commitment") is not None
                or job.get("commitment") is not None,
                "locations": location_value is not None,
                "required_skills": job.get("requiredSkills") is not None,
                "preferred_skills": job.get("preferredSkills") is not None,
                "responsibilities": bool(responsibilities),
                "salary": salary_from_mapping(job.get("salaryRange") or job.get("salary"))
                is not None,
                "posted_at": parse_datetime(job.get("createdAt")) is not None,
                "closes_at": parse_datetime(job.get("expiresAt")) is not None,
                "status": status is not None,
            }.items()
            if present
        ),
        source_payload=dict(job),
    )
    return enrich_from_description(fields)
