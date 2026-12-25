#!/usr/bin/env python3
"""Byte-for-byte SVT-AV1 deterministic regression on 7-frame and 120-frame streams."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from common import WIDTH, HEIGHT, FPS, now_iso, write_json, sha256_file, ffmpeg_version_line, ffmpeg_has_encoder
from errors import EXIT_REGRESSION

ROOT = Path(__file__).resolve().parents[1]
SOURCE_A = ROOT / "assets" / "source_a.png"


def _run(cmd: list[str], timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)


def _make_raw(dest: Path, frames: int) -> None:
    zoom = f"1.0+(1.15-1.0)*on/{frames - 1}"
    vf = (
        f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d=1:s={WIDTH}x{HEIGHT}:fps={FPS},format=yuv420p"
    )
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-loop", "1", "-framerate", str(FPS), "-i", str(SOURCE_A),
        "-frames:v", str(frames), "-vf", vf,
        "-an", "-f", "rawvideo", "-pix_fmt", "yuv420p", str(dest),
    ]
    r = _run(cmd)
    if r.returncode != 0:
        raise RuntimeError(f"regression raw generation failed: {r.stderr[-500:]}")
    expected = WIDTH * HEIGHT * 3 // 2 * frames
    actual = dest.stat().st_size
    if actual != expected:
        raise RuntimeError(f"regression raw size {actual} != expected {expected}")


def _encode(raw: Path, out: Path, preset: int, crf: int, gop: int) -> subprocess.CompletedProcess:
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS),
        "-i", str(raw),
        "-c:v", "libsvtav1", "-preset", str(preset), "-crf", str(crf), "-g", str(gop),
        "-svtav1-params", "lp=1", "-an", "-f", "ivf", str(out),
    ]
    return _run(cmd)


def run_regression(outdir: Path, frame_counts: list[int], preset: int, crf: int, gop: int) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    if not ffmpeg_has_encoder("libsvtav1"):
        raise RuntimeError("libsvtav1 is not available")
    results = []
    max_frames = max(frame_counts)
    raw_all = outdir / f"frames_{max_frames}.yuv"
    _make_raw(raw_all, max_frames)
    raw_bytes_per_frame = WIDTH * HEIGHT * 3 // 2
    for n in frame_counts:
        raw_n = raw_all if n == max_frames else outdir / f"frames_{n}.yuv"
        if n != max_frames:
            with open(raw_all, "rb") as src, open(raw_n, "wb") as dst:
                remaining = n * raw_bytes_per_frame
                while remaining > 0:
                    chunk = src.read(min(8 * 1024 * 1024, remaining))
                    if not chunk:
                        break
                    dst.write(chunk)
                    remaining -= len(chunk)
        hashes = []
        sizes = []
        runs = []
        for run_no in (1, 2):
            ivf = outdir / f"regression_{n}f_run{run_no}.ivf"
            r = _encode(raw_n, ivf, preset, crf, gop)
            if r.returncode != 0:
                raise RuntimeError(f"regression encode {n}f run{run_no} failed: {r.stderr[-500:]}")
            hashes.append(sha256_file(ivf))
            sizes.append(ivf.stat().st_size)
            runs.append({"run": run_no, "ivf": ivf.name, "sha256": hashes[-1], "bytes": sizes[-1]})
        results.append({
            "frames": n,
            "resolution": f"{WIDTH}x{HEIGHT}",
            "fps": FPS,
            "preset": preset,
            "crf": crf,
            "gop": gop,
            "lp": 1,
            "runs": runs,
            "byte_identical": hashes[0] == hashes[1],
            "sha256": hashes[0],
            "bytes": sizes[0],
        })
    for p in outdir.glob("frames_*.yuv"):
        try:
            p.unlink()
        except OSError:
            pass
    summary = {
        "started_at": now_iso(),
        "finished_at": now_iso(),
        "ffmpeg_version": ffmpeg_version_line(),
        "encoder": "SVT-AV1 via ffmpeg libsvtav1",
        "determinism_method": "two independent encodes of identical 4K raw frames with svtav1 lp=1",
        "upstream_candidate_note": "The referenced handoff pinned revisions were unavailable; this run records the installed encoder version and a byte-for-byte determinism regression instead.",
        "all_pass": all(x["byte_identical"] for x in results),
        "results": results,
    }
    write_json(outdir / "regression.json", summary)
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default="evidence/regression/run")
    ap.add_argument("--frames", default="7,120")
    ap.add_argument("--preset", type=int, default=10)
    ap.add_argument("--crf", type=int, default=42)
    ap.add_argument("--gop", type=int, default=24)
    args = ap.parse_args()
    frame_counts = [int(x) for x in args.frames.split(",") if x.strip()]
    try:
        summary = run_regression(Path(args.outdir), frame_counts, args.preset, args.crf, args.gop)
    except Exception as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, indent=2), file=sys.stderr)
        return EXIT_REGRESSION
    print(json.dumps(summary, indent=2))
    return 0 if summary["all_pass"] else EXIT_REGRESSION


if __name__ == "__main__":
    raise SystemExit(main())
