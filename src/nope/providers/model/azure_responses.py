from __future__ import annotations

import asyncio
import http.client
import ipaddress
import json
import socket
import ssl
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Protocol, cast
from urllib.parse import urlsplit

import certifi

from nope.providers.model.azure import AzureTransportFailure, AzureTransportResponse

ReasoningEffort = Literal["none", "low", "medium", "high", "xhigh", "max"]


@dataclass(frozen=True, slots=True)
class JsonPostResponse:
    status_code: int
    payload: object
    peer_ip: str


class JsonPostClient(Protocol):
    def post(
        self,
        *,
        url: str,
        api_key: str,
        body: dict[str, object],
        admitted_ips: frozenset[str],
    ) -> JsonPostResponse: ...


class PinnedHttpsJsonClient:
    """One-shot HTTPS JSON client pinned to a pre-admitted public IP.

    It never follows redirects or retries. TLS still validates the endpoint hostname,
    while the TCP connection uses an address selected from the admitted DNS set.
    """

    def __init__(
        self,
        *,
        timeout_seconds: float = 30.0,
        maximum_response_bytes: int = 2_000_000,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if maximum_response_bytes <= 0:
            raise ValueError("maximum_response_bytes must be positive")
        self._timeout_seconds = timeout_seconds
        self._maximum_response_bytes = maximum_response_bytes

    def post(
        self,
        *,
        url: str,
        api_key: str,
        body: dict[str, object],
        admitted_ips: frozenset[str],
    ) -> JsonPostResponse:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        if parsed.scheme != "https" or hostname is None:
            raise AzureTransportFailure("Azure Responses endpoint must be HTTPS")
        if parsed.username is not None or parsed.password is not None:
            raise AzureTransportFailure("credential-bearing Azure endpoints are forbidden")
        if not api_key.strip():
            raise AzureTransportFailure("Azure API key is empty")
        if not admitted_ips:
            raise AzureTransportFailure("Azure endpoint has no admitted IP addresses")

        peer_target = min(
            admitted_ips,
            key=lambda value: (ipaddress.ip_address(value).version, value),
        )
        port = parsed.port or 443
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Content-Length": str(len(encoded)),
            "Host": hostname if port == 443 else f"{hostname}:{port}",
            "api-key": api_key,
        }

        connection = http.client.HTTPConnection(hostname, port, timeout=self._timeout_seconds)
        raw_socket: socket.socket | None = None
        try:
            raw_socket = socket.create_connection(
                (peer_target, port),
                timeout=self._timeout_seconds,
            )
            tls_socket = ssl.create_default_context(cafile=certifi.where()).wrap_socket(
                raw_socket,
                server_hostname=hostname,
            )
            raw_socket = None
            connection.sock = tls_socket
            peer_ip = str(tls_socket.getpeername()[0])
            connection.request("POST", path, body=encoded, headers=headers)
            response = connection.getresponse()
            response_bytes = response.read(self._maximum_response_bytes + 1)
            if len(response_bytes) > self._maximum_response_bytes:
                raise AzureTransportFailure("Azure response exceeded the configured byte limit")
            if response.status != 200:
                raise AzureTransportFailure(
                    f"Azure response returned HTTP {response.status}: "
                    f"{_sanitized_error_detail(response_bytes)}"
                )
            try:
                payload = json.loads(response_bytes)
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise AzureTransportFailure("Azure response was not valid JSON") from error
            return JsonPostResponse(
                status_code=response.status,
                payload=payload,
                peer_ip=peer_ip,
            )
        except AzureTransportFailure:
            raise
        except (OSError, ssl.SSLError, http.client.HTTPException) as error:
            raise AzureTransportFailure("Azure HTTPS request failed") from error
        finally:
            if raw_socket is not None:
                raw_socket.close()
            connection.close()


