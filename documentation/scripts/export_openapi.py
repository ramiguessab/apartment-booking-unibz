#!/usr/bin/env python3
"""Export the FastAPI OpenAPI schema to documentation/openapi.json."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from apartment_booking.web import create_app  # noqa: E402

OUTPUT = ROOT / "documentation" / "openapi.json"


def main() -> None:
    specification = create_app().openapi()
    OUTPUT.write_text(
        json.dumps(specification, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()
