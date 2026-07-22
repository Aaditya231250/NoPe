from __future__ import annotations

import html
import json
import re
from collections.abc import Iterable, Mapping
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from typing import Any

from nope.contracts.jobs import SalaryRange
from nope.discovery.canonical import normalize_text
from nope.parsing.base import RawJobFields, parse_datetime

_EXPERIENCE_PATTERN = re.compile(
    r"(?i)\b(?:minimum(?:\s+of)?|at\s+least|requires?|have)?\s*"
    r"(?P<years>\d{1,2})(?:\s*\+|\s*(?:-|to)\s*\d{1,2})?\s+years?\s+of\s+experience\b"
)
_GRADUATION_PATTERN = re.compile(
    r"(?i)\b(?:graduat(?:e|ed|ing|ion)|class\s+of)[^.\n]{0,80}\b"
    r"(?:20\d{2})(?:\s*[-\N{EN DASH}]\s*20\d{2})?\b"
)
_AUTHORIZATION_PATTERN = re.compile(
    r"(?i)(?:legally\s+authorized|work\s+authori[sz]ation|citizenship|required\s+to\s+work)"
)
_SPONSORSHIP_PATTERN = re.compile(r"(?i)(?:visa\s+sponsorship|sponsorship|sponsor\s+(?:a\s+)?visa)")
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+|\n+")
_LIST_SPLIT = re.compile(r"\s*(?:\n|,|;|\|)\s*")


