from __future__ import annotations

import pytest

from nope.contracts.candidate import CandidateFact
from nope.runtime.hashing import canonical_json_bytes, sha256_contract

pytestmark = pytest.mark.offline


def fact(allowed_uses: frozenset[str]) -> CandidateFact:
    return CandidateFact(
        fact_id="fact-1",
        category="experience",
        claim="Built telemetry tooling during a verified internship.",
        source_refs=("resume:internship",),
        verified=True,
        confidence=1.0,
        allowed_uses=allowed_uses,
        sensitivity="normal",
    )


def test_contract_hash_is_stable_for_unordered_sets() -> None:
    first = fact(frozenset(("application", "interview")))
    second = fact(frozenset(("interview", "application")))

    assert canonical_json_bytes(first) == canonical_json_bytes(second)
    assert sha256_contract(first) == sha256_contract(second)
    assert len(sha256_contract(first)) == 64


def test_contract_hash_rejects_unsupported_objects() -> None:
    with pytest.raises(TypeError, match="unsupported canonical hash value"):
        sha256_contract(object())
