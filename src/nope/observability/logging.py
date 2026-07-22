from __future__ import annotations

import logging
import sys
from collections.abc import MutableMapping
from typing import Any

import structlog

from nope.observability.redaction import redact_mapping


def redact_event(
    _logger: object,
    _method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    redacted = redact_mapping(event_dict)
    if not isinstance(redacted, dict):
        raise TypeError("structured log event must remain a mapping")
    event_dict.clear()
    event_dict.update(redacted)
    return event_dict


def configure_structured_logging(*, level: int = logging.INFO) -> None:
    """Configure deterministic JSON logs with redaction before rendering."""

    logging.basicConfig(stream=sys.stderr, level=level, format="%(message)s", force=True)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            redact_event,
            structlog.processors.JSONRenderer(sort_keys=True),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=True,
    )

