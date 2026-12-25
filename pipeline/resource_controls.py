#!/usr/bin/env python3
"""Resource controls: low-cap OOM, interrupted run, unwritable output, stale output."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from common import now_iso, write_json, MEMORY_LIMIT_BYTES

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
SOURCE_A = ROOT / "assets" / "source_a.png"
PUSH = "slow push in toward the center"


def _run(cmd: list[str], timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)


def _add(cases: list[dict], case_id: str, expected: str, pass_condition: bool, actual: dict,
         first_failing_component: str, evidence: dict | None = None) -> None:
    cases.append({
        "id": case_id,
        "group": "resource",
        "expected": expected,
        "actual": actual,
        "pass": bool(pass_condition),
        "first_failing_component": first_failing_component,
        "evidence": evidence or {},
    })


def run_resource_controls(outdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    cases: list[dict] = []

    lowdir = outdir / "low_cap_oom"
    lowdir.mkdir(parents=True, exist_ok=True)
    low_run = lowdir / "run"
    low_run.mkdir(exist_ok=True)
    alloc = (
        "x=bytearray(300*1024*1024)\n"
        "for i in range(0, len(x), 4096): x[i]=1\n"
        "print('allocation survived')\n"
    )
    cmd = [
        PY, str(ROOT / "pipeline" / "cgroup_run.py"),
        "--outdir", str(low_run), "--limit-bytes", "120000000", "--swap-max", "0",
        "--label", "lowcap", "--", PY, "-c", alloc,
    ]
    r = _run(cmd)
    cg = json.loads((low_run / "cgroup.json").read_text()) if (low_run / "cgroup.json").exists() else {}
    events = cg.get("memory_events") or {}
    pass_low = (
        r.returncode == 8 and cg.get("outcome") == "oom_killed" and events.get("oom_kill", 0) > 0
    )
    _add(cases, "resource_low_cap_enforced", "oom_killed:memory_events.oom_kill>0", pass_low,
         {"cgroup_exit_code": r.returncode, "outcome": cg.get("outcome"), "memory_events": events,
          "memory_peak_bytes": cg.get("memory_peak_bytes"), "limit_bytes": cg.get("requested_limit_bytes"),
          "effective_limit_bytes": cg.get("effective_limit_bytes"),
          "stderr_tail": (r.stderr or "")[-300:]},
         "cgroup memory limit", {"cgroup_json": str(low_run / "cgroup.json")})

    intdir = outdir / "interrupted_run"
    intdir.mkdir(parents=True, exist_ok=True)
    int_run = intdir / "run"
    int_run.mkdir(exist_ok=True)
    cmd = [
        PY, str(ROOT / "pipeline" / "cgroup_run.py"),
        "--outdir", str(intdir), "--limit-bytes", str(MEMORY_LIMIT_BYTES), "--swap-max", "0",
        "--label", "interrupt", "--timeout-seconds", "1.5", "--",
        PY, str(ROOT / "pipeline" / "run_pipeline.py"),
        "--source", str(SOURCE_A), "--prompt", PUSH,
        "--outdir", str(int_run), "--run-id", "interrupted-control",
    ]
    r = _run(cmd)
    cg = json.loads((intdir / "cgroup.json").read_text()) if (intdir / "cgroup.json").exists() else {}
    failed = json.loads((int_run / "manifest.failed.json").read_text()) if (int_run / "manifest.failed.json").exists() else {}
    pass_int = (
        not (int_run / "manifest.json").exists()
        and failed.get("status") == "fail"
        and failed.get("error", {}).get("category") in ("interrupted", "tool_error")
        and cg.get("outcome") in ("interrupted", "child_failed")
        and cg.get("timed_out") is True
    )
    _add(cases, "resource_interrupted_run", "interrupted:no_success_manifest", pass_int,
         {"cgroup_exit_code": r.returncode, "cgroup_outcome": cg.get("outcome"),
          "timed_out": cg.get("timed_out"), "child_exit_code": cg.get("child_exit_code"),
          "success_manifest_exists": (int_run / "manifest.json").exists(),
          "failure_category": failed.get("error", {}).get("category"),
          "failure_message": failed.get("error", {}).get("message")},
         "run_pipeline interrupt handler", {"cgroup_json": str(intdir / "cgroup.json")})

    bad_out = Path("/proc/cpu4k-no-write")
    r = _run([PY, str(ROOT / "pipeline" / "run_pipeline.py"),
              "--source", str(SOURCE_A), "--prompt", PUSH, "--outdir", str(bad_out),
              "--run-id", "unwritable-control"])
    pass_unwritable = r.returncode == 4 and "output_error" in (r.stderr or "")
    _add(cases, "resource_unwritable_output", "reject:output_error_exit_4", pass_unwritable,
         {"exit_code": r.returncode, "stderr_tail": (r.stderr or "")[-500:]},
         "run_pipeline output preparation")

    staledir = outdir / "stale_output"
    staledir.mkdir(parents=True, exist_ok=True)
    stale_run = staledir / "run"
    stale_run.mkdir(exist_ok=True)
    (stale_run / "manifest.json").write_text(json.dumps({"status": "pass", "run_id": "old-run"}))
    (stale_run / "clip.mp4").write_bytes(b"OLD STALE CLIP FROM EARLIER RUN")
    r = _run([PY, str(ROOT / "pipeline" / "run_pipeline.py"),
              "--source", str(SOURCE_A), "--prompt", "make it dance",
              "--outdir", str(stale_run), "--run-id", "stale-control"])
    failed = json.loads((stale_run / "manifest.failed.json").read_text()) if (stale_run / "manifest.failed.json").exists() else {}
    pass_stale = (
        r.returncode == 3
        and not (stale_run / "manifest.json").exists()
        and not (stale_run / "clip.mp4").exists()
        and failed.get("status") == "fail"
        and failed.get("error", {}).get("category") == "unsupported_prompt"
    )
    _add(cases, "resource_stale_output", "reject:stale_success_removed", pass_stale,
         {"exit_code": r.returncode, "success_manifest_exists": (stale_run / "manifest.json").exists(),
          "stale_clip_exists": (stale_run / "clip.mp4").exists(),
          "failure_category": failed.get("error", {}).get("category")},
         "run_pipeline stale-output guard")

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
        summary = run_resource_controls(Path(args.outdir))
    except Exception as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, indent=2), file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2))
    return 0 if summary["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
