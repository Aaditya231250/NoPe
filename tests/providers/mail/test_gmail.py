from __future__ import annotations

import base64
from datetime import UTC, datetime
from pathlib import Path

import pytest

from nope.providers.mail.gmail import (
    _DELIVERY_CLOCK_SKEW,
    GmailReadonlyVerificationGateway,
)

pytestmark = pytest.mark.offline


def test_gmail_delivery_skew_covers_second_rounded_verification_mail() -> None:
    requested_at = datetime(2026, 7, 24, 4, 32, 23, 229_995, tzinfo=UTC)
    received_at = datetime(2026, 7, 24, 4, 32, 23, tzinfo=UTC)

    assert received_at >= requested_at - _DELIVERY_CLOCK_SKEW


def test_greenhouse_code_extraction_preserves_original_case(tmp_path: Path) -> None:
    body = (
        "Copy and paste this code into the security code field on your application: "
        "AbC123Z9. After you enter the code, resubmit your application."
    )
    encoded = base64.urlsafe_b64encode(body.encode()).decode().rstrip("=")
    gateway = GmailReadonlyVerificationGateway(token_path=tmp_path / "token.json")

    matched = gateway._match_message(
        {
            "id": "message-1",
            "internalDate": "1784869200000",
            "payload": {
                "headers": [
                    {
                        "name": "From",
                        "value": "Greenhouse <no-reply@us.greenhouse-mail.io>",
                    }
                ],
                "body": {"data": encoded},
            },
        }
    )

    assert matched is not None
    assert matched.reveal_once() == "AbC123Z9"
