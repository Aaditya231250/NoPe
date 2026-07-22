from pathlib import Path

import pytest
from pydantic import ValidationError

from nope.config.settings import NoPeSettings
from nope.contracts.enums import ATSKind
from nope.contracts.forms import ApplicationQuestion
from nope.runtime.shadow_batch import ShadowBatchManifest, ShadowJobSeed, _response_value

pytestmark = pytest.mark.offline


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
        )
        == "Yes"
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
