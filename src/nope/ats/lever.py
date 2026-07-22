from __future__ import annotations

from nope.ats.base import ATSAdapter
from nope.ats.models import FormSnapshot
from nope.contracts.enums import ATSKind


class LeverAdapter(ATSAdapter):
    ats_kind = ATSKind.LEVER
    submission_supported = True

    def recognizes(self, snapshot: FormSnapshot) -> bool:
        return "lever.co" in snapshot.final_url.casefold() or "lever" in (
            snapshot.form_locator.casefold()
        )

