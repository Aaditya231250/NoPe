from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from nope.contracts.base import Sha256
from nope.contracts.enums import ATSKind, OpportunityKind
from nope.contracts.jobs import Company
from nope.runtime.hashing import sha256_contract

_WHITESPACE = re.compile(r"\s+")
_MULTIPLE_SLASHES = re.compile(r"/{2,}")
_LEGAL_SUFFIX = re.compile(
    r"(?:,?\s+)(?:inc\.?|incorporated|llc|ltd\.?|limited|corp\.?|corporation|plc)$",
    re.IGNORECASE,
)
_TRACKING_PARAMETERS = frozenset({"fbclid", "gclid", "mc_cid", "mc_eid", "ref", "source", "trk"})


def normalize_text(value: str) -> str:
    return _WHITESPACE.sub(" ", unicodedata.normalize("NFKC", value)).strip()


def normalize_identity_text(value: str) -> str:
    return normalize_text(value).casefold()


def normalize_company_name(value: str) -> str:
    normalized = normalize_text(value)
    while True:
        without_suffix = _LEGAL_SUFFIX.sub("", normalized).strip(" ,")
        if without_suffix == normalized:
            break
        normalized = without_suffix
    return normalized.casefold()


def canonicalize_url(url: str) -> str:
    parsed = urlsplit(normalize_text(url))
    if parsed.scheme.casefold() not in {"http", "https"} or not parsed.hostname:
        raise ValueError("job URL must be an absolute HTTP(S) URL")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("job URL must not contain credentials")

    scheme = parsed.scheme.casefold()
    hostname = parsed.hostname.casefold().rstrip(".")
    port = parsed.port
    include_port = port is not None and not (
        (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    )
    netloc = f"{hostname}:{port}" if include_port else hostname

    path = _MULTIPLE_SLASHES.sub("/", parsed.path or "/")
    if path != "/":
        path = path.rstrip("/")
    query_items = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.casefold().startswith("utm_") and key.casefold() not in _TRACKING_PARAMETERS
    ]
    query = urlencode(sorted(query_items))
    return urlunsplit((scheme, netloc, path, query, ""))


def normalize_locations(values: Iterable[str]) -> tuple[str, ...]:
    by_identity: dict[str, str] = {}
    for raw_value in values:
        value = normalize_text(raw_value)
        if value:
            by_identity.setdefault(value.casefold(), value)
    return tuple(by_identity[key] for key in sorted(by_identity))


def make_company(
    name: str,
    *,
    domain: str | None = None,
    aliases: Iterable[str] = (),
) -> Company:
    canonical_name = normalize_text(name)
    normalized_domain = _normalize_domain(domain) if domain else None
    identity = normalized_domain or normalize_company_name(canonical_name)
    company_id = f"company_{sha256_contract({'identity': identity})[:24]}"
    normalized_aliases = tuple(
        sorted(
            {
                normalize_text(alias)
                for alias in aliases
                if normalize_company_name(alias) != normalize_company_name(canonical_name)
            },
            key=str.casefold,
        )
    )
    return Company(
        company_id=company_id,
        canonical_name=canonical_name,
        canonical_domain=normalized_domain,
        aliases=normalized_aliases,
    )


def stable_job_fingerprint(
    *,
    company_name: str,
    title: str,
    locations: Iterable[str],
    ats_kind: ATSKind,
    source_external_id: str | None,
    canonical_url: str,
) -> Sha256:
    return sha256_contract(
        {
            "company": normalize_company_name(company_name),
            "title": normalize_identity_text(title),
            "locations": [
                normalize_identity_text(location) for location in normalize_locations(locations)
            ],
            "ats": ats_kind.value,
            "external_id": normalize_text(source_external_id) if source_external_id else None,
            "canonical_url": canonicalize_url(canonical_url),
        }
    )


def stable_job_id(fingerprint: Sha256, opportunity_kind: OpportunityKind) -> str:
    prefix = "outreach" if opportunity_kind is OpportunityKind.SPECULATIVE_OUTREACH else "job"
    return f"{prefix}_{fingerprint[:24]}"


def _normalize_domain(domain: str) -> str:
    candidate = domain.strip().casefold().rstrip(".")
    if "://" in candidate:
        parsed = urlsplit(candidate)
        if not parsed.hostname:
            raise ValueError("company domain is invalid")
        candidate = parsed.hostname.casefold().rstrip(".")
    if not candidate or "/" in candidate or " " in candidate:
        raise ValueError("company domain is invalid")
    return candidate
