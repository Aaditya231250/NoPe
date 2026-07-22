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


class GreenhouseParser:
    ats_kind = ATSKind.GREENHOUSE
    name = "greenhouse"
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
            native_extractor=_extract_greenhouse,
        )


def _extract_greenhouse(
    payload: Mapping[str, Any], company_hint: str | None
) -> RawJobFields | None:
    job = as_mapping(payload.get("job")) or payload
    title = as_string(job.get("title"))
    external_id = as_string(job.get("id"))
    if title is None and external_id is None:
        return None
    location = as_mapping(job.get("location"))
    location_value: object = location.get("name") if location else job.get("location")
    company = as_mapping(job.get("company"))
    source_company = as_string(job.get("company_name")) or (
        as_string(company.get("name")) if company else None
    )
    description = html_to_text(as_string(job.get("content") or job.get("description")) or "")
    salary = salary_from_mapping(job.get("salary") or job.get("pay_range"))
    status = as_string(job.get("status")) or ("open" if job.get("active") is True else None)
    fields = RawJobFields(
        title=title,
        company_name=source_company or company_hint,
        source_external_id=external_id,
        application_url=as_string(job.get("absolute_url") or job.get("application_url")),
        employment_type=as_string(job.get("employment_type")),
        locations=split_values(location_value),
        required_skills=split_values(job.get("required_skills")),
        preferred_skills=split_values(job.get("preferred_skills")),
        responsibilities=split_values(job.get("responsibilities")),
        salary=salary,
        posted_at=parse_datetime(job.get("created_at") or job.get("first_published")),
        closes_at=parse_datetime(job.get("expires_at")),
        status=status,
        description_text=description,
        evidenced_fields=frozenset(
            key
            for key, present in {
                "title": title is not None,
                "company_name": source_company is not None,
                "source_external_id": external_id is not None,
                "application_url": job.get("absolute_url") is not None
                or job.get("application_url") is not None,
                "employment_type": job.get("employment_type") is not None,
                "locations": location_value is not None,
                "required_skills": job.get("required_skills") is not None,
                "preferred_skills": job.get("preferred_skills") is not None,
                "responsibilities": job.get("responsibilities") is not None,
                "salary": salary is not None,
                "posted_at": parse_datetime(job.get("created_at") or job.get("first_published"))
                is not None,
                "closes_at": parse_datetime(job.get("expires_at")) is not None,
                "status": status is not None,
            }.items()
            if present
        ),
        source_payload=dict(job),
    )
    return enrich_from_description(fields)
