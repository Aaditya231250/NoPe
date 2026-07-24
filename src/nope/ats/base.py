from __future__ import annotations

import re
from abc import ABC, abstractmethod

from nope.ats.models import FormSnapshot, ObservedField
from nope.contracts.enums import ATSKind, CaptchaState
from nope.contracts.forms import ApplicationQuestion, FieldMapping, FormMap
from nope.runtime.hashing import sha256_contract

_SEMANTIC_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("first_name", ("first name", "firstname", "given name")),
    ("last_name", ("last name", "lastname", "family name", "surname")),
    ("full_name", ("full name", "name")),
    ("email", ("email", "email address")),
    ("phone", ("phone", "phone number", "mobile")),
    ("current_company", ("current company", "current organization", "employer")),
    ("grade_point_average", ("grade point average", "gpa", "cgpa")),
    (
        "university",
        (
            "school",
            "what university did you graduate from",
            "which university did you graduate from",
            "university did you attend",
        ),
    ),
    (
        "undergraduate_degree",
        ("degree", "undergraduate degree", "bachelor degree", "bachelor s degree"),
    ),
    ("academic_discipline", ("discipline", "field of study", "academic major")),
    (
        "graduation_date",
        ("graduation date", "when did you graduate", "when will you graduate"),
    ),
    ("graduation_month", ("end date month", "graduation month")),
    ("graduation_year", ("end date year", "graduation year")),
    ("current_country_presence", ("currently based in",)),
    (
        "preferred_technical_area",
        ("more comfortable with backend or frontend",),
    ),
    ("project_share_available", ("personal project you re proud of",)),
    (
        "recruiting_privacy_consent",
        (
            "accept terms of privacy",
            "applicant privacy acknowledgement",
            "precautions for submitting a resume",
            "privacy notice",
            "privacy policy",
            "recruitment privacy notice",
        ),
    ),
    ("years_experience", ("years of experience", "number of years of experience")),
    ("current_salary", ("current salary", "current base salary", "current ctc")),
    ("current_stipend", ("current stipend", "current stiphend")),
    (
        "current_offers",
        ("current offers", "offers you are considering", "offers are you considering"),
    ),
    (
        "expected_salary",
        ("expected salary", "salary expectation", "desired salary", "expected ctc"),
    ),
    ("expected_stipend", ("expected stipend", "expected stiphend")),
    ("notice_period", ("notice period", "current notice period")),
    (
        "availability",
        ("start date", "when can you start", "how quickly you would be able to start"),
    ),
    (
        "internship_hours_per_week",
        ("hours you are eligible to work per week", "hours per week are you available"),
    ),
    (
        "internship_availability",
        ("how many months are you available", "internship duration"),
    ),
    ("resume", ("resume", "cv", "resume/cv")),
    ("cover_letter", ("cover letter",)),
    ("linkedin_url", ("linkedin", "linkedin profile", "linkedin url")),
    ("github_url", ("github", "github profile", "github url")),
    ("website_url", ("website", "portfolio", "personal website")),
    (
        "current_location",
        ("current location", "location city", "city are you currently residing in", "location"),
    ),
    (
        "onsite_acknowledgement",
        ("understand this is an in person role", "understand this is an on site role"),
    ),
    ("career_fair_attendance", ("attend a career fair", "attend a 2026 spring career fair")),
    (
        "sponsorship",
        ("sponsorship", "visa sponsorship", "require sponsorship", "employer sponsored"),
    ),
    (
        "work_authorization",
        ("authorized to work", "work authorization", "legally authorized"),
    ),
    ("nationality", ("nationality", "country of citizenship")),
    ("current_country", ("country", "country of residence")),
    ("demographic_race", ("race", "ethnicity", "race/ethnicity")),
    ("demographic_gender", ("gender", "gender identity")),
    ("demographic_veteran", ("veteran", "veteran status")),
    ("demographic_disability", ("disability", "disability status")),
)

_SENSITIVE_SEMANTICS = frozenset(
    {
        "work_authorization",
        "sponsorship",
        "nationality",
        "demographic_race",
        "demographic_gender",
        "demographic_veteran",
        "demographic_disability",
        "recruiting_privacy_consent",
    }
)


