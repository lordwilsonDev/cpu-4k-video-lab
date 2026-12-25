#!/usr/bin/env python3
"""Measured pipeline: validate, generate, encode, mux, verify, write manifest."""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from common import (
    WIDTH, HEIGHT, FPS, FRAMES, DURATION_SECONDS, MEMORY_LIMIT_BYTES,
    PIPELINE_VERSION, MODE_LABEL, REMOTE_SERVICES,
    sha256_file, now_iso, write_json, ffmpeg_version_line, ffmpeg_has_encoder,
    expected_raw_bytes,
)
from errors import (
    PipelineError, EXIT_INPUT, EXIT_PROMPT, EXIT_OUTPUT, EXIT_TOOL,
    EXIT_VERIFY, EXIT_INTERRUPTED, EXIT_MEMORY,
)
from validate_input import validate_source
from prompts import interpret_prompt, PROMPTS
from render import generate_frames, encode_ivf, mux_mp4
from verify import verify_video

STALE_FILES = ["manifest.json", "manifest.failed.json", "clip.mp4", "raw.yuv", "encoded.ivf"]


def _read(path: Path, default: str = "") -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return default


def _events(path: Path) -> dict:
    out = {}
    for line in _read(path).splitlines():
        parts = line.split()
        if len(parts) == 2:
            try:
                out[parts[0]] = int(parts[1])
            except ValueError:
                pass
    return out


def read_cgroup_memory() -> dict:
    cg = os.environ.get("CGROUP_DIR")
    if not cg:
        return {"enforced": False, "reason": "CGROUP_DIR not set; run through pipeline/cgroup_run.py"}
    p = Path(cg)
    if not p.exists():
        return {"enforced": False, "reason": f"cgroup path missing: {cg}"}
    peak_raw = _read(p / "memory.peak")
    max_raw = _read(p / "memory.max")
    swap_raw = _read(p / "memory.swap.max")
    try:
        peak = int(peak_raw)
    except ValueError:
        peak = None
    return {
        "enforced": True,
        "cgroup_version": "2",
        "cgroup_path": cg,
        "memory_max": max_raw,
        "memory_max_bytes": int(max_raw) if max_raw.isdigit() else None,
        "memory_swap_max": swap_raw,
        "memory_swap_max_bytes": int(swap_raw) if swap_raw.isdigit() else None,
        "memory_peak_bytes": peak,
        "memory_events": _events(p / "memory.events"),
        "memory_current_bytes": int(_read(p / "memory.current")) if _read(p / "memory.current").isdigit() else None,
        "memory_swap_current_bytes": int(_read(p / "memory.swap.current")) if _read(p / "memory.swap.current").isdigit() else None,
        "peak_strictly_below_limit": bool(peak is not None and peak < MEMORY_LIMIT_BYTES),
        "swap_disabled": swap_raw == "0",
    }


def _clean_intermediates(outdir: Path, keep: bool) -> None:
    if keep:
        return
    for name in ("raw.yuv", "encoded.ivf"):
        p = outdir / name
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass


