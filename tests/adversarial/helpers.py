from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import cast

from nope.ats.base import ATSAdapter
from nope.ats.models import (
    FieldWriteResult,
    FillBinding,
    FormSnapshot,
    FrozenFillPlan,
    ObservedField,
    SubmissionClickObservation,
)
from nope.browser.interfaces import BrowserSession, NavigationGuard
from nope.contracts.base import JsonPayload
from nope.contracts.enums import ATSKind, RuntimeMode
from nope.contracts.forms import FieldMapping
from nope.contracts.gateway import OpenFormRequest
from nope.contracts.runtime import RuntimeCapabilities, SubmissionCommand
from nope.contracts.writing import ProposedResponse
from nope.runtime.hashing import sha256_contract
from nope.runtime.package_freezer import freeze_application_package

NOW = datetime(2026, 7, 22, 12, tzinfo=UTC)


def h(value: str) -> str:
    return sha256_contract({"value": value})


class FixedClock:
    def now(self) -> datetime:
        return NOW


class FakeSession(BrowserSession):
    def __init__(self, snapshots: tuple[FormSnapshot, ...]) -> None:
        self._snapshots = snapshots
        self._snapshot_index = 0
        self.writes: list[tuple[str, object, str | None]] = []

    async def navigate(self, url: str, *, navigation_guard: NavigationGuard) -> str:
        navigation_guard(url, top_level=True)
        final_url = self._snapshots[0].final_url
        if final_url != url:
            navigation_guard(final_url, top_level=True)
        return final_url

    async def snapshot(self) -> FormSnapshot:
        index = min(self._snapshot_index, len(self._snapshots) - 1)
        self._snapshot_index += 1
        return self._snapshots[index]

    async def write_field(
        self,
        field: ObservedField,
        value: object,
        *,
        upload_path: str | None = None,
    ) -> FieldWriteResult:
        self.writes.append((field.locator_key, value, upload_path))
        return FieldWriteResult(accepted=True)

    async def click_submit(self) -> SubmissionClickObservation:
        raise AssertionError("adversarial form test must never expose submit")

    async def prepare_submission(self) -> None:
        return None

    async def close(self) -> None:
        return None


class FakeSessionFactory:
    def __init__(self, session: FakeSession) -> None:
        self._session = session

    async def create(self, browser_run_id: str) -> BrowserSession:
        del browser_run_id
        return self._session


def capabilities(mode: RuntimeMode = RuntimeMode.OFFLINE_FIXTURE) -> RuntimeCapabilities:
    return RuntimeCapabilities(
        run_id="run-1",
        mode=mode,
        release_id="release-1" if mode in {RuntimeMode.PILOT, RuntimeMode.LIVE} else None,
        external_network_allowed=mode is not RuntimeMode.OFFLINE_FIXTURE,
        paid_ai_allowed=False,
        submission_allowed=mode in {RuntimeMode.PILOT, RuntimeMode.LIVE},
        attended=mode is RuntimeMode.PILOT,
    )


def open_request(
    *,
    ats_kind: ATSKind,
    read_only: bool,
    url: str = "http://localhost:8000/jobs/1",
) -> OpenFormRequest:
    return OpenFormRequest(
        browser_run_id="browser-run-1",
        application_id="application-1",
        url=url,
        ats_kind=ats_kind,
        read_only=read_only,
        capabilities=capabilities(),
    )


def snapshot(
    ats_kind: ATSKind,
    *,
    fields: tuple[ObservedField, ...] | None = None,
    page_text: str = "Apply for this role",
) -> FormSnapshot:
    form_locator = {
        ATSKind.ASHBY: "#ashby-form",
        ATSKind.GREENHOUSE: "#greenhouse-form",
        ATSKind.LEVER: "#lever-form",
        ATSKind.GENERIC: "#generic-form",
        ATSKind.UNKNOWN: "#unknown-form",
    }[ats_kind]
    return FormSnapshot(
        final_url="http://localhost:8000/jobs/1",
        form_locator=form_locator,
        fields=fields
        or (
            ObservedField(
                stable_key="email",
                locator_key="#email",
                label="Email",
                kind="email",
                required=True,
            ),
        ),
        page_text=page_text,
        submit_locator="#submit",
    )


def plan_for(adapter: ATSAdapter, observed: FormSnapshot) -> FrozenFillPlan:
    inspected = adapter.inspect("application-1", observed)
    selected_answer_ids: list[str] = []
    mappings: list[FieldMapping] = []
    bindings: list[FillBinding] = []
    fields_by_locator = {field.locator_key: field for field in observed.fields}
    for index, mapping in enumerate(inspected.mappings):
        answer_id = f"answer-{index}"
        selected_answer_ids.append(answer_id)
        selected = mapping.model_copy(update={"answer_id": answer_id})
        mappings.append(selected)
        field = fields_by_locator[mapping.locator_key]
        value = cast(
            JsonPayload,
            {
                "email": "candidate@example.test",
                "work_authorization": "Yes",
            }.get(mapping.semantic_key, "fixture answer"),
        )
        bindings.append(
            FillBinding(
                mapping=selected,
                response=ProposedResponse(
                    response_id=h(f"response-{index}"),
                    application_id="application-1",
                    question_id=mapping.question_id,
                    value=value,
                    source="autonomy",
                    sensitive=field.stable_key == "work_authorization",
                    created_at=NOW,
                ),
            )
        )
    form_map = inspected.model_copy(update={"mappings": tuple(mappings)})
    package = freeze_application_package(
        package_id="package-1",
        application_id="application-1",
        job_id="job-1",
        release_sha256=h("release"),
        resume_sha256=h("resume"),
        policy_sha256=h("policy"),
        evidence_bundle_sha256=h("evidence"),
        inspected_form_signature=form_map.form_signature,
        question_ids=tuple(question.question_id for question in form_map.questions),
        selected_answer_ids=tuple(selected_answer_ids),
        prepared_at=NOW,
        expires_at=NOW + timedelta(hours=1),
    )
    return FrozenFillPlan(package=package, form_map=form_map, bindings=tuple(bindings))


def submission_command(*, attempt_id: str = "attempt-1") -> SubmissionCommand:
    return SubmissionCommand(
        application_id="application-1",
        attempt_id=attempt_id,
        idempotency_key=h("idempotency"),
        release_sha256=h("release"),
        resume_sha256=h("resume"),
        expected_form_signature=h("form"),
        capabilities=capabilities(RuntimeMode.PILOT),
    )
