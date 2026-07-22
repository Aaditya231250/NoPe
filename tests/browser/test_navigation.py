from __future__ import annotations

import pytest

from nope.browser import BrowserNavigationPolicy, BrowserSafetyError
from nope.contracts.enums import ATSKind, RuntimeMode

from .helpers import capabilities, open_request

pytestmark = pytest.mark.offline


class FixedResolver:
    def __init__(self, addresses: tuple[str, ...]) -> None:
        self.addresses = addresses
        self.calls: list[tuple[str, int]] = []

    def resolve(self, hostname: str, port: int) -> tuple[str, ...]:
        self.calls.append((hostname, port))
        return self.addresses


def test_private_dns_answer_blocks_browser_request_before_transport() -> None:
    resolver = FixedResolver(("127.0.0.1",))
    policy = BrowserNavigationPolicy(resolver=resolver)
    request = open_request(
        ats_kind=ATSKind.ASHBY,
        read_only=True,
        url="https://jobs.ashbyhq.com/acme/job",
    ).model_copy(update={"capabilities": capabilities(RuntimeMode.SHADOW)})

    with pytest.raises(BrowserSafetyError) as caught:
        policy.validate_request(
            request,
            "https://assets.example.test/script.js",
            top_level=False,
        )

    assert caught.value.code == "REDIRECT_BLOCKED"
    assert resolver.calls == [("assets.example.test", 443)]


def test_public_dns_is_admitted_but_unrelated_top_level_redirect_is_not() -> None:
    resolver = FixedResolver(("93.184.216.34",))
    policy = BrowserNavigationPolicy(resolver=resolver)
    request = open_request(
        ats_kind=ATSKind.GREENHOUSE,
        read_only=True,
        url="https://boards.greenhouse.io/acme/jobs/1",
    ).model_copy(update={"capabilities": capabilities(RuntimeMode.SHADOW)})

    policy.validate_request(
        request,
        "https://cdn.example.test/form.css",
        top_level=False,
    )
    with pytest.raises(BrowserSafetyError, match="unrelated"):
        policy.validate_request(
            request,
            "https://phishing.example.test/login",
            top_level=True,
        )
