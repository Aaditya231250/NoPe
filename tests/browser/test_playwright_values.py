from __future__ import annotations

import pytest

from nope.browser.playwright import NativePlaywrightSession

pytestmark = pytest.mark.offline


def test_country_combobox_option_strips_only_trailing_dial_code() -> None:
    key = NativePlaywrightSession._combobox_option_key

    assert key("India +91") == "India"
    assert key("  India   +91  ") == "India"
    assert key("British Indian Ocean Territory +246") == "British Indian Ocean Territory"
    assert key("C++") == "C++"


def test_combobox_exact_key_expands_only_the_known_iit_school_shorthand() -> None:
    key = NativePlaywrightSession._combobox_match_key

    assert key("Example Institute of Technology") == key("Example Institute of Technology")
    assert key("Other") != key("Other (please specify)")


def test_dynamic_consent_combobox_accepts_only_affirmative_exact_variants() -> None:
    accepted = NativePlaywrightSession._combobox_accepted_keys("I Agree")
    key = NativePlaywrightSession._combobox_match_key

    assert key("Agree") in accepted
    assert key("I acknowledge") in accepted
    assert key("Yes") in accepted
    assert key("No") not in accepted
    assert key("I Disagree") not in accepted


def test_submission_response_filter_rejects_captcha_and_tracking_posts() -> None:
    accepted = NativePlaywrightSession._is_submission_response_url

    assert accepted("https://jobs.ashbyhq.com/api/non-user-application-form")
    assert accepted(
        "https://jobs.ashbyhq.com/api/non-user-graphql?op=ApiSubmitSingleApplicationFormAction"
    )
    assert accepted("https://job-boards.greenhouse.io/acme/jobs/1")
    assert accepted("https://jobs.lever.co/acme/123/apply")
    assert not accepted("https://jobs.ashbyhq.com/api/non-user-graphql?op=ApiSetFormValue")
    assert not accepted("https://jobs.ashbyhq.com/api/non-user-graphql?op=ApiSetFormValueToFile")
    assert not accepted(
        "https://jobs.ashbyhq.com/api/non-user-graphql"
        "?op=ApiSubmitSingleApplicationFormAction&op=ApiSetFormValue"
    )
    assert not accepted("https://www.recaptcha.net/recaptcha/api2/reload")
    assert not accepted("https://www.google-analytics.com/g/collect")


def test_explicit_ashby_rejection_is_a_terminal_visible_page_state() -> None:
    assert NativePlaywrightSession._terminal_page_state_visible(
        "We couldn't submit your application. It was flagged as possible spam."
    )
