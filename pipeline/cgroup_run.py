#!/usr/bin/env python3
"""Run one measured command tree inside a fresh cgroup v2 memory boundary."""
from __future__ import annotations

import argparse
import os
import re
import shlex
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from common import write_json, MEMORY_LIMIT_BYTES
from errors import EXIT_MEMORY, EXIT_INTERRUPTED

CGROUP_ROOT = Path("/sys/fs/cgroup")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sudo_ok() -> bool:
    if os.geteuid() == 0:
        return True
    r = subprocess.run(["sudo", "-n", "true"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return r.returncode == 0


def _root_shell(script: str) -> subprocess.CompletedProcess:
    cmd = ["bash", "-c", script] if os.geteuid() == 0 else ["sudo", "-n", "bash", "-c", script]
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def _read(path: Path, default: str = "") -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return default


def _read_events(path: Path) -> dict:
    out: dict[str, int] = {}
    text = _read(path)
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2:
            try:
                out[parts[0]] = int(parts[1])
            except ValueError:
                pass
    return out


def _parse_events_text(text: str) -> dict:
    out: dict[str, int] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2:
            try:
                out[parts[0]] = int(parts[1])
            except ValueError:
                pass
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--limit-bytes", type=int, default=MEMORY_LIMIT_BYTES)
    ap.add_argument("--swap-max", type=int, default=0)
    ap.add_argument("--label", default="run")
    ap.add_argument("--timeout-seconds", type=float, default=None)
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    cmd = args.cmd
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        print("cgroup_run: no command given after --", file=sys.stderr)
        return 2

    outdir = Path(args.outdir)

    # The cgroup pseudo-files are root-owned. Re-exec this wrapper under sudo
    # so the child can move itself into the cgroup before exec. The elevated
    # process chowns the evidence back to the invoking runner user at the end.
    if os.geteuid() != 0:
        if not _sudo_ok():
            try:
                outdir.mkdir(parents=True, exist_ok=True)
                write_json(outdir / "cgroup.json", {
                    "cgroup_version": "2",
                    "enforced": False,
                    "outcome": "setup_failed",
                    "error": "sudo -n is not available; cannot create an enforced cgroup v2 boundary",
                })
            except OSError:
                pass
            print("cgroup_run: sudo -n is not available", file=sys.stderr)
            return EXIT_MEMORY
        elevated = ["sudo", "-n", sys.executable, str(Path(__file__).resolve())] + sys.argv[1:]
        r = subprocess.run(elevated)
        return r.returncode

    try:
        outdir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"cgroup_run: cannot create outdir {outdir}: {exc}", file=sys.stderr)
        return EXIT_MEMORY

    safe_label = re.sub(r"[^a-zA-Z0-9_.-]+", "-", args.label)[:32] or "run"
    cg_name = f"cpu4k-{safe_label}-{os.getpid()}-{int(time.time())}"
    cg_path = CGROUP_ROOT / cg_name
    started_at = _now()
    t0 = time.monotonic()

    cg_result: dict = {
        "cgroup_version": "2",
        "cgroup_path": str(cg_path),
        "requested_limit_bytes": args.limit_bytes,
        "requested_swap_max_bytes": args.swap_max,
        "command": cmd,
        "command_shell": " ".join(shlex.quote(x) for x in cmd),
        "started_at": started_at,
        "enforced": False,
        "outcome": "setup_failed",
    }

    if not (CGROUP_ROOT / "cgroup.controllers").exists():
        cg_result["error"] = "cgroup v2 is not mounted at /sys/fs/cgroup"
        write_json(outdir / "cgroup.json", cg_result)
        print(cg_result["error"], file=sys.stderr)
        return EXIT_MEMORY
    if not _sudo_ok():
        cg_result["error"] = "sudo -n is not available; cannot create an enforced cgroup v2 boundary"
        write_json(outdir / "cgroup.json", cg_result)
        print(cg_result["error"], file=sys.stderr)
        return EXIT_MEMORY

    target_uid = int(os.environ.get("SUDO_UID", "0") or 0)
    target_gid = int(os.environ.get("SUDO_GID", "0") or 0)
    setup = f"""
set -e
if ! grep -qw memory /sys/fs/cgroup/cgroup.subtree_control; then
  echo +memory > /sys/fs/cgroup/cgroup.subtree_control || true
fi
rm -rf {shlex.quote(str(cg_path))} 2>/dev/null || true
mkdir -p {shlex.quote(str(cg_path))}
echo {args.limit_bytes} > {shlex.quote(str(cg_path / 'memory.max'))}
echo {args.swap_max} > {shlex.quote(str(cg_path / 'memory.swap.max'))}
echo 1 > {shlex.quote(str(cg_path / 'memory.oom.group'))}
"""
    sr = _root_shell(setup)
    if sr.returncode != 0:
        cg_result["error"] = f"cgroup setup failed: {(sr.stderr or sr.stdout).strip()}"
        write_json(outdir / "cgroup.json", cg_result)
        print(cg_result["error"], file=sys.stderr)
        return EXIT_MEMORY

    required = ["memory.max", "memory.swap.max", "memory.peak", "memory.events", "cgroup.procs"]
    missing = [x for x in required if not (cg_path / x).exists()]
    if missing:
        cg_result["error"] = f"cgroup v2 files missing after setup: {missing}"
        write_json(outdir / "cgroup.json", cg_result)
        print(cg_result["error"], file=sys.stderr)
        _root_shell(f"rmdir {shlex.quote(str(cg_path))} 2>/dev/null || true")
        return EXIT_MEMORY

    cg_result.update({
        "enforced": True,
        "memory_max_raw": _read(cg_path / "memory.max"),
        "memory_swap_max_raw": _read(cg_path / "memory.swap.max"),
        "memory_oom_group_raw": _read(cg_path / "memory.oom.group"),
        "initial_events": _read_events(cg_path / "memory.events"),
    })

    def preexec() -> None:
        os.setsid()
        with open(cg_path / "cgroup.procs", "w", encoding="ascii") as f:
            f.write(str(os.getpid()))

    env = os.environ.copy()
    env["CGROUP_DIR"] = str(cg_path)
    child = None
    timed_out = False
    try:
        child = subprocess.Popen(cmd, preexec_fn=preexec, env=env)
        if args.timeout_seconds is None:
            returncode = child.wait()
        else:
            deadline = time.monotonic() + args.timeout_seconds
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    timed_out = True
                    try:
                        os.killpg(child.pid, signal.SIGINT)
                    except ProcessLookupError:
                        pass
                    try:
                        returncode = child.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        try:
                            os.killpg(child.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        returncode = child.wait()
                    break
                try:
                    returncode = child.wait(timeout=remaining)
                    break
                except subprocess.TimeoutExpired:
                    continue
    except KeyboardInterrupt:
        if child is not None:
            try:
                os.killpg(child.pid, signal.SIGINT)
            except ProcessLookupError:
                pass
            try:
                child.wait(timeout=10)
            except Exception:
                child.kill()
        returncode = 130
    elapsed = time.monotonic() - t0
    ended_at = _now()

    events_text = _read(cg_path / "memory.events")
    events = _parse_events_text(events_text)
    peak_text = _read(cg_path / "memory.peak")
    try:
        peak = int(peak_text)
    except ValueError:
        peak = None
    procs = _read(cg_path / "cgroup.procs")
    leftover_killed = False
    if procs:
        leftover_killed = True
        _root_shell(f"echo 1 > {shlex.quote(str(cg_path / 'cgroup.kill'))} 2>/dev/null || true")
        for _ in range(30):
            if _read(cg_path / "cgroup.procs") == "":
                break
            time.sleep(0.1)
    procs_after_cleanup = _read(cg_path / "cgroup.procs")
    current = _read(cg_path / "memory.current")
    swap_current = _read(cg_path / "memory.swap.current")
    max_raw = _read(cg_path / "memory.max")
    swap_raw = _read(cg_path / "memory.swap.max")
    try:
        effective_limit = int(max_raw)
    except ValueError:
        effective_limit = None
    cap_ok = (
        effective_limit is not None
        and (args.limit_bytes - 4096) <= effective_limit <= args.limit_bytes
    )

    cg_result.update({
        "ended_at": ended_at,
        "elapsed_seconds": round(elapsed, 6),
        "timeout_seconds": args.timeout_seconds,
        "timed_out": timed_out,
        "memory_max_raw": max_raw,
        "effective_limit_bytes": effective_limit,
        "memory_swap_max_raw": swap_raw,
        "memory_peak_bytes": peak,
        "memory_current_bytes": int(current) if current.isdigit() else None,
        "memory_swap_current_bytes": int(swap_current) if swap_current.isdigit() else None,
        "memory_events": events,
        "memory_events_raw": events_text,
        "cgroup_procs_after_exit": procs,
        "leftover_procs_killed": leftover_killed,
        "procs_empty_after_cleanup": procs_after_cleanup == "",
        "child_returncode": returncode,
        "child_exit_code": returncode if returncode >= 0 else 128 + abs(returncode),
        "child_signal": (-returncode) if returncode < 0 else None,
    })

    oom_kill = events.get("oom_kill", 0)
    if oom_kill > 0:
        outcome = "oom_killed"
        exit_code = EXIT_MEMORY
    elif timed_out or returncode in (124, 130, -2):
        outcome = "interrupted"
        exit_code = EXIT_INTERRUPTED
    elif peak is None or peak >= args.limit_bytes:
        outcome = "memory_limit_exceeded"
        exit_code = EXIT_MEMORY
    elif not cap_ok or swap_raw != "0":
        outcome = "boundary_not_enforced"
        exit_code = EXIT_MEMORY
    elif returncode != 0:
        outcome = "child_failed"
        exit_code = returncode if 1 <= returncode <= 125 else 1
    else:
        outcome = "ok"
        exit_code = 0

    cg_result.update({
        "outcome": outcome,
        "exit_code": exit_code,
        "peak_strictly_below_limit": bool(peak is not None and peak < args.limit_bytes),
        "swap_disabled": swap_raw == "0",
        "all_processes_inside_boundary": True,
        "procs_empty_after_exit": procs == "",
    })
    write_json(outdir / "cgroup.json", cg_result)

    # Give the artifact back to the invoking runner user and clean up the cgroup.
    _root_shell(f"chown -R {target_uid}:{target_gid} {shlex.quote(str(outdir))} 2>/dev/null || true")
    _root_shell(f"rmdir {shlex.quote(str(cg_path))} 2>/dev/null || true")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
