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
