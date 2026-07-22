from __future__ import annotations

from pathlib import Path

import pytest

from nope.ats import AshbyAdapter, GenericAdapter, GreenhouseAdapter, LeverAdapter
from nope.ats.base import ATSAdapter
from nope.ats.models import FormSnapshot, ObservedField
from nope.contracts.enums import ATSKind

pytestmark = pytest.mark.offline

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    ("name", "adapter", "kind"),
    (
        ("ashby", AshbyAdapter(), ATSKind.ASHBY),
        ("greenhouse", GreenhouseAdapter(), ATSKind.GREENHOUSE),
        ("lever", LeverAdapter(), ATSKind.LEVER),
    ),
)
def test_native_adapter_inventory_is_deterministic_and_fail_closed(
    name: str,
    adapter: ATSAdapter,
    kind: ATSKind,
) -> None:
    snapshot = FormSnapshot.model_validate_json(
        (FIXTURES / f"{name}.json").read_text(encoding="utf-8")
    )

    first = adapter.inspect("application-1", snapshot)
    second = adapter.inspect("application-1", snapshot)

    assert adapter.recognizes(snapshot)
    assert adapter.ats_kind is kind
    assert adapter.submission_supported is True
    assert first == second
    assert first.form_signature == second.form_signature
    assert all(question.form_signature == first.form_signature for question in first.questions)
    assert len(first.unknown_required_question_ids) == (1 if name == "ashby" else 0)


def test_sensitive_fields_are_marked_from_semantics() -> None:
    snapshot = FormSnapshot.model_validate_json(
        (FIXTURES / "greenhouse.json").read_text(encoding="utf-8")
    )
    form_map = GreenhouseAdapter().inspect("application-1", snapshot)
    authorization = next(
        question for question in form_map.questions if question.semantic_key == "work_authorization"
    )
    assert authorization.sensitive is True


def test_country_combobox_maps_to_current_country() -> None:
    snapshot = FormSnapshot(
        final_url="http://localhost:8000/greenhouse/job-1",
        form_locator="#greenhouse-form",
        fields=(
            ObservedField(
                stable_key="country",
                locator_key="#country",
                label="Country",
                kind="combobox",
                required=True,
            ),
        ),
    )

    form_map = GreenhouseAdapter().inspect("application-1", snapshot)

    assert form_map.questions[0].semantic_key == "current_country"
    assert form_map.unknown_required_question_ids == ()


def test_current_company_is_a_deterministic_candidate_field() -> None:
    snapshot = FormSnapshot(
        final_url="http://localhost:8000/lever/job-1",
        form_locator="form",
        fields=(
            ObservedField(
                stable_key="org",
                locator_key="input[name=org]",
                label="Current company",
                kind="text",
                required=True,
            ),
        ),
    )

    form_map = LeverAdapter().inspect("application-1", snapshot)

    assert form_map.questions[0].semantic_key == "current_company"
    assert form_map.unknown_required_question_ids == ()


def test_accessible_question_context_participates_in_semantic_mapping() -> None:
    snapshot = FormSnapshot(
        final_url="http://localhost:8000/lever/job-1",
        form_locator="form",
        fields=(
            ObservedField(
                stable_key="cards[field0]",
                locator_key="input[name=cards\\[field0\\]]",
                label="Yes",
                help_text="Are you legally authorized to work in India? Yes No",
                kind="radio",
                required=True,
            ),
        ),
    )

    form_map = LeverAdapter().inspect("application-1", snapshot)

    assert form_map.questions[0].semantic_key == "work_authorization"


def test_signature_changes_when_required_options_change() -> None:
    snapshot = FormSnapshot.model_validate_json(
        (FIXTURES / "greenhouse.json").read_text(encoding="utf-8")
    )
    changed_field = snapshot.fields[1].model_copy(update={"required": False})
    changed = snapshot.model_copy(update={"fields": (snapshot.fields[0], changed_field)})
    adapter = GreenhouseAdapter()
    assert (
        adapter.inspect("application-1", snapshot).form_signature
        != adapter.inspect("application-1", changed).form_signature
    )


def test_file_input_removal_does_not_change_structural_signature() -> None:
    email = ObservedField(
        stable_key="email",
        locator_key="#email",
        label="Email",
        kind="email",
        required=True,
    )
    resume = ObservedField(
        stable_key="resume",
        locator_key="#resume",
        label="Resume/CV",
        kind="file",
        required=True,
    )
    with_file = FormSnapshot(
        final_url="http://localhost:8000/greenhouse/job-1",
        form_locator="#greenhouse-form",
        fields=(email, resume),
    )
    after_upload = with_file.model_copy(update={"fields": (email,)})
    adapter = GreenhouseAdapter()

    assert (
        adapter.inspect("application-1", with_file).form_signature
        == adapter.inspect("application-1", after_upload).form_signature
    )


def test_captcha_and_login_markers_are_observed_without_bypass() -> None:
    captcha = FormSnapshot(
        final_url="http://localhost:8000/job",
        form_locator="#ashby-form",
        fields=(),
        page_text="Verify you are human",
        iframe_urls=("https://captcha.test/recaptcha/frame",),
    )
    login = captcha.model_copy(
        update={
            "page_text": "Sign in to apply",
            "iframe_urls": (),
            "fields": (
                ObservedField(
                    stable_key="password",
                    locator_key="#password",
                    label="Password",
                    kind="hidden",
                    required=True,
                    visible=False,
                ),
            ),
        }
    )
    adapter = AshbyAdapter()
    assert adapter.inspect("application-1", captcha).captcha_detected is True
    assert adapter.inspect("application-1", login).login_required is True


def test_anti_bot_interstitial_uses_the_same_fail_closed_automation_gate() -> None:
    anti_bot = FormSnapshot(
        final_url="http://localhost:8000/job",
        form_locator="#ashby-form",
        fields=(),
        page_text="Access denied: automated requests detected",
    )
    assert AshbyAdapter().inspect("application-1", anti_bot).captcha_detected is True


def test_generic_adapter_is_inventory_only() -> None:
    adapter = GenericAdapter()
    snapshot = FormSnapshot(
        final_url="http://localhost:8000/generic",
        form_locator="#generic-form",
        fields=(),
    )
    assert adapter.recognizes(snapshot)
    assert adapter.submission_supported is False
    assert adapter.inspect("application-1", snapshot).ats_kind is ATSKind.GENERIC
