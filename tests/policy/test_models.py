from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from nope.policy.models import AuthorizationPolicy, LocationPolicy, RolePolicy

pytestmark = pytest.mark.offline


def test_location_aliases_cannot_appear_in_both_allow_and_deny_sets() -> None:
    with pytest.raises(ValidationError, match="both allowed and prohibited"):
        LocationPolicy(
            willing_to_relocate=True,
            allowed_countries=frozenset({"US"}),
            prohibited_countries=frozenset({"United States"}),
            remote_from_india_allowed=True,
            on_site_allowed=True,
            hybrid_allowed=True,
        )


def test_role_aliases_cannot_appear_in_both_allow_and_deny_sets() -> None:
    with pytest.raises(ValidationError, match="both allowed and prohibited"):
        RolePolicy(
            allowed_families=frozenset({"software_engineering"}),
            prohibited_families=frozenset({"Software Engineer"}),
            maximum_requested_experience_years=Decimal("2"),
            tier_a_maximum_requested_experience_years=Decimal("3"),
            allow_stretch_roles=True,
        )


def test_conflicting_authorization_aliases_fail_closed() -> None:
    with pytest.raises(ValidationError, match="conflicting authorization"):
        AuthorizationPolicy(
            citizenships=frozenset({"India"}),
            current_work_authorization_by_country={"US": False, "United States": True},
            requires_sponsorship_by_country={"United States": True},
        )
