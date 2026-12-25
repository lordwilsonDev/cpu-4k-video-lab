#!/usr/bin/env python3
"""Validate an approved 4K source image by content, dimensions and hash."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image

from common import WIDTH, HEIGHT, sha256_file
from errors import PipelineError, EXIT_INPUT

VALID_EXTENSIONS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}


def validate_source(path: str | Path) -> dict:
    p = Path(path)
    if not p.exists():
        raise PipelineError("missing_file", f"Input image does not exist: {p}", EXIT_INPUT)
    if not p.is_file():
        raise PipelineError("not_a_file", f"Input image is not a regular file: {p}", EXIT_INPUT)

    ext = p.suffix.lower()
    if ext not in VALID_EXTENSIONS:
        raise PipelineError(
            "unsupported_extension",
            f"Input image extension must be .png, .jpg or .jpeg, got {ext!r}",
            EXIT_INPUT,
        )

    try:
        with Image.open(p) as im:
            actual_format = (im.format or "").upper()
            size = im.size
            mode = im.mode
            im.load()
            ext_format = VALID_EXTENSIONS[ext]
            if actual_format != ext_format:
                raise PipelineError(
                    "extension_mismatch",
                    f"File extension {ext!r} claims {ext_format}, but content is {actual_format or 'unknown'}",
                    EXIT_INPUT,
                    {"extension": ext, "detected_format": actual_format},
                )
    except PipelineError:
        raise
    except Exception as exc:
        raise PipelineError(
            "truncated_or_invalid_image",
            f"Image could not be fully decoded: {type(exc).__name__}: {exc}",
            EXIT_INPUT,
            {"path": str(p)},
        ) from exc

    w, h = size
    if (w, h) == (HEIGHT, WIDTH):
        raise PipelineError(
            "portrait_4k",
            f"Portrait 4K images are not supported: got {w}x{h}, need landscape {WIDTH}x{HEIGHT}",
            EXIT_INPUT,
            {"width": w, "height": h},
        )
    if w * h < WIDTH * HEIGHT:
        raise PipelineError(
            "below_required_resolution",
            f"Image is below required 4K resolution: got {w}x{h}, need {WIDTH}x{HEIGHT}",
            EXIT_INPUT,
            {"width": w, "height": h},
        )
    if (w, h) != (WIDTH, HEIGHT):
        raise PipelineError(
            "wrong_dimensions",
            f"Image dimensions must be exactly {WIDTH}x{HEIGHT}, got {w}x{h}",
            EXIT_INPUT,
            {"width": w, "height": h},
        )

    return {
        "path": str(p),
        "sha256": sha256_file(p),
        "bytes": p.stat().st_size,
        "width": w,
        "height": h,
        "format": actual_format,
        "mode": mode,
        "extension": ext,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    args = ap.parse_args()
    try:
        info = validate_source(args.source)
    except PipelineError as exc:
        print(json.dumps(exc.as_dict(), indent=2), file=sys.stderr)
        return exc.exit_code
    print(json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
