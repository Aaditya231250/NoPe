from __future__ import annotations

import pytest

from nope.browser.fixture import FixtureBrowserSession, FixtureBrowserSessionFactory
from nope.contracts.enums import ATSKind

from .helpers import snapshot

pytestmark = pytest.mark.offline


@pytest.mark.asyncio
async def test_fixture_browser_is_fifo_and_has_zero_external_calls() -> None:
    observed = snapshot(ATSKind.ASHBY)
    session = FixtureBrowserSession((observed,))
    factory = FixtureBrowserSessionFactory((session,))

    created = await factory.create("browser-run-1")
    final_url = await created.navigate(
        observed.final_url,
        navigation_guard=lambda url, top_level: None,
    )

    assert final_url == observed.final_url
    assert await created.snapshot() == observed
    assert factory.fixture_call_count == 1
    assert factory.external_call_count == 0


@pytest.mark.asyncio
async def test_fixture_browser_requires_an_explicit_submit_observation() -> None:
    session = FixtureBrowserSession((snapshot(ATSKind.ASHBY),))

    with pytest.raises(AssertionError, match="did not configure"):
        await session.click_submit()
