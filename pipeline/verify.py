#!/usr/bin/env python3
"""Full decode, metadata, frame-count and motion-direction verifier."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image

from common import WIDTH, HEIGHT, FPS, FRAMES, DURATION_SECONDS, sha256_file
from errors import EXIT_VERIFY


def _capture(cmd: list[str], timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)


def _fraction(text: str | None) -> float | None:
    if not text:
        return None
    try:
        return float(Fraction(text))
    except Exception:
        try:
            return float(text)
        except Exception:
            return None


def _extract_samples(video: str, indices: list[int], width: int, height: int, outdir: Path) -> list[Path]:
    select = "+".join(f"eq(n,{i})" for i in indices)
    sample_w = min(960, width)
    sample_h = int(round(sample_w * height / width))
    vf = f"select='{select}',scale={sample_w}:{sample_h}"
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", video,
        "-vf", vf, "-vsync", "0", str(outdir / "sample_%02d.png"),
    ]
    r = _capture(cmd)
    if r.returncode != 0:
        return []
    return sorted(outdir.glob("sample_*.png"))


def _ring_radii(paths: list[Path]) -> list[float | None]:
    radii: list[float | None] = []
    for p in paths:
        a = np.asarray(Image.open(p).convert("RGB"), dtype=np.int32)
        r, g, b = a[..., 0], a[..., 1], a[..., 2]
        mask = (g > 120) & (r < 130) & (b < 150) & ((g - r) > 50) & ((g - b) > 30)
        ys, xs = np.where(mask)
        if xs.size == 0:
            radii.append(None)
            continue
        cx = (a.shape[1] - 1) / 2.0
        cy = (a.shape[0] - 1) / 2.0
        d = np.sqrt((xs - cx) ** 2 + (ys - cy) ** 2)
        radii.append(round(float(np.median(d)), 3))
    return radii


def verify_video(
    path: str | Path,
    expected_width: int = WIDTH,
    expected_height: int = HEIGHT,
    expected_fps: float = FPS,
    expected_frames: int = FRAMES,
    expected_duration: float = DURATION_SECONDS,
    direction: str | None = None,
) -> dict:
    p = Path(path)
    failures: list[dict] = []
    checks: dict[str, bool] = {}
    observed: dict = {}

    def fail(category: str, message: str) -> None:
        failures.append({"category": category, "message": message})

    if not p.exists() or not p.is_file():
        fail("missing_output", f"Output video does not exist: {p}")
        return {"ok": False, "checks": checks, "failures": failures, "observed": observed}
    if p.stat().st_size == 0:
        fail("empty_output", "Output video is zero bytes")
        return {"ok": False, "checks": checks, "failures": failures, "observed": observed}

    observed["sha256"] = sha256_file(p)
    observed["bytes"] = p.stat().st_size

    probe_cmd = [
        "ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
        "-show_entries",
        "stream=index,codec_name,codec_type,width,height,r_frame_rate,avg_frame_rate,nb_read_frames,duration:format=duration,size,format_name",
        "-of", "json", str(p),
    ]
    try:
        pr = _capture(probe_cmd)
    except Exception as exc:
        fail("decode_error", f"ffprobe could not start: {exc}")
        return {"ok": False, "checks": checks, "failures": failures, "observed": observed}
    if pr.returncode != 0:
        fail("decode_error", f"ffprobe failed: {(pr.stderr or '').strip()[-500:]}")
        return {"ok": False, "checks": checks, "failures": failures, "observed": observed}
    try:
        meta = json.loads(pr.stdout)
    except Exception as exc:
        fail("decode_error", f"ffprobe returned invalid JSON: {exc}")
        return {"ok": False, "checks": checks, "failures": failures, "observed": observed}

    streams = meta.get("streams") or []
    if not streams:
        fail("missing_video_stream", "No video stream found")
        return {"ok": False, "checks": checks, "failures": failures, "observed": observed}
    s = streams[0]
    fmt = meta.get("format") or {}
    codec = s.get("codec_name")
    width = int(s.get("width") or 0)
    height = int(s.get("height") or 0)
    r_fps = _fraction(s.get("r_frame_rate"))
    avg_fps = _fraction(s.get("avg_frame_rate"))
    try:
        frames = int(s.get("nb_read_frames"))
    except Exception:
        frames = 0
    stream_duration = _fraction(s.get("duration"))
    format_duration = _fraction(fmt.get("duration"))
    duration = format_duration if format_duration is not None else stream_duration
    observed.update({
        "codec": codec,
        "width": width,
        "height": height,
        "r_frame_rate": r_fps,
        "avg_frame_rate": avg_fps,
        "frames": frames,
        "stream_duration": stream_duration,
        "format_duration": format_duration,
        "container": fmt.get("format_name"),
    })

    checks["codec_av1"] = codec == "av1"
    if not checks["codec_av1"]:
        fail("codec_mismatch", f"Expected AV1, got {codec!r}")
    checks["resolution"] = (width, height) == (expected_width, expected_height)
    if not checks["resolution"]:
        fail("resolution_mismatch", f"Expected {expected_width}x{expected_height}, got {width}x{height}")
    checks["frame_rate"] = (
        r_fps is not None and avg_fps is not None
        and abs(r_fps - expected_fps) <= 0.01 and abs(avg_fps - expected_fps) <= 0.01
    )
    if not checks["frame_rate"]:
        fail("fps_mismatch", f"Expected {expected_fps} fps, got r={r_fps}, avg={avg_fps}")
    checks["frame_count"] = frames == expected_frames
    if not checks["frame_count"]:
        fail("frame_count_mismatch", f"Expected {expected_frames} decoded frames, got {frames}")
    checks["duration"] = duration is not None and abs(duration - expected_duration) <= 0.02
    if not checks["duration"]:
        fail("duration_mismatch", f"Expected duration {expected_duration:.3f}s, got {duration}")
    if stream_duration is not None and abs(stream_duration - expected_duration) > 0.02:
        checks["duration"] = False
        fail("duration_mismatch", f"Stream duration {stream_duration:.3f}s is not {expected_duration:.3f}s")

    audio_cmd = ["ffprobe", "-v", "error", "-show_entries", "stream=index,codec_type", "-of", "json", str(p)]
    ar = _capture(audio_cmd)
    audio_streams = []
    if ar.returncode == 0:
        try:
            audio_streams = [x for x in json.loads(ar.stdout).get("streams", []) if x.get("codec_type") == "audio"]
        except Exception:
            audio_streams = []
    checks["silent"] = len(audio_streams) == 0
    if not checks["silent"]:
        fail("audio_stream_present", f"Found {len(audio_streams)} audio stream(s)")

    md5_cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(p), "-map", "0:v:0", "-f", "framemd5", "-"]
    try:
        mr = _capture(md5_cmd)
    except Exception as exc:
        fail("decode_error", f"Full decode could not start: {exc}")
        mr = None
    frame_hashes: list[str] = []
    if mr is not None:
        if mr.returncode != 0 or (mr.stderr or "").strip():
            fail("decode_error", f"Full decode failed: {(mr.stderr or '').strip()[-500:]}")
        else:
            for line in mr.stdout.splitlines():
                if line and not line.startswith("#"):
                    parts = line.split(",")
                    if len(parts) >= 6:
                        frame_hashes.append(parts[-1].strip())
    checks["full_decode"] = mr is not None and mr.returncode == 0 and not (mr.stderr or "").strip()
    observed["decoded_frame_hashes"] = len(frame_hashes)
    observed["unique_frame_hashes"] = len(set(frame_hashes))
    if len(frame_hashes) != expected_frames:
        checks["full_decode"] = False
        fail("decoded_hash_count_mismatch", f"Full decode produced {len(frame_hashes)} frame hashes, expected {expected_frames}")
    checks["motion_hashes"] = len(set(frame_hashes)) >= 2
    if not checks["motion_hashes"]:
        fail("motion_missing", "All decoded frames are identical; the clip is static")

    sample_w = min(960, expected_width)
    sample_h = int(round(sample_w * expected_height / expected_width))
    indices = sorted(set([0, expected_frames // 4, expected_frames // 2, 3 * expected_frames // 4, expected_frames - 1]))
    with tempfile.TemporaryDirectory(prefix="verify-frames-") as td:
        paths = _extract_samples(str(p), indices, expected_width, expected_height, Path(td))
        radii = _ring_radii(paths)
    observed["sample_indices"] = indices
    observed["sample_width"] = sample_w
    observed["sample_height"] = sample_h
    observed["ring_radii_px"] = radii
    valid = [(i, r) for i, r in zip(indices, radii) if r is not None]
    checks["ring_detectable"] = len(valid) == len(indices) and len(valid) >= 2
    if not checks["ring_detectable"]:
        fail("motion_marker_missing", f"Could not detect the green ring in every sampled frame: {radii}")
    else:
        xs = np.array([i for i, _ in valid], dtype=float)
        ys = np.array([r for _, r in valid], dtype=float)
        slope, intercept = np.polyfit(xs, ys, 1)
        delta = float(ys[-1] - ys[0])
        observed["motion_slope_px_per_frame"] = round(float(slope), 6)
        observed["motion_delta_px"] = round(delta, 3)
        observed["motion_first_ring_px"] = round(float(ys[0]), 3)
        observed["motion_last_ring_px"] = round(float(ys[-1]), 3)
        checks["motion"] = abs(delta) >= 5.0
        if not checks["motion"]:
            fail("motion_missing", f"Ring radius barely changed: first={ys[0]:.2f}px last={ys[-1]:.2f}px delta={delta:.2f}px")
        if direction in ("in", "out"):
            expected_sign = 1 if direction == "in" else -1
            checks["motion_direction"] = (
                expected_sign * delta >= 5.0 and expected_sign * float(slope) > 0.02
            )
            if not checks["motion_direction"]:
                fail(
                    "motion_direction_mismatch",
                    f"Expected motion direction {direction!r}, but ring delta={delta:.2f}px slope={slope:.4f}px/frame",
                )
        else:
            checks["motion_direction"] = True

    ok = len(failures) == 0 and all(checks.values())
    return {"ok": ok, "checks": checks, "failures": failures, "observed": observed}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--width", type=int, default=WIDTH)
    ap.add_argument("--height", type=int, default=HEIGHT)
    ap.add_argument("--fps", type=float, default=FPS)
    ap.add_argument("--frames", type=int, default=FRAMES)
    ap.add_argument("--duration", type=float, default=DURATION_SECONDS)
    ap.add_argument("--direction", choices=["in", "out"], default=None)
    args = ap.parse_args()
    result = verify_video(
        args.video, args.width, args.height, args.fps, args.frames, args.duration, args.direction
    )
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else EXIT_VERIFY


if __name__ == "__main__":
    raise SystemExit(main())
