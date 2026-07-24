from __future__ import annotations

from typing import Protocol

from nope.ats.models import (
    FieldWriteResult,
    FormSnapshot,
    FrozenFillPlan,
    ObservedField,
    SubmissionClickObservation,
)
from nope.contracts.forms import ApplicationQuestion, FormFillAttempt
from nope.contracts.writing import GuardrailEvaluation, ProposedResponse


class BrowserSession(Protocol):
    async def navigate(
        self,
        url: str,
        *,
        navigation_guard: NavigationGuard,
    ) -> str: ...

    async def snapshot(self) -> FormSnapshot: ...

    async def write_field(
        self,
        field: ObservedField,
        value: object,
        *,
        upload_path: str | None = None,
    ) -> FieldWriteResult: ...

    async def prepare_submission(self) -> None: ...

    async def click_submit(self) -> SubmissionClickObservation: ...

    async def email_verification_ready(self) -> bool: ...

    async def enter_email_verification_code(self, code: str) -> bool: ...

    async def capture_diagnostic(
        self,
        screenshot_path: str,
        dom_path: str,
        metadata_path: str | None = None,
    ) -> None: ...

    async def close(self) -> None: ...


class BrowserSessionFactory(Protocol):
    async def create(self, browser_run_id: str) -> BrowserSession: ...


class FrozenPackageStore(Protocol):
    def get(self, package_sha256: str) -> FrozenFillPlan: ...


class BrowserFailureSink(Protocol):
    async def record_response(self, response: ProposedResponse) -> None: ...

    async def record_question_response_then_evaluation(
        self,
        question: ApplicationQuestion,
        response: ProposedResponse,
        evaluation: GuardrailEvaluation,
    ) -> None: ...

    async def record_evaluation(self, evaluation: GuardrailEvaluation) -> None: ...

    async def record_fill_attempt(self, attempt: FormFillAttempt) -> None: ...


class SubmissionClickTransport(Protocol):
    async def click_submit(self) -> SubmissionClickObservation: ...


class NavigationGuard(Protocol):
    def __call__(self, url: str, *, top_level: bool) -> None: ...
