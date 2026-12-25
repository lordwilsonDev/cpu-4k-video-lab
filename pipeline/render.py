"""Stream 4K frames with zoompan, encode with SVT-AV1, and mux to MP4."""
from __future__ import annotations

import subprocess
from pathlib import Path

from common import (
    WIDTH, HEIGHT, FPS, FRAMES, DURATION_SECONDS,
    expected_raw_bytes, ffmpeg_has_encoder,
)
from errors import PipelineError, EXIT_TOOL


def _run_ffmpeg(cmd: list[str], stage: str, timeout: int = 1800) -> None:
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
    except Exception as exc:
        raise PipelineError(
            "tool_error",
            f"{stage} could not start ffmpeg: {type(exc).__name__}: {exc}",
            EXIT_TOOL,
            {"stage": stage, "cmd": cmd},
        ) from exc
    if r.returncode != 0:
        tail = "\n".join((r.stderr or "").splitlines()[-20:])
        raise PipelineError(
            "tool_error",
            f"{stage} failed with ffmpeg exit code {r.returncode}: {tail}",
            EXIT_TOOL,
            {"stage": stage, "cmd": cmd, "returncode": r.returncode, "stderr_tail": tail},
        )


def generate_frames(source: str | Path, spec: dict, raw_path: str | Path) -> list[str]:
    """Generate exactly 240 4K yuv420p frames into a raw stream file.

    The raw file is a bounded transport buffer: frames are written one at a
    time and are never all held in RAM.
    """
    z0 = float(spec["zoom_start"])
    z1 = float(spec["zoom_end"])
    zoom_expr = f"{z0}+({z1}-{z0})*on/{FRAMES - 1}"
    vf = (
        f"zoompan=z='{zoom_expr}':"
        "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d=1:s={WIDTH}x{HEIGHT}:fps={FPS},format=yuv420p"
    )
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-loop", "1", "-framerate", str(FPS), "-i", str(source),
        "-frames:v", str(FRAMES), "-vf", vf,
        "-an", "-f", "rawvideo", "-pix_fmt", "yuv420p", str(raw_path),
    ]
    _run_ffmpeg(cmd, "generation")
    expected = expected_raw_bytes(WIDTH, HEIGHT, FRAMES)
    actual = Path(raw_path).stat().st_size if Path(raw_path).exists() else 0
    if actual != expected:
        raise PipelineError(
            "generation_size_mismatch",
            f"Generation produced {actual} raw bytes, expected {expected} (240 frames at {WIDTH}x{HEIGHT} yuv420p)",
            EXIT_TOOL,
            {"expected_bytes": expected, "actual_bytes": actual},
        )
    return cmd


def encode_ivf(raw_path: str | Path, ivf_path: str | Path, preset: int = 11, crf: int = 42, gop: int = 24, svtav1_params: str | None = "lp=2") -> list[str]:
    if not ffmpeg_has_encoder("libsvtav1"):
        raise PipelineError(
            "encoder_missing",
            "ffmpeg does not provide the libsvtav1 encoder; install an ffmpeg build with SVT-AV1",
            EXIT_TOOL,
        )
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS),
        "-i", str(raw_path),
        "-c:v", "libsvtav1", "-preset", str(preset), "-crf", str(crf), "-g", str(gop),
    ]
    if svtav1_params:
        cmd += ["-svtav1-params", svtav1_params]
    cmd += ["-an", "-f", "ivf", str(ivf_path)]
    _run_ffmpeg(cmd, "encode")
    return cmd


def mux_mp4(ivf_path: str | Path, mp4_path: str | Path, title: str) -> list[str]:
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-r", str(FPS), "-i", str(ivf_path),
        "-c", "copy", "-an", "-movflags", "+faststart",
        "-metadata", f"title={title}",
        str(mp4_path),
    ]
    _run_ffmpeg(cmd, "mux")
    return cmd
