from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from nope.ats.base import ATSAdapter
from nope.ats.models import FillBinding, FormSnapshot, FrozenFillPlan, ObservedField
from nope.ats.registry import ATSAdapterRegistry
from nope.browser.errors import BrowserSafetyError, ConfirmationNotFound
from nope.browser.interfaces import (
    BrowserFailureSink,
    BrowserSession,
    BrowserSessionFactory,
    FrozenPackageStore,
    SubmissionClickTransport,
)
from nope.browser.navigation import BrowserNavigationPolicy, application_form_url
from nope.contracts.base import JsonPayload, Sha256
from nope.contracts.enums import ATSKind, GuardrailClass, GuardrailReasonCode, RuntimeMode
from nope.contracts.forms import FieldAttemptBundle, FormFillAttempt, FormMap
from nope.contracts.gateway import (
    ConfirmationEvidence,
    ConfirmationRequest,
    FillFormRequest,
    FillFormResult,
    InspectFormRequest,
    OpenFormRequest,
    OpenFormResult,
)
from nope.contracts.writing import GuardrailEvaluation, ProposedResponse
from nope.ports.clock import Clock
from nope.runtime.hashing import sha256_contract
from nope.runtime.package_freezer import package_hash_matches


@dataclass(slots=True)
class _Run:
    request: OpenFormRequest
    session: BrowserSession
    snapshot: FormSnapshot
    adapter: ATSAdapter


