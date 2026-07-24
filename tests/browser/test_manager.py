from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from nope.ats import AshbyAdapter, GenericAdapter, GreenhouseAdapter, LeverAdapter
from nope.ats.base import ATSAdapter
from nope.ats.models import FieldWriteResult, FillBinding, FrozenFillPlan, ObservedField
from nope.browser import (
    BrowserManager,
    BrowserNavigationPolicy,
    BrowserSafetyError,
    InMemoryBrowserFailureSink,
    InMemoryFrozenPackageStore,
)
from nope.contracts.enums import ATSKind, CaptchaState, GuardrailReasonCode, RuntimeMode
from nope.contracts.forms import FieldMapping
from nope.contracts.gateway import (
    ConfirmationRequest,
    FillFormRequest,
    InspectFormRequest,
)
from nope.contracts.writing import ProposedResponse
from nope.runtime.package_freezer import package_content_sha256

from .helpers import (
    NOW,
    FakeSession,
    FakeSessionFactory,
    FixedClock,
    capabilities,
    h,
    open_request,
    plan_for,
    snapshot,
)

pytestmark = pytest.mark.offline


def manager_for(
    session: FakeSession,
    *,
    plan: object | None = None,
    clock: FixedClock | None = None,
    navigation_policy: BrowserNavigationPolicy | None = None,
) -> tuple[BrowserManager, InMemoryBrowserFailureSink, FakeSessionFactory]:
    from nope.ats.models import FrozenFillPlan

    store = InMemoryFrozenPackageStore((plan,) if isinstance(plan, FrozenFillPlan) else ())
    sink = InMemoryBrowserFailureSink()
    factory = FakeSessionFactory((session,))
    manager = BrowserManager(
        session_factory=factory,
        package_store=store,
        failure_sink=sink,
        clock=clock or FixedClock(),
        policy_sha256=h("policy"),
        navigation_policy=navigation_policy,
    )
    return manager, sink, factory


@pytest.mark.asyncio
async def test_read_only_inventory_has_no_mutation_path() -> None:
    observed = snapshot(ATSKind.ASHBY)
    plan = plan_for(AshbyAdapter(), observed)
    session = FakeSession((observed,))
    manager, _, _ = manager_for(session, plan=plan)
    request = open_request(ats_kind=ATSKind.ASHBY, read_only=True)

    opened = await manager.open_form(request)
    form_map = await manager.inspect_form(
        InspectFormRequest(
            browser_run_id=request.browser_run_id,
            application_id=request.application_id,
            expected_ats_kind=ATSKind.ASHBY,
        )
    )

    assert opened.form_signature == form_map.form_signature
    assert session.writes == []
    with pytest.raises(BrowserSafetyError, match="cannot mutate"):
        await manager.fill_form(
            FillFormRequest(
                browser_run_id=request.browser_run_id,
                application_id=request.application_id,
                package_sha256=plan.package.package_sha256,
                expected_form_signature=plan.package.inspected_form_signature,
            )
        )


@pytest.mark.asyncio
async def test_submission_preflight_blocks_captcha_that_became_interactive_late() -> None:
    url = "https://jobs.lever.co/acme/1/apply"
    passive = snapshot(ATSKind.LEVER, final_url=url)
    interactive = passive.model_copy(
        update={
            "captcha_state": CaptchaState.INTERACTIVE_REQUIRED,
            "captcha_provider": "hcaptcha",
            "captcha_visible": True,
        }
    )
    session = FakeSession((passive, interactive))
    manager, sink, _ = manager_for(session)
    request = open_request(ats_kind=ATSKind.LEVER, read_only=False, url=url).model_copy(
        update={"capabilities": capabilities(RuntimeMode.PILOT)}
    )
    await manager.open_form(request)

    with pytest.raises(BrowserSafetyError) as caught:
        await manager.validate_submission_preflight(
            request.browser_run_id,
            request.application_id,
        )

    assert caught.value.code == "CAPTCHA_INTERACTIVE_REQUIRED"
    assert session.prepare_submission_count == 1
    assert session.click_count == 0
    assert any(
        evaluation.reason_code is GuardrailReasonCode.CAPTCHA_DETECTED
        for evaluation in sink.evaluations
    )


