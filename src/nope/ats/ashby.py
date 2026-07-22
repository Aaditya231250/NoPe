from __future__ import annotations

from nope.ats.base import ATSAdapter
from nope.ats.models import FormSnapshot
from nope.contracts.enums import ATSKind


class AshbyAdapter(ATSAdapter):
    ats_kind = ATSKind.ASHBY
    submission_supported = True

    def recognizes(self, snapshot: FormSnapshot) -> bool:
        return "ashbyhq.com" in snapshot.final_url.casefold() or "ashby" in (
            snapshot.form_locator.casefold()
        )

