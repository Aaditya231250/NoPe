from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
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
from nope.browser.errors import BrowserSafetyError, SubmissionTransportError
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
    def __init__(self, now: datetime = NOW) -> None:
        self.value = now

    def now(self) -> datetime:
        return self.value


class FakeSession(BrowserSession):
    def __init__(
        self,
        snapshots: tuple[FormSnapshot, ...],
        *,
        write_results: tuple[FieldWriteResult, ...] = (),
        click_observation: SubmissionClickObservation | None = None,
        click_error: SubmissionTransportError | None = None,
        prepare_error: BrowserSafetyError | None = None,
    ) -> None:
        self._snapshots = snapshots
        self._snapshot_index = 0
        self._write_results = list(write_results)
        self._click_observation = click_observation
        self._click_error = click_error
        self._prepare_error = prepare_error
        self.navigations: list[str] = []
        self.writes: list[tuple[str, object, str | None]] = []
        self.prepare_submission_count = 0
        self.click_count = 0
        self.diagnostic_paths: list[tuple[str, str, str | None]] = []
        self.closed = False

    async def navigate(
        self,
        url: str,
        *,
        navigation_guard: NavigationGuard,
    ) -> str:
        self.navigations.append(url)
        navigation_guard(url, top_level=True)
        final_url = self._snapshots[0].final_url
        if final_url != url:
            navigation_guard(final_url, top_level=True)
        return final_url

    async def snapshot(self) -> FormSnapshot:
        index = min(self._snapshot_index, len(self._snapshots) - 1)
        snapshot = self._snapshots[index]
        self._snapshot_index += 1
        return snapshot

    async def write_field(
        self,
        field: ObservedField,
        value: object,
        *,
        upload_path: str | None = None,
    ) -> FieldWriteResult:
        self.writes.append((field.locator_key, value, upload_path))
        if self._write_results:
            return self._write_results.pop(0)
        return FieldWriteResult(accepted=True)

    async def prepare_submission(self) -> None:
        self.prepare_submission_count += 1
        if self._prepare_error is not None:
            raise self._prepare_error

    async def click_submit(self) -> SubmissionClickObservation:
        self.click_count += 1
        if self._click_error is not None:
            raise self._click_error
        if self._click_observation is None:
            raise AssertionError("test did not configure a click observation")
        return self._click_observation

    async def email_verification_ready(self) -> bool:
        return False

    async def enter_email_verification_code(self, code: str) -> bool:
        del code
        return False

    async def capture_diagnostic(
        self,
        screenshot_path: str,
        dom_path: str,
        metadata_path: str | None = None,
    ) -> None:
        self.diagnostic_paths.append((screenshot_path, dom_path, metadata_path))

    async def close(self) -> None:
        self.closed = True


class FakeSessionFactory:
    def __init__(self, sessions: tuple[FakeSession, ...]) -> None:
        self._sessions = list(sessions)
        self.create_count = 0
        self.external_call_count = 0

    async def create(self, browser_run_id: str) -> BrowserSession:
        del browser_run_id
        self.create_count += 1
        if not self._sessions:
            raise AssertionError("no fake browser session remains")
        return self._sessions.pop(0)


def capabilities(
    mode: RuntimeMode = RuntimeMode.OFFLINE_FIXTURE,
) -> RuntimeCapabilities:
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
    browser_run_id: str = "browser-run-1",
    url: str = "http://localhost:8000/jobs/1",
) -> OpenFormRequest:
    return OpenFormRequest(
        browser_run_id=browser_run_id,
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
    final_url: str = "http://localhost:8000/jobs/1",
    iframe_urls: tuple[str, ...] = (),
) -> FormSnapshot:
    form_locator = {
        ATSKind.ASHBY: "#ashby-form",
        ATSKind.GREENHOUSE: "#greenhouse-form",
        ATSKind.LEVER: "#lever-form",
        ATSKind.GENERIC: "#generic-form",
        ATSKind.UNKNOWN: "#unknown-form",
    }[ats_kind]
    return FormSnapshot(
        final_url=final_url,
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
        iframe_urls=iframe_urls,
        submit_locator="#submit",
    )


def plan_for(
    adapter: ATSAdapter,
    observed: FormSnapshot,
    *,
    now: datetime = NOW,
    expires_at: datetime | None = None,
    upload_path: Path | None = None,
) -> FrozenFillPlan:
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
                "first_name": "Alex",
                "last_name": "Jain",
                "work_authorization": "Yes",
                "sponsorship": "Yes",
                "demographic_race": "Asian",
                "resume": str(upload_path) if upload_path else "/fixture/resume.pdf",
            }.get(mapping.semantic_key, "fixture answer"),
        )
        response = ProposedResponse(
            response_id=h(f"response-{index}"),
            application_id="application-1",
            question_id=mapping.question_id,
            value=value,
            source="autonomy",
            sensitive=field.stable_key in {"race", "sponsorship", "work_authorization"},
            created_at=now,
        )
        upload_hash = None
        if field.kind == "file" and upload_path is not None:
            upload_hash = h("not-used")
            import hashlib

            upload_hash = hashlib.sha256(upload_path.read_bytes()).hexdigest()
        bindings.append(
            FillBinding(
                mapping=selected,
                response=response,
                upload_path=str(upload_path) if field.kind == "file" and upload_path else None,
                upload_sha256=upload_hash,
            )
        )
    form_map = inspected.model_copy(update={"mappings": tuple(mappings)})
    resume_hash = (
        bindings[0].upload_sha256
        if bindings and bindings[0].mapping.semantic_key == "resume"
        else h("resume")
    )
    package = freeze_application_package(
        package_id="package-1",
        application_id="application-1",
        job_id="job-1",
        release_sha256=h("release"),
        resume_sha256=resume_hash or h("resume"),
        policy_sha256=h("policy"),
        evidence_bundle_sha256=h("evidence"),
        inspected_form_signature=form_map.form_signature,
        question_ids=tuple(question.question_id for question in form_map.questions),
        selected_answer_ids=tuple(selected_answer_ids),
        prepared_at=now,
        expires_at=expires_at or now + timedelta(hours=1),
    )
    return FrozenFillPlan(package=package, form_map=form_map, bindings=tuple(bindings))


def submission_command(
    *,
    mode: RuntimeMode = RuntimeMode.OFFLINE_FIXTURE,
    attempt_id: str = "attempt-1",
) -> SubmissionCommand:
    return SubmissionCommand(
        application_id="application-1",
        attempt_id=attempt_id,
        idempotency_key=h("idempotency"),
        release_sha256=h("release"),
        resume_sha256=h("resume"),
        expected_form_signature=h("form"),
        capabilities=capabilities(mode),
    )
