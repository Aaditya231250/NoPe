from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from threading import Lock

from pydantic import AwareDatetime, Field, model_validator

from nope.contracts.base import ContractModel, NonNegativeInt
from nope.policy.models import RateLimitPolicy
from nope.policy.reasons import RateReasonCode


class RateSnapshot(ContractModel):
    submitted_at: tuple[AwareDatetime, ...] = ()
    applications_per_company: dict[str, NonNegativeInt] = Field(default_factory=dict)
    active_company_ids: frozenset[str] = frozenset()

    @model_validator(mode="after")
    def timestamps_are_ordered(self) -> RateSnapshot:
        if tuple(sorted(self.submitted_at)) != self.submitted_at:
            raise ValueError("submission timestamps must be ordered")
        return self


class RateAdmission(ContractModel):
    allowed: bool
    reason_code: RateReasonCode
    hourly_count: NonNegativeInt
    daily_count: NonNegativeInt
    company_application_count: NonNegativeInt
    retry_after_seconds: float | None = Field(default=None, ge=0)


def evaluate_rate_admission(
    *,
    company_id: str,
    now: datetime,
    snapshot: RateSnapshot,
    policy: RateLimitPolicy,
) -> RateAdmission:
    """Evaluate a submission against frozen cap/rate policy without side effects."""

    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("rate admission requires a timezone-aware current time")

    company_count = snapshot.applications_per_company.get(company_id, 0)
    hour_start = now - timedelta(hours=1)
    day_start = now - timedelta(days=1)
    historical = tuple(value for value in snapshot.submitted_at if value <= now)
    hourly_count = sum(value > hour_start for value in historical)
    daily_count = sum(value > day_start for value in historical)

    def decision(
        allowed: bool,
        reason_code: RateReasonCode,
        retry_after_seconds: float | None = None,
    ) -> RateAdmission:
        return RateAdmission(
            allowed=allowed,
            reason_code=reason_code,
            hourly_count=hourly_count,
            daily_count=daily_count,
            company_application_count=company_count,
            retry_after_seconds=retry_after_seconds,
        )

    if company_count >= policy.maximum_applications_per_company:
        return decision(False, RateReasonCode.COMPANY_CAP_REACHED)
    if company_id in snapshot.active_company_ids:
        return decision(False, RateReasonCode.COMPANY_ALREADY_ACTIVE)
    if daily_count >= policy.max_submissions_per_day:
        return decision(False, RateReasonCode.DAILY_LIMIT_REACHED)
    if hourly_count >= policy.max_submissions_per_hour:
        return decision(False, RateReasonCode.HOURLY_LIMIT_REACHED)
    if historical:
        elapsed = (now - historical[-1]).total_seconds()
        if elapsed < policy.min_seconds_between_submissions:
            return decision(
                False,
                RateReasonCode.MINIMUM_INTERVAL_NOT_ELAPSED,
                policy.min_seconds_between_submissions - elapsed,
            )
    return decision(True, RateReasonCode.ALLOWED)


@dataclass(frozen=True, slots=True)
class CompanyLease:
    """An idempotently releasable in-process company-serialization lease."""

    company_id: str
    _token: int
    _release: Callable[[str, int], None]

    def release(self) -> None:
        self._release(self.company_id, self._token)

    def __enter__(self) -> CompanyLease:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.release()


class CompanyLeaseBook:
    """Thread-safe V1 primitive; persistent schedulers still reserve atomically in SQLite."""

    def __init__(self) -> None:
        self._active: dict[str, int] = {}
        self._next_token = 1
        self._lock = Lock()

    def try_acquire(self, company_id: str) -> CompanyLease | None:
        with self._lock:
            if company_id in self._active:
                return None
            token = self._next_token
            self._next_token += 1
            self._active[company_id] = token
        return CompanyLease(company_id=company_id, _token=token, _release=self._release)

    def is_active(self, company_id: str) -> bool:
        with self._lock:
            return company_id in self._active

    def _release(self, company_id: str, token: int) -> None:
        with self._lock:
            if self._active.get(company_id) == token:
                del self._active[company_id]
