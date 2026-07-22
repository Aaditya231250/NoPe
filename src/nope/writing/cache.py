from __future__ import annotations

from nope.contracts.base import Sha256
from nope.writing.models import StructuredDraft


class WritingDraftCache:
    """Process-local exact-prompt cache; cache hits are always re-audited per application."""

    def __init__(self) -> None:
        self._drafts: dict[Sha256, StructuredDraft] = {}

    def get(self, prompt_sha256: Sha256) -> StructuredDraft | None:
        return self._drafts.get(prompt_sha256)

    def put(self, prompt_sha256: Sha256, draft: StructuredDraft) -> None:
        self._drafts[prompt_sha256] = draft

    def __len__(self) -> int:
        return len(self._drafts)
