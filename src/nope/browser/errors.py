from __future__ import annotations


class BrowserSafetyError(RuntimeError):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


class SubmissionTransportError(RuntimeError):
    def __init__(self, detail: str, *, click_started: bool) -> None:
        super().__init__(detail)
        self.click_started = click_started


class ConfirmationNotFound(BrowserSafetyError):
    def __init__(self) -> None:
        super().__init__("CONFIRMATION_NOT_FOUND", "no tied confirmation evidence was found")

