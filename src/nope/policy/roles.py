from __future__ import annotations

import re

_ROLE_ALIASES: dict[str, str] = {
    "agent_engineer": "agent_engineering",
    "ai_agent_engineering": "agent_engineering",
    "applied_ai_engineering": "applied_ai",
    "backend_engineer": "backend",
    "backend_engineering": "backend",
    "distributed_system": "distributed_systems",
    "infrastructure_engineering": "infrastructure",
    "llm_engineering": "llm_systems",
    "machine_learning": "ml_systems",
    "machine_learning_engineering": "ml_systems",
    "ml_engineering": "ml_systems",
    "platform_engineering": "platform",
    "software_development": "software_engineering",
    "software_engineer": "software_engineering",
}


def canonical_role_family(value: str) -> str:
    """Map deterministic parser vocabulary onto the frozen role taxonomy."""

    normalized = re.sub(r"[^a-z0-9]+", "_", value.casefold()).strip("_")
    return _ROLE_ALIASES.get(normalized, normalized)
