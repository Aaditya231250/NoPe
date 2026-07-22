from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.offline


def test_local_html_fixture_families_cover_native_and_blocked_forms() -> None:
    fixture_dir = Path(__file__).parent / "fixtures"
    ashby = (fixture_dir / "ashby_form.html").read_text(encoding="utf-8")
    greenhouse = (fixture_dir / "greenhouse_changed_form.html").read_text(encoding="utf-8")
    lever = (fixture_dir / "lever_blocked_form.html").read_text(encoding="utf-8")

    assert 'id="ashby-form"' in ashby
    assert "security_clearance_details" in greenhouse
    assert "Sign in to apply" in lever
    assert "recaptcha" in lever
