#!/usr/bin/env python3
"""Interpret only the motion prompts supported by the procedural backend."""
from __future__ import annotations

import argparse
import json
import re
import sys

from errors import PipelineError, EXIT_PROMPT

PROMPTS = {
    "slow push in toward the center": {
        "prompt_id": "push_in",
        "direction": "in",
        "zoom_start": 1.0,
        "zoom_end": 1.15,
        "description": "Camera moves toward the centre; the image content expands.",
    },
    "slow pull back from the center": {
        "prompt_id": "pull_back",
        "direction": "out",
        "zoom_start": 1.15,
        "zoom_end": 1.0,
        "description": "Camera moves away from the centre; the image content shrinks.",
    },
}


def normalize_prompt(prompt: str | None) -> str:
    if prompt is None:
        return ""
    return re.sub(r"\s+", " ", prompt.strip().lower())


def interpret_prompt(prompt: str | None) -> dict:
    norm = normalize_prompt(prompt)
    if not norm:
        raise PipelineError("blank_prompt", "Prompt is blank; provide a supported motion prompt", EXIT_PROMPT)
    spec = PROMPTS.get(norm)
    if spec is None:
        raise PipelineError(
            "unsupported_prompt",
            f"Unsupported prompt: {prompt!r}. Supported prompts: {list(PROMPTS)}",
            EXIT_PROMPT,
            {"prompt": prompt, "supported": list(PROMPTS)},
        )
    out = dict(spec)
    out["prompt"] = norm
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True)
    args = ap.parse_args()
    try:
        spec = interpret_prompt(args.prompt)
    except PipelineError as exc:
        print(json.dumps(exc.as_dict(), indent=2), file=sys.stderr)
        return exc.exit_code
    print(json.dumps(spec, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
