from __future__ import annotations

import os
import socket
from collections.abc import Generator

import pytest


@pytest.fixture(autouse=True)
def enforce_offline_defaults(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[None, None, None]:
    """Make every offline test fail closed at both configuration and socket layers."""

    if request.node.get_closest_marker("offline") is None:
        yield
        return

    monkeypatch.setenv("APP_MODE", "offline_fixture")
    monkeypatch.setenv("MODEL_PROVIDER", "mock")
    monkeypatch.setenv("WEB_PROVIDER", "fixture")
    monkeypatch.setenv("SUBMISSION_ENABLED", "false")
    monkeypatch.setenv("EXTERNAL_NETWORK_ENABLED", "false")
    for environment_key in tuple(os.environ):
        if environment_key.startswith(
            ("ANTHROPIC_", "AZURE_", "GOOGLE_API_", "OPENAI_")
        ):
            monkeypatch.delenv(environment_key, raising=False)

    original_connect = socket.socket.connect

    def guarded_connect(sock: socket.socket, address: object) -> object:
        host = address[0] if isinstance(address, tuple) and address else None
        if host not in {"127.0.0.1", "::1", "localhost"}:
            raise AssertionError(f"offline test attempted a network connection to {address!r}")
        return original_connect(sock, address)  # type: ignore[arg-type]

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    yield