@pytest.mark.asyncio
async def test_submission_preflight_records_pointer_activated_captcha() -> None:
    url = "https://jobs.lever.co/acme/1/apply"
    passive = snapshot(ATSKind.LEVER, final_url=url)
    interactive = passive.model_copy(
        update={
            "captcha_state": CaptchaState.INTERACTIVE_REQUIRED,
            "captcha_provider": "hcaptcha",
            "captcha_visible": True,
        }
    )
    session = FakeSession(
        (passive, interactive),
        prepare_error=BrowserSafetyError(
            "CAPTCHA_INTERACTIVE_REQUIRED",
            "hcaptcha CAPTCHA became interactive after pointer preflight",
        ),
    )
    manager, sink, _ = manager_for(session)
    request = open_request(ats_kind=ATSKind.LEVER, read_only=False, url=url).model_copy(
        update={"capabilities": capabilities(RuntimeMode.PILOT)}
    )
    await manager.open_form(request)

    with pytest.raises(BrowserSafetyError) as caught:
        await manager.validate_submission_preflight(
            request.browser_run_id,
            request.application_id,
        )

    assert caught.value.code == "CAPTCHA_INTERACTIVE_REQUIRED"
    assert session.prepare_submission_count == 1
    assert session.click_count == 0
    assert [evaluation.reason_code for evaluation in sink.evaluations] == [
        GuardrailReasonCode.CAPTCHA_DETECTED
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "adapter"),
    (
        (ATSKind.ASHBY, AshbyAdapter()),
        (ATSKind.GREENHOUSE, GreenhouseAdapter()),
        (ATSKind.LEVER, LeverAdapter()),
    ),
)
async def test_native_adapters_fill_only_from_frozen_package(
    kind: ATSKind,
    adapter: ATSAdapter,
) -> None:
    observed = snapshot(kind)
    plan = plan_for(adapter, observed)
    session = FakeSession((observed,))
    manager, sink, factory = manager_for(session, plan=plan)
    request = open_request(ats_kind=kind, read_only=False)
    await manager.open_form(request)

    result = await manager.fill_form(
        FillFormRequest(
            browser_run_id=request.browser_run_id,
            application_id=request.application_id,
            package_sha256=plan.package.package_sha256,
            expected_form_signature=plan.package.inspected_form_signature,
        )
    )

    assert result.all_required_fields_valid is True
    assert len(session.writes) == 1
    assert len(sink.fill_attempts) == 1
    assert sink.evaluations == []
    assert factory.external_call_count == 0


@pytest.mark.asyncio
async def test_hidden_backing_field_does_not_block_its_visible_semantic_widget() -> None:
    visible = ObservedField(
        stable_key="location",
        locator_key="#location",
        label="Current location",
        kind="text",
        required=True,
    )
    backing = ObservedField(
        stable_key="selectedLocation",
        locator_key="#selected-location",
        label="Current location",
        kind="hidden",
        required=True,
        visible=False,
    )
    observed = snapshot(ATSKind.LEVER, fields=(visible, backing))
    plan = plan_for(LeverAdapter(), observed)
    session = FakeSession((observed,))
    manager, _, _ = manager_for(session, plan=plan)
    request = open_request(ats_kind=ATSKind.LEVER, read_only=False)
    await manager.open_form(request)

    result = await manager.fill_form(
        FillFormRequest(
            browser_run_id=request.browser_run_id,
            application_id=request.application_id,
            package_sha256=plan.package.package_sha256,
            expected_form_signature=plan.package.inspected_form_signature,
        )
    )

    assert result.all_required_fields_valid is True
    assert session.writes == [("#location", "fixture answer", None)]


@pytest.mark.asyncio
async def test_new_required_question_halts_before_fill_and_preserves_exact_failure() -> None:
    initial = snapshot(ATSKind.ASHBY)
    plan = plan_for(AshbyAdapter(), initial)
    custom = ObservedField(
        stable_key="security_clearance_details",
        locator_key="#clearance",
        label="Describe your active security clearance",
        help_text="Required for this role",
        kind="textarea",
        required=True,
    )
    changed = initial.model_copy(update={"fields": (*initial.fields, custom)})
    session = FakeSession((changed,))
    manager, sink, _ = manager_for(session, plan=plan)
    request = open_request(ats_kind=ATSKind.ASHBY, read_only=False)
    await manager.open_form(request)

    with pytest.raises(BrowserSafetyError) as caught:
        await manager.fill_form(
            FillFormRequest(
                browser_run_id=request.browser_run_id,
                application_id=request.application_id,
                package_sha256=plan.package.package_sha256,
                expected_form_signature=plan.package.inspected_form_signature,
            )
        )

    assert caught.value.code == "REQUIRED_FIELD_UNKNOWN"
    assert session.writes == []
    assert len(sink.responses) == 1
    assert sink.responses[0].value == {
        "status": "not_prepared",
        "label": "Describe your active security clearance",
        "stable_key": "security_clearance_details",
        "options": [],
    }
    assert sink.evaluations[0].reason_code is GuardrailReasonCode.REQUIRED_FIELD_UNKNOWN
    assert sink.evaluations[0].subject_id == sink.responses[0].response_id
    assert sink.events[:3] == [
        ("question", sink.questions[0].question_id),
        ("response", sink.responses[0].response_id),
        ("evaluation", sink.evaluations[0].evaluation_id),
    ]


