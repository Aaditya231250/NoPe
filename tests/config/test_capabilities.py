from __future__ import annotations

from datetime import UTC, datetime

import pytest

from nope.config.capabilities import CapabilityResolutionError, resolve_runtime_capabilities
from nope.config.defaults import ResolvedSafetySettings
from nope.contracts.enums import ReleaseState, RuntimeMode
from nope.contracts.releases import ReleaseHashes, RunRelease

pytestmark = pytest.mark.offline

SHA = "c" * 64


def release(state: ReleaseState) -> RunRelease:
    return RunRelease(
        release_id="release-1",
        version=1,
        state=state,
        hashes=ReleaseHashes(
            config_sha256=SHA,
            dossier_sha256=SHA,
            resume_sha256=SHA,
            prompts_sha256=SHA,
            code_contract_sha256=SHA,
        ),
        release_sha256=SHA,
        frozen_at=datetime(2026, 7, 22, tzinfo=UTC),
    )


def settings(**updates: object) -> ResolvedSafetySettings:
    values: dict[str, object] = {
        "app_mode": "offline_fixture",
        "model_provider": "mock",
        "web_provider": "fixture",
        "submission_enabled": False,
        "external_network_enabled": False,
    }
    values.update(updates)
    return ResolvedSafetySettings.model_validate(values)


def test_offline_defaults_resolve_to_zero_side_effects() -> None:
    capabilities = resolve_runtime_capabilities(
        run_id="run-1",
        settings=settings(),
        release=None,
        attended=False,
    )

    assert capabilities.mode is RuntimeMode.OFFLINE_FIXTURE
    assert capabilities.external_network_allowed is False
    assert capabilities.paid_ai_allowed is False
    assert capabilities.submission_allowed is False


def test_offline_mode_rejects_provider_mismatch() -> None:
    with pytest.raises(CapabilityResolutionError, match="mock and fixture"):
        resolve_runtime_capabilities(
            run_id="run-1",
            settings=settings(model_provider="azure"),
            release=None,
            attended=False,
        )


def test_shadow_cannot_enable_submission() -> None:
    with pytest.raises(CapabilityResolutionError, match="shadow"):
        resolve_runtime_capabilities(
            run_id="run-1",
            settings=settings(
                app_mode="shadow",
                submission_enabled=True,
                external_network_enabled=True,
            ),
            release=release(ReleaseState.POLICY_FROZEN),
            attended=False,
        )


def test_pilot_requires_attendance_and_matching_release_state() -> None:
    with pytest.raises(CapabilityResolutionError, match="pilot-in-progress"):
        resolve_runtime_capabilities(
            run_id="run-1",
            settings=settings(
                app_mode="pilot",
                submission_enabled=True,
                external_network_enabled=True,
            ),
            release=release(ReleaseState.POLICY_FROZEN),
            attended=True,
        )


def test_live_submission_requires_pilot_approved_release() -> None:
    capabilities = resolve_runtime_capabilities(
        run_id="run-1",
        settings=settings(
            app_mode="live",
            submission_enabled=True,
            external_network_enabled=True,
        ),
        release=release(ReleaseState.PILOT_APPROVED),
        attended=False,
    )

    assert capabilities.mode is RuntimeMode.LIVE
    assert capabilities.submission_allowed is True