def _normalized(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value.casefold()).split())


def _contains_phrase(candidate: str, phrase: str) -> bool:
    return f" {_normalized(phrase)} " in f" {_normalized(candidate)} "


def _semantic_match(candidate: str, *, exact: bool = False) -> str | None:
    normalized = _normalized(candidate)
    for semantic_key, aliases in _SEMANTIC_ALIASES:
        if any(
            normalized == _normalized(alias)
            if exact
            else alias not in {"location", "employer"} and _contains_phrase(normalized, alias)
            for alias in aliases
        ):
            return semantic_key
    return None


def semantic_key_for(field: ObservedField) -> str | None:
    # Stable machine keys are authoritative when they exactly name a standard
    # field. Labels are next. Context is only consulted for generic custom
    # controls such as a radio labelled merely "Yes"; shared page text must not
    # override an email/phone/resume key.
    local = _semantic_without_context(field)
    if local is not None:
        return local
    if field.help_text:
        return _semantic_match(field.help_text)
    return None


def _semantic_without_context(field: ObservedField) -> str | None:
    exact_key = _semantic_match(field.stable_key, exact=True)
    if exact_key is not None:
        return exact_key
    exact_label = _semantic_match(field.label, exact=True)
    if exact_label is not None:
        return exact_label
    local = _semantic_match(f"{field.stable_key} {field.label}")
    if local is not None:
        return local
    if re.fullmatch(r"language\s+\d+", _normalized(field.label)):
        normalized_options = {_normalized(option.label) for option in field.options}
        proficiency_markers = {"beginner", "intermediate", "advanced"}
        if "english" in normalized_options and not any(
            any(marker in option for marker in proficiency_markers) for option in normalized_options
        ):
            return "spoken_language"
    return None


def _signature_help_text(field: ObservedField) -> str | None:
    """Retain context only for otherwise ambiguous legacy choice children.

    Widget display text is mutable state: selected values, loading notices, and
    open calendar contents must not change a logical form signature. Modern
    grouped controls already carry the full question label and exact options.
    """

    label = _normalized(field.label)
    stable_key = _normalized(field.stable_key)
    if (
        field.kind in {"radio", "checkbox"}
        and label in {"yes", "no", "on", "off"}
        and stable_key.startswith("cards ")
    ):
        return _normalized(field.help_text or "") or None
    return None


def is_sensitive_semantic(semantic_key: str | None) -> bool:
    return semantic_key in _SENSITIVE_SEMANTICS


