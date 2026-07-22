from __future__ import annotations

from typing import Protocol

from nope.contracts.forms import FormMap
from nope.contracts.gateway import (
    ConfirmationEvidence,
    ConfirmationRequest,
    FillFormRequest,
    FillFormResult,
    InspectFormRequest,
    OpenFormRequest,
    OpenFormResult,
)


class BrowserPort(Protocol):
    async def open_form(self, request: OpenFormRequest) -> OpenFormResult: ...

    async def inspect_form(self, request: InspectFormRequest) -> FormMap: ...

    async def fill_form(self, request: FillFormRequest) -> FillFormResult: ...

    async def capture_confirmation(
        self,
        request: ConfirmationRequest,
    ) -> ConfirmationEvidence: ...

