from __future__ import annotations

from nope.ats.base import ATSAdapter
from nope.ats.models import FormSnapshot
from nope.contracts.enums import ATSKind


class GreenhouseAdapter(ATSAdapter):
    ats_kind = ATSKind.GREENHOUSE
    submission_supported = True

    def recognizes(self, snapshot: FormSnapshot) -> bool:
        target = snapshot.final_url.casefold()
        return "greenhouse.io" in target or "greenhouse" in snapshot.form_locator.casefold()

