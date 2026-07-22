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


class AshbyParser:
    ats_kind = ATSKind.ASHBY
    name = "ashby"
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
            native_extractor=_extract_ashby,
        )


def _extract_ashby(payload: Mapping[str, Any], company_hint: str | None) -> RawJobFields | None:
    job = as_mapping(payload.get("job")) or payload
    title = as_string(job.get("title"))
    external_id = as_string(job.get("id") or job.get("jobId"))
    if title is None and external_id is None:
        return None
    organization = as_mapping(job.get("organization"))
    source_company = as_string(job.get("companyName")) or (
        as_string(organization.get("name")) if organization else None
    )
    description = html_to_text(
        as_string(
            job.get("descriptionPlain") or job.get("descriptionHtml") or job.get("description")
        )
        or ""
    )
    locations = split_values(job.get("locationName") or job.get("location") or job.get("locations"))
    is_listed = job.get("isListed")
    status = (
        "open"
        if is_listed is True
        else "closed"
        if is_listed is False
        else as_string(job.get("status"))
    )
    source_presence = {
        "title": title is not None,
        "company_name": source_company is not None,
        "source_external_id": external_id is not None,
        "application_url": job.get("applicationUrl") is not None,
        "employment_type": job.get("employmentType") is not None,
        "locations": bool(locations),
        "required_skills": job.get("requiredSkills") is not None,
        "preferred_skills": job.get("preferredSkills") is not None,
        "responsibilities": job.get("responsibilities") is not None,
        "salary": salary_from_mapping(job.get("compensation") or job.get("salary")) is not None,
        "posted_at": parse_datetime(job.get("publishedAt") or job.get("postedAt")) is not None,
        "closes_at": parse_datetime(job.get("closesAt")) is not None,
        "status": status is not None,
    }
    fields = RawJobFields(
        title=title,
        company_name=source_company or company_hint,
        source_external_id=external_id,
        application_url=as_string(job.get("applicationUrl") or job.get("jobUrl")),
        employment_type=as_string(job.get("employmentType")),
        locations=locations,
        required_skills=split_values(job.get("requiredSkills")),
        preferred_skills=split_values(job.get("preferredSkills")),
        responsibilities=split_values(job.get("responsibilities")),
        salary=salary_from_mapping(job.get("compensation") or job.get("salary")),
        posted_at=parse_datetime(job.get("publishedAt") or job.get("postedAt")),
        closes_at=parse_datetime(job.get("closesAt")),
        status=status,
        description_text=description,
        evidenced_fields=frozenset(key for key, present in source_presence.items() if present),
        source_payload=dict(job),
    )
    return enrich_from_description(fields)