class HTMLProbe(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.metadata: dict[str, str] = {}
        self.json_scripts: list[tuple[str, str]] = []
        self.links: dict[str, str] = {}
        self.title_parts: list[str] = []
        self.h1_parts: list[str] = []
        self.text_parts: list[str] = []
        self._script_type: str | None = None
        self._script_parts: list[str] = []
        self._in_title = False
        self._h1_depth = 0
        self._ignored_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = {key.casefold(): value or "" for key, value in attrs}
        normalized_tag = tag.casefold()
        if normalized_tag == "meta":
            key = attributes.get("property") or attributes.get("name")
            content = attributes.get("content")
            if key and content:
                self.metadata[key.casefold()] = normalize_text(content)
        elif normalized_tag == "link":
            relation = attributes.get("rel", "").casefold()
            href = attributes.get("href")
            if relation and href:
                self.links[relation] = href
        elif normalized_tag == "script":
            self._script_type = attributes.get("type", "").casefold()
            self._script_parts = []
            self._ignored_depth += 1
        elif normalized_tag == "title":
            self._in_title = True
        elif normalized_tag == "h1":
            self._h1_depth += 1
        elif normalized_tag in {"style", "noscript", "svg"}:
            self._ignored_depth += 1

    def handle_endtag(self, tag: str) -> None:
        normalized_tag = tag.casefold()
        if normalized_tag == "script":
            script_text = "".join(self._script_parts).strip()
            if script_text:
                self.json_scripts.append((self._script_type or "", script_text))
            self._script_type = None
            self._script_parts = []
            self._ignored_depth = max(0, self._ignored_depth - 1)
        elif normalized_tag == "title":
            self._in_title = False
        elif normalized_tag == "h1":
            self._h1_depth = max(0, self._h1_depth - 1)
        elif normalized_tag in {"style", "noscript", "svg"}:
            self._ignored_depth = max(0, self._ignored_depth - 1)

    def handle_data(self, data: str) -> None:
        if self._script_type is not None:
            self._script_parts.append(data)
            return
        text = normalize_text(data)
        if not text or self._ignored_depth:
            return
        self.text_parts.append(text)
        if self._in_title:
            self.title_parts.append(text)
        if self._h1_depth:
            self.h1_parts.append(text)

    @property
    def visible_text(self) -> str:
        return normalize_text(" ".join(self.text_parts))

    @property
    def title(self) -> str | None:
        title = normalize_text(" ".join(self.title_parts))
        return title or None

    @property
    def h1(self) -> str | None:
        heading = normalize_text(" ".join(self.h1_parts))
        return heading or None


def probe_html(raw_html: str) -> HTMLProbe:
    probe = HTMLProbe()
    probe.feed(raw_html)
    probe.close()
    return probe


def parse_json_mapping(raw_content: str) -> Mapping[str, Any] | None:
    try:
        payload = json.loads(raw_content)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def embedded_json_mappings(probe: HTMLProbe) -> tuple[Mapping[str, Any], ...]:
    mappings: list[Mapping[str, Any]] = []
    for script_type, script_text in probe.json_scripts:
        if "json" not in script_type:
            continue
        try:
            payload = json.loads(script_text)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            mappings.append(payload)
    return tuple(mappings)


def json_ld_job_postings(probe: HTMLProbe) -> tuple[Mapping[str, Any], ...]:
    postings: list[Mapping[str, Any]] = []
    for script_type, script_text in probe.json_scripts:
        if script_type != "application/ld+json":
            continue
        try:
            payload = json.loads(script_text)
        except json.JSONDecodeError:
            continue
        postings.extend(_walk_job_postings(payload))
    return tuple(postings)


def fields_from_json_ld(
    payload: Mapping[str, Any],
    *,
    company_hint: str | None,
) -> RawJobFields:
    hiring = as_mapping(payload.get("hiringOrganization"))
    company_name = as_string(hiring.get("name")) if hiring else None
    company_name = company_name or company_hint
    locations = _json_ld_locations(payload)
    description = html_to_text(as_string(payload.get("description")) or "")
    salary = salary_from_json_ld(payload.get("baseSalary"))
    application_url = as_string(payload.get("url"))
    fields = RawJobFields(
        title=as_string(payload.get("title")),
        company_name=company_name,
        source_external_id=as_string(payload.get("identifier")),
        application_url=application_url,
        employment_type=as_string(payload.get("employmentType")),
        locations=locations,
        salary=salary,
        posted_at=parse_datetime(payload.get("datePosted")),
        closes_at=parse_datetime(payload.get("validThrough")),
        status=as_string(payload.get("jobStatus")),
        description_text=description,
        evidenced_fields=frozenset(
            field_name
            for field_name, present in {
                "title": payload.get("title") is not None,
                "company_name": hiring is not None and hiring.get("name") is not None,
                "source_external_id": payload.get("identifier") is not None,
                "application_url": application_url is not None,
                "employment_type": payload.get("employmentType") is not None,
                "locations": bool(locations),
                "salary": salary is not None,
                "posted_at": parse_datetime(payload.get("datePosted")) is not None,
                "closes_at": parse_datetime(payload.get("validThrough")) is not None,
                "status": payload.get("jobStatus") is not None,
            }.items()
            if present
        ),
        source_payload=dict(payload),
    )
    return enrich_from_description(fields)


def fields_from_semantic_html(
    probe: HTMLProbe,
    *,
    company_hint: str | None,
    source_url: str,
) -> RawJobFields | None:
    title = probe.h1 or probe.metadata.get("og:title") or probe.title
    company_from_source = probe.metadata.get("og:site_name")
    company_name = company_from_source or company_hint
    if not title and not company_name:
        return None
    application_url = (
        probe.metadata.get("job:application_url") or probe.links.get("canonical") or source_url
    )
    locations = split_values(
        probe.metadata.get("job:location") or probe.metadata.get("job_location")
    )
    fields = RawJobFields(
        title=title,
        company_name=company_name,
        application_url=application_url,
        employment_type=probe.metadata.get("job:employment_type"),
        locations=locations,
        status=probe.metadata.get("job:status"),
        description_text=probe.visible_text,
        evidenced_fields=frozenset(
            field_name
            for field_name, present in {
                "title": title is not None,
                "company_name": company_from_source is not None,
                "application_url": application_url is not None,
                "employment_type": "job:employment_type" in probe.metadata,
                "locations": bool(locations),
                "status": "job:status" in probe.metadata,
            }.items()
            if present
        ),
        source_payload=dict(probe.metadata),
    )
    return enrich_from_description(fields)


def fields_from_deterministic_text(
    text: str,
    *,
    company_hint: str | None,
    source_url: str,
) -> RawJobFields | None:
    """Extract only explicitly labelled identity fields from otherwise unstructured text."""

    normalized = normalize_text(text)
    title_match = re.search(r"(?i)\b(?:job\s+title|role)\s*:\s*([^|;]{2,120})", normalized)
    company_match = re.search(r"(?i)\bcompany\s*:\s*([^|;]{2,120})", normalized)
    title = normalize_text(title_match.group(1)) if title_match else None
    source_company = normalize_text(company_match.group(1)) if company_match else None
    if not title:
        return None
    fields = RawJobFields(
        title=title,
        company_name=source_company or company_hint,
        application_url=source_url,
        description_text=normalized,
        evidenced_fields=frozenset(
            {"title", "application_url"} | ({"company_name"} if source_company else set())
        ),
        source_payload={"deterministic_text": normalized},
    )
    return enrich_from_description(fields)


def enrich_from_description(fields: RawJobFields) -> RawJobFields:
    description = fields.description_text
    updates: dict[str, object] = {}
    evidenced = set(fields.evidenced_fields)
    experience_match = _EXPERIENCE_PATTERN.search(description)
    if fields.requested_experience_years is None and experience_match:
        updates["requested_experience_years"] = Decimal(experience_match.group("years"))
        evidenced.add("requested_experience_years")
    graduation_match = _GRADUATION_PATTERN.search(description)
    if fields.graduation_window is None and graduation_match:
        updates["graduation_window"] = normalize_text(graduation_match.group(0))
        evidenced.add("graduation_window")
    if fields.authorization_text is None:
        sentence = first_matching_sentence(description, _AUTHORIZATION_PATTERN)
        if sentence:
            updates["authorization_text"] = sentence
            evidenced.add("authorization_text")
    if fields.sponsorship is None:
        sentence = first_matching_sentence(description, _SPONSORSHIP_PATTERN)
        if sentence:
            updates["sponsorship"] = sentence
            evidenced.add("sponsorship")
    if fields.remote_policy is None:
        remote_policy = explicit_remote_policy(fields.locations, description)
        if remote_policy:
            updates["remote_policy"] = remote_policy
            evidenced.add("remote_policy")
    updates["evidenced_fields"] = frozenset(evidenced)
    return fields.model_copy(update=updates)


def explicit_remote_policy(locations: Iterable[str], description: str) -> str | None:
    combined = " ".join((*locations, description)).casefold()
    remote_match = re.search(r"\bfully\s+remote\b|\bremote(?:-|\s+)only\b", combined)
    remote_negated = re.search(
        r"\b(?:not|isn't|is\s+not)\s+(?:a\s+)?(?:fully\s+)?remote\b|\bno\s+remote\b",
        combined,
    )
    if remote_match and not remote_negated:
        return "remote"
    hybrid_match = re.search(r"\bhybrid\b", combined)
    hybrid_negated = re.search(r"\b(?:not|isn't|is\s+not)\s+(?:a\s+)?hybrid\b", combined)
    if hybrid_match and not hybrid_negated:
        return "hybrid"
    onsite_match = re.search(r"\bon(?:-|\s+)site\b|\bin(?:-|\s+)office\b", combined)
    onsite_negated = re.search(
        r"\b(?:not|isn't|is\s+not)\s+(?:an?\s+)?(?:on(?:-|\s+)site|in(?:-|\s+)office)\b",
        combined,
    )
    if onsite_match and not onsite_negated:
        return "on_site"
    return None


def first_matching_sentence(text: str, pattern: re.Pattern[str]) -> str | None:
    for sentence in _SENTENCE_BOUNDARY.split(text):
        normalized = normalize_text(sentence)
        if pattern.search(normalized):
            return normalized[:500]
    return None


def salary_from_json_ld(value: object) -> SalaryRange | None:
    salary = as_mapping(value)
    if salary is None:
        return None
    currency = as_string(salary.get("currency"))
    value_mapping = as_mapping(salary.get("value")) or salary
    minimum = as_decimal(value_mapping.get("minValue"))
    maximum = as_decimal(value_mapping.get("maxValue"))
    exact = as_decimal(value_mapping.get("value"))
    if minimum is None and maximum is None and exact is not None:
        minimum = maximum = exact
    if minimum is None and maximum is None:
        return None
    return SalaryRange(
        minimum=minimum,
        maximum=maximum,
        currency=currency,
        period=as_string(value_mapping.get("unitText")),
    )


def salary_from_mapping(value: object) -> SalaryRange | None:
    salary = as_mapping(value)
    if salary is None:
        return None
    minimum = as_decimal(salary.get("minimum") or salary.get("min") or salary.get("minValue"))
    maximum = as_decimal(salary.get("maximum") or salary.get("max") or salary.get("maxValue"))
    if minimum is None and maximum is None:
        exact = as_decimal(salary.get("value"))
        minimum = maximum = exact
    if minimum is None and maximum is None:
        return None
    return SalaryRange(
        minimum=minimum,
        maximum=maximum,
        currency=as_string(salary.get("currency")),
        period=as_string(salary.get("period") or salary.get("unitText")),
    )


def as_mapping(value: object) -> Mapping[str, Any] | None:
    return value if isinstance(value, dict) else None


def as_string(value: object) -> str | None:
    if isinstance(value, str):
        normalized = normalize_text(html.unescape(value))
        return normalized or None
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, dict):
        nested = value.get("value")
        return as_string(nested)
    return None


