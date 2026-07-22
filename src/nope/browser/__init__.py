"""Native browser lifecycle and submission-safe execution boundary."""

from nope.browser.errors import BrowserSafetyError, ConfirmationNotFound
from nope.browser.manager import BrowserManager
from nope.browser.navigation import BrowserNavigationPolicy
from nope.browser.playwright import NativePlaywrightSessionFactory
from nope.browser.store import InMemoryBrowserFailureSink, InMemoryFrozenPackageStore
from nope.browser.submission import (
    FakeSubmissionGateway,
    FrozenSubmissionPermit,
    PlaywrightSubmissionGateway,
    SubmissionGuardian,
)

__all__ = [
    "BrowserManager",
    "BrowserNavigationPolicy",
    "BrowserSafetyError",
    "ConfirmationNotFound",
    "FakeSubmissionGateway",
    "FrozenSubmissionPermit",
    "InMemoryBrowserFailureSink",
    "InMemoryFrozenPackageStore",
    "NativePlaywrightSessionFactory",
    "PlaywrightSubmissionGateway",
    "SubmissionGuardian",
]
