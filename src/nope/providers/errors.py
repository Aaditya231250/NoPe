from __future__ import annotations


class GatewayError(RuntimeError):
    """Base class for typed, reportable provider failures."""


class GatewayCapabilityError(GatewayError):
    """Raised before provider use when the capability token is insufficient."""


class GatewayRequestError(GatewayError):
    """Raised when an immutable request invariant is invalid."""


class ModelOutputValidationError(GatewayError):
    """Raised when a provider response fails the requested Pydantic contract."""


class ProviderFailureError(GatewayError):
    """Raised for an explicitly reported provider/transport failure."""


class ProviderTimeoutError(GatewayError):
    """Raised when a bounded provider call exceeds its deadline."""


class FixtureNotFoundError(GatewayError):
    """Raised when an offline request has no deterministic fixture."""

