from __future__ import annotations

from nope.ats.models import FrozenFillPlan
from nope.contracts.forms import ApplicationQuestion, FormFillAttempt
from nope.contracts.writing import GuardrailEvaluation, ProposedResponse
from nope.runtime.package_freezer import package_hash_matches


class InMemoryFrozenPackageStore:
    def __init__(self, plans: tuple[FrozenFillPlan, ...] = ()) -> None:
        self._plans: dict[str, FrozenFillPlan] = {}
        for plan in plans:
            self.add(plan)

    def add(self, plan: FrozenFillPlan) -> None:
        if not package_hash_matches(plan.package):
            raise ValueError("frozen package content does not match its self-hash")
        package_hash = plan.package.package_sha256
        current = self._plans.get(package_hash)
        if current is not None and current != plan:
            raise ValueError("package hash collision with different frozen content")
        self._plans[package_hash] = plan

    def get(self, package_sha256: str) -> FrozenFillPlan:
        try:
            return self._plans[package_sha256]
        except KeyError as error:
            raise KeyError(f"unknown frozen package: {package_sha256}") from error


class InMemoryBrowserFailureSink:
    """Deterministic test/fixture sink that preserves response-before-evaluation order."""

    def __init__(self) -> None:
        self.responses: list[ProposedResponse] = []
        self.questions: list[ApplicationQuestion] = []
        self.evaluations: list[GuardrailEvaluation] = []
        self.fill_attempts: list[FormFillAttempt] = []
        self.events: list[tuple[str, str]] = []
        self._response_ids: set[str] = set()
        self._question_ids: set[str] = set()
        self._evaluation_ids: set[str] = set()
        self._fill_attempt_ids: set[str] = set()

    async def record_response(self, response: ProposedResponse) -> None:
        if response.response_id in self._response_ids:
            return
        self.responses.append(response)
        self._response_ids.add(response.response_id)
        self.events.append(("response", response.response_id))

    async def record_question_response_then_evaluation(
        self,
        question: ApplicationQuestion,
        response: ProposedResponse,
        evaluation: GuardrailEvaluation,
    ) -> None:
        if response.question_id != question.question_id:
            raise ValueError("response must reference the observed application question")
        if evaluation.subject_kind != "response" or evaluation.subject_id != response.response_id:
            raise ValueError(
                "evaluation must reference the response persisted immediately before it"
            )
        if question.question_id not in self._question_ids:
            self.questions.append(question)
            self._question_ids.add(question.question_id)
            self.events.append(("question", question.question_id))
        await self.record_response(response)
        if evaluation.evaluation_id not in self._evaluation_ids:
            self.evaluations.append(evaluation)
            self._evaluation_ids.add(evaluation.evaluation_id)
            self.events.append(("evaluation", evaluation.evaluation_id))

    async def record_evaluation(self, evaluation: GuardrailEvaluation) -> None:
        if evaluation.evaluation_id in self._evaluation_ids:
            return
        self.evaluations.append(evaluation)
        self._evaluation_ids.add(evaluation.evaluation_id)
        self.events.append(("evaluation", evaluation.evaluation_id))

    async def record_fill_attempt(self, attempt: FormFillAttempt) -> None:
        if attempt.fill_attempt_id in self._fill_attempt_ids:
            return
        self.fill_attempts.append(attempt)
        self._fill_attempt_ids.add(attempt.fill_attempt_id)
        self.events.append(("fill", attempt.fill_attempt_id))
