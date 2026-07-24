from __future__ import annotations

from nope.ats.models import (
    FieldWriteResult,
    FormSnapshot,
    ObservedField,
    SubmissionClickObservation,
)
from nope.browser.interfaces import BrowserSession, NavigationGuard


class FixtureBrowserSession(BrowserSession):
    """A socket-free deterministic browser session for offline orchestration tests."""

    def __init__(
        self,
        snapshots: tuple[FormSnapshot, ...],
        *,
        write_results: tuple[FieldWriteResult, ...] = (),
        click_observation: SubmissionClickObservation | None = None,
    ) -> None:
        if not snapshots:
            raise ValueError("fixture browser session requires at least one snapshot")
        self._snapshots = snapshots
        self._snapshot_index = 0
        self._write_results = list(write_results)
        self._click_observation = click_observation
        self.navigations: list[str] = []
        self.writes: list[tuple[str, object, str | None]] = []
        self.click_count = 0
        self.closed = False

    async def navigate(
        self,
        url: str,
        *,
        navigation_guard: NavigationGuard,
    ) -> str:
        navigation_guard(url, top_level=True)
        self.navigations.append(url)
        final_url = self._snapshots[0].final_url
        if final_url != url:
            navigation_guard(final_url, top_level=True)
        return final_url

    async def snapshot(self) -> FormSnapshot:
        index = min(self._snapshot_index, len(self._snapshots) - 1)
        self._snapshot_index += 1
        return self._snapshots[index]

    async def write_field(
        self,
        field: ObservedField,
        value: object,
        *,
        upload_path: str | None = None,
    ) -> FieldWriteResult:
        self.writes.append((field.locator_key, value, upload_path))
        if self._write_results:
            return self._write_results.pop(0)
        return FieldWriteResult(accepted=True)

    async def click_submit(self) -> SubmissionClickObservation:
        self.click_count += 1
        if self._click_observation is None:
            raise AssertionError("offline fixture did not configure a click observation")
        return self._click_observation

    async def prepare_submission(self) -> None:
        return None

    async def email_verification_ready(self) -> bool:
        return False

    async def enter_email_verification_code(self, code: str) -> bool:
        del code
        return False

    async def capture_diagnostic(
        self,
        screenshot_path: str,
        dom_path: str,
        metadata_path: str | None = None,
    ) -> None:
        del screenshot_path, dom_path, metadata_path

    async def close(self) -> None:
        self.closed = True


class FixtureBrowserSessionFactory:
    """FIFO factory with explicit zero-external-call proof counters."""

    def __init__(self, sessions: tuple[FixtureBrowserSession, ...]) -> None:
        self._sessions = list(sessions)
        self.create_count = 0
        self.fixture_call_count = 0
        self.external_call_count = 0

    async def create(self, browser_run_id: str) -> BrowserSession:
        del browser_run_id
        self.create_count += 1
        if not self._sessions:
            raise AssertionError("no fixture browser session remains")
        self.fixture_call_count += 1
        return self._sessions.pop(0)
