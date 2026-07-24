from __future__ import annotations

from pathlib import Path

import pytest

from nope.ats import AshbyAdapter, GenericAdapter, GreenhouseAdapter, LeverAdapter
from nope.ats.base import ATSAdapter
from nope.ats.models import FormSnapshot, ObservedField, ObservedOption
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


def test_nationality_is_a_sensitive_deterministic_semantic() -> None:
    nationality = ObservedField(
        stable_key="cards[nationality][field0]",
        locator_key='select[name="cards[nationality][field0]"]',
        label="What is your nationality? ✱",
        kind="select",
        required=True,
    )
    form_map = LeverAdapter().inspect(
        "application-1",
        FormSnapshot(
            final_url="https://jobs.lever.co/example/job/apply",
            form_locator="form",
            fields=(nationality,),
        ),
    )

    assert form_map.questions[0].semantic_key == "nationality"
    assert form_map.questions[0].sensitive is True
    assert form_map.unknown_required_question_ids == ()


def test_repeated_spoken_language_is_not_confused_with_programming_proficiency() -> None:
    natural = ObservedField(
        stable_key="cards[languages][field0]",
        locator_key="select[name=natural]",
        label="Language 1 ✱",
        kind="select",
        required=True,
        options=(
            ObservedOption(value="English", label="English"),
            ObservedOption(value="Hindi", label="Hindi"),
        ),
    )
    programming = natural.model_copy(
        update={
            "stable_key": "cards[programming][field0]",
            "locator_key": "select[name=programming]",
            "options": (
                ObservedOption(value="Python Advanced", label="Python Advanced"),
                ObservedOption(value="Go Intermediate", label="Go Intermediate"),
            ),
        }
    )
    form_map = LeverAdapter().inspect(
        "application-1",
        FormSnapshot(
            final_url="https://jobs.lever.co/example/job/apply",
            form_locator="form",
            fields=(natural, programming),
        ),
    )

    assert form_map.questions[0].semantic_key == "spoken_language"
    assert form_map.questions[1].semantic_key is None


@pytest.mark.parametrize(
    ("label", "semantic_key"),
    (
        ("Do you have any current offers you are considering?", "current_offers"),
        ("What is your current Stiphend?", "current_stipend"),
        ("What is your expected Stiphend?", "expected_stipend"),
        ("What city are you currently residing in?", "current_location"),
        (
            "If less than 40 hours/week, state how many hours you are eligible to work per week",
            "internship_hours_per_week",
        ),
        ("How many months are you available?", "internship_availability"),
    ),
)
def test_candidate_confirmed_operational_facts_have_typed_semantics(
    label: str,
    semantic_key: str,
) -> None:
    observed = ObservedField(
        stable_key="custom-field",
        locator_key="#custom-field",
        label=label,
        kind="text",
        required=True,
    )

    form_map = LeverAdapter().inspect(
        "application-1",
        FormSnapshot(
            final_url="https://jobs.lever.co/example/job/apply",
            form_locator="form",
            fields=(observed,),
        ),
    )

    assert form_map.questions[0].semantic_key == semantic_key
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


@pytest.mark.parametrize(
    ("label", "kind", "semantic_key"),
    (
        ("Location", "combobox", "current_location"),
        (
            "Do you currently require employer-sponsored work authorization?",
            "checkbox",
            "sponsorship",
        ),
    ),
)
def test_exact_ashby_labels_beat_generic_placeholder_or_employer_text(
    label: str,
    kind: str,
    semantic_key: str,
) -> None:
    snapshot = FormSnapshot(
        final_url="https://jobs.ashbyhq.com/example/job/application",
        form_locator="form",
        fields=(
            ObservedField(
                stable_key="12345678-1234-1234-1234-123456789012",
                locator_key="#custom",
                label=label,
                kind=kind,
                required=True,
                visible=True,
            ),
        ),
    )

    form_map = AshbyAdapter().inspect("application-1", snapshot)

    assert form_map.questions[0].semantic_key == semantic_key
    assert form_map.unknown_required_question_ids == ()


