from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence

SENSITIVE_KEY_FRAGMENTS = frozenset(
    {
        "authorization",
        "citizenship",
        "demographic",
        "email",
        "legal_name",
        "password",
        "phone",
        "race",
        "salary",
        "secret",
        "sponsorship",
        "token",
    }
)
SENSITIVE_EXACT_KEYS = frozenset(
    {
        "absolute_path",
        "answer",
        "artifact_path",
        "availability_date",
        "current_city",
        "current_country",
        "detail",
        "github_url",
        "graduation_date",
        "linkedin_url",
        "observed_value",
        "portfolio_url",
        "preferred_name",
        "prompt",
        "required_value",
        "response",
        "response_value",
        "source_path",
    }
)

PUBLIC_REDACTION_CLASSES = frozenset({"none", "public"})
KNOWN_REDACTION_CLASSES = frozenset(
    {
        *PUBLIC_REDACTION_CLASSES,
        "authorization",
        "contact",
        "demographic",
        "identity",
        "legal",
        "salary",
        "sensitive",
    }
)


def _fingerprint(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
        default=str,
    ).encode()
    return hashlib.sha256(encoded).hexdigest()[:12]


def redacted_marker(value: object, *, classification: str = "sensitive") -> str:
    """Return a stable correlation marker without exposing the original value."""

    requested_class = classification.strip().casefold().replace(" ", "_")
    normalized = (
        requested_class if requested_class in KNOWN_REDACTION_CLASSES else "sensitive"
    )
    return f"[REDACTED:{normalized}:{_fingerprint(value)}]"


def redact_by_class(value: object, *, classification: str, sensitive: bool = False) -> object:
    if sensitive or classification.casefold() not in PUBLIC_REDACTION_CLASSES:
        return redacted_marker(value, classification=classification)
    return redact_mapping(value)


def redact_mapping(value: object) -> object:
    """Recursively redact values whose keys carry sensitive semantics."""

    if isinstance(value, Mapping):
        redacted: dict[str, object] = {}
        for raw_key, nested in value.items():
            key = str(raw_key)
            normalized_key = key.casefold()
            if normalized_key in SENSITIVE_EXACT_KEYS or any(
                fragment in normalized_key for fragment in SENSITIVE_KEY_FRAGMENTS
            ):
                redacted[key] = redacted_marker(nested, classification=key)
            else:
                redacted[key] = redact_mapping(nested)
        return redacted
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [redact_mapping(item) for item in value]
    return value
