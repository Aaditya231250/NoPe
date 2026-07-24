import asyncio
import hashlib
from decimal import Decimal
from pathlib import Path

import pytest
import sqlalchemy as sa
from browser.helpers import FakeSession, FakeSessionFactory, snapshot
from pydantic import ValidationError

from nope.ats import LeverAdapter
from nope.browser import (
    BrowserManager,
    BrowserNavigationPolicy,
    BrowserSafetyError,
    InMemoryFrozenPackageStore,
)
from nope.config.settings import NoPeSettings
from nope.contracts.enums import ApplicationState, ATSKind, CaptchaState, ReleaseState
from nope.contracts.forms import ApplicationQuestion, FormMap
from nope.contracts.releases import ReleaseHashes, RunRelease
from nope.persistence.browser_sink import SqliteBrowserFailureSink
from nope.persistence.engine import create_sqlite_engine, migrate_database
from nope.persistence.schema_v1 import browser_runs, submission_attempts
from nope.persistence.uow import UnitOfWork
from nope.runtime.shadow_batch import (
    RequiredQuestionAnswer,
    ShadowBatchManifest,
    ShadowBatchOptions,
    ShadowFitAssessment,
    ShadowJobSeed,
    _advance,
    _Assessed,
    _complete_one,
    _Inventory,
    _ordinary_required_fallback,
    _question_batches,
    _raw_job_payload,
    _read_verified_context,
    _reconcile_required_answers,
    _relevant_context,
    _required_question_candidates,
    _response_value,
    _seed_ledger,
    _SystemClock,
)

pytestmark = pytest.mark.offline


def test_shadow_assessment_concurrency_defaults_to_twenty(tmp_path: Path) -> None:
    options = ShadowBatchOptions(
        endpoint="https://example.test/responses",
        deployment="fixture",
        resume_path=tmp_path / "resume.pdf",
        output_path=tmp_path / "output",
        database_url="sqlite://",
        concurrency=4,
        reasoning_effort="low",
        input_cost_per_million_usd=Decimal("5"),
        output_cost_per_million_usd=Decimal("30"),
    )

    assert options.assessment_concurrency == 20


@pytest.mark.parametrize("value", (0, 21))
def test_shadow_rejects_unbounded_assessment_concurrency(tmp_path: Path, value: int) -> None:
    with pytest.raises(ValueError, match="assessment concurrency"):
        ShadowBatchOptions(
            endpoint="https://example.test/responses",
            deployment="fixture",
            resume_path=tmp_path / "resume.pdf",
            output_path=tmp_path / "output",
            database_url="sqlite://",
            concurrency=4,
            reasoning_effort="low",
            input_cost_per_million_usd=Decimal("5"),
            output_cost_per_million_usd=Decimal("30"),
            assessment_concurrency=value,
        )


def question(*, semantic_key: str, options: tuple[str, ...] = ()) -> ApplicationQuestion:
    return ApplicationQuestion(
        question_id="q1",
        application_id="a1",
        stable_key=semantic_key,
        label=semantic_key,
        help_text=None,
        kind="select" if options else "text",
        required=True,
        options=options,
        semantic_key=semantic_key,
        sensitive=semantic_key.startswith("demographic_"),
        form_signature="1" * 64,
    )


def unknown_question(
    question_id: str,
    label: str,
    *,
    required: bool = True,
    kind: str = "text",
    stable_key: str | None = None,
    options: tuple[str, ...] = (),
    sensitive: bool = False,
) -> ApplicationQuestion:
    return ApplicationQuestion(
        question_id=question_id,
        application_id="a1",
        stable_key=stable_key or question_id,
        label=label,
        help_text=None,
        kind=kind,
        required=required,
        options=options,
        semantic_key=None,
        sensitive=sensitive,
        form_signature="1" * 64,
    )


def unknown_form(questions: tuple[ApplicationQuestion, ...]) -> FormMap:
    return FormMap(
        application_id="a1",
        ats_kind=ATSKind.ASHBY,
        form_signature="1" * 64,
        questions=questions,
        mappings=(),
        unknown_required_question_ids=tuple(question.question_id for question in questions),
    )


def test_fit_assessment_schema_requires_empty_answer_boundary_for_azure_strict_mode() -> None:
    schema = ShadowFitAssessment.model_json_schema()

    assert "required_answers" in schema["required"]


