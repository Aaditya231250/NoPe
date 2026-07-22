from __future__ import annotations

from nope.config.defaults import ResolvedSafetySettings
from nope.contracts.enums import ReleaseState, RuntimeMode
from nope.contracts.releases import RunRelease
from nope.contracts.runtime import RuntimeCapabilities


class CapabilityResolutionError(ValueError):
    """Raised when resolved settings cannot safely grant requested capabilities."""


def _runtime_mode(value: str) -> RuntimeMode:
    try:
        return RuntimeMode(value)
    except ValueError as error:
        raise CapabilityResolutionError(f"unknown APP_MODE: {value!r}") from error


def resolve_runtime_capabilities(
    *,
    run_id: str,
    settings: ResolvedSafetySettings,
    release: RunRelease | None,
    attended: bool,
) -> RuntimeCapabilities:
    """Resolve settings into a closed capability token or reject the combination."""

    mode = _runtime_mode(settings.app_mode)
    paid_requested = settings.model_provider != "mock"
    public_web_requested = settings.web_provider != "fixture"

    if mode is RuntimeMode.OFFLINE_FIXTURE:
        if paid_requested or public_web_requested:
            raise CapabilityResolutionError("offline mode requires mock and fixture providers")
        if settings.submission_enabled or settings.external_network_enabled:
            raise CapabilityResolutionError("offline mode cannot enable external side effects")
        return RuntimeCapabilities(
            run_id=run_id,
            mode=mode,
            release_id=release.release_id if release else None,
            external_network_allowed=False,
            paid_ai_allowed=False,
            submission_allowed=False,
            attended=False,
        )

    if (paid_requested or public_web_requested) and not settings.external_network_enabled:
        raise CapabilityResolutionError("external providers require external network capability")
    if settings.submission_enabled and not settings.external_network_enabled:
        raise CapabilityResolutionError("submission requires external network capability")

    if mode is RuntimeMode.SHADOW:
        if settings.submission_enabled:
            raise CapabilityResolutionError("shadow mode cannot enable submission")
    elif mode is RuntimeMode.PILOT:
        if not attended:
            raise CapabilityResolutionError("pilot mode must be attended")
        if release is None or release.state is not ReleaseState.PILOT_IN_PROGRESS:
            raise CapabilityResolutionError("pilot mode requires a pilot-in-progress release")
    elif mode is RuntimeMode.LIVE:
        if release is None or release.state is not ReleaseState.PILOT_APPROVED:
            raise CapabilityResolutionError("live mode requires a pilot-approved release")

    return RuntimeCapabilities(
        run_id=run_id,
        mode=mode,
        release_id=release.release_id if release else None,
        external_network_allowed=settings.external_network_enabled,
        paid_ai_allowed=paid_requested,
        submission_allowed=settings.submission_enabled,
        attended=attended,
    )
