from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from nope.cli._output import emit_json, fail
from nope.cli.doctor import doctor_payload
from nope.config.loader import ConfigurationLoadError, load_settings

safety_app = typer.Typer(no_args_is_help=True, help="Side-effect-free safety and readiness views.")


@safety_app.command("readiness")
def safety_readiness(
    config: Annotated[Path | None, typer.Option("--config")] = None,
    database_url: Annotated[str | None, typer.Option("--database-url")] = None,
) -> None:
    """Inspect readiness without enabling network, paid AI, submission, pilot, or live mode."""

    try:
        settings = load_settings(config)
    except (ConfigurationLoadError, OSError):
        fail("configuration could not be loaded")
    payload = doctor_payload(settings, database_url=database_url)
    database = dict(payload["database"])
    if "error" in database:
        database["error"] = "inspection_failed"
    emit_json(
        {
            "capabilities": payload["capabilities"],
            "capability_error": payload["capability_error"],
            "configuration_sha256": payload["configuration_sha256"],
            "database": database,
            "readiness": payload["readiness"],
            "safety": {
                "app_mode": payload["app_mode"],
                "external_network_enabled": payload["external_network_enabled"],
                "model_provider": payload["model_provider"],
                "submission_enabled": payload["submission_enabled"],
                "web_provider": payload["web_provider"],
            },
        }
    )
