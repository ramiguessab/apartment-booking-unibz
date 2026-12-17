#!/usr/bin/env python3
"""Export the merged FastAPI OpenAPI schema to documentation/openapi.json."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.openapi import merge_openapi  # noqa: E402
from services.apartments.app import (  # noqa: E402
    create_app as create_apartments_app,
)
from services.bookings.app import (  # noqa: E402
    create_app as create_bookings_app,
)

OUTPUT = ROOT / "documentation" / "openapi.json"


def merged_openapi() -> dict:
    return merge_openapi(
        create_apartments_app().openapi(),
        create_bookings_app().openapi(),
    )


def main() -> None:
    specification = merged_openapi()
    OUTPUT.write_text(
        json.dumps(specification, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()