class BrowserManager:
    """BrowserPort implementation with separate inventory and frozen-fill phases."""

    def __init__(
        self,
        *,
        session_factory: BrowserSessionFactory,
        package_store: FrozenPackageStore,
        failure_sink: BrowserFailureSink,
        clock: Clock,
        policy_sha256: Sha256,
        adapter_registry: ATSAdapterRegistry | None = None,
        navigation_policy: BrowserNavigationPolicy | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._package_store = package_store
        self._failure_sink = failure_sink
        self._clock = clock
        self._policy_sha256 = policy_sha256
        self._adapters = adapter_registry or ATSAdapterRegistry()
        self._navigation = navigation_policy or BrowserNavigationPolicy()
        self._runs: dict[str, _Run] = {}
        self._recorded_evaluation_ids: set[str] = set()

    async def open_form(self, request: OpenFormRequest) -> OpenFormResult:
        if request.browser_run_id in self._runs:
            raise BrowserSafetyError("DUPLICATE_BROWSER_RUN", "browser run ID is already active")
        self._navigation.validate_initial(request)
        session = await self._session_factory.create(request.browser_run_id)
        try:
            target_url = application_form_url(
                request.url,
                request.ats_kind,
                offline=request.capabilities.mode is RuntimeMode.OFFLINE_FIXTURE,
            )
            final_url = await session.navigate(
                target_url,
                navigation_guard=lambda candidate, top_level: self._navigation.validate_request(
                    request, candidate, top_level=top_level
                ),
            )
            self._navigation.validate_final(request, final_url)
            snapshot = await session.snapshot()
            if snapshot.final_url != final_url:
                raise BrowserSafetyError(
                    "SNAPSHOT_URL_MISMATCH", "snapshot URL differs from the admitted navigation URL"
                )
            adapter = self._adapters.for_kind(request.ats_kind, snapshot)
            form_map = adapter.inspect(request.application_id, snapshot)
        except Exception:
            await session.close()
            raise
        self._runs[request.browser_run_id] = _Run(
            request=request,
            session=session,
            snapshot=snapshot,
            adapter=adapter,
        )
        return OpenFormResult(
            browser_run_id=request.browser_run_id,
            final_url=final_url,
            role_active=snapshot.role_active,
            login_required=form_map.login_required,
            captcha_detected=form_map.captcha_detected,
            captcha_state=form_map.captcha_state,
            captcha_provider=form_map.captcha_provider,
            captcha_visible=form_map.captcha_visible,
            captcha_token_present=form_map.captcha_token_present,
            form_signature=form_map.form_signature,
        )

    async def inspect_form(self, request: InspectFormRequest) -> FormMap:
        run = self._run(request.browser_run_id, request.application_id)
        if request.expected_ats_kind is not run.request.ats_kind:
            raise BrowserSafetyError(
                "ATS_KIND_DRIFT", "inspection ATS kind differs from open request"
            )
        form_map = run.adapter.inspect(request.application_id, run.snapshot)
        await self._record_open_blockers(run, form_map)
        return form_map

    def source_text(self, browser_run_id: str, application_id: str) -> str:
        """Return the already-captured page text without another network navigation."""

        return self._run(browser_run_id, application_id).snapshot.page_text

    async def fill_form(self, request: FillFormRequest) -> FillFormResult:
        run = self._run(request.browser_run_id, request.application_id)
        if run.request.read_only:
            raise BrowserSafetyError(
                "READ_ONLY_PHASE", "preparation-time inventory cannot mutate a form"
            )
        plan = self._package_store.get(request.package_sha256)
        self._validate_plan_request(request, plan)

        current_snapshot = await run.session.snapshot()
        current_map = run.adapter.inspect(request.application_id, current_snapshot)
        await self._record_open_blockers(run, current_map)
        await self._record_adapter_blocker(run, plan, current_map)
        await self._reject_inactive_role(run, plan, current_snapshot)
        self._require_supported_and_safe(run, current_map)
        await self._reject_invisible_required(run, plan, current_snapshot, current_map)
        await self._reject_new_or_unknown_required(run, plan, current_map)
        if current_map.form_signature != request.expected_form_signature:
            await self._record_form_drift(run, plan, current_map)
            raise BrowserSafetyError(
                "FORM_SIGNATURE_CHANGED", "reopened form differs from the frozen inventory"
            )

        fields_by_locator = {field.locator_key: field for field in current_snapshot.fields}
        bindings_by_question = {binding.mapping.question_id: binding for binding in plan.bindings}
        attempts: list[FormFillAttempt] = []
        all_required_valid = True
        for question in current_map.questions:
            binding = bindings_by_question.get(question.question_id)
            if binding is None:
                if question.required:
                    await self._record_missing_response(run, plan, question)
                    raise BrowserSafetyError(
                        "REQUIRED_FIELD_UNKNOWN",
                        f"required field {question.stable_key!r} has no frozen response",
                    )
                continue
            field = fields_by_locator.get(binding.mapping.locator_key)
            attempt = await self._fill_one(run, plan, current_map, binding, field)
            attempts.append(attempt)
            await self._failure_sink.record_fill_attempt(attempt)
            if attempt.result != "filled":
                all_required_valid = False
                await self._record_fill_failure(run, plan, binding, attempt)
                break

            refreshed_snapshot = await run.session.snapshot()
            refreshed_map = run.adapter.inspect(request.application_id, refreshed_snapshot)
            await self._reject_new_or_unknown_required(run, plan, refreshed_map)
            if refreshed_map.form_signature != current_map.form_signature:
                await self._record_form_drift(run, plan, refreshed_map)
                raise BrowserSafetyError(
                    "FORM_SIGNATURE_CHANGED", "form structure changed while fields were filled"
                )

        return FillFormResult(
            browser_run_id=request.browser_run_id,
            application_id=request.application_id,
            final_form_signature=current_map.form_signature,
            attempts=FieldAttemptBundle(
                mappings=tuple(binding.mapping for binding in plan.bindings),
                fill_attempts=tuple(attempts),
                diagnostic=None if all_required_valid else {"status": "blocked"},
            ),
            all_required_fields_valid=all_required_valid,
        )

    async def capture_confirmation(
        self,
        request: ConfirmationRequest,
    ) -> ConfirmationEvidence:
        run = self._run(request.browser_run_id, request.application_id)
        snapshot = await run.session.snapshot()
        text = " ".join(snapshot.page_text.split())
        lowered = text.casefold()
        confirmation_marker = next(
            (
                marker
                for marker in (
                    "application submitted",
                    "application received",
                    "thanks for applying",
                    "thank you for applying",
                )
                if marker in lowered
            ),
            None,
        )
        if confirmation_marker is None:
            raise ConfirmationNotFound()
        evidence_sha256 = sha256_contract(
            {
                "application_id": request.application_id,
                "attempt_id": request.attempt_id,
                "url": snapshot.final_url,
                "confirmation_marker": confirmation_marker,
                "page_text": text,
            }
        )
        return ConfirmationEvidence(
            application_id=request.application_id,
            attempt_id=request.attempt_id,
            evidence_kind="text",
            provider_submission_id=None,
            evidence_sha256=evidence_sha256,
            captured_at=self._clock.now(),
        )

    def submission_transport(self, browser_run_id: str) -> SubmissionClickTransport:
        try:
            run = self._runs[browser_run_id]
        except KeyError as error:
            raise BrowserSafetyError("BROWSER_RUN_NOT_OPEN", "unknown browser run ID") from error
        if run.request.read_only:
            raise BrowserSafetyError("READ_ONLY_PHASE", "read-only runs cannot expose submit")
        return run.session

    async def validate_submission_preflight(
        self,
        browser_run_id: str,
        application_id: str,
    ) -> None:
        """Recheck dynamic blockers before crossing the durable click boundary."""

        run = self._run(browser_run_id, application_id)
        try:
            await run.session.prepare_submission()
        except BrowserSafetyError as error:
            if error.code == "CAPTCHA_INTERACTIVE_REQUIRED":
                blocked_snapshot = await run.session.snapshot()
                blocked_map = run.adapter.inspect(application_id, blocked_snapshot)
                await self._record_open_blockers(run, blocked_map)
            raise
        snapshot = await run.session.snapshot()
        form_map = run.adapter.inspect(application_id, snapshot)
        await self._record_open_blockers(run, form_map)
        if form_map.captcha_state.blocking:
            raise BrowserSafetyError(
                "CAPTCHA_INTERACTIVE_REQUIRED",
                f"{form_map.captcha_state.value} CAPTCHA blocks submission preflight",
            )
        self._require_supported_and_safe(run, form_map)
        if snapshot.submit_locator is None:
            raise BrowserSafetyError(
                "SUBMIT_CONTROL_ABSENT",
                "submit control disappeared before the durable submission boundary",
            )

    async def email_verification_ready(self, browser_run_id: str, application_id: str) -> bool:
        run = self._run(browser_run_id, application_id)
        return await run.session.email_verification_ready()

    async def enter_email_verification_code(
        self,
        browser_run_id: str,
        application_id: str,
        code: str,
    ) -> bool:
        run = self._run(browser_run_id, application_id)
        return await run.session.enter_email_verification_code(code)

    async def capture_diagnostic(
        self,
        browser_run_id: str,
        application_id: str,
        *,
        screenshot_path: str,
        dom_path: str,
        metadata_path: str | None = None,
    ) -> None:
        run = self._run(browser_run_id, application_id)
        await run.session.capture_diagnostic(screenshot_path, dom_path, metadata_path)

    async def close_run(self, browser_run_id: str) -> None:
        run = self._runs.pop(browser_run_id, None)
        if run is not None:
            await run.session.close()

    def _run(self, browser_run_id: str, application_id: str) -> _Run:
        try:
            run = self._runs[browser_run_id]
        except KeyError as error:
            raise BrowserSafetyError("BROWSER_RUN_NOT_OPEN", "unknown browser run ID") from error
        if run.request.application_id != application_id:
            raise BrowserSafetyError("APPLICATION_MISMATCH", "browser run belongs to another app")
        return run

    def _validate_plan_request(self, request: FillFormRequest, plan: FrozenFillPlan) -> None:
        if not package_hash_matches(plan.package):
            raise BrowserSafetyError(
                "PACKAGE_CONTENT_TAMPERED",
                "stored package content does not match its frozen self-hash",
            )
        if plan.package.application_id != request.application_id:
            raise BrowserSafetyError("PACKAGE_APPLICATION_DRIFT", "package belongs to another app")
        if plan.package.package_sha256 != request.package_sha256:
            raise BrowserSafetyError("PACKAGE_HASH_DRIFT", "package content hash does not match")
        if plan.package.inspected_form_signature != request.expected_form_signature:
            raise BrowserSafetyError("PACKAGE_FORM_DRIFT", "request differs from package form hash")
        now = self._clock.now()
        if now >= plan.package.expires_at:
            raise BrowserSafetyError("PACKAGE_EXPIRED", "frozen package has expired")

    @staticmethod
    def _require_supported_and_safe(run: _Run, form_map: FormMap) -> None:
        if (
            form_map.captcha_state.blocking
            and run.request.capabilities.mode is not RuntimeMode.SHADOW
        ):
            raise BrowserSafetyError(
                "CAPTCHA_INTERACTIVE_REQUIRED",
                f"{form_map.captcha_state.value} CAPTCHA blocks unattended form handling",
            )
        if form_map.login_required:
            raise BrowserSafetyError("LOGIN_REQUIRED", "login-gated form handling is forbidden")
        if run.adapter.ats_kind is ATSKind.GENERIC or not run.adapter.submission_supported:
            raise BrowserSafetyError(
                "GENERIC_ATS_SUBMIT_FORBIDDEN", "generic ATS forms remain read-only in V1"
            )

    async def _record_open_blockers(self, run: _Run, form_map: FormMap) -> None:
        if form_map.captcha_state.blocking:
            await self._record_evaluation_once(
                self._browser_evaluation(
                    run=run,
                    guardrail_id="browser.no_captcha_bypass",
                    reason_code=GuardrailReasonCode.CAPTCHA_DETECTED,
                    detail=(
                        f"{form_map.captcha_state.value} CAPTCHA from "
                        f"{form_map.captcha_provider or 'unknown'} requires human handling"
                    ),
                )
            )
        if form_map.login_required:
            await self._record_evaluation_once(
                self._browser_evaluation(
                    run=run,
                    guardrail_id="browser.no_login_automation",
                    reason_code=GuardrailReasonCode.LOGIN_REQUIRED,
                    detail="login requirement detected; credentials were not entered",
                )
            )

    async def _record_evaluation_once(self, evaluation: GuardrailEvaluation) -> None:
        if evaluation.evaluation_id in self._recorded_evaluation_ids:
            return
        await self._failure_sink.record_evaluation(evaluation)
        self._recorded_evaluation_ids.add(evaluation.evaluation_id)

    def _browser_evaluation(
        self,
        *,
        run: _Run,
        guardrail_id: str,
        reason_code: GuardrailReasonCode,
        detail: str,
    ) -> GuardrailEvaluation:
        return GuardrailEvaluation(
            evaluation_id=sha256_contract(
                {"browser_run_id": run.request.browser_run_id, "reason_code": reason_code.value}
            ),
            application_id=run.request.application_id,
            stage="form_open",
            guardrail_id=guardrail_id,
            guardrail_class=GuardrailClass.IMMUTABLE_SAFETY,
            subject_kind="browser",
            subject_id=run.request.browser_run_id,
            passed=False,
            observed_value=True,
            required_value=False,
            reason_code=reason_code,
            detail=detail,
            evidence_ids=(),
            policy_sha256=self._policy_sha256,
            evaluator_version="browser-ats-v1.1",
            evaluated_at=self._clock.now(),
        )

    async def _reject_new_or_unknown_required(
        self,
        run: _Run,
        plan: FrozenFillPlan,
        current_map: FormMap,
    ) -> None:
        frozen_keys = {question.stable_key for question in plan.form_map.questions}
        unknown_ids = set(current_map.unknown_required_question_ids)
        prepared_question_ids = {binding.response.question_id for binding in plan.bindings}
        blockers = tuple(
            question
            for question in current_map.questions
            if question.required
            and (
                question.stable_key not in frozen_keys
                or (
                    question.question_id in unknown_ids
                    and question.question_id not in prepared_question_ids
                )
            )
        )
        if not blockers:
            return
        for question in blockers:
            await self._record_missing_response(run, plan, question)
        raise BrowserSafetyError(
            "REQUIRED_FIELD_UNKNOWN", "new or unmapped required question blocks the package"
        )

    async def _record_missing_response(
        self,
        run: _Run,
        plan: FrozenFillPlan,
        question: object,
    ) -> None:
        await self._record_blocked_question(
            run,
            plan,
            question,
            status="not_prepared",
            reason_code=GuardrailReasonCode.REQUIRED_FIELD_UNKNOWN,
            detail="required question was not safely answered in the frozen package",
        )

    async def _record_blocked_question(
        self,
        run: _Run,
        plan: FrozenFillPlan,
        question: object,
        *,
        status: str,
        reason_code: GuardrailReasonCode,
        detail: str,
    ) -> None:
        from nope.contracts.forms import ApplicationQuestion

        if not isinstance(question, ApplicationQuestion):
            raise TypeError("blocked question telemetry requires an application question")
        response = ProposedResponse(
            response_id=sha256_contract(
                {
                    "application_id": run.request.application_id,
                    "question_id": question.question_id,
                    "failure": status,
                }
            ),
            application_id=run.request.application_id,
            question_id=question.question_id,
            value={
                "status": status,
                "label": question.label,
                "stable_key": question.stable_key,
                "options": list(question.options),
            },
            source="deterministic",
            sensitive=question.sensitive,
            created_at=self._clock.now(),
        )
        evaluation = GuardrailEvaluation(
            evaluation_id=sha256_contract(
                {"response_id": response.response_id, "reason": reason_code.value}
            ),
            application_id=run.request.application_id,
            stage="form_revalidation",
            guardrail_id="quality.mapping_threshold",
            guardrail_class=GuardrailClass.QUALITY_THRESHOLD,
            subject_kind="response",
            subject_id=response.response_id,
            passed=False,
            observed_value=response.value,
            required_value={"frozen_response_present": True},
            reason_code=reason_code,
            detail=detail,
            evidence_ids=(),
            policy_sha256=plan.package.policy_sha256,
            evaluator_version="browser-ats-v1.1",
            evaluated_at=self._clock.now(),
        )
        await self._failure_sink.record_question_response_then_evaluation(
            question, response, evaluation
        )

    async def _record_form_drift(
        self,
        run: _Run,
        plan: FrozenFillPlan,
        current_map: FormMap,
    ) -> None:
        evaluation = GuardrailEvaluation(
            evaluation_id=sha256_contract(
                {
                    "browser_run_id": run.request.browser_run_id,
                    "current_signature": current_map.form_signature,
                    "reason": "form_drift",
                }
            ),
            application_id=run.request.application_id,
            stage="form_revalidation",
            guardrail_id="quality.mapping_threshold",
            guardrail_class=GuardrailClass.QUALITY_THRESHOLD,
            subject_kind="browser",
            subject_id=run.request.browser_run_id,
            passed=False,
            observed_value=self._form_shape(current_map),
            required_value=self._form_shape(plan.form_map),
            reason_code=GuardrailReasonCode.FORM_SIGNATURE_CHANGED,
            detail="reopened form signature differs from the frozen form signature",
            evidence_ids=(),
            policy_sha256=plan.package.policy_sha256,
            evaluator_version="browser-ats-v1.1",
            evaluated_at=self._clock.now(),
        )
        await self._failure_sink.record_evaluation(evaluation)

    @staticmethod
    def _form_shape(form_map: FormMap) -> JsonPayload:
        return {
            "form_signature": form_map.form_signature,
            "questions": [
                {
                    "stable_key": question.stable_key,
                    "label": question.label,
                    "kind": question.kind,
                    "required": question.required,
                    "options": list(question.options),
                }
                for question in form_map.questions
            ],
        }

    async def _reject_inactive_role(
        self,
        run: _Run,
        plan: FrozenFillPlan,
        snapshot: FormSnapshot,
    ) -> None:
        if snapshot.role_active:
            return
        evaluation = GuardrailEvaluation(
            evaluation_id=sha256_contract(
                {
                    "browser_run_id": run.request.browser_run_id,
                    "reason": "role_inactive",
                }
            ),
            application_id=run.request.application_id,
            stage="form_revalidation",
            guardrail_id="quality.mapping_threshold",
            guardrail_class=GuardrailClass.QUALITY_THRESHOLD,
            subject_kind="browser",
            subject_id=run.request.browser_run_id,
            passed=False,
            observed_value={"role_active": False, "url": snapshot.final_url},
            required_value={"role_active": True},
            reason_code=GuardrailReasonCode.CAPABILITY_DENIED,
            detail="role is inactive; frozen package cannot be filled or submitted",
            evidence_ids=(),
            policy_sha256=plan.package.policy_sha256,
            evaluator_version="browser-ats-v1.1",
            evaluated_at=self._clock.now(),
        )
        await self._failure_sink.record_evaluation(evaluation)
        raise BrowserSafetyError("ROLE_INACTIVE", "role is no longer active")

    async def _reject_invisible_required(
        self,
        run: _Run,
        plan: FrozenFillPlan,
        snapshot: FormSnapshot,
        current_map: FormMap,
    ) -> None:
        invisible_keys = {
            field.stable_key
            for field in snapshot.fields
            if field.required and not field.visible and not field.disabled and field.kind != "file"
        }
        if not invisible_keys:
            return
        blockers = tuple(
            question
            for question in current_map.questions
            if question.required
            and any(
                question.stable_key == key or question.stable_key.startswith(f"{key}#")
                for key in invisible_keys
            )
        )
        if not blockers:
            return
        for question in blockers:
            await self._record_blocked_question(
                run,
                plan,
                question,
                status="not_visible",
                reason_code=GuardrailReasonCode.WIDGET_UNSUPPORTED,
                detail="required field is not visible and will not be manipulated",
            )
        raise BrowserSafetyError(
            "INVISIBLE_REQUIRED_FIELD", "required invisible field blocks safe form handling"
        )

    async def _record_adapter_blocker(
        self,
        run: _Run,
        plan: FrozenFillPlan,
        current_map: FormMap,
    ) -> None:
        if run.adapter.ats_kind is not ATSKind.GENERIC and run.adapter.submission_supported:
            return
        evaluation = GuardrailEvaluation(
            evaluation_id=sha256_contract(
                {
                    "browser_run_id": run.request.browser_run_id,
                    "reason": "generic_submit_forbidden",
                }
            ),
            application_id=run.request.application_id,
            stage="form_revalidation",
            guardrail_id="ats.generic_submit_forbidden",
            guardrail_class=GuardrailClass.IMMUTABLE_SAFETY,
            subject_kind="browser",
            subject_id=run.request.browser_run_id,
            passed=False,
            observed_value=current_map.ats_kind.value,
            required_value=[
                ATSKind.ASHBY.value,
                ATSKind.GREENHOUSE.value,
                ATSKind.LEVER.value,
            ],
            reason_code=GuardrailReasonCode.CAPABILITY_DENIED,
            detail="generic ATS form is inventory-only in V1",
            evidence_ids=(),
            policy_sha256=plan.package.policy_sha256,
            evaluator_version="browser-ats-v1.1",
            evaluated_at=self._clock.now(),
        )
        await self._failure_sink.record_evaluation(evaluation)

    async def _fill_one(
        self,
        run: _Run,
        plan: FrozenFillPlan,
        form_map: FormMap,
        binding: FillBinding,
        field: ObservedField | None,
    ) -> FormFillAttempt:
        now = self._clock.now()
        locator_signature = sha256_contract(
            {"locator_key": binding.mapping.locator_key, "question_id": binding.mapping.question_id}
        )
        if field is None:
            return FormFillAttempt(
                fill_attempt_id=sha256_contract(
                    {"response_id": binding.response.response_id, "result": "locator_missing"}
                ),
                application_id=run.request.application_id,
                question_id=binding.response.question_id,
                mapping_id=binding.mapping.mapping_id,
                response_id=binding.response.response_id,
                browser_run_id=run.request.browser_run_id,
                result="locator_missing",
                validation_message="frozen locator is absent from reopened form",
                locator_signature=locator_signature,
                form_signature_before=form_map.form_signature,
                form_signature_after=form_map.form_signature,
                attempted_at=now,
            )
        if field.kind in {"hidden", "unsupported"} or (not field.visible and field.kind != "file"):
            return FormFillAttempt(
                fill_attempt_id=sha256_contract(
                    {"response_id": binding.response.response_id, "result": "widget_unsupported"}
                ),
                application_id=run.request.application_id,
                question_id=binding.response.question_id,
                mapping_id=binding.mapping.mapping_id,
                response_id=binding.response.response_id,
                browser_run_id=run.request.browser_run_id,
                result="widget_unsupported",
                validation_message=(
                    "field is not visible"
                    if not field.visible
                    else f"widget kind {field.kind!r} is not fillable"
                ),
                locator_signature=locator_signature,
                form_signature_before=form_map.form_signature,
                form_signature_after=form_map.form_signature,
                attempted_at=now,
            )
        self._validate_upload(plan, binding, field)
        result = await run.session.write_field(
            field,
            binding.response.value,
            upload_path=binding.upload_path,
        )
        return FormFillAttempt(
            fill_attempt_id=sha256_contract(
                {
                    "response_id": binding.response.response_id,
                    "browser_run_id": run.request.browser_run_id,
                    "result": "filled" if result.accepted else "validation_rejected",
                }
            ),
            application_id=run.request.application_id,
            question_id=binding.response.question_id,
            mapping_id=binding.mapping.mapping_id,
            response_id=binding.response.response_id,
            browser_run_id=run.request.browser_run_id,
            result="filled" if result.accepted else "validation_rejected",
            validation_message=result.validation_message,
            locator_signature=locator_signature,
            form_signature_before=form_map.form_signature,
            form_signature_after=form_map.form_signature,
            attempted_at=now,
        )

    @staticmethod
    def _validate_upload(
        plan: FrozenFillPlan,
        binding: FillBinding,
        field: ObservedField,
    ) -> None:
        if field.kind != "file":
            if binding.upload_path is not None:
                raise BrowserSafetyError("UPLOAD_BINDING_INVALID", "non-file field has an upload")
            return
        if binding.upload_path is None or binding.upload_sha256 is None:
            raise BrowserSafetyError("UPLOAD_MISSING", "file field has no frozen upload artifact")
        path = Path(binding.upload_path)
        try:
            content = path.read_bytes()
        except OSError as error:
            raise BrowserSafetyError("UPLOAD_UNREADABLE", str(error)) from error
        actual_hash = hashlib.sha256(content).hexdigest()
        if actual_hash != binding.upload_sha256:
            raise BrowserSafetyError(
                "UPLOAD_HASH_DRIFT", "upload artifact changed after preparation"
            )
        if binding.mapping.semantic_key == "resume" and actual_hash != plan.package.resume_sha256:
            raise BrowserSafetyError("RESUME_HASH_DRIFT", "resume does not match frozen release")

    async def _record_fill_failure(
        self,
        run: _Run,
        plan: FrozenFillPlan,
        binding: FillBinding,
        attempt: FormFillAttempt,
    ) -> None:
        await self._failure_sink.record_response(binding.response)
        reason_code = (
            GuardrailReasonCode.WIDGET_UNSUPPORTED
            if attempt.result == "widget_unsupported"
            else GuardrailReasonCode.FILL_VALIDATION_REJECTED
        )
        evaluation = GuardrailEvaluation(
            evaluation_id=sha256_contract(
                {"fill_attempt_id": attempt.fill_attempt_id, "reason": reason_code.value}
            ),
            application_id=run.request.application_id,
            stage="form_fill",
            guardrail_id="quality.mapping_threshold",
            guardrail_class=GuardrailClass.QUALITY_THRESHOLD,
            subject_kind="fill",
            subject_id=attempt.fill_attempt_id,
            passed=False,
            observed_value={
                "result": attempt.result,
                "validation_message": attempt.validation_message,
                "response": binding.response.value,
            },
            required_value={"result": "filled"},
            reason_code=reason_code,
            detail=attempt.validation_message or "field fill did not validate",
            evidence_ids=binding.response.evidence_ids,
            policy_sha256=plan.package.policy_sha256,
            evaluator_version="browser-ats-v1.1",
            evaluated_at=self._clock.now(),
        )
        await self._failure_sink.record_evaluation(evaluation)