def test_verified_context_is_hash_pinned_and_retrieved_by_question(tmp_path: Path) -> None:
    context = tmp_path / "calibration.md"
    context.write_text(
        "1. **Identity:**\nAlex Candidate.\n\n"
        "2. **Project ownership:**\nBuilt Distributed Systems Project end to end and "
        "debugged scaling failures.\n",
        encoding="utf-8",
    )
    digest = hashlib.sha256(context.read_bytes()).hexdigest()
    settings = NoPeSettings.model_validate(
        {
            "candidate": {
                "verified_context_path": str(context),
                "verified_context_sha256": digest,
            }
        }
    )
    asked = unknown_question("ownership", "Tell us about project ownership and grit")

    loaded = _read_verified_context(settings)

    assert loaded == context.read_text(encoding="utf-8")
    assert "Distributed Systems Project" in _relevant_context(loaded, (asked,))


def test_verified_context_hash_drift_is_rejected(tmp_path: Path) -> None:
    context = tmp_path / "calibration.md"
    context.write_text("candidate context", encoding="utf-8")
    settings = NoPeSettings.model_validate(
        {
            "candidate": {
                "verified_context_path": str(context),
                "verified_context_sha256": "0" * 64,
            }
        }
    )

    with pytest.raises(ValueError, match="hash differs"):
        _read_verified_context(settings)


def test_shadow_manifest_is_bounded_and_requires_exact_ats_host() -> None:
    valid = ShadowJobSeed(
        seed_id="job-1",
        ats_kind=ATSKind.GREENHOUSE,
        url="https://job-boards.greenhouse.io/acme/jobs/1",
        company_name="Acme",
        role_title="Software Intern",
        location="India",
    )
    assert ShadowBatchManifest(jobs=(valid,)).jobs == (valid,)

    with pytest.raises(ValidationError, match="supported public ATS hostname"):
        ShadowJobSeed(
            seed_id="job-2",
            ats_kind=ATSKind.GREENHOUSE,
            url="https://example.com/acme/jobs/2",
            company_name="Acme",
            role_title="Software Intern",
            location="India",
        )


