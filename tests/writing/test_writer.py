from __future__ import annotations

import pytest

from nope.providers.model.mock import MockModelGateway
from nope.writing import (
    AnswerPlan,
    ApplicationWriter,
    WritingDraftCache,
    WritingRequest,
    build_prompt,
)

from ._support import accepted_draft, answer_plan, writing_request

pytestmark = pytest.mark.offline


def _plan() -> tuple[WritingRequest, AnswerPlan]:
    request = writing_request()
    return request, answer_plan(request)


def test_prompt_is_stable_and_contains_closed_evidence_and_voice_rules() -> None:
    request, plan = _plan()
    prompt = build_prompt(question=request.question, plan=plan)

    assert prompt == build_prompt(question=request.question, plan=plan)
    assert "I built a deterministic queue processor." in prompt
    assert "I served millions of users." not in prompt
    assert "Do not paraphrase, combine, inflate" in prompt
    assert "Do not add greetings or closings" in prompt


@pytest.mark.asyncio
async def test_writer_cache_hit_makes_no_second_gateway_request_but_returns_draft() -> None:
    request, plan = _plan()
    gateway = MockModelGateway({"call-writing-1": accepted_draft().model_dump(mode="json")})
    cache = WritingDraftCache()
    writer = ApplicationWriter(gateway, cache=cache)

    first = await writer.draft(
        call_id="call-writing-1",
        run_id=request.run_id,
        question=request.question,
        plan=plan,
        capabilities=request.capabilities,
    )
    second = await writer.draft(
        call_id="call-writing-2",
        run_id=request.run_id,
        question=request.question,
        plan=plan,
        capabilities=request.capabilities,
    )

    assert first.from_writing_cache is False
    assert second.from_writing_cache is True
    assert second.model_call_id is None
    assert second.draft == first.draft
    assert gateway.counters.snapshot().requests == 1
