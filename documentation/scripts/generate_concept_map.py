#!/usr/bin/env python3
"""Generate the apartment-booking domain concept map with Graphviz.

The script is intentionally dependency-free (Python standard library only).
It writes the DOT source next to the rendered images so the diagram can be
reviewed, diffed, and regenerated later.

Usage:
    uv run python documentation/scripts/generate_concept_map.py
    uv run python documentation/scripts/generate_concept_map.py --out-dir /tmp/map
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT_DIR = REPO_ROOT / "documentation"

# Concepts are nouns. ``fill`` and ``border`` keep the visual vocabulary stable
# when the map is regenerated or extended.
CONCEPTS: dict[str, dict[str, str]] = {
    "User": {"fill": "#DCE9F7", "border": "#3B6EA5"},
    "Apartment": {"fill": "#D7EFE6", "border": "#2E7D64"},
    "Booking": {"fill": "#FBE7C6", "border": "#B7791F"},
    "DateRange": {
        "label": "Date Range",
        "fill": "#E8E1F5",
        "border": "#6B4FA0",
    },
    "Address": {"fill": "#EDEDED", "border": "#6B7280"},
}

# (source, target, arrow label)
RELATIONSHIPS: list[tuple[str, str, str]] = [
    ("User", "Apartment", "manages"),
    ("User", "Booking", "creates"),
    ("Booking", "Apartment", "reserves"),
    ("Booking", "DateRange", "covers"),
    ("Apartment", "DateRange", "is available during"),
    ("Apartment", "Address", "is located at"),
]

GRAPH_ATTRS = {
    "rankdir": "TB",
    "bgcolor": "#F7F3EA",
    "pad": "0.55",
    "nodesep": "0.75",
    "ranksep": "0.95",
    "splines": "true",
    "dpi": "200",
    "fontname": "DejaVu Sans",
    "labelloc": "t",
    "labeljust": "l",
}

NODE_ATTRS = {
    "shape": "box",
    "style": '"rounded,filled"',
    "fontname": "DejaVu Sans",
    "fontsize": "20",
    "fontcolor": "#1F2933",
    "penwidth": "2.2",
    "margin": '"0.32,0.24"',
}

EDGE_ATTRS = {
    "fontname": "DejaVu Sans",
    "fontsize": "13",
    "color": "#52606D",
    "fontcolor": "#3E4C59",
    "penwidth": "1.8",
    "arrowsize": "0.8",
}

TITLE_HTML = """<
  <TABLE BORDER="0" CELLBORDER="0" CELLSPACING="0" CELLPADDING="0">
    <TR><TD ALIGN="LEFT"><FONT POINT-SIZE="32" COLOR="#1F2933"><B>Apartment Booking</B></FONT></TD></TR>
    <TR><TD ALIGN="LEFT"><FONT POINT-SIZE="17" COLOR="#52606D">Domain concept map  ·  concepts are nouns, arrow labels are relationships</FONT></TD></TR>
    <TR><TD ALIGN="LEFT" HEIGHT="26"><FONT POINT-SIZE="13" COLOR="#8A5A12">Business rule: two active bookings for the same apartment must not overlap.</FONT></TD></TR>
  </TABLE>
>"""


def quote(value: str) -> str:
    """Quote a DOT attribute value."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def build_dot() -> str:
    lines = ["digraph domain_concept_map {"]

    attrs = {
        **GRAPH_ATTRS,
        "label": TITLE_HTML,
    }
    lines.append("  graph [")
    for key, value in attrs.items():
        rendered = value if value.startswith("<") else quote(value)
        lines.append(f"    {key}={rendered}")
    lines.append("  ];")

    lines.append("  node [")
    for key, value in NODE_ATTRS.items():
        rendered = value if value.startswith('"') else quote(value)
        lines.append(f"    {key}={rendered}")
    lines.append("  ];")

    lines.append("  edge [")
    for key, value in EDGE_ATTRS.items():
        lines.append(f"    {key}={quote(value)}")
    lines.append("  ];")
    lines.append("")

    for name, style in CONCEPTS.items():
        label = style.get("label", name)
        lines.append(
            f"  {name} ["
            f"label={quote(label)}, "
            f"fillcolor={quote(style['fill'])}, "
            f"color={quote(style['border'])}"
            "];"
        )

    lines.append("")
    for source, target, label in RELATIONSHIPS:
        lines.append(f"  {source} -> {target} [label={quote(label)}];")

    lines.append("}")
    return "\n".join(lines) + "\n"


def render(dot_source: Path, out_dir: Path) -> list[Path]:
    dot = shutil.which("dot")
    if dot is None:
        raise SystemExit(
            "Graphviz 'dot' was not found on PATH. Install Graphviz and retry.\n"
            "  Debian/Ubuntu: sudo apt install graphviz\n"
            "  macOS:         brew install graphviz"
        )

    outputs: list[Path] = []
    for extension, extra_args in (
        ("png", ["-Gdpi=200"]),
        ("svg", []),
    ):
        target = out_dir / f"domain-concept-map.{extension}"
        subprocess.run(
            [dot, *extra_args, f"-T{extension}", str(dot_source), "-o", str(target)],
            check=True,
        )
        outputs.append(target)
    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help=f"Directory for generated files (default: {DEFAULT_OUT_DIR})",
    )
    args = parser.parse_args()

    out_dir: Path = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    dot_source = out_dir / "domain-concept-map.dot"
    dot_source.write_text(build_dot(), encoding="utf-8")

    print(f"Wrote {dot_source}")
    for output in render(dot_source, out_dir):
        print(f"Wrote {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
