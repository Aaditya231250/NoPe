"""Bounded single-pass application writing with immutable failure telemetry."""

from typing import TYPE_CHECKING, Any

from nope.writing.cache import WritingDraftCache
from nope.writing.classifier import QuestionClassifier
from nope.writing.models import (
    AnswerPlan,
    DraftClaim,
    QuestionCategory,
    StructuredDraft,
    WritingPolicy,
    WritingQuestion,
    WritingRequest,
)
from nope.writing.persistence import WritingAuditSink
from nope.writing.writer import ApplicationWriter, build_prompt

if TYPE_CHECKING:
    from nope.writing.pipeline import (
        ProseGenerationDeniedError,
        WritingOutcome,
        WritingPipeline,
    )

__all__ = [
    "AnswerPlan",
    "ApplicationWriter",
    "DraftClaim",
    "ProseGenerationDeniedError",
    "QuestionCategory",
    "QuestionClassifier",
    "StructuredDraft",
    "WritingAuditSink",
    "WritingDraftCache",
    "WritingOutcome",
    "WritingPipeline",
    "WritingPolicy",
    "WritingQuestion",
    "WritingRequest",
    "build_prompt",
]


def __getattr__(name: str) -> Any:
    """Load the pipeline lazily so audits can import writing models without a cycle."""

    if name in {"ProseGenerationDeniedError", "WritingOutcome", "WritingPipeline"}:
        from nope.writing import pipeline

        return getattr(pipeline, name)
    raise AttributeError(name)
