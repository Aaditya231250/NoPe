from __future__ import annotations

from urllib.parse import urlsplit, urlunsplit

from nope.browser.errors import BrowserSafetyError
from nope.contracts.enums import ATSKind, RuntimeMode
from nope.contracts.gateway import DestinationProvenance, OpenFormRequest
from nope.security.network_guard import (
    HostResolver,
    SystemHostResolver,
    UnsafeDestinationError,
    admit_destination,
    validate_destination_url,
)

_ATS_HOSTS: dict[ATSKind, frozenset[str]] = {
    ATSKind.ASHBY: frozenset({"jobs.ashbyhq.com"}),
    ATSKind.GREENHOUSE: frozenset({"boards.greenhouse.io", "job-boards.greenhouse.io"}),
    ATSKind.LEVER: frozenset({"jobs.lever.co"}),
    ATSKind.GENERIC: frozenset(),
    ATSKind.UNKNOWN: frozenset(),
}


def application_form_url(url: str, ats_kind: ATSKind, *, offline: bool) -> str:
    """Return the ATS form route while preserving the admitted origin."""

    if offline or ats_kind is ATSKind.GREENHOUSE:
        return url
    parsed = urlsplit(url)
    path = parsed.path.rstrip("/")
    suffix = "/application" if ats_kind is ATSKind.ASHBY else "/apply"
    if ats_kind not in {ATSKind.ASHBY, ATSKind.LEVER} or path.endswith(suffix):
        return url
    return urlunsplit(
        (parsed.scheme, parsed.netloc, f"{path}{suffix}", parsed.query, parsed.fragment)
    )


class BrowserNavigationPolicy:
    """Fail-closed syntax, capability, and top-level redirect policy for browser pages."""

    def __init__(self, *, resolver: HostResolver | None = None) -> None:
        self._resolver = resolver or SystemHostResolver()

    def validate_initial(self, request: OpenFormRequest) -> None:
        offline = request.capabilities.mode is RuntimeMode.OFFLINE_FIXTURE
        if not offline and not request.capabilities.external_network_allowed:
            raise BrowserSafetyError(
                "CAPABILITY_DENIED", "external browser navigation requires explicit capability"
            )
        provenance = DestinationProvenance(
            kind="offline_fixture" if offline else "canonical_job",
            source_id=request.application_id,
        )
        try:
            validate_destination_url(request.url, provenance=provenance, offline=offline)
        except UnsafeDestinationError as error:
            raise BrowserSafetyError("NAVIGATION_BLOCKED", str(error)) from error

    def validate_final(self, request: OpenFormRequest, final_url: str) -> None:
        self.validate_request(request, final_url, top_level=True)

    def validate_request(
        self,
        request: OpenFormRequest,
        candidate_url: str,
        *,
        top_level: bool,
    ) -> None:
        """DNS-admit every request and constrain main-frame redirects before transport."""

        offline = request.capabilities.mode is RuntimeMode.OFFLINE_FIXTURE
        provenance = DestinationProvenance(
            kind="offline_fixture" if offline else "ats_redirect",
            source_id=request.application_id,
        )
        try:
            admit_destination(
                candidate_url,
                provenance=provenance,
                offline=offline,
                resolver=self._resolver,
            )
        except UnsafeDestinationError as error:
            raise BrowserSafetyError("REDIRECT_BLOCKED", str(error)) from error

        if not top_level:
            return

        initial_host = (urlsplit(request.url).hostname or "").casefold()
        candidate_host = (urlsplit(candidate_url).hostname or "").casefold()
        if offline:
            if candidate_host != initial_host:
                raise BrowserSafetyError(
                    "REDIRECT_BLOCKED", "offline fixtures cannot redirect to another hostname"
                )
            return
        if candidate_host != initial_host and candidate_host not in _ATS_HOSTS[request.ats_kind]:
            raise BrowserSafetyError(
                "REDIRECT_BLOCKED", "top-level redirect is unrelated to the canonical job/ATS"
            )
