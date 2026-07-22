from __future__ import annotations

from nope.ats.base import ATSAdapter
from nope.ats.models import FormSnapshot
from nope.contracts.enums import ATSKind


class GenericAdapter(ATSAdapter):
    ats_kind = ATSKind.GENERIC
    submission_supported = False

    def recognizes(self, snapshot: FormSnapshot) -> bool:
        return True

