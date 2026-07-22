from __future__ import annotations

from collections.abc import Iterable, Mapping

from pydantic import AwareDatetime

from nope.contracts.enums import ATSKind
from nope.contracts.gateway import DestinationProvenance
from nope.discovery.canonical import canonicalize_url
from nope.discovery.models import DiscoverySeed, RawJobSnapshot
from nope.runtime.hashing import sha256_contract


def manual_url_seeds(
    urls: Iterable[str],
    *,
    ats_hint: ATSKind = ATSKind.UNKNOWN,
) -> tuple[DiscoverySeed, ...]:
    """Admit operator-provided URLs without opening them.

    Duplicate URL spellings that canonicalize to the same value collapse deterministically.
    """

    unique_urls = sorted({canonicalize_url(url) for url in urls})
    return tuple(
        DiscoverySeed(
            seed_id=f"seed_{sha256_contract({'url': url})[:24]}",
            url=url,
            ats_hint=ats_hint,
            provenance=DestinationProvenance(kind="operator_seed", source_id=url),
        )
        for url in unique_urls
    )


def ingest_manual_content(
    seed: DiscoverySeed,
    *,
    raw_content: str,
    content_type: str,
    retrieved_at: AwareDatetime,
    http_metadata: Mapping[str, str] | None = None,
) -> RawJobSnapshot:
    """Turn already-retrieved content into a snapshot; this function never fetches."""

    return RawJobSnapshot.from_text(
        source_url=seed.url,
        ats_hint=seed.ats_hint,
        retrieved_at=retrieved_at,
        content_type=content_type,
        raw_content=raw_content,
        http_metadata=http_metadata,
    )