@pytest.mark.asyncio
async def test_prepared_semantic_mapping_is_reused_without_model_call_during_fill() -> None:
    custom = ObservedField(
        stable_key="custom_systems_story",
        locator_key="#systems-story",
        label="Describe a difficult systems problem",
        kind="textarea",
        required=True,
    )
    observed = snapshot(ATSKind.ASHBY, fields=(custom,))
    base_plan = plan_for(AshbyAdapter(), observed)
    question = base_plan.form_map.questions[0]
    mapping = FieldMapping(
        mapping_id=h("custom-mapping"),
        question_id=question.question_id,
        locator_key=custom.locator_key,
        semantic_key="technical_project_story",
        source="model",
        confidence=0.93,
        answer_id="answer-custom",
    )
    response = ProposedResponse(
        response_id=h("custom-response"),
        application_id="application-1",
        question_id=question.question_id,
        value="I built a deterministic fixture answer before the submission phase.",
        source="model",
        sensitive=False,
        prompt_sha256=h("prompt"),
        model_call_id="model-call-preparation",
        created_at=NOW,
    )
    changed_package = base_plan.package.model_copy(
        update={"selected_answer_ids": ("answer-custom",)}
    )
    changed_package = changed_package.model_copy(
        update={"package_sha256": package_content_sha256(changed_package)}
    )
    plan = FrozenFillPlan(
        package=changed_package,
        form_map=base_plan.form_map.model_copy(
            update={
                "mappings": (mapping,),
                "unknown_required_question_ids": (),
            }
        ),
        bindings=(FillBinding(mapping=mapping, response=response),),
    )
    session = FakeSession((observed,))
    manager, _, _ = manager_for(session, plan=plan)
    request = open_request(ats_kind=ATSKind.ASHBY, read_only=False)
    await manager.open_form(request)

    result = await manager.fill_form(
        FillFormRequest(
            browser_run_id=request.browser_run_id,
            application_id=request.application_id,
            package_sha256=plan.package.package_sha256,
            expected_form_signature=plan.package.inspected_form_signature,
        )
    )

    assert result.all_required_fields_valid is True
    assert session.writes == [
        (
            "#systems-story",
            "I built a deterministic fixture answer before the submission phase.",
            None,
        )
    ]


def test_frozen_package_store_rejects_content_tampering() -> None:
    observed = snapshot(ATSKind.ASHBY)
    plan = plan_for(AshbyAdapter(), observed)
    tampered = plan.model_copy(
        update={
            "package": plan.package.model_copy(update={"selected_answer_ids": ("unfrozen-answer",)})
        }
    )

    with pytest.raises(ValueError, match="self-hash"):
        InMemoryFrozenPackageStore((tampered,))


@pytest.mark.asyncio
async def test_changed_form_signature_halts_before_fill() -> None:
    initial = snapshot(ATSKind.GREENHOUSE)
    plan = plan_for(GreenhouseAdapter(), initial)
    changed_field = initial.fields[0].model_copy(update={"label": "Primary email"})
    changed = initial.model_copy(update={"fields": (changed_field,)})
    session = FakeSession((changed,))
    manager, sink, _ = manager_for(session, plan=plan)
    request = open_request(ats_kind=ATSKind.GREENHOUSE, read_only=False)
    await manager.open_form(request)

    with pytest.raises(BrowserSafetyError) as caught:
        await manager.fill_form(
            FillFormRequest(
                browser_run_id=request.browser_run_id,
                application_id=request.application_id,
                package_sha256=plan.package.package_sha256,
                expected_form_signature=plan.package.inspected_form_signature,
            )
        )

    assert caught.value.code == "FORM_SIGNATURE_CHANGED"
    assert session.writes == []
    assert sink.evaluations[-1].reason_code is GuardrailReasonCode.FORM_SIGNATURE_CHANGED


