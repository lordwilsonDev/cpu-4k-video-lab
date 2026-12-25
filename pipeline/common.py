"""Constants and small helpers shared by the CPU 4K video pipeline."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

WIDTH = 3840
HEIGHT = 2160
FPS = 24
FRAMES = 240
DURATION_SECONDS = 10.0
MEMORY_LIMIT_BYTES = 6_000_000_000
PIPELINE_VERSION = "1.0.0"
MODE_LABEL = "procedural image motion"
REMOTE_SERVICES = "none"


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_json(path: str | Path, data: object) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, sort_keys=False) + "\n", encoding="utf-8")


def read_json(path: str | Path) -> object:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def run_capture(cmd: list[str], cwd: str | Path | None = None, timeout: int | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
    )


def ffmpeg_version_line() -> str:
    exe = shutil.which("ffmpeg") or "ffmpeg"
    r = run_capture([exe, "-version"])
    lines = r.stdout.splitlines() if r.stdout else []
    return lines[0] if lines else "ffmpeg version unknown"


def ffmpeg_has_encoder(encoder: str) -> bool:
    exe = shutil.which("ffmpeg") or "ffmpeg"
    r = run_capture([exe, "-hide_banner", "-encoders"])
    return any(encoder in line for line in r.stdout.splitlines())


def raw_frame_bytes(width: int = WIDTH, height: int = HEIGHT) -> int:
    return width * height * 3 // 2


def expected_raw_bytes(width: int = WIDTH, height: int = HEIGHT, frames: int = FRAMES) -> int:
    return raw_frame_bytes(width, height) * frames
