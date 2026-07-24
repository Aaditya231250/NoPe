from __future__ import annotations

import asyncio
import base64
import html
import json
import re
from datetime import UTC, datetime, timedelta
from email.utils import parseaddr
from pathlib import Path
from typing import Any

from nope.ports.mail import MailGateway, VerificationCode, VerificationMailRequest

GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
DEFAULT_GREENHOUSE_SENDERS = frozenset(
    {
        "no-reply@greenhouse.io",
        "no-reply@us.greenhouse-mail.io",
        "no-reply@eu.greenhouse-mail.io",
        "no-reply@anz.greenhouse.io",
    }
)
_REQUIRED_PHRASES = (
    "security code field on your application",
    "after you enter the code, resubmit your application",
)
_CODE_PATTERN = re.compile(
    r"copy and paste this code into the security code field on your application:\s*"
    r"([A-Za-z0-9]{6,12})",
    re.IGNORECASE,
)
_DELIVERY_CLOCK_SKEW = timedelta(seconds=5)


class GmailReadonlyVerificationGateway(MailGateway):
    """Poll Gmail for a narrowly matched Greenhouse application code."""

    def __init__(
        self,
        *,
        token_path: Path,
        allowed_senders: frozenset[str] = DEFAULT_GREENHOUSE_SENDERS,
    ) -> None:
        self._token_path = token_path
        self._allowed_senders = frozenset(sender.casefold() for sender in allowed_senders)
        self._consumed_path = token_path.with_name(f"{token_path.stem}.consumed.json")
        self._consumed_message_ids = _load_consumed_ids(self._consumed_path)

    async def wait_for_greenhouse_code(
        self, request: VerificationMailRequest
    ) -> VerificationCode | None:
        deadline = asyncio.get_running_loop().time() + request.timeout_seconds
        while asyncio.get_running_loop().time() < deadline:
            matched = await asyncio.to_thread(self._find_newest_match, request)
            if matched is not None:
                _mark_consumed(self._consumed_path, self._consumed_message_ids, matched.message_id)
                return matched
            await asyncio.sleep(request.poll_interval_seconds)
        return None

    def _find_newest_match(self, request: VerificationMailRequest) -> VerificationCode | None:
        service = _gmail_service(self._token_path)
        # Gmail's search index and internalDate can be rounded to whole
        # seconds. A code triggered just after requested_at may therefore look
        # a few milliseconds older or be excluded by a strict `after:` query.
        # The narrow sender/body checks and consumed-message IDs remain the
        # authority; this bounded window only tolerates delivery clock skew.
        after_epoch = int((request.requested_at - _DELIVERY_CLOCK_SKEW).timestamp())
        response = (
            service.users()
            .messages()
            .list(userId="me", q=f"after:{after_epoch}", maxResults=25)
            .execute()
        )
        candidates: list[VerificationCode] = []
        for item in response.get("messages", []):
            message_id = item.get("id")
            if not isinstance(message_id, str) or message_id in self._consumed_message_ids:
                continue
            message = (
                service.users().messages().get(userId="me", id=message_id, format="full").execute()
            )
            matched = self._match_message(message)
            if (
                matched is not None
                and matched.received_at >= request.requested_at - _DELIVERY_CLOCK_SKEW
            ):
                candidates.append(matched)
        return max(candidates, key=lambda item: item.received_at, default=None)

    def _match_message(self, message: dict[str, Any]) -> VerificationCode | None:
        payload = message.get("payload")
        if not isinstance(payload, dict):
            return None
        headers = payload.get("headers", [])
        sender_header = next(
            (
                str(header.get("value", ""))
                for header in headers
                if str(header.get("name", "")).casefold() == "from"
            ),
            "",
        )
        sender = parseaddr(sender_header)[1].casefold()
        if sender not in self._allowed_senders:
            return None
        body = _normalized_body(_message_body(payload))
        folded_body = body.casefold()
        if not all(phrase in folded_body for phrase in _REQUIRED_PHRASES):
            return None
        match = _CODE_PATTERN.search(body)
        if match is None:
            return None
        received_ms = message.get("internalDate")
        if not isinstance(received_ms, str) or not received_ms.isdigit():
            return None
        return VerificationCode(
            code=match.group(1),
            message_id=str(message.get("id", "")),
            received_at=datetime.fromtimestamp(int(received_ms) / 1000, tz=UTC),
        )


def authorize_gmail_readonly(*, client_secrets_path: Path, token_path: Path) -> None:
    from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore[import-untyped]

    flow = InstalledAppFlow.from_client_secrets_file(
        str(client_secrets_path), scopes=[GMAIL_READONLY_SCOPE]
    )
    credentials = flow.run_local_server(port=0, open_browser=True)
    token_path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    token_path.write_text(credentials.to_json(), encoding="utf-8")
    token_path.chmod(0o600)


def _gmail_service(token_path: Path) -> Any:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build  # type: ignore[import-untyped]

    credentials = Credentials.from_authorized_user_file(  # type: ignore[no-untyped-call]
        str(token_path), scopes=[GMAIL_READONLY_SCOPE]
    )
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        token_path.write_text(credentials.to_json(), encoding="utf-8")
        token_path.chmod(0o600)
    if not credentials.valid:
        raise ValueError("Gmail OAuth token is invalid; run nope email authorize")
    return build("gmail", "v1", credentials=credentials, cache_discovery=False)


def _message_body(payload: dict[str, Any]) -> str:
    parts = payload.get("parts")
    if isinstance(parts, list):
        bodies = [_message_body(part) for part in parts if isinstance(part, dict)]
        return "\n".join(body for body in bodies if body)
    body = payload.get("body")
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, str):
        return ""
    padding = "=" * (-len(data) % 4)
    try:
        return base64.urlsafe_b64decode(data + padding).decode("utf-8", errors="replace")
    except (ValueError, UnicodeError):
        return ""


def _normalized_body(value: str) -> str:
    without_tags = re.sub(r"<[^>]+>", " ", html.unescape(value))
    # Phrase matching is case-insensitive, but the security token is not.
    # Preserve the original token case and fold only the separate phrase-check
    # view in ``_match_message``.
    return " ".join(without_tags.split())


def _load_consumed_ids(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    try:
        values = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    if not isinstance(values, list):
        return set()
    return {value for value in values if isinstance(value, str)}


def _mark_consumed(path: Path, consumed: set[str], message_id: str) -> None:
    consumed.add(message_id)
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(sorted(consumed)), encoding="utf-8")
    temporary.chmod(0o600)
    temporary.replace(path)
    path.chmod(0o600)
