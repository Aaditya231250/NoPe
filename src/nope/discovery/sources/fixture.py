from __future__ import annotations

from pathlib import Path

from pydantic import AwareDatetime

from nope.contracts.enums import ATSKind
from nope.discovery.canonical import canonicalize_url
from nope.discovery.models import RawJobSnapshot


def load_fixture_snapshot(
    path: Path,
    *,
    source_url: str,
    ats_hint: ATSKind,
    retrieved_at: AwareDatetime,
    content_type: str | None = None,
) -> RawJobSnapshot:
    """Read a deterministic UTF-8 fixture into the same raw snapshot used in production."""

    resolved = path.resolve(strict=True)
    inferred_content_type = content_type or (
        "application/json" if resolved.suffix.casefold() == ".json" else "text/html"
    )
    return RawJobSnapshot.from_text(
        source_url=canonicalize_url(source_url),
        ats_hint=ats_hint,
        retrieved_at=retrieved_at,
        content_type=inferred_content_type,
        raw_content=resolved.read_text(encoding="utf-8"),
        artifact_path=str(resolved),
    )