def test_shadow_manifest_loads_yaml_sequence_at_the_input_boundary(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.yaml"
    manifest.write_text(
        """version: 1
jobs:
  - seed_id: one
    ats_kind: greenhouse
    url: https://job-boards.greenhouse.io/acme/jobs/1
    company_name: Acme
    role_title: Software Intern
    location: India
""",
        encoding="utf-8",
    )

    assert ShadowBatchManifest.load(manifest).jobs[0].seed_id == "one"


def test_shadow_ashby_seed_uses_ashby_native_payload_shape() -> None:
    seed = ShadowJobSeed(
        seed_id="ashby-job",
        ats_kind=ATSKind.ASHBY,
        url="https://jobs.ashbyhq.com/acme/job-id",
        company_name="Acme",
        role_title="Software Engineer",
        location="India",
    )

    assert _raw_job_payload(seed) == {
        "id": "ashby-job",
        "title": "Software Engineer",
        "companyName": "Acme",
        "locationName": "India",
        "applicationUrl": "https://jobs.ashbyhq.com/acme/job-id",
        "isListed": True,
    }


@pytest.mark.parametrize(
    ("semantic_key", "label", "expected"),
    (
        ("current_salary", "Current Base Salary", "0"),
        ("notice_period", "Current Notice period (in days)", "0"),
        ("years_experience", "Number of years of experience", "0"),
        ("expected_salary", "Expected salary (in LPA)", "10"),
        ("availability", "How quickly can you start (in days)", "0"),
    ),
)
def test_candidate_context_resolves_employment_and_compensation_fields(
    tmp_path: Path, semantic_key: str, label: str, expected: str
) -> None:
    settings = NoPeSettings.model_validate(
        {
            "candidate": {
                "current_country": "India",
                "availability_date": "Remote immediately; onsite full-time from 2027-06",
            },
            "salary": {"numeric_policy_by_country": {"India": "1000000"}},
        }
    )
    asked = ApplicationQuestion(
        question_id="q1",
        application_id="a1",
        stable_key=semantic_key,
        label=label,
        help_text=None,
        kind="text",
        required=True,
        options=(),
        semantic_key=semantic_key,
        sensitive=False,
        form_signature="1" * 64,
    )

    assert (
        _response_value(
            asked,
            semantic_key,
            settings,
            tmp_path / "resume.pdf",
            location_hint="India (Remote)",
        )
        == expected
    )


def test_verified_gpa_is_deterministically_rescaled_to_requested_scale(tmp_path: Path) -> None:
    settings = NoPeSettings.model_validate(
        {"candidate": {"grade_point_average": "8.50", "grade_point_scale": "10"}}
    )
    asked = ApplicationQuestion(
        question_id="q1",
        application_id="a1",
        stable_key="gpa",
        label="What is your GPA (on a 4.0 scale)?",
        help_text=None,
        kind="text",
        required=True,
        options=(),
        semantic_key="grade_point_average",
        sensitive=False,
        form_signature="1" * 64,
    )

    assert (
        _response_value(
            asked,
            "grade_point_average",
            settings,
            tmp_path / "resume.pdf",
        )
        == "3.4"
    )


@pytest.mark.parametrize(
    ("kind", "options", "expected"),
    (
        ("text", (), "Example Institute of Technology"),
        ("combobox", (), "Other"),
        (
            "select",
            ("Indian Institute of Technology - Delhi", "Example Institute of Technology"),
            "Example Institute of Technology",
        ),
    ),
)
def test_verified_university_uses_control_appropriate_exact_value(
    tmp_path: Path,
    kind: str,
    options: tuple[str, ...],
    expected: str,
) -> None:
    settings = NoPeSettings.model_validate(
        {"candidate": {"university": "Example Institute of Technology"}}
    )
    asked = ApplicationQuestion(
        question_id="q1",
        application_id="a1",
        stable_key="school",
        label="School",
        help_text=None,
        kind=kind,
        required=True,
        options=options,
        semantic_key="university",
        sensitive=False,
        form_signature="1" * 64,
    )

    assert _response_value(asked, "university", settings, tmp_path / "resume.pdf") == expected


def test_degree_category_and_discipline_use_exact_directory_values(tmp_path: Path) -> None:
    settings = NoPeSettings.model_validate(
        {
            "candidate": {
                "undergraduate_degree": "Bachelor of Technology in Computer Science",
                "undergraduate_degree_category": "Bachelor's Degree",
                "academic_discipline": "Computer Science",
            }
        }
    )
    degree = unknown_question("degree", "Degree", kind="combobox")
    discipline = unknown_question("discipline", "Discipline", kind="combobox")

    assert (
        _response_value(
            degree,
            "undergraduate_degree",
            settings,
            tmp_path / "resume.pdf",
        )
        == "Bachelor's Degree"
    )
    assert (
        _response_value(
            discipline,
            "academic_discipline",
            settings,
            tmp_path / "resume.pdf",
        )
        == "Computer Science"
    )


@pytest.mark.parametrize(
    ("semantic_key", "expected"),
    (("onsite_acknowledgement", "Yes"), ("career_fair_attendance", "No")),
)
def test_dynamic_boolean_campaign_preferences_are_prepared_for_exact_widget_match(
    tmp_path: Path,
    semantic_key: str,
    expected: str,
) -> None:
    settings = NoPeSettings.model_validate({"location": {"on_site_allowed": True}})
    asked = ApplicationQuestion(
        question_id="q1",
        application_id="a1",
        stable_key=semantic_key,
        label=semantic_key,
        help_text="Select...",
        kind="combobox",
        required=True,
        options=(),
        semantic_key=semantic_key,
        sensitive=False,
        form_signature="1" * 64,
    )

    assert _response_value(asked, semantic_key, settings, tmp_path / "resume.pdf") == expected


def test_explicit_project_and_recruiting_privacy_preferences_are_typed(tmp_path: Path) -> None:
    settings = NoPeSettings.model_validate(
        {
            "candidate": {
                "github_url": "https://github.com/candidate",
                "share_personal_projects": True,
            },
            "application": {"accept_recruiting_privacy_terms": True},
        }
    )
    project = unknown_question("project", "Share a project?", kind="combobox")
    portfolio = question(semantic_key="website_url")
    privacy = unknown_question("privacy", "I accept terms of Privacy", kind="checkbox")
    privacy_combobox = unknown_question(
        "privacy-select",
        "Precautions for Submitting a Resume",
        kind="combobox",
    )

    assert (
        _response_value(
            project,
            "project_share_available",
            settings,
            tmp_path / "resume.pdf",
        )
        == "Yes"
    )
    assert (
        _response_value(
            portfolio,
            "website_url",
            settings,
            tmp_path / "resume.pdf",
        )
        == "https://github.com/candidate"
    )
    assert (
        _response_value(
            privacy,
            "recruiting_privacy_consent",
            settings,
            tmp_path / "resume.pdf",
        )
        is True
    )
    assert (
        _response_value(
            privacy_combobox,
            "recruiting_privacy_consent",
            settings,
            tmp_path / "resume.pdf",
        )
        == "I Agree"
    )


def test_resume_value_is_only_bound_to_file_control(tmp_path: Path) -> None:
    settings = NoPeSettings()
    asked = ApplicationQuestion(
        question_id="q1",
        application_id="a1",
        stable_key="resume_text",
        label="Resume details",
        help_text=None,
        kind="text",
        required=False,
        options=(),
        semantic_key="resume",
        sensitive=False,
        form_signature="1" * 64,
    )

    assert _response_value(asked, "resume", settings, tmp_path / "resume.pdf") is None


def test_candidate_values_are_deterministic_and_sensitive_options_are_exact(
    tmp_path: Path,
) -> None:
    resume = tmp_path / "resume.pdf"
    settings = NoPeSettings.model_validate(
        {
            "candidate": {
                "legal_name": "Alex Candidate",
                "current_company": "Example Cloud",
                "current_country": "India",
            },
            "authorization": {
                "current_work_authorization_by_country": {"India": True},
                "requires_sponsorship_by_country": {"India": False},
            },
            "demographics": {
                "race_ethnicity": "Asian",
                "gender_identity": "Male",
                "has_disability": False,
                "is_veteran": False,
                "answer_race_ethnicity_when_exact_option_available": True,
            },
        }
    )

    assert (
        _response_value(question(semantic_key="first_name"), "first_name", settings, resume)
        == "Alex"
    )
    assert (
        _response_value(
            question(semantic_key="current_company"),
            "current_company",
            settings,
            resume,
        )
        == "Example Cloud"
    )
    assert (
        _response_value(
            question(semantic_key="work_authorization", options=("Yes", "No")),
            "work_authorization",
            settings,
            resume,
            location_hint="India",
        )
        == "Yes"
    )
    checkbox_authorization = question(semantic_key="work_authorization").model_copy(
        update={"kind": "checkbox", "options": ()}
    )
    assert (
        _response_value(
            checkbox_authorization,
            "work_authorization",
            settings,
            resume,
            location_hint="India",
        )
        is True
    )
    assert (
        _response_value(
            question(semantic_key="demographic_race", options=("Asian", "White")),
            "demographic_race",
            settings,
            resume,
        )
        == "Asian"
    )
    assert (
        _response_value(
            question(semantic_key="demographic_race", options=("Other", "White")),
            "demographic_race",
            settings,
            resume,
        )
        is None
    )
    assert (
        _response_value(
            question(semantic_key="demographic_gender", options=("Male", "Female")),
            "demographic_gender",
            settings,
            resume,
        )
        == "Male"
    )
    assert (
        _response_value(
            question(
                semantic_key="demographic_disability",
                options=(
                    "Yes, I have a disability or previously had a disability",
                    "No, I do not have a disability and have not had one in the past",
                    "I do not wish to answer",
                ),
            ),
            "demographic_disability",
            settings,
            resume,
        )
        == "No, I do not have a disability and have not had one in the past"
    )
    assert (
        _response_value(
            question(
                semantic_key="demographic_veteran",
                options=("I am a protected veteran", "I am not a protected veteran"),
            ),
            "demographic_veteran",
            settings,
            resume,
        )
        == "I am not a protected veteran"
    )


def test_ashby_degree_and_authorization_radio_options_use_truthful_equivalents(
    tmp_path: Path,
) -> None:
    settings = NoPeSettings.model_validate(
        {
            "candidate": {
                "undergraduate_degree": ("Bachelor of Technology (B.Tech.) in Computer Science"),
                "undergraduate_degree_category": "Bachelor's Degree",
            },
            "authorization": {"current_work_authorization_by_country": {"India": True}},
        }
    )
    degree = question(
        semantic_key="undergraduate_degree",
        options=("PhD", "MSc with thesis", "BSc or equivalent"),
    ).model_copy(update={"kind": "radio"})
    authorization = question(
        semantic_key="work_authorization",
        options=(
            "I already have authorization to work at this location",
            "I will require visa sponsorship to work at this location",
        ),
    ).model_copy(update={"kind": "radio"})

    assert (
        _response_value(
            degree,
            "undergraduate_degree",
            settings,
            tmp_path / "resume.pdf",
        )
        == "BSc or equivalent"
    )
    assert (
        _response_value(
            authorization,
            "work_authorization",
            settings,
            tmp_path / "resume.pdf",
            location_hint="India",
        )
        == "I already have authorization to work at this location"
    )


def test_example_us_sensitive_questions_use_job_jurisdiction_not_candidate_residence(
    tmp_path: Path,
) -> None:
    settings = NoPeSettings.model_validate(
        {
            "candidate": {"current_country": "India"},
            "authorization": {
                "current_work_authorization_by_country": {
                    "India": True,
                    "United States": False,
                },
                "requires_sponsorship_by_country": {
                    "India": False,
                    "United States": True,
                },
            },
        }
    )
    sponsorship = unknown_question(
        "example-sponsorship",
        "Will you now or in the future require sponsorship for employment visa status?*",
        kind="combobox",
        sensitive=True,
    )
    authorization = unknown_question(
        "example-authorization",
        "Are you legally authorized to work in the United States on a full-time basis?*",
        kind="combobox",
        sensitive=True,
    )
    resume = tmp_path / "resume.pdf"

    assert (
        _response_value(
            sponsorship,
            "sponsorship",
            settings,
            resume,
            location_hint="United States",
        )
        == "Yes"
    )
    assert (
        _response_value(
            authorization,
            "work_authorization",
            settings,
            resume,
            location_hint="United States",
        )
        == "No"
    )


def test_sensitive_question_without_unique_jurisdiction_fails_closed(tmp_path: Path) -> None:
    settings = NoPeSettings.model_validate(
        {
            "candidate": {"current_country": "India"},
            "authorization": {
                "current_work_authorization_by_country": {
                    "India": True,
                    "United States": False,
                }
            },
        }
    )
    asked = unknown_question(
        "authorization",
        "Are you legally authorized to work in this role?",
        kind="combobox",
        sensitive=True,
    )

    assert (
        _response_value(
            asked,
            "work_authorization",
            settings,
            tmp_path / "resume.pdf",
        )
        is None
    )


def test_verified_single_citizenship_answers_nationality_exactly(tmp_path: Path) -> None:
    settings = NoPeSettings.model_validate({"authorization": {"citizenships": ["India"]}})
    nationality = question(
        semantic_key="nationality",
        options=("Select...", "India", "United States"),
    )

    assert (
        _response_value(
            nationality,
            "nationality",
            settings,
            tmp_path / "resume.pdf",
        )
        == "India"
    )


def test_confirmed_operational_candidate_facts_fill_exact_required_controls(
    tmp_path: Path,
) -> None:
    settings = NoPeSettings.model_validate(
        {
            "candidate": {
                "current_offers_summary": "No current offers under consideration.",
                "spoken_languages": ["English", "Hindi"],
                "internship_hours_per_week": 40,
                "internship_availability_text": (
                    "12 months, available immediately through {{GRADUATION_DATE}}."
                ),
            }
        }
    )
    language_two = unknown_question(
        "language-two",
        "Language 2",
        kind="select",
        options=("Select...", "English", "Hindi"),
    )
    offers = unknown_question("offers", "Current offers")
    hours = unknown_question(
        "hours",
        "If less than 40 hours/week, state available hours per week",
    )
    duration = unknown_question("duration", "How many months are you available?")

    assert (
        _response_value(
            language_two,
            "spoken_language",
            settings,
            tmp_path / "resume.pdf",
        )
        == "Hindi"
    )
    assert (
        _response_value(offers, "current_offers", settings, tmp_path / "resume.pdf")
        == "No current offers under consideration."
    )
    assert (
        _response_value(
            hours,
            "internship_hours_per_week",
            settings,
            tmp_path / "resume.pdf",
        )
        == "Not applicable - available 40 hours per week."
    )
    assert (
        _response_value(
            duration,
            "internship_availability",
            settings,
            tmp_path / "resume.pdf",
        )
        == "12 months, available immediately through {{GRADUATION_DATE}}."
    )


def test_zero_experience_and_no_notice_choose_exact_radio_options(tmp_path: Path) -> None:
    settings = NoPeSettings.model_validate(
        {"candidate": {"current_company": "Not currently employed"}}
    )
    experience = question(
        semantic_key="years_experience",
        options=("0 - 2 years", "2.1 - 4 years", "4+ years"),
    )
    notice = question(
        semantic_key="notice_period",
        options=("I am immediately available.", "15-30 days", "31-45 days"),
    )

    assert (
        _response_value(
            experience,
            "years_experience",
            settings,
            tmp_path / "resume.pdf",
        )
        == "0 - 2 years"
    )
    assert (
        _response_value(
            notice,
            "notice_period",
            settings,
            tmp_path / "resume.pdf",
        )
        == "I am immediately available."
    )


def test_zero_experience_uses_greenhouse_dynamic_lowest_band(tmp_path: Path) -> None:
    experience = unknown_question(
        "experience",
        "How many years of experience do you have?",
        kind="combobox",
    )

    assert (
        _response_value(
            experience,
            "years_experience",
            NoPeSettings(),
            tmp_path / "resume.pdf",
        )
        == "0-2"
    )


def test_internship_stipend_is_separate_from_annual_salary(tmp_path: Path) -> None:
    settings = NoPeSettings.model_validate(
        {
            "candidate": {"current_country": "India"},
            "salary": {
                "numeric_policy_by_country": {"India": 7_000_000},
                "internship_stipend_monthly_by_country": {"India": 60_000},
            },
        }
    )

    assert (
        _response_value(
            question(semantic_key="current_stipend"),
            "current_stipend",
            settings,
            tmp_path / "resume.pdf",
        )
        == "0"
    )
    assert (
        _response_value(
            question(semantic_key="expected_stipend"),
            "expected_stipend",
            settings,
            tmp_path / "resume.pdf",
        )
        == "60000"
    )


def test_hidden_fields_and_unverified_answers_are_not_prepared(tmp_path: Path) -> None:
    hidden = question(semantic_key="email").model_copy(update={"kind": "hidden"})
    settings = NoPeSettings()

    assert _response_value(hidden, "email", settings, tmp_path / "resume.pdf") is None
    assert (
        _response_value(
            question(semantic_key="cover_letter"),
            "cover_letter",
            settings,
            tmp_path / "resume.pdf",
        )
        is None
    )


def test_large_required_form_is_stably_batched_and_widget_noise_is_excluded() -> None:
    ordinary = tuple(
        unknown_question(f"q-{index:02d}", f"Engineering question {index}") for index in range(45)
    )
    optional = tuple(
        unknown_question(
            f"optional-{index}",
            f"Optional detail {index}",
            required=False,
        )
        for index in range(6)
    )
    widget_children = tuple(
        unknown_question(
            f"language-{index}",
            language,
            kind="checkbox",
            stable_key=(
                "cards[languages][field0]"
                if index == 0
                else f"cards[languages][field0]#{index + 1}"
            ),
        )
        for index, language in enumerate(("English", "Hindi", "Spanish"))
    )
    noise = (
        unknown_question("hidden", "layout", kind="hidden"),
        unknown_question("captcha", "g-recaptcha-response", kind="textarea"),
    )
    candidates = _required_question_candidates(
        unknown_form((*ordinary, *optional, *widget_children, *noise))
    )
    batches = _question_batches(candidates)

    assert tuple(question.question_id for question in candidates) == tuple(
        question.question_id for question in ordinary
    )
    assert tuple(len(batch) for batch in batches) == (12, 12, 12, 9)
    assert tuple(question.question_id for batch in batches for question in batch) == tuple(
        question.question_id for question in ordinary
    )


def test_required_answer_reconciliation_keeps_partial_batches_and_fails_closed() -> None:
    motivation = unknown_question("motivation", "Why this role?")
    source = unknown_question(
        "source",
        "How did you hear about us?",
        kind="select",
        options=("LinkedIn", "Other"),
    )
    location = unknown_question(
        "location",
        "Choose a location",
        kind="select",
        options=("Bengaluru", "Pune"),
    )
    project = unknown_question("project", "Describe a project")
    reconciled = _reconcile_required_answers(
        (motivation, source, location, project),
        (
            (
                RequiredQuestionAnswer(
                    question_id="motivation",
                    answer="I want to build reliable systems.",
                ),
                RequiredQuestionAnswer(
                    question_id="motivation",
                    answer="  I want to build reliable systems.  ",
                ),
                RequiredQuestionAnswer(question_id="not-on-form", answer="ignore me"),
            ),
            (
                RequiredQuestionAnswer(question_id="project", answer="First answer"),
                RequiredQuestionAnswer(question_id="project", answer="Different answer"),
            ),
        ),
    )

    assert reconciled.answers == (
        RequiredQuestionAnswer(
            question_id="motivation",
            answer="I want to build reliable systems.",
        ),
    )
    # Source is safely covered by deterministic "Other"; the omitted select
    # and conflicting project response remain explicit blockers.
    assert reconciled.missing_question_ids == ("location", "project")
    assert reconciled.conflicting_question_ids == ("project",)
    assert reconciled.unexpected_question_ids == ("not-on-form",)


@pytest.mark.parametrize(
    ("asked", "expected"),
    (
        (
            unknown_question(
                "source",
                "How did you hear about us?",
                kind="select",
                options=("Agency", "Other"),
            ),
            "Other",
        ),
        (
            unknown_question(
                "fair",
                "Did you attend a career fair?",
                kind="select",
                options=("Yes", "No"),
            ),
            "No",
        ),
        (
            unknown_question("referral", "Were you referred?", kind="checkbox"),
            False,
        ),
        (
            unknown_question(
                "saas-experience",
                "Do you have experience working in a SaaS domain?",
                kind="combobox",
            ),
            "No",
        ),
    ),
)
def test_required_fallback_is_limited_to_safe_campaign_metadata(
    asked: ApplicationQuestion, expected: object
) -> None:
    assert _ordinary_required_fallback(asked) == expected


@pytest.mark.parametrize(
    "label",
    (
        "What is your full legal name?",
        "Which university did you attend?",
        "List your employment history",
        "Describe your greatest achievement",
        "Are you legally authorized to work here?",
        "What is your citizenship?",
        "Do you consent to this legal attestation?",
        "What is your race or ethnicity?",
        "What was your previous salary?",
    ),
)
def test_required_fallback_never_invents_consequential_facts(label: str) -> None:
    assert _ordinary_required_fallback(unknown_question("unsafe", label)) is None


def test_policy_owned_model_answer_is_rejected_even_with_a_matching_id() -> None:
    consent = unknown_question("consent", "Yes, I consent", kind="checkbox")
    reconciled = _reconcile_required_answers(
        (consent,),
        ((RequiredQuestionAnswer(question_id="consent", answer="Yes"),),),
    )

    assert reconciled.answers == ()
    assert reconciled.missing_question_ids == ("consent",)


@pytest.mark.asyncio
async def test_shadow_lever_late_captcha_is_terminal_without_submit_and_keeps_diagnostics(
    tmp_path: Path,
) -> None:
    class PublicResolver:
        def resolve(self, hostname: str, port: int) -> tuple[str, ...]:
            del hostname, port
            return ("93.184.216.34",)

    database_url = f"sqlite:///{tmp_path / 'shadow-lever.db'}"
    migrate_database(database_url)
    engine = create_sqlite_engine(database_url)
    output_path = tmp_path / "artifacts"
    output_path.mkdir()
    resume_path = tmp_path / "resume.pdf"
    resume_path.write_bytes(b"fixture resume")
    resume_sha256 = hashlib.sha256(resume_path.read_bytes()).hexdigest()
    settings = NoPeSettings.model_validate(
        {
            "app_mode": "shadow",
            "external_network_enabled": True,
            "candidate": {"email": "candidate@example.test"},
        }
    )
    manifest = ShadowBatchManifest(
        jobs=(
            ShadowJobSeed(
                seed_id="lever-late-captcha",
                ats_kind=ATSKind.LEVER,
                url="https://jobs.lever.co/acme/role-1",
                company_name="Acme",
                role_title="Software Engineer",
                location="India",
            ),
        )
    )
    release = RunRelease(
        release_id="shadow-lever-release",
        version=1,
        state=ReleaseState.DRAFT,
        hashes=ReleaseHashes(
            config_sha256=settings.sha256(),
            dossier_sha256="a" * 64,
            resume_sha256=resume_sha256,
            prompts_sha256="b" * 64,
            code_contract_sha256="c" * 64,
        ),
        release_sha256="d" * 64,
    )
    run_id = "shadow-lever-run"
    seeded = _seed_ledger(
        engine=engine,
        manifest=manifest,
        release=release,
        run_id=run_id,
        resume_sha256=resume_sha256,
        settings=settings,
    )[0]
    _advance(engine, run_id, seeded.application_id, (ApplicationState.SCORED,))
    apply_url = "https://jobs.lever.co/acme/role-1/apply"
    passive = snapshot(ATSKind.LEVER, final_url=apply_url)
    interactive = passive.model_copy(
        update={
            "captcha_state": CaptchaState.INTERACTIVE_REQUIRED,
            "captcha_provider": "hcaptcha",
            "captcha_visible": True,
        }
    )
    session = FakeSession(
        (passive, passive, passive, passive, interactive),
        prepare_error=BrowserSafetyError(
            "CAPTCHA_INTERACTIVE_REQUIRED",
            "hCaptcha became interactive during non-clicking preflight",
        ),
    )
    package_store = InMemoryFrozenPackageStore()
    browser = BrowserManager(
        session_factory=FakeSessionFactory((session,)),
        package_store=package_store,
        failure_sink=SqliteBrowserFailureSink(engine),
        clock=_SystemClock(),
        policy_sha256=release.hashes.config_sha256,
        navigation_policy=BrowserNavigationPolicy(resolver=PublicResolver()),
    )
    form_map = LeverAdapter().inspect(seeded.application_id, passive)
    item = _Assessed(
        inventory=_Inventory(
            seeded=seeded,
            form_map=form_map,
            page_text=passive.page_text,
            role_active=True,
            captcha_detected=False,
            captcha_state=CaptchaState.NONE,
            login_required=False,
            error_code=None,
        ),
        assessment=ShadowFitAssessment(
            active_role=True,
            india_eligible=True,
            student_eligible=True,
            fit_score=1,
            fit_reasons=("fixture",),
            evidence_gaps=(),
            recommendation="proceed",
            required_answers=(),
        ),
        model_error=None,
    )

    try:
        result = await _complete_one(
            engine=engine,
            browser=browser,
            package_store=package_store,
            semaphore=asyncio.Semaphore(1),
            item=item,
            settings=settings,
            release=release,
            resume_path=resume_path,
            capabilities=settings.capabilities(
                run_id=run_id,
                release=release,
                attended=True,
            ),
            output_path=output_path,
            run_id=run_id,
            post_fill=None,
        )

        with UnitOfWork(engine) as ledger:
            assert ledger.current_state(seeded.application_id) is ApplicationState.SKIPPED_CAPTCHA
        with engine.connect() as connection:
            browser_row = (
                connection.execute(
                    sa.select(browser_runs).where(
                        browser_runs.c.application_id == seeded.application_id
                    )
                )
                .mappings()
                .one()
            )
            submit_count = connection.scalar(
                sa.select(sa.func.count()).select_from(submission_attempts)
            )

        assert result.status == "shadow_blocked"
        assert result.error_code == "CAPTCHA_INTERACTIVE_REQUIRED"
        assert result.fill_attempt_count == 1
        assert result.filled_count == 1
        assert session.prepare_submission_count == 1
        assert session.click_count == 0
        assert submit_count == 0
        assert browser_row["end_state"] == ApplicationState.SKIPPED_CAPTCHA.value
        assert browser_row["result"] == "shadow_blocked"
        assert browser_row["error_code"] == "CAPTCHA_INTERACTIVE_REQUIRED"
        assert len(browser_row["artifact_paths"]) == 3
        assert session.diagnostic_paths == [
            (
                str(output_path / "diagnostic-lever-late-captcha.png"),
                str(output_path / "diagnostic-lever-late-captcha.html"),
                str(output_path / "diagnostic-lever-late-captcha.json"),
            )
        ]
    finally:
        engine.dispose()
