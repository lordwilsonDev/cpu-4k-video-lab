#!/usr/bin/env python3
"""Confirm committed source images match assets/manifest.json dimensions and hashes."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image

from common import sha256_file

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    manifest = json.loads((ROOT / "assets" / "manifest.json").read_text())
    ok = True
    for name, expected in manifest.items():
        path = ROOT / expected["path"]
        if not path.exists():
            print(f"MISSING {name}", file=sys.stderr)
            ok = False
            continue
        with Image.open(path) as im:
            im.load()
            dims = im.size
        actual = {
            "width": dims[0],
            "height": dims[1],
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
        for key in ("width", "height", "bytes", "sha256"):
            if actual[key] != expected[key]:
                print(f"MISMATCH {name}.{key}: actual={actual[key]} expected={expected[key]}", file=sys.stderr)
                ok = False
        if ok:
            print(f"OK {name} {actual['width']}x{actual['height']} {actual['bytes']} bytes sha256={actual['sha256']}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