@pytest.mark.parametrize(
    ("label", "semantic_key"),
    (
        ("What is your GPA (on a 4.0 scale)?", "grade_point_average"),
        ("What university did you graduate from?", "university"),
        ("What is your undergraduate degree?", "undergraduate_degree"),
        ("Degree", "undergraduate_degree"),
        ("Discipline", "academic_discipline"),
        ("When did you graduate from your bachelor's?", "graduation_date"),
        ("Are you currently based in Turkey?", "current_country_presence"),
        (
            "Are you more comfortable with backend or frontend technologies?",
            "preferred_technical_area",
        ),
        (
            "Do you have a personal project you're proud of that you'd like to share?",
            "project_share_available",
        ),
        ("I accept terms of Privacy.", "recruiting_privacy_consent"),
        ("Precautions for Submitting a Resume *", "recruiting_privacy_consent"),
        ("Applicant Privacy Acknowledgement *", "recruiting_privacy_consent"),
        (
            "I understand this is an in-person role in Philadelphia, PA.*",
            "onsite_acknowledgement",
        ),
        ("Did you attend a 2026 spring career fair?*", "career_fair_attendance"),
    ),
)
def test_campaign_preference_fields_have_deterministic_semantics(
    label: str,
    semantic_key: str,
) -> None:
    snapshot = FormSnapshot(
        final_url="http://localhost:8000/job",
        form_locator="form",
        fields=(
            ObservedField(
                stable_key="custom-question",
                locator_key="#custom-question",
                label=label,
                kind="combobox",
                required=True,
            ),
        ),
    )

    form_map = GreenhouseAdapter().inspect("application-1", snapshot)

    assert form_map.questions[0].semantic_key == semantic_key
    assert form_map.unknown_required_question_ids == ()


def test_generic_location_word_does_not_overwrite_preference_question_semantics() -> None:
    snapshot = FormSnapshot(
        final_url="http://localhost:8000/job",
        form_locator="form",
        fields=(
            ObservedField(
                stable_key="cards[preferred-office]",
                locator_key="#preferred-office",
                label="What are your preferred office locations?",
                kind="checkbox",
                required=True,
            ),
        ),
    )

    form_map = LeverAdapter().inspect("application-1", snapshot)

    assert form_map.questions[0].semantic_key is None


def test_hidden_semantic_backing_field_is_owned_by_visible_widget() -> None:
    visible = ObservedField(
        stable_key="location",
        locator_key="#location",
        label="Current location",
        kind="text",
        required=True,
    )
    backing = ObservedField(
        stable_key="selectedLocation",
        locator_key="#selectedLocation",
        label="Current location",
        kind="hidden",
        required=True,
        visible=False,
    )
    snapshot = FormSnapshot(
        final_url="http://localhost:8000/job",
        form_locator="form",
        fields=(visible, backing),
    )

    form_map = LeverAdapter().inspect("application-1", snapshot)

    assert tuple(question.stable_key for question in form_map.questions) == ("location",)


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


@pytest.mark.parametrize(
    ("stable_key", "label", "semantic_key"),
    (
        ("last_name", "Last Name*", "last_name"),
        ("email", "Email*", "email"),
        ("phone", "Phone*", "phone"),
        ("resume", "Attach", "resume"),
        ("org", "Current company *", "current_company"),
    ),
)
def test_shared_help_text_cannot_contaminate_standard_field_semantics(
    stable_key: str,
    label: str,
    semantic_key: str,
) -> None:
    snapshot = FormSnapshot(
        final_url="http://localhost:8000/lever/job-1",
        form_locator="form",
        fields=(
            ObservedField(
                stable_key=stable_key,
                locator_key=f"#{stable_key}",
                label=label,
                help_text=("First Name Last Name Email Phone Resume/CV Full name Current company"),
                kind="file" if stable_key == "resume" else "text",
                required=True,
            ),
        ),
    )

    form_map = LeverAdapter().inspect("application-1", snapshot)

    assert form_map.questions[0].semantic_key == semantic_key


