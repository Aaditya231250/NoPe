from __future__ import annotations

from nope.ats.ashby import AshbyAdapter
from nope.ats.base import ATSAdapter
from nope.ats.generic import GenericAdapter
from nope.ats.greenhouse import GreenhouseAdapter
from nope.ats.lever import LeverAdapter
from nope.ats.models import FormSnapshot
from nope.contracts.enums import ATSKind


class ATSAdapterRegistry:
    def __init__(self, adapters: tuple[ATSAdapter, ...] | None = None) -> None:
        configured = adapters or (
            AshbyAdapter(),
            GreenhouseAdapter(),
            LeverAdapter(),
            GenericAdapter(),
        )
        self._by_kind = {adapter.ats_kind: adapter for adapter in configured}
        if len(self._by_kind) != len(configured):
            raise ValueError("ATS adapters must have unique kinds")
        if ATSKind.GENERIC not in self._by_kind:
            raise ValueError("ATS registry requires a generic read-only adapter")

    def for_kind(self, kind: ATSKind, snapshot: FormSnapshot) -> ATSAdapter:
        if kind is ATSKind.UNKNOWN:
            return self._by_kind[ATSKind.GENERIC]
        adapter = self._by_kind.get(kind)
        if adapter is None or not adapter.recognizes(snapshot):
            return self._by_kind[ATSKind.GENERIC]
        return adapter