def _sanitized_error_detail(response_bytes: bytes) -> str:
    """Return only provider error metadata, never echoed request or secret data."""

    try:
        payload = json.loads(response_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return "non-JSON provider error"
    if not isinstance(payload, dict) or not isinstance(payload.get("error"), dict):
        return "unstructured provider error"
    error = payload["error"]
    parts = [
        str(error.get(key, "")).replace("\n", " ")[:1_000]
        for key in ("code", "param", "message")
        if error.get(key)
    ]
    return " | ".join(parts) or "provider error without metadata"


class AzureResponsesTransport:
    """Azure OpenAI-compatible Responses API transport with structured output."""

    def __init__(
        self,
        *,
        api_key: str,
        reasoning_effort: ReasoningEffort = "none",
        input_cost_per_million_usd: Decimal = Decimal(0),
        output_cost_per_million_usd: Decimal = Decimal(0),
        maximum_output_tokens: int = 1_000,
        client: JsonPostClient | None = None,
    ) -> None:
        if not api_key.strip():
            raise ValueError("api_key must not be empty")
        if reasoning_effort not in {"none", "low", "medium", "high", "xhigh", "max"}:
            raise ValueError("unsupported reasoning_effort")
        if input_cost_per_million_usd < 0 or output_cost_per_million_usd < 0:
            raise ValueError("model token prices must be non-negative")
        if maximum_output_tokens <= 0:
            raise ValueError("maximum_output_tokens must be positive")
        self._api_key = api_key
        self._reasoning_effort = reasoning_effort
        self._input_cost = input_cost_per_million_usd
        self._output_cost = output_cost_per_million_usd
        self._maximum_output_tokens = maximum_output_tokens
        self._client = client or PinnedHttpsJsonClient()

    async def complete_structured(
        self,
        *,
        endpoint_url: str,
        deployment: str,
        api_version: str,
        prompt: str,
        response_schema: dict[str, object],
        admitted_ips: frozenset[str],
    ) -> AzureTransportResponse:
        if not deployment.strip():
            raise AzureTransportFailure("Azure deployment must not be empty")
        if api_version not in {"", "v1"}:
            raise AzureTransportFailure("Azure Responses API supports only the v1 API surface")
        if not urlsplit(endpoint_url).path.rstrip("/").lower().endswith("/openai/v1/responses"):
            raise AzureTransportFailure("Azure endpoint must target /openai/v1/responses")

        request_body: dict[str, object] = {
            "model": deployment,
            "input": prompt,
            "max_output_tokens": self._maximum_output_tokens,
            "reasoning": {"effort": self._reasoning_effort},
            "store": False,
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "nope_structured_output",
                    "strict": True,
                    "schema": response_schema,
                }
            },
        }
        response = await asyncio.to_thread(
            self._client.post,
            url=endpoint_url,
            api_key=self._api_key,
            body=request_body,
            admitted_ips=admitted_ips,
        )
        if response.status_code != 200:
            raise AzureTransportFailure(
                f"Azure response returned unexpected HTTP {response.status_code}"
            )
        payload = _require_mapping(response.payload)
        _require_complete_response(payload)
        output_text = _extract_output_text(payload)
        try:
            structured_payload = json.loads(output_text)
        except json.JSONDecodeError as error:
            raise AzureTransportFailure("Azure structured output was not valid JSON") from error

        usage = _require_mapping(payload.get("usage", {}))
        input_tokens = _non_negative_int(usage.get("input_tokens", 0), "input_tokens")
        output_tokens = _non_negative_int(usage.get("output_tokens", 0), "output_tokens")
        estimated_cost = (
            Decimal(input_tokens) * self._input_cost + Decimal(output_tokens) * self._output_cost
        ) / Decimal(1_000_000)
        return AzureTransportResponse(
            payload=structured_payload,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_cost_usd=estimated_cost,
            peer_ip=response.peer_ip,
        )

    async def complete_web_search(
        self,
        *,
        endpoint_url: str,
        deployment: str,
        api_version: str,
        prompt: str,
        response_schema: dict[str, object],
        admitted_ips: frozenset[str],
    ) -> AzureTransportResponse:
        if api_version not in {"", "v1"} or not endpoint_url.rstrip("/").lower().endswith(
            "/openai/v1/responses"
        ):
            raise AzureTransportFailure("Azure web search requires the v1 Responses endpoint")
        request_body: dict[str, object] = {
            "model": deployment,
            "input": prompt,
            "tools": [{"type": "web_search"}],
            "tool_choice": "required",
            "max_output_tokens": self._maximum_output_tokens,
            "store": False,
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "nope_web_search",
                    "strict": True,
                    "schema": response_schema,
                }
            },
        }
        response = await asyncio.to_thread(
            self._client.post,
            url=endpoint_url,
            api_key=self._api_key,
            body=request_body,
            admitted_ips=admitted_ips,
        )
        payload = _require_mapping(response.payload)
        output_text = _extract_output_text(payload)
        try:
            structured_payload = json.loads(output_text)
        except json.JSONDecodeError as error:
            raise AzureTransportFailure("Azure web search output was not valid JSON") from error
        usage = _require_mapping(payload.get("usage", {}))
        input_tokens = _non_negative_int(usage.get("input_tokens", 0), "input_tokens")
        output_tokens = _non_negative_int(usage.get("output_tokens", 0), "output_tokens")
        estimated_cost = (
            Decimal(input_tokens) * self._input_cost + Decimal(output_tokens) * self._output_cost
        ) / Decimal(1_000_000)
        return AzureTransportResponse(
            payload=structured_payload,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_cost_usd=estimated_cost,
            peer_ip=response.peer_ip,
        )


def _require_mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise AzureTransportFailure("Azure response JSON has an invalid shape")
    return cast(dict[str, object], value)


def _require_complete_response(payload: dict[str, object]) -> None:
    if payload.get("status") != "incomplete":
        return
    details = payload.get("incomplete_details")
    reason = details.get("reason") if isinstance(details, dict) else None
    safe_reason = str(reason)[:200] if reason else "unknown"
    raise AzureTransportFailure(f"Azure response was incomplete: {safe_reason}")


def _extract_output_text(payload: dict[str, object]) -> str:
    direct = payload.get("output_text")
    if isinstance(direct, str) and direct:
        return direct
    output = payload.get("output")
    if not isinstance(output, list):
        raise AzureTransportFailure("Azure response did not contain model output")
    texts: list[str] = []
    for item in output:
        if not isinstance(item, dict):
            continue
        content = item.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if not isinstance(part, dict):
                continue
            text = part.get("text")
            if part.get("type") == "output_text" and isinstance(text, str):
                texts.append(text)
    if not texts:
        raise AzureTransportFailure("Azure response did not contain output text")
    return "".join(texts)


def _non_negative_int(value: object, field: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise AzureTransportFailure(f"Azure usage field {field} is invalid")
    return value