def test_required_privacy_policy_checkbox_maps_to_frozen_consent_policy() -> None:
    snapshot = FormSnapshot(
        final_url="https://job-boards.greenhouse.io/pay2dc/jobs/4024283006",
        form_locator="form",
        fields=(
            ObservedField(
                stable_key="question_4185047006[]",
                locator_key="#question_4185047006",
                label="I agree",
                help_text="Privacy Policy for Job Applicants",
                kind="checkbox",
                required=True,
            ),
        ),
    )

    form_map = GreenhouseAdapter().inspect("application-paypay", snapshot)

    assert form_map.questions[0].semantic_key == "recruiting_privacy_consent"
    assert form_map.unknown_required_question_ids == ()


def test_hidden_runtime_fields_and_visibility_do_not_change_logical_signature() -> None:
    email = ObservedField(
        stable_key="email",
        locator_key="#email",
        label="Email",
        kind="email",
        required=True,
        visible=True,
    )
    runtime_token = ObservedField(
        stable_key="runtimeToken",
        locator_key="input[name=runtimeToken]",
        label="runtimeToken",
        kind="hidden",
        required=False,
        visible=False,
    )
    before = FormSnapshot(
        final_url="http://localhost:8000/greenhouse/job-1",
        form_locator="form",
        fields=(email, runtime_token),
    )
    after = before.model_copy(update={"fields": (email.model_copy(update={"visible": False}),)})
    adapter = GreenhouseAdapter()

    assert (
        adapter.inspect("application-1", before).form_signature
        == adapter.inspect("application-1", after).form_signature
    )


def test_standard_field_context_and_form_container_do_not_change_logical_signature() -> None:
    before = FormSnapshot(
        final_url="http://localhost:8000/greenhouse/job-1",
        form_locator="#application-form-inventory",
        fields=(
            ObservedField(
                stable_key="email",
                locator_key="#email",
                label="Email*",
                help_text="First Name Last Name Email Phone Resume/CV",
                kind="email",
                required=True,
            ),
        ),
    )
    after = before.model_copy(
        update={
            "form_locator": "#application-form-fill",
            "fields": (
                before.fields[0].model_copy(update={"help_text": "Resume uploaded successfully"}),
            ),
        }
    )
    adapter = GreenhouseAdapter()

    assert (
        adapter.inspect("application-1", before).form_signature
        == adapter.inspect("application-1", after).form_signature
    )


def test_mutable_widget_display_text_does_not_change_logical_signature() -> None:
    month = ObservedField(
        stable_key="end-month--0",
        locator_key="#end-month--0",
        label="End date month*",
        help_text="Select...",
        kind="combobox",
        required=True,
    )
    before = FormSnapshot(
        final_url="http://localhost:8000/job",
        form_locator="form",
        fields=(month,),
    )
    selected = before.model_copy(
        update={"fields": (month.model_copy(update={"help_text": "July"}),)}
    )

    adapter = GreenhouseAdapter()

    assert (
        adapter.inspect("application-1", before).form_signature
        == adapter.inspect("application-1", selected).form_signature
    )


def test_custom_question_context_remains_part_of_logical_signature() -> None:
    question = ObservedField(
        stable_key="cards[field0]",
        locator_key="input[name=cards\\[field0\\]]",
        label="Yes",
        help_text="Are you legally authorized to work in India? Yes No",
        kind="radio",
        required=True,
    )
    before = FormSnapshot(
        final_url="http://localhost:8000/lever/job-1",
        form_locator="form",
        fields=(question,),
    )
    changed = before.model_copy(
        update={
            "fields": (
                question.model_copy(
                    update={"help_text": "Do you require sponsorship in India? Yes No"}
                ),
            )
        }
    )
    adapter = LeverAdapter()

    assert (
        adapter.inspect("application-1", before).form_signature
        != adapter.inspect("application-1", changed).form_signature
    )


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
