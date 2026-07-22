from __future__ import annotations

from abc import ABC, abstractmethod

from nope.ats.models import FormSnapshot, ObservedField
from nope.contracts.enums import ATSKind
from nope.contracts.forms import ApplicationQuestion, FieldMapping, FormMap
from nope.runtime.hashing import sha256_contract

_SEMANTIC_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("first_name", ("first name", "firstname", "given name")),
    ("last_name", ("last name", "lastname", "family name", "surname")),
    ("full_name", ("full name", "name")),
    ("email", ("email", "email address")),
    ("phone", ("phone", "phone number", "mobile")),
    ("current_company", ("current company", "current organization", "employer")),
    ("resume", ("resume", "cv", "resume/cv")),
    ("cover_letter", ("cover letter",)),
    ("linkedin_url", ("linkedin", "linkedin profile", "linkedin url")),
    ("github_url", ("github", "github profile", "github url")),
    ("website_url", ("website", "portfolio", "personal website")),
    ("current_location", ("current location", "location")),
    (
        "work_authorization",
        ("authorized to work", "work authorization", "legally authorized"),
    ),
    ("sponsorship", ("sponsorship", "visa sponsorship", "require sponsorship")),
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
        "demographic_race",
        "demographic_gender",
        "demographic_veteran",
        "demographic_disability",
    }
)


def _normalized(value: str) -> str:
    return " ".join(value.lower().replace("_", " ").replace("-", " ").split())


def semantic_key_for(field: ObservedField) -> str | None:
    candidate = _normalized(f"{field.stable_key} {field.label} {field.help_text or ''}")
    for semantic_key, aliases in _SEMANTIC_ALIASES:
        if any(_normalized(alias) in candidate for alias in aliases):
            return semantic_key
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
        captcha = self._captcha_detected(snapshot)
        login = self._login_required(snapshot)
        active_fields = tuple(field for field in snapshot.fields if not field.disabled)
        # File inputs are validated independently by frozen path/hash and positive
        # upload evidence. ATS clients often remove them after acceptance, so they
        # must not create a false structural drift after a successful upload.
        structural_fields = tuple(field for field in active_fields if field.kind != "file")
        form_signature = sha256_contract(
            {
                "ats_kind": self.ats_kind.value,
                "form_locator": snapshot.form_locator,
                "fields": [
                    {
                        "stable_key": field.stable_key,
                        "label": field.label,
                        "help_text": field.help_text,
                        "kind": field.kind,
                        "required": field.required,
                        "visible": field.visible,
                        "options": [
                            {"value": option.value, "label": option.label}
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
            captcha_detected=captcha,
            login_required=login,
        )

    @staticmethod
    def _captcha_detected(snapshot: FormSnapshot) -> bool:
        text = snapshot.page_text.casefold()
        if any(
            marker in text
            for marker in (
                "captcha",
                "verify you are human",
                "cloudflare",
                "unusual traffic",
                "automated requests",
                "bot detection",
                "access denied",
            )
        ):
            return True
        return any(
            any(marker in url.casefold() for marker in ("recaptcha", "hcaptcha", "turnstile"))
            for url in snapshot.iframe_urls
        )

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
