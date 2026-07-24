from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from nope.cli._output import emit_json, fail
from nope.providers.mail.gmail import authorize_gmail_readonly

email_app = typer.Typer(no_args_is_help=True, help="Configure local email verification access.")


@email_app.command("authorize")
def authorize(
    client_secrets: Annotated[Path, typer.Option("--client-secrets", exists=True, dir_okay=False)],
    token: Annotated[Path, typer.Option("--token")],
) -> None:
    """Authorize Gmail readonly access using a local browser OAuth flow."""

    if token.exists():
        fail("token path already exists; move it aside before re-authorizing", code=2)
    try:
        authorize_gmail_readonly(
            client_secrets_path=client_secrets.resolve(), token_path=token.resolve()
        )
    except (OSError, ValueError) as error:
        fail(f"Gmail authorization failed: {error}")
    emit_json(
        {
            "authorized": True,
            "oauth_scope": "https://www.googleapis.com/auth/gmail.readonly",
            "token_path": str(token.resolve()),
        }
    )
