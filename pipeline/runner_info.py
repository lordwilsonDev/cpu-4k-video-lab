#!/usr/bin/env python3
"""Record runner, CPU-only, encoder and cgroup facts for the evidence artifact."""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

import PIL
import numpy

from common import now_iso, write_json, MEMORY_LIMIT_BYTES


def _cap(cmd: list[str], timeout: int = 60) -> dict:
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
        return {"cmd": cmd, "returncode": r.returncode, "stdout": r.stdout.strip(), "stderr": r.stderr.strip()}
    except Exception as exc:
        return {"cmd": cmd, "returncode": None, "stdout": "", "stderr": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="evidence/runner_info.json")
    args = ap.parse_args()

    enc = _cap(["ffmpeg", "-hide_banner", "-encoders"])
    av1_lines = [line.strip() for line in enc["stdout"].splitlines() if "av1" in line.lower()]
    env_names = sorted(
        k for k in os.environ
        if any(tok in k.upper() for tok in ("OPENAI", "ANTHROPIC", "REPLICATE", "HUGGINGFACE", "HF_", "STABILITY", "RUNWAY", "FAL_", "COMFY", "MODEL"))
    )
    nvidia_devs = sorted(str(p) for p in Path("/dev").glob("nvidia*")) if Path("/dev").exists() else []
    dri_devs = sorted(str(p) for p in Path("/dev/dri").glob("*")) if Path("/dev/dri").exists() else []
    cgroup_info = {
        "mount": _cap(["bash", "-lc", "mount | grep cgroup || true"])["stdout"],
        "proc_self_cgroup": _cap(["cat", "/proc/self/cgroup"])["stdout"],
        "controllers": _cap(["cat", "/sys/fs/cgroup/cgroup.controllers"])["stdout"],
        "root_memory_max": _cap(["cat", "/sys/fs/cgroup/memory.max"])["stdout"],
        "root_memory_swap_max": _cap(["cat", "/sys/fs/cgroup/memory.swap.max"])["stdout"],
    }
    info = {
        "collected_at": now_iso(),
        "runner": {
            "os": os.environ.get("RUNNER_OS", platform.system()),
            "name": os.environ.get("RUNNER_NAME", platform.node()),
            "arch": os.environ.get("RUNNER_ARCH", platform.machine()),
            "image": os.environ.get("ImageOS", ""),
            "image_version": os.environ.get("ImageVersion", ""),
        },
        "github": {
            "repository": os.environ.get("GITHUB_REPOSITORY"),
            "workflow": os.environ.get("GITHUB_WORKFLOW"),
            "run_id": os.environ.get("GITHUB_RUN_ID"),
            "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
            "sha": os.environ.get("GITHUB_SHA"),
            "event": os.environ.get("GITHUB_EVENT_NAME"),
        },
        "host": {
            "uname": _cap(["uname", "-a"])["stdout"],
            "nproc": _cap(["nproc"])["stdout"],
            "lscpu_head": "\n".join(_cap(["lscpu"])["stdout"].splitlines()[:35]),
            "meminfo_head": "\n".join(_cap(["head", "-n", "5", "/proc/meminfo"])["stdout"].splitlines()),
            "swap_total": _cap(["bash", "-lc", "free -b | awk '/Swap:/ {print $2}'"])["stdout"],
        },
        "python": {
            "version": sys.version,
            "executable": sys.executable,
            "pillow": PIL.__version__,
            "numpy": numpy.__version__,
        },
        "ffmpeg": {
            "path": shutil.which("ffmpeg"),
            "version": _cap(["ffmpeg", "-version"])["stdout"].splitlines()[:6],
            "av1_encoder_lines": av1_lines,
            "has_libsvtav1": any("libsvtav1" in x for x in av1_lines),
        },
        "cpu_only_evidence": {
            "gpu_devices": nvidia_devs,
            "dri_devices": dri_devs,
            "nvidia_smi_present": bool(shutil.which("nvidia-smi")),
            "model_service_like_env_names": env_names,
            "remote_services_declared": "none",
            "note": "The pipeline runs ffmpeg, Python and standard OS tools only. No model inference SDK is imported or called.",
        },
        "cgroup_v2": cgroup_info,
        "memory_limit_bytes": MEMORY_LIMIT_BYTES,
    }
    write_json(args.out, info)
    print(json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
