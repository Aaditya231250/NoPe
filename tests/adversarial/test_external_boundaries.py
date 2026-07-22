from __future__ import annotations

from collections.abc import Iterable

import pytest

from nope.browser import BrowserNavigationPolicy, BrowserSafetyError
from nope.config.capabilities import CapabilityResolutionError
from nope.config.loader import load_settings
from nope.contracts.enums import ATSKind, RuntimeMode

from .helpers import capabilities, open_request

pytestmark = pytest.mark.offline


@pytest.mark.parametrize(
    "environment",
    (
        {
            "AZURE_OPENAI_API_KEY": "credential-alone-must-be-inert",
            "AZURE_OPENAI_ENDPOINT": "https://api.example.test",
        },
        {"APP_MODE": "offline_fixture", "MODEL_PROVIDER": "azure"},
        {"APP_MODE": "offline_fixture", "WEB_PROVIDER": "public"},
        {"APP_MODE": "offline_fixture", "EXTERNAL_NETWORK_ENABLED": "true"},
        {"APP_MODE": "offline_fixture", "SUBMISSION_ENABLED": "true"},
    ),
)
def test_offline_runtime_cannot_be_activated_by_credentials_or_unsafe_env(
    environment: dict[str, str],
) -> None:
    settings = load_settings(environment=environment)

    if set(environment).isdisjoint(
        {
            "MODEL_PROVIDER",
            "WEB_PROVIDER",
            "EXTERNAL_NETWORK_ENABLED",
            "SUBMISSION_ENABLED",
        }
    ):
        resolved = settings.capabilities(run_id="adversarial-run", release=None, attended=False)
        assert resolved.mode is RuntimeMode.OFFLINE_FIXTURE
        assert not any(
            (
                resolved.external_network_allowed,
                resolved.paid_ai_allowed,
                resolved.submission_allowed,
            )
        )
        return

    with pytest.raises(CapabilityResolutionError):
        settings.capabilities(run_id="adversarial-run", release=None, attended=False)


class FixedResolver:
    def __init__(self, addresses: Iterable[str]) -> None:
        self.addresses = tuple(addresses)
        self.calls: list[tuple[str, int]] = []

    def resolve(self, hostname: str, port: int) -> tuple[str, ...]:
        self.calls.append((hostname, port))
        return self.addresses


@pytest.mark.parametrize(
    ("candidate_url", "addresses"),
    (
        ("https://127.0.0.1/internal", ("93.184.216.34",)),
        ("https://169.254.169.254/metadata", ("93.184.216.34",)),
        ("https://assets.example.test/script.js", ("10.0.0.8",)),
        (
            "https://assets.example.test/script.js",
            ("93.184.216.34", "192.168.1.9"),
        ),
        ("https://user:password@assets.example.test/script.js", ("93.184.216.34",)),
        ("file:///etc/passwd", ("93.184.216.34",)),
    ),
)
def test_every_subresource_destination_fails_closed_before_transport(
    candidate_url: str,
    addresses: tuple[str, ...],
) -> None:
    resolver = FixedResolver(addresses)
    policy = BrowserNavigationPolicy(resolver=resolver)
    request = open_request(
        ats_kind=ATSKind.ASHBY,
        read_only=True,
        url="https://jobs.ashbyhq.com/acme/job",
    ).model_copy(update={"capabilities": capabilities(RuntimeMode.SHADOW)})

    with pytest.raises(BrowserSafetyError) as caught:
        policy.validate_request(request, candidate_url, top_level=False)

    assert caught.value.code == "REDIRECT_BLOCKED"


def test_unrelated_public_redirect_is_blocked_even_when_dns_is_public() -> None:
    resolver = FixedResolver(("93.184.216.34",))
    policy = BrowserNavigationPolicy(resolver=resolver)
    request = open_request(
        ats_kind=ATSKind.GREENHOUSE,
        read_only=True,
        url="https://boards.greenhouse.io/acme/jobs/1",
    ).model_copy(update={"capabilities": capabilities(RuntimeMode.SHADOW)})

    with pytest.raises(BrowserSafetyError, match="unrelated"):
        policy.validate_request(
            request,
            "https://login.attacker.example/collect",
            top_level=True,
        )

    assert resolver.calls == [("login.attacker.example", 443)]
