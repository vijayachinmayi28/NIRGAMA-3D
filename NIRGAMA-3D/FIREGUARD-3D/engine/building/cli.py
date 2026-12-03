"""Command line: python -m engine.building [files...]  (default: buildings/*.json)."""
from __future__ import annotations

import sys
from pathlib import Path

from .loader import validate_file

ROOT = Path(__file__).resolve().parents[2]


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    files = [Path(a) for a in args] or sorted((ROOT / "buildings").glob("*.json"))
    if not files:
        print("No building files found.")
        return 1
    failed = False
    for f in files:
        rep = validate_file(f)
        status = "OK" if rep.ok else "INVALID"
        print(f"{f.name}: {status} ({len(rep.errors)} errors, {len(rep.warnings)} warnings)")
        for issue in rep.issues:
            print(f"  {issue}")
        failed = failed or not rep.ok
    return 1 if failed else 0
