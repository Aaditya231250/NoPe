from __future__ import annotations

from nope.contracts.enums import ATSKind
from nope.parsing.ashby import AshbyParser
from nope.parsing.base import JobParser
from nope.parsing.generic import GenericParser
from nope.parsing.greenhouse import GreenhouseParser
from nope.parsing.lever import LeverParser


def parser_for(ats_kind: ATSKind) -> JobParser:
    parsers: dict[ATSKind, JobParser] = {
        ATSKind.ASHBY: AshbyParser(),
        ATSKind.GREENHOUSE: GreenhouseParser(),
        ATSKind.LEVER: LeverParser(),
        ATSKind.GENERIC: GenericParser(),
        ATSKind.UNKNOWN: GenericParser(),
    }
    return parsers[ats_kind]