def _runner_info() -> dict:
    return {
        "runner_os": os.environ.get("RUNNER_OS", platform.system()),
        "runner_name": os.environ.get("RUNNER_NAME", platform.node()),
        "runner_arch": os.environ.get("RUNNER_ARCH", platform.machine()),
        "github_sha": os.environ.get("GITHUB_SHA"),
        "github_run_id": os.environ.get("GITHUB_RUN_ID"),
        "github_workflow": os.environ.get("GITHUB_WORKFLOW"),
        "cpu_count": os.cpu_count(),
        "python": sys.version.split()[0],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--run-id", default=None)
    ap.add_argument("--preset", type=int, default=11)
    ap.add_argument("--crf", type=int, default=42)
    ap.add_argument("--gop", type=int, default=24)
    ap.add_argument("--svtav1-params", default="lp=2")
    ap.add_argument("--keep-intermediates", action="store_true")
    args = ap.parse_args()
    # An explicit empty string disables extra SVT-AV1 params.
    args.svtav1_params = (args.svtav1_params or "").strip() or None

    outdir = Path(args.outdir)
    # Stale success evidence must never survive a new attempt.
    try:
        outdir.mkdir(parents=True, exist_ok=True)
        for name in STALE_FILES:
            p = outdir / name
            if p.exists():
                p.unlink()
    except OSError as exc:
        print(json.dumps({"category": "output_error", "message": f"Cannot prepare output directory {outdir}: {exc}", "exit_code": EXIT_OUTPUT}, indent=2), file=sys.stderr)
        return EXIT_OUTPUT

    run_id = args.run_id or f"run-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    started_at = now_iso()
    t0 = time.monotonic()
    timings: dict[str, float] = {}
    source_info: dict | None = None
    prompt_spec: dict | None = None
    raw_sha256: str | None = None
    raw_hash_seconds: float | None = None
    verification: dict | None = None
    commands: dict = {}
    stage = "validation"
    raw_path = outdir / "raw.yuv"
    ivf_path = outdir / "encoded.ivf"
    mp4_path = outdir / "clip.mp4"

    def write_failure(exc: PipelineError) -> None:
        timings["total_seconds_to_verified"] = round(time.monotonic() - t0, 6)
        mem = read_cgroup_memory()
        failure = {
            "pipeline_version": PIPELINE_VERSION,
            "run_id": run_id,
            "generated_at": now_iso(),
            "status": "fail",
            "stage": stage,
            "error": exc.as_dict(),
            "source": source_info,
            "prompt": prompt_spec or {"input": args.prompt},
            "mode_label": MODE_LABEL,
            "timings": timings,
            "memory": mem,
            "commands": commands,
            "runner": _runner_info(),
        }
        if verification is not None:
            failure["verification"] = verification
        write_json(outdir / "manifest.failed.json", failure)
        _clean_intermediates(outdir, args.keep_intermediates)
        print(json.dumps(failure, indent=2), file=sys.stderr)

    try:
        # 1. Input contract
        t = time.monotonic()
        source_info = validate_source(args.source)
        timings["validation_seconds"] = round(time.monotonic() - t, 6)

        # 2. Prompt contract
        t = time.monotonic()
        prompt_spec = interpret_prompt(args.prompt)
        timings["prompt_seconds"] = round(time.monotonic() - t, 6)

        if not ffmpeg_has_encoder("libsvtav1"):
            raise PipelineError("encoder_missing", "libsvtav1 encoder is not available in ffmpeg", EXIT_TOOL)

        # 3. Generation: 240 4K frames streamed to a raw yuv420p buffer file.
        stage = "generation"
        t = time.monotonic()
        commands["generation"] = generate_frames(args.source, prompt_spec, raw_path)
        timings["generation_seconds"] = round(time.monotonic() - t, 6)

        # Record the exact raw frame stream, so encoder variants can prove they used identical input.
        t = time.monotonic()
        raw_sha256 = sha256_file(raw_path)
        raw_hash_seconds = round(time.monotonic() - t, 6)
        timings["raw_hash_seconds"] = raw_hash_seconds

        # 4. Encode: SVT-AV1 to IVF.
        stage = "encode"
        t = time.monotonic()
        commands["encode"] = encode_ivf(raw_path, ivf_path, args.preset, args.crf, args.gop, args.svtav1_params)
        timings["encode_seconds"] = round(time.monotonic() - t, 6)

        # 5. Mux: copy the AV1 stream into a silent, fast-start MP4.
        stage = "mux"
        t = time.monotonic()
        commands["mux"] = mux_mp4(ivf_path, mp4_path, f"{run_id} {prompt_spec['prompt']} [{MODE_LABEL}]")
        timings["mux_seconds"] = round(time.monotonic() - t, 6)

        # 6. Verification: full decode, metadata, frame count, silence, motion.
        stage = "verification"
        t = time.monotonic()
        verification = verify_video(
            mp4_path,
            expected_width=WIDTH,
            expected_height=HEIGHT,
            expected_fps=FPS,
            expected_frames=FRAMES,
            expected_duration=DURATION_SECONDS,
            direction=prompt_spec["direction"],
        )
        timings["verification_seconds"] = round(time.monotonic() - t, 6)
        if not verification["ok"]:
            cats = ", ".join(x["category"] for x in verification["failures"])
            raise PipelineError(
                "verification_failed",
                f"Output verification failed: {cats}",
                EXIT_VERIFY,
                {"verification": verification},
            )

        timings["total_seconds_to_verified"] = round(time.monotonic() - t0, 6)
        memory = read_cgroup_memory()
        clip_info = {
            "filename": "clip.mp4",
            "path": "clip.mp4",
            "sha256": sha256_file(mp4_path),
            "bytes": mp4_path.stat().st_size,
            "width": WIDTH,
            "height": HEIGHT,
            "fps": FPS,
            "decoded_frames": FRAMES,
            "duration_seconds": DURATION_SECONDS,
            "silent": True,
            "codec": "AV1",
        }
        manifest = {
            "pipeline_version": PIPELINE_VERSION,
            "run_id": run_id,
            "generated_at": now_iso(),
            "status": "pass",
            "mode_label": MODE_LABEL,
            "generation_resolution": {"width": WIDTH, "height": HEIGHT},
            "export_resolution": {"width": WIDTH, "height": HEIGHT},
            "cpu_only": True,
            "remote_services": REMOTE_SERVICES,
            "source": source_info,
            "prompt": {
                "input": args.prompt,
                "normalized": prompt_spec["prompt"],
                "prompt_id": prompt_spec["prompt_id"],
                "direction": prompt_spec["direction"],
                "zoom_start": prompt_spec["zoom_start"],
                "zoom_end": prompt_spec["zoom_end"],
                "description": prompt_spec["description"],
                "supported_prompts": list(PROMPTS),
            },
            "encoder": {
                "name": "SVT-AV1 via ffmpeg libsvtav1",
                "ffmpeg_version": ffmpeg_version_line(),
                "preset": args.preset,
                "crf": args.crf,
                "gop": args.gop,
                "svtav1_params": args.svtav1_params,
                "intermediate": "IVF (AV1)",
                "container": "MP4",
                "handoff_baseline": "The referenced SVT-AV1 handoff and run 51711037245 were absent from the workspace; deterministic SVT-AV1 regression is recorded separately in regression.json.",
            },
            "raw": {
                "sha256": raw_sha256,
                "bytes": expected_raw_bytes(),
                "hash_seconds": raw_hash_seconds,
            },
            "clip": clip_info,
            "timings": timings,
            "render_speed": {
                "generation_fps": round(FRAMES / timings["generation_seconds"], 4),
                "encode_fps": round(FRAMES / timings["encode_seconds"], 4),
                "mux_fps": round(FRAMES / timings["mux_seconds"], 4),
                "end_to_end_fps": round(FRAMES / timings["total_seconds_to_verified"], 4),
            },
            "verification": verification,
            "memory": memory,
            "commands": commands,
            "runner": _runner_info(),
        }
        write_json(outdir / "manifest.json", manifest)
        write_json(outdir / "verification.json", verification)
        write_json(outdir / "timings.json", timings)
        _clean_intermediates(outdir, args.keep_intermediates)
        print(json.dumps(manifest, indent=2))
        return 0

    except KeyboardInterrupt:
        exc = PipelineError("interrupted", "Run was interrupted before verification completed", EXIT_INTERRUPTED)
        write_failure(exc)
        return EXIT_INTERRUPTED
    except PipelineError as exc:
        write_failure(exc)
        return exc.exit_code
    except Exception as exc:
        pe = PipelineError("unexpected_error", f"{type(exc).__name__}: {exc}", EXIT_TOOL)
        write_failure(pe)
        return EXIT_TOOL


if __name__ == "__main__":
    raise SystemExit(main())