@pytest.mark.asyncio
async def test_expired_package_is_rejected_without_form_mutation() -> None:
    observed = snapshot(ATSKind.LEVER)
    plan = plan_for(LeverAdapter(), observed, expires_at=NOW + timedelta(minutes=1))
    session = FakeSession((observed,))
    manager, _, _ = manager_for(
        session,
        plan=plan,
        clock=FixedClock(NOW + timedelta(minutes=2)),
    )
    request = open_request(ats_kind=ATSKind.LEVER, read_only=False)
    await manager.open_form(request)

    with pytest.raises(BrowserSafetyError) as caught:
        await manager.fill_form(
            FillFormRequest(
                browser_run_id=request.browser_run_id,
                application_id=request.application_id,
                package_sha256=plan.package.package_sha256,
                expected_form_signature=plan.package.inspected_form_signature,
            )
        )
    assert caught.value.code == "PACKAGE_EXPIRED"
    assert session.writes == []


@pytest.mark.asyncio
async def test_inactive_role_is_blocked_before_any_field_write() -> None:
    observed = snapshot(ATSKind.ASHBY).model_copy(update={"role_active": False})
    plan = plan_for(AshbyAdapter(), observed)
    session = FakeSession((observed,))
    manager, sink, _ = manager_for(session, plan=plan)
    request = open_request(ats_kind=ATSKind.ASHBY, read_only=False)
    opened = await manager.open_form(request)
    assert opened.role_active is False

    with pytest.raises(BrowserSafetyError) as caught:
        await manager.fill_form(
            FillFormRequest(
                browser_run_id=request.browser_run_id,
                application_id=request.application_id,
                package_sha256=plan.package.package_sha256,
                expected_form_signature=plan.package.inspected_form_signature,
            )
        )
    assert caught.value.code == "ROLE_INACTIVE"
    assert session.writes == []
    assert sink.evaluations[-1].detail.startswith("role is inactive")


@pytest.mark.asyncio
async def test_invisible_required_field_is_never_manipulated() -> None:
    invisible = ObservedField(
        stable_key="email",
        locator_key="#hidden-email",
        label="Email",
        kind="email",
        required=True,
        visible=False,
    )
    observed = snapshot(ATSKind.GREENHOUSE, fields=(invisible,))
    plan = plan_for(GreenhouseAdapter(), observed)
    session = FakeSession((observed,))
    manager, sink, _ = manager_for(session, plan=plan)
    request = open_request(ats_kind=ATSKind.GREENHOUSE, read_only=False)
    await manager.open_form(request)

    with pytest.raises(BrowserSafetyError) as caught:
        await manager.fill_form(
            FillFormRequest(
                browser_run_id=request.browser_run_id,
                application_id=request.application_id,
                package_sha256=plan.package.package_sha256,
                expected_form_signature=plan.package.inspected_form_signature,
            )
        )
    assert caught.value.code == "INVISIBLE_REQUIRED_FIELD"
    assert session.writes == []
    assert sink.responses[0].value == {
        "status": "not_visible",
        "label": "Email",
        "stable_key": "email",
        "options": [],
    }
    assert sink.evaluations[0].reason_code is GuardrailReasonCode.WIDGET_UNSUPPORTED


@pytest.mark.asyncio
async def test_resume_upload_requires_the_frozen_file_hash(tmp_path: Path) -> None:
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"approved immutable resume")
    resume_field = ObservedField(
        stable_key="resume",
        locator_key="#resume",
        label="Resume/CV",
        kind="file",
        required=True,
    )
    observed = snapshot(ATSKind.LEVER, fields=(resume_field,))
    plan = plan_for(LeverAdapter(), observed, upload_path=resume)

    success_session = FakeSession((observed,))
    manager, _, _ = manager_for(success_session, plan=plan)
    request = open_request(ats_kind=ATSKind.LEVER, read_only=False)
    await manager.open_form(request)
    result = await manager.fill_form(
        FillFormRequest(
            browser_run_id=request.browser_run_id,
            application_id=request.application_id,
            package_sha256=plan.package.package_sha256,
            expected_form_signature=plan.package.inspected_form_signature,
        )
    )
    assert result.all_required_fields_valid is True
    assert success_session.writes[0][2] == str(resume)

    resume.write_bytes(b"mutated resume")
    drift_session = FakeSession((observed,))
    drift_manager, _, _ = manager_for(drift_session, plan=plan)
    drift_request = open_request(
        ats_kind=ATSKind.LEVER,
        read_only=False,
        browser_run_id="browser-run-drift",
    )
    await drift_manager.open_form(drift_request)
    with pytest.raises(BrowserSafetyError) as caught:
        await drift_manager.fill_form(
            FillFormRequest(
                browser_run_id=drift_request.browser_run_id,
                application_id=drift_request.application_id,
                package_sha256=plan.package.package_sha256,
                expected_form_signature=plan.package.inspected_form_signature,
            )
        )
    assert caught.value.code == "UPLOAD_HASH_DRIFT"
    assert drift_session.writes == []