class ATSAdapter(ABC):
    ats_kind: ATSKind
    submission_supported: bool

    @abstractmethod
    def recognizes(self, snapshot: FormSnapshot) -> bool:
        """Return whether this adapter recognizes the captured form."""

    def inspect(self, application_id: str, snapshot: FormSnapshot) -> FormMap:
        captcha_state = self._captcha_state(snapshot)
        login = self._login_required(snapshot)
        enabled_fields = tuple(field for field in snapshot.fields if not field.disabled)
        non_hidden_semantics = {
            semantic_key
            for field in enabled_fields
            if field.kind != "hidden"
            if (semantic_key := semantic_key_for(field)) is not None
        }
        # Lever and similar ATS clients keep required hidden backing values next
        # to a visible semantic control. The visible control owns the answer;
        # directly writing the hidden React state would bypass widget validation.
        # Unique hidden requirements remain inventoried and fail closed.
        active_fields = tuple(
            field
            for field in enabled_fields
            if not (field.kind == "hidden" and semantic_key_for(field) in non_hidden_semantics)
        )
        # File inputs are validated independently by frozen path/hash and positive
        # upload evidence. ATS clients often remove them after acceptance, so they
        # must not create a false structural drift after a successful upload.
        structural_fields = tuple(
            field for field in active_fields if field.kind not in {"file", "hidden"}
        )
        form_signature = sha256_contract(
            {
                "ats_kind": self.ats_kind.value,
                "fields": [
                    {
                        "stable_key": _normalized(field.stable_key),
                        "label": _normalized(field.label),
                        # Context is part of identity only when the machine key
                        # and label cannot identify the question. This preserves
                        # grouped custom-question safety without hashing shared,
                        # hydration-sensitive section text for standard fields.
                        "help_text": _signature_help_text(field),
                        "kind": field.kind,
                        "required": field.required,
                        "options": [
                            {
                                "value": _normalized(option.value),
                                "label": _normalized(option.label),
                            }
                            for option in field.options
                        ],
                    }
                    for field in structural_fields
                ],
            }
        )
        questions: list[ApplicationQuestion] = []
        mappings: list[FieldMapping] = []
        unknown_required: list[str] = []
        stable_key_counts: dict[str, int] = {}
        for field in active_fields:
            occurrence = stable_key_counts.get(field.stable_key, 0) + 1
            stable_key_counts[field.stable_key] = occurrence
            stable_key = field.stable_key if occurrence == 1 else f"{field.stable_key}#{occurrence}"
            semantic_key = semantic_key_for(field)
            question_id = sha256_contract(
                {
                    "application_id": application_id,
                    "stable_key": stable_key,
                    "locator_key": field.locator_key,
                    "form_signature": form_signature,
                }
            )
            question = ApplicationQuestion(
                question_id=question_id,
                application_id=application_id,
                stable_key=stable_key,
                label=field.label,
                help_text=field.help_text,
                kind=field.kind,
                required=field.required,
                options=tuple(option.label for option in field.options),
                semantic_key=semantic_key,
                sensitive=is_sensitive_semantic(semantic_key),
                form_signature=form_signature,
            )
            questions.append(question)
            if semantic_key is None:
                if field.required:
                    unknown_required.append(question_id)
                    mappings.append(
                        FieldMapping(
                            mapping_id=sha256_contract(
                                {
                                    "question_id": question_id,
                                    "locator_key": field.locator_key,
                                    "semantic_key": "model_required",
                                }
                            ),
                            question_id=question_id,
                            locator_key=field.locator_key,
                            semantic_key="model_required",
                            source="model",
                            confidence=0.75,
                            answer_id=None,
                        )
                    )
                continue
            mappings.append(
                FieldMapping(
                    mapping_id=sha256_contract(
                        {
                            "question_id": question_id,
                            "locator_key": field.locator_key,
                            "semantic_key": semantic_key,
                        }
                    ),
                    question_id=question_id,
                    locator_key=field.locator_key,
                    semantic_key=semantic_key,
                    source="deterministic",
                    confidence=1.0,
                    answer_id=None,
                )
            )
        return FormMap(
            application_id=application_id,
            ats_kind=self.ats_kind,
            form_signature=form_signature,
            questions=tuple(questions),
            mappings=tuple(mappings),
            unknown_required_question_ids=tuple(unknown_required),
            captcha_detected=captcha_state.blocking,
            captcha_state=captcha_state,
            captcha_provider=snapshot.captcha_provider,
            captcha_visible=snapshot.captcha_visible,
            captcha_token_present=snapshot.captcha_token_present,
            captcha_evidence=snapshot.captcha_evidence,
            login_required=login,
        )

    @staticmethod
    def _captcha_state(snapshot: FormSnapshot) -> CaptchaState:
        if snapshot.captcha_state is not None:
            return snapshot.captcha_state
        text = snapshot.page_text.casefold()
        if any(
            marker in text
            for marker in (
                "verify you are human",
                "unusual traffic",
                "automated requests",
                "bot detection",
                "access denied",
            )
        ):
            return CaptchaState.INTERACTIVE_REQUIRED
        if any(
            any(marker in url.casefold() for marker in ("recaptcha", "hcaptcha", "turnstile"))
            for url in snapshot.iframe_urls
        ):
            return CaptchaState.PASSIVE_PRESENT
        return CaptchaState.NONE

    @staticmethod
    def _login_required(snapshot: FormSnapshot) -> bool:
        text = snapshot.page_text.casefold()
        if any("password" in field.stable_key for field in snapshot.fields):
            return True
        return any(
            phrase in text
            for phrase in (
                "sign in to apply",
                "log in to apply",
                "login to apply",
                "create an account",
            )
        )
