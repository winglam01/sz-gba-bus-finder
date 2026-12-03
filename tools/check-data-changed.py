#!/usr/bin/env python3
"""Has the timetable actually changed since the last commit?

The refresh workflow rebuilds the dataset on a schedule.  Most weeks the
sources have not moved, so the rebuilt payload is identical to the committed
one apart from `meta.generated` (the build timestamp).  This script compares
the two while ignoring that stamp and exits:

    0 - the data is unchanged, nothing to commit
    1 - the data changed, commit it
    2 - the comparison could not be made
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
PAYLOAD = REPO / "data" / "bus.json"
COMMITTED = "HEAD:data/bus.json"


def _committed() -> dict | None:
    proc = subprocess.run(
        ["git", "show", COMMITTED], cwd=REPO, capture_output=True
    )
    if proc.returncode != 0:
        return None
    try:
        return json.loads(proc.stdout.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None


def main() -> int:
    try:
        new = json.loads(PAYLOAD.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot read {PAYLOAD}: {exc}", file=sys.stderr)
        return 2

    old = _committed()
    if old is None:
        print("no committed payload to compare against")
        return 1

    for payload in (old, new):
        meta = payload.get("meta")
        if isinstance(meta, dict):
            meta.pop("generated", None)

    if old == new:
        print("data unchanged")
        return 0

    print("data changed")
    return 1


if __name__ == "__main__":
    sys.exit(main())