@pytest.mark.asyncio
async def test_visually_hidden_file_input_accepts_frozen_upload(tmp_path: Path) -> None:
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"approved immutable resume")
    resume_field = ObservedField(
        stable_key="resume",
        locator_key="#resume",
        label="Resume/CV",
        kind="file",
        required=True,
        visible=False,
    )
    observed = snapshot(ATSKind.LEVER, fields=(resume_field,))
    plan = plan_for(LeverAdapter(), observed, upload_path=resume)
    session = FakeSession((observed,))
    manager, _, _ = manager_for(session, plan=plan)
    request = open_request(ats_kind=ATSKind.LEVER, read_only=False)
    await manager.open_form(request)

    result = await manager.fill_form(
        FillFormRequest(
            browser_run_id=request.browser_run_id,
            application_id=request.application_id,
            package_sha256=plan.package.package_sha256,
            expected_form_signature=plan.package.inspected_form_signature,
        )
    )

    assert result.all_required_fields_valid is True
    assert session.writes == [("#resume", str(resume), str(resume))]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("page_text", "iframe_urls", "expected_code", "reason"),
    (
        (
            "Verify you are human",
            ("https://captcha.example/recaptcha",),
            "CAPTCHA_INTERACTIVE_REQUIRED",
            GuardrailReasonCode.CAPTCHA_DETECTED,
        ),
        (
            "Sign in to apply",
            (),
            "LOGIN_REQUIRED",
            GuardrailReasonCode.LOGIN_REQUIRED,
        ),
    ),
)
async def test_captcha_and_login_block_without_bypass(
    page_text: str,
    iframe_urls: tuple[str, ...],
    expected_code: str,
    reason: GuardrailReasonCode,
) -> None:
    observed = snapshot(
        ATSKind.ASHBY,
        page_text=page_text,
        iframe_urls=iframe_urls,
    )
    plan = plan_for(AshbyAdapter(), observed)
    session = FakeSession((observed,))
    manager, sink, _ = manager_for(session, plan=plan)
    request = open_request(ats_kind=ATSKind.ASHBY, read_only=False)
    await manager.open_form(request)
    form_map = await manager.inspect_form(
        InspectFormRequest(
            browser_run_id=request.browser_run_id,
            application_id=request.application_id,
            expected_ats_kind=ATSKind.ASHBY,
        )
    )

    assert (form_map.captcha_detected or form_map.login_required) is True
    with pytest.raises(BrowserSafetyError) as caught:
        await manager.fill_form(
            FillFormRequest(
                browser_run_id=request.browser_run_id,
                application_id=request.application_id,
                package_sha256=plan.package.package_sha256,
                expected_form_signature=plan.package.inspected_form_signature,
            )
        )
    assert caught.value.code == expected_code
    assert reason in {evaluation.reason_code for evaluation in sink.evaluations}
    assert session.writes == []


