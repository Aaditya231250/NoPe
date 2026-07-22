from __future__ import annotations

import re
from collections.abc import Iterable

_ALIASES: dict[str, frozenset[str]] = {
    "canada": frozenset({"canada", "ca"}),
    "india": frozenset({"india", "in"}),
    "singapore": frozenset({"singapore", "sg"}),
    "united arab emirates": frozenset({"united arab emirates", "uae"}),
    "united kingdom": frozenset({"united kingdom", "uk", "great britain"}),
    "united states": frozenset({"united states", "united states of america", "usa", "us"}),
}


def canonical_country(country: str) -> str:
    normalized = _normalize(country)
    for canonical, aliases in _ALIASES.items():
        if normalized == canonical or normalized in aliases:
            return canonical
    return normalized


def countries_from_locations(
    locations: Iterable[str],
    *,
    policy_countries: Iterable[str],
) -> tuple[str, ...]:
    """Resolve countries conservatively from structured-ish location strings.

    Matching happens on comma/slash/parenthesis-delimited segments and known
    aliases. It intentionally does not infer a country from a city.
    """

    known = {canonical_country(country) for country in policy_countries}
    found: set[str] = set()
    for location in locations:
        segments = {_normalize(part) for part in re.split(r"[,/;|()]", location)}
        normalized_location = _normalize(location)
        for country in known:
            aliases = _ALIASES.get(country, frozenset({country})) | frozenset({country})
            if any(alias in segments for alias in aliases):
                found.add(country)
                continue
            if any(
                len(alias) > 3
                and re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", normalized_location)
                for alias in aliases
            ):
                found.add(country)
    return tuple(sorted(found))


def is_remote_only(locations: Iterable[str]) -> bool:
    values = tuple(_normalize(location) for location in locations)
    return bool(values) and all(value in {"remote", "worldwide remote"} for value in values)


def _normalize(value: str) -> str:
    return " ".join(value.casefold().replace(".", "").split())
