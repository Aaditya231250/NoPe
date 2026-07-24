"""Safety boundaries shared by adapters."""

from nope.security.network_guard import (
    DestinationAdmission,
    DestinationResolutionError,
    HostResolver,
    SystemHostResolver,
    UnsafeDestinationError,
    admit_destination,
    admit_redirect_chain,
    revalidate_connection,
    validate_destination_url,
)

__all__ = [
    "DestinationAdmission",
    "DestinationResolutionError",
    "HostResolver",
    "SystemHostResolver",
    "UnsafeDestinationError",
    "admit_destination",
    "admit_redirect_chain",
    "revalidate_connection",
    "validate_destination_url",
]