@pytest.mark.asyncio
async def test_shadow_can_fill_around_captcha_but_records_immutable_blocker() -> None:
    class PublicResolver:
        def resolve(self, hostname: str, port: int) -> tuple[str, ...]:
            del hostname, port
            return ("93.184.216.34",)

    observed = snapshot(
        ATSKind.ASHBY,
        page_text="Verify you are human",
        iframe_urls=("https://captcha.example/recaptcha",),
        final_url="https://jobs.ashbyhq.com/acme/job-1",
    )
    plan = plan_for(AshbyAdapter(), observed)
    session = FakeSession((observed,))
    manager, sink, _ = manager_for(
        session,
        plan=plan,
        navigation_policy=BrowserNavigationPolicy(resolver=PublicResolver()),
    )
    request = open_request(
        ats_kind=ATSKind.ASHBY,
        read_only=False,
        url=observed.final_url,
    ).model_copy(update={"capabilities": capabilities(RuntimeMode.SHADOW)})
    await manager.open_form(request)
    await manager.inspect_form(
        InspectFormRequest(
            browser_run_id=request.browser_run_id,
            application_id=request.application_id,
            expected_ats_kind=ATSKind.ASHBY,
        )
    )

    result = await manager.fill_form(
        FillFormRequest(
            browser_run_id=request.browser_run_id,
            application_id=request.application_id,
            package_sha256=plan.package.package_sha256,
            expected_form_signature=plan.package.inspected_form_signature,
        )
    )

    assert result.all_required_fields_valid is True
    assert session.writes == [("#email", "candidate@example.test", None)]
    assert GuardrailReasonCode.CAPTCHA_DETECTED in {
        evaluation.reason_code for evaluation in sink.evaluations
    }
    assert request.capabilities.submission_allowed is False


@pytest.mark.asyncio
async def test_unrelated_redirect_is_blocked_and_session_closed() -> None:
    observed = snapshot(
        ATSKind.ASHBY,
        final_url="http://evil.localhost:8000/credential-harvest",
    )
    session = FakeSession((observed,))
    manager, _, factory = manager_for(session)
    request = open_request(ats_kind=ATSKind.ASHBY, read_only=True)

    with pytest.raises(BrowserSafetyError) as caught:
        await manager.open_form(request)

    assert caught.value.code == "REDIRECT_BLOCKED"
    assert session.closed is True
    assert session.writes == []
    assert factory.external_call_count == 0


@pytest.mark.asyncio
async def test_generic_form_can_be_inventoried_but_never_filled() -> None:
    observed = snapshot(ATSKind.GENERIC)
    plan = plan_for(GenericAdapter(), observed)
    session = FakeSession((observed,))
    manager, _, _ = manager_for(session, plan=plan)
    request = open_request(ats_kind=ATSKind.GENERIC, read_only=False)
    await manager.open_form(request)

    with pytest.raises(BrowserSafetyError) as caught:
        await manager.fill_form(
            FillFormRequest(
                browser_run_id=request.browser_run_id,
                application_id=request.application_id,
                package_sha256=plan.package.package_sha256,
                expected_form_signature=plan.package.inspected_form_signature,
            )
        )
    assert caught.value.code == "GENERIC_ATS_SUBMIT_FORBIDDEN"
    assert session.writes == []


@pytest.mark.asyncio
async def test_validation_failure_retains_exact_response_and_reason() -> None:
    observed = snapshot(ATSKind.GREENHOUSE)
    plan = plan_for(GreenhouseAdapter(), observed)
    session = FakeSession(
        (observed,),
        write_results=(
            FieldWriteResult(
                accepted=False,
                validation_message="Please enter a company email address",
            ),
        ),
    )
    manager, sink, _ = manager_for(session, plan=plan)
    request = open_request(ats_kind=ATSKind.GREENHOUSE, read_only=False)
    await manager.open_form(request)

    result = await manager.fill_form(
        FillFormRequest(
            browser_run_id=request.browser_run_id,
            application_id=request.application_id,
            package_sha256=plan.package.package_sha256,
            expected_form_signature=plan.package.inspected_form_signature,
        )
    )

    assert result.all_required_fields_valid is False
    assert sink.responses[0].value == "candidate@example.test"
    assert sink.evaluations[0].reason_code is GuardrailReasonCode.FILL_VALIDATION_REJECTED
    assert sink.evaluations[0].observed_value == {
        "result": "validation_rejected",
        "validation_message": "Please enter a company email address",
        "response": "candidate@example.test",
    }


@pytest.mark.asyncio
async def test_confirmation_capture_requires_tied_page_evidence() -> None:
    before = snapshot(ATSKind.LEVER)
    after = before.model_copy(update={"page_text": "Thank you for applying"})
    session = FakeSession((before, after))
    manager, _, _ = manager_for(session)
    request = open_request(ats_kind=ATSKind.LEVER, read_only=False)
    await manager.open_form(request)

    evidence = await manager.capture_confirmation(
        ConfirmationRequest(
            browser_run_id=request.browser_run_id,
            application_id=request.application_id,
            attempt_id="attempt-1",
        )
    )
    assert evidence.attempt_id == "attempt-1"
    assert evidence.evidence_kind == "text"
    assert len(evidence.evidence_sha256) == 64