def as_decimal(value: object) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, str | int | float | Decimal):
        return None
    try:
        result = Decimal(str(value).replace(",", "").strip())
    except InvalidOperation:
        return None
    return result if result >= 0 else None


def split_values(value: object) -> tuple[str, ...]:
    if isinstance(value, list | tuple):
        values = [item for item in (as_string(item) for item in value) if item]
        return tuple(values)
    text = as_string(value)
    return tuple(item for item in _LIST_SPLIT.split(text) if item) if text else ()


def html_to_text(value: str) -> str:
    return probe_html(value).visible_text if "<" in value else normalize_text(html.unescape(value))


def _walk_job_postings(value: object) -> list[Mapping[str, Any]]:
    postings: list[Mapping[str, Any]] = []
    if isinstance(value, dict):
        type_value = value.get("@type")
        types = (
            {type_value}
            if isinstance(type_value, str)
            else {item for item in type_value if isinstance(item, str)}
            if isinstance(type_value, list)
            else set()
        )
        if "JobPosting" in types:
            postings.append(value)
        for nested in value.values():
            postings.extend(_walk_job_postings(nested))
    elif isinstance(value, list):
        for nested in value:
            postings.extend(_walk_job_postings(nested))
    return postings


def _json_ld_locations(payload: Mapping[str, Any]) -> tuple[str, ...]:
    raw_locations = payload.get("jobLocation")
    values = raw_locations if isinstance(raw_locations, list) else [raw_locations]
    locations: list[str] = []
    for value in values:
        location = as_mapping(value)
        if not location:
            continue
        address = as_mapping(location.get("address")) or location
        parts = [
            as_string(address.get(key))
            for key in ("addressLocality", "addressRegion", "addressCountry")
        ]
        joined = ", ".join(part for part in parts if part)
        if joined:
            locations.append(joined)
    applicant_location = as_mapping(payload.get("applicantLocationRequirements"))
    if applicant_location:
        name = as_string(applicant_location.get("name"))
        if name:
            locations.append(name)
    job_location_type = as_string(payload.get("jobLocationType"))
    if job_location_type and "telecommute" in job_location_type.casefold():
        locations.append("Remote")
    return tuple(locations)
