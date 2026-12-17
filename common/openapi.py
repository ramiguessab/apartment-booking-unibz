"""Merge the OpenAPI documents of the apartments and bookings services."""

from __future__ import annotations

from copy import deepcopy
from typing import Any


def merge_openapi(
    apartments: dict[str, Any], bookings: dict[str, Any]
) -> dict[str, Any]:
    """Combine two OpenAPI documents into the public gateway contract.

    The apartments document provides the base metadata, tags, and system
    routes. Paths and component schemas from the bookings document are added
    when absent; identical duplicates are tolerated and divergent duplicates
    raise ``ValueError`` so the committed contract cannot silently drift.
    """

    merged = deepcopy(apartments)

    for path, path_item in bookings.get("paths", {}).items():
        if path in merged["paths"]:
            if merged["paths"][path] != path_item:
                raise ValueError(
                    f"Conflicting OpenAPI path definitions for {path}"
                )
            continue
        merged["paths"][path] = deepcopy(path_item)

    schemas = merged.setdefault("components", {}).setdefault("schemas", {})
    for name, schema in bookings.get("components", {}).get("schemas", {}).items():
        if name in schemas:
            if schemas[name] != schema:
                raise ValueError(
                    f"Conflicting OpenAPI schema definitions for {name}"
                )
            continue
        schemas[name] = deepcopy(schema)

    return merged
