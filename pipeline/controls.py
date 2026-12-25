#!/usr/bin/env python3
"""Negative controls and a small intact AV1 control to run before each trial."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image

from common import WIDTH, HEIGHT, FPS, now_iso, write_json, sha256_file, ffmpeg_has_encoder
from errors import PipelineError
from validate_input import validate_source
from prompts import interpret_prompt
from verify import verify_video

ROOT = Path(__file__).resolve().parents[1]
SOURCE_A = ROOT / "assets" / "source_a.png"


def _capture_error(fn) -> dict:
    try:
        out = fn()
        return {"ok": True, "result": out}
    except PipelineError as exc:
        return {"ok": False, **exc.as_dict()}


def _make_clip(
    dest: Path,
    frames: int,
    fps: int = FPS,
    width: int = 640,
    height: int = 360,
    z0: float = 1.0,
    z1: float = 1.15,
    static: bool = False,
) -> None:
    if static:
        vf = f"scale={width}:{height},format=yuv420p"
    else:
        zoom = f"{z0}+({z1}-{z0})*on/{frames - 1}"
        vf = (
            f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d=1:s={width}x{height}:fps={fps},format=yuv420p"
        )
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-loop", "1", "-framerate", str(fps), "-i", str(SOURCE_A),
        "-frames:v", str(frames), "-vf", vf,
        "-c:v", "libsvtav1", "-preset", "12", "-crf", "50", "-g", "24",
        "-an", "-movflags", "+faststart", str(dest),
    ]
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"control clip generation failed: {r.stderr[-500:]}")
    if not dest.exists() or dest.stat().st_size == 0:
        raise RuntimeError(f"control clip was not created: {dest}")


def run_controls(outdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    fixtures = outdir / "fixtures"
    fixtures.mkdir(exist_ok=True)
    cases: list[dict] = []

    def add(case_id: str, group: str, expected: str, pass_condition: bool, actual: dict,
            first_failing_component: str, evidence: dict | None = None) -> None:
        cases.append({
            "id": case_id,
            "group": group,
            "expected": expected,
            "actual": actual,
            "pass": bool(pass_condition),
            "first_failing_component": first_failing_component,
            "evidence": evidence or {},
        })

    missing = fixtures / "does-not-exist.png"
    actual = _capture_error(lambda: validate_source(missing))
    add("input_missing_file", "input", "reject:missing_file",
        (not actual["ok"]) and actual.get("category") == "missing_file", actual, "validate_input")

    trunc = fixtures / "truncated.png"
    trunc.write_bytes(SOURCE_A.read_bytes()[:5000])
    actual = _capture_error(lambda: validate_source(trunc))
    add("input_truncated_image", "input", "reject:truncated_or_invalid_image",
        (not actual["ok"]) and actual.get("category") == "truncated_or_invalid_image", actual, "validate_input")

    misleading = fixtures / "misleading.jpg"
    shutil.copyfile(SOURCE_A, misleading)
    actual = _capture_error(lambda: validate_source(misleading))
    add("input_misleading_extension", "input", "reject:extension_mismatch",
        (not actual["ok"]) and actual.get("category") == "extension_mismatch", actual, "validate_input")

    unicode_name = fixtures / "café 4K source.png"
    shutil.copyfile(SOURCE_A, unicode_name)
    actual = _capture_error(lambda: validate_source(unicode_name))
    add("input_spaces_unicode_filename", "input", "accept:same_hash_3840x2160",
        actual["ok"] and actual["result"]["width"] == WIDTH and actual["result"]["height"] == HEIGHT
        and actual["result"]["sha256"] == sha256_file(SOURCE_A),
        actual, "none")

    portrait = fixtures / "portrait_4k.png"
    Image.new("RGB", (HEIGHT, WIDTH), (180, 180, 180)).save(portrait)
    actual = _capture_error(lambda: validate_source(portrait))
    add("input_portrait_4k", "input", "reject:portrait_4k",
        (not actual["ok"]) and actual.get("category") == "portrait_4k", actual, "validate_input")

    small = fixtures / "below_4k.png"
    Image.new("RGB", (1920, 1080), (180, 180, 180)).save(small)
    actual = _capture_error(lambda: validate_source(small))
    add("input_below_4k", "input", "reject:below_required_resolution",
        (not actual["ok"]) and actual.get("category") == "below_required_resolution", actual, "validate_input")

    actual = _capture_error(lambda: interpret_prompt("   "))
    add("prompt_blank", "prompt", "reject:blank_prompt",
        (not actual["ok"]) and actual.get("category") == "blank_prompt", actual, "prompts")

    actual = _capture_error(lambda: interpret_prompt("make it dance and spin"))
    add("prompt_unsupported", "prompt", "reject:unsupported_prompt",
        (not actual["ok"]) and actual.get("category") == "unsupported_prompt", actual, "prompts")

    p_in = interpret_prompt("slow push in toward the center")
    p_out = interpret_prompt("slow pull back from the center")
    actual = {"ok": True, "push_in": p_in, "pull_back": p_out,
              "distinct": p_in["direction"] != p_out["direction"] and p_in["zoom_start"] < p_in["zoom_end"] and p_out["zoom_start"] > p_out["zoom_end"]}
    add("prompt_supported_pair", "prompt", "accept:two_distinct_directions_on_same_input",
        actual["distinct"], actual, "none")

    if not ffmpeg_has_encoder("libsvtav1"):
        raise RuntimeError("libsvtav1 is required for video controls and is not available")

    intact = fixtures / "intact_640x360_48f_push.mp4"
    _make_clip(intact, frames=48, fps=24, width=640, height=360, z0=1.0, z1=1.15)
    res = verify_video(intact, 640, 360, 24, 48, 2.0, "in")
    add("video_intact_control", "video", "accept:small_intact_av1_clip",
        res["ok"], {"ok": res["ok"], "failures": res["failures"], "observed": res["observed"]}, "none")

    bad_res = fixtures / "bad_320x180.mp4"
    _make_clip(bad_res, frames=48, fps=24, width=320, height=180)
    res = verify_video(bad_res, 640, 360, 24, 48, 2.0, "in")
    cats = [f["category"] for f in res["failures"]]
    add("video_wrong_resolution", "video", "reject:resolution_mismatch",
        (not res["ok"]) and "resolution_mismatch" in cats,
        {"ok": res["ok"], "failure_categories": cats, "observed": res["observed"]}, "verifier")

    bad_count = fixtures / "bad_239_frames.mp4"
    _make_clip(bad_count, frames=239, fps=24, width=640, height=360)
    res = verify_video(bad_count, 640, 360, 24, 240, 10.0, "in")
    cats = [f["category"] for f in res["failures"]]
    add("video_239_frames", "video", "reject:frame_count_mismatch",
        (not res["ok"]) and "frame_count_mismatch" in cats,
        {"ok": res["ok"], "failure_categories": cats, "observed": res["observed"]}, "verifier")

    bad_fps = fixtures / "bad_25fps.mp4"
    _make_clip(bad_fps, frames=240, fps=25, width=640, height=360)
    res = verify_video(bad_fps, 640, 360, 24, 240, 10.0, "in")
    cats = [f["category"] for f in res["failures"]]
    add("video_wrong_fps", "video", "reject:fps_mismatch",
        (not res["ok"]) and "fps_mismatch" in cats,
        {"ok": res["ok"], "failure_categories": cats, "observed": res["observed"]}, "verifier")

    trunc_clip = fixtures / "bad_truncated.mp4"
    _make_clip(trunc_clip, frames=48, fps=24, width=640, height=360)
    data = trunc_clip.read_bytes()
    trunc_clip.write_bytes(data[: max(1, int(len(data) * 0.55))])
    res = verify_video(trunc_clip, 640, 360, 24, 48, 2.0, "in")
    cats = [f["category"] for f in res["failures"]]
    add("video_truncated_output", "video", "reject:decode_or_frame_count",
        (not res["ok"]) and any(c in cats for c in ("decode_error", "frame_count_mismatch", "decoded_hash_count_mismatch")),
        {"ok": res["ok"], "failure_categories": cats, "observed": res["observed"]}, "verifier")

    still = fixtures / "bad_repeated_still.mp4"
    _make_clip(still, frames=48, fps=24, width=640, height=360, static=True)
    res = verify_video(still, 640, 360, 24, 48, 2.0, "in")
    cats = [f["category"] for f in res["failures"]]
    add("video_repeated_still_frames", "video", "reject:motion_missing",
        (not res["ok"]) and "motion_missing" in cats,
        {"ok": res["ok"], "failure_categories": cats, "observed": res["observed"]}, "verifier")

    summary = {
        "started_at": now_iso(),
        "finished_at": now_iso(),
        "all_pass": all(c["pass"] for c in cases),
        "case_count": len(cases),
        "cases": cases,
    }
    write_json(outdir / "results.json", summary)
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args()
    try:
        summary = run_controls(Path(args.outdir))
    except Exception as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, indent=2), file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2))
    return 0 if summary["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
