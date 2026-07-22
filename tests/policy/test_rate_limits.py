from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from nope.policy.models import RateLimitPolicy
from nope.policy.rate_limits import CompanyLeaseBook, RateSnapshot, evaluate_rate_admission
from nope.policy.reasons import RateReasonCode

pytestmark = pytest.mark.offline


@pytest.fixture
def rate_policy() -> RateLimitPolicy:
    return RateLimitPolicy(
        target_submissions_per_hour=100,
        max_submissions_per_hour=120,
        max_submissions_per_day=1200,
        min_seconds_between_submissions=10,
        maximum_applications_per_company=5,
        per_company_max_concurrency=1,
    )


def test_company_cap_five_precedes_rate_availability(rate_policy: RateLimitPolicy) -> None:
    now = datetime(2026, 7, 22, 12, tzinfo=UTC)
    result = evaluate_rate_admission(
        company_id="company-1",
        now=now,
        snapshot=RateSnapshot(
            submitted_at=(now - timedelta(seconds=1),),
            applications_per_company={"company-1": 5},
        ),
        policy=rate_policy,
    )

    assert result.allowed is False
    assert result.reason_code is RateReasonCode.COMPANY_CAP_REACHED


def test_active_company_is_serialized(rate_policy: RateLimitPolicy) -> None:
    result = evaluate_rate_admission(
        company_id="company-1",
        now=datetime(2026, 7, 22, 12, tzinfo=UTC),
        snapshot=RateSnapshot(active_company_ids=frozenset({"company-1"})),
        policy=rate_policy,
    )

    assert result.allowed is False
    assert result.reason_code is RateReasonCode.COMPANY_ALREADY_ACTIVE


def test_company_lease_book_allows_only_one_concurrent_owner() -> None:
    book = CompanyLeaseBook()

    with ThreadPoolExecutor(max_workers=8) as executor:
        leases = list(executor.map(lambda _: book.try_acquire("company-1"), range(32)))

    acquired = [lease for lease in leases if lease is not None]
    assert len(acquired) == 1
    assert book.is_active("company-1") is True

    acquired[0].release()
    assert book.is_active("company-1") is False
    replacement = book.try_acquire("company-1")
    assert replacement is not None
    # A stale duplicate release from the prior lease cannot release its successor.
    acquired[0].release()
    assert book.is_active("company-1") is True
    replacement.release()


def test_rate_admission_rejects_naive_time(rate_policy: RateLimitPolicy) -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        evaluate_rate_admission(
            company_id="company-1",
            now=datetime(2026, 7, 22, 12),
            snapshot=RateSnapshot(),
            policy=rate_policy,
        )


def test_hourly_hard_cap_is_not_a_target_quota(rate_policy: RateLimitPolicy) -> None:
    now = datetime(2026, 7, 22, 12, tzinfo=UTC)
    submissions = tuple(now - timedelta(seconds=11 + index) for index in reversed(range(120)))
    result = evaluate_rate_admission(
        company_id="new-company",
        now=now,
        snapshot=RateSnapshot(submitted_at=submissions),
        policy=rate_policy,
    )

    assert result.allowed is False
    assert result.hourly_count == 120
    assert result.reason_code is RateReasonCode.HOURLY_LIMIT_REACHED


def test_minimum_interval_reports_retry_delay(rate_policy: RateLimitPolicy) -> None:
    now = datetime(2026, 7, 22, 12, tzinfo=UTC)
    result = evaluate_rate_admission(
        company_id="new-company",
        now=now,
        snapshot=RateSnapshot(submitted_at=(now - timedelta(seconds=4),)),
        policy=rate_policy,
    )

    assert result.reason_code is RateReasonCode.MINIMUM_INTERVAL_NOT_ELAPSED
    assert result.retry_after_seconds == 6
