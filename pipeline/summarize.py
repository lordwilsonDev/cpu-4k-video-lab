#!/usr/bin/env python3
"""Collect trial, control, memory and regression evidence into one summary."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from common import write_json, MEMORY_LIMIT_BYTES

ALL_TRIALS = ["source_a_push", "source_a_pull", "source_b_push"]
EXPECTED_DIRECTION = {
    "source_a_push": "in",
    "source_a_pull": "out",
    "source_b_push": "in",
    "baseline_preset10": "in",
    "preset11": "in",
    "preset11_lp2": "in",
}


def _load(path: Path):
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            return None
    return None


def collect(evidence: Path, only_trials: list[str] | None = None) -> dict:
    trials = {}
    names = list(only_trials) if only_trials else list(ALL_TRIALS)
    # Include any additional trial directories present in the normal workflow.
    if only_trials is None and evidence.exists():
        for d in sorted(evidence.iterdir()):
            if d.is_dir() and (d / "run").exists() and d.name not in names and d.name != "regression":
                names.append(d.name)
    for name in names:
        base = evidence / name
        if not base.exists():
            continue
        exit_code = None
        ep = base / "exit_code.txt"
        if ep.exists():
            try:
                exit_code = int(ep.read_text().strip())
            except ValueError:
                exit_code = None
        manifest = _load(base / "run" / "manifest.json")
        failed = _load(base / "run" / "manifest.failed.json")
        controls = _load(base / "controls" / "results.json")
        resources = _load(base / "resource_controls" / "results.json")
        cgroup = _load(base / "run" / "cgroup.json")
        trials[name] = {
            "exit_code": exit_code,
            "manifest": manifest,
            "failed": failed,
            "controls_all_pass": bool(controls and controls.get("all_pass")),
            "controls_case_count": (controls or {}).get("case_count"),
            "resource_controls_all_pass": bool(resources and resources.get("all_pass")),
            "resource_controls_case_count": (resources or {}).get("case_count"),
            "cgroup": cgroup,
        }
    regression = None
    reg_base = evidence / "regression"
    if reg_base.exists():
        rc = None
        if (reg_base / "exit_code.txt").exists():
            try:
                rc = int((reg_base / "exit_code.txt").read_text().strip())
            except ValueError:
                rc = None
        regression = {
            "exit_code": rc,
            "result": _load(reg_base / "run" / "regression.json"),
            "cgroup": _load(reg_base / "cgroup.json"),
        }
    runner_info = _load(evidence / "runner_info.json")
    return {
        "generated_at": os.environ.get("GITHUB_RUN_ID") or "local",
        "memory_limit_bytes": MEMORY_LIMIT_BYTES,
        "runner_info": runner_info,
        "trials": trials,
        "regression": regression,
    }


def to_markdown(summary: dict) -> str:
    lines = ["# CPU 4K video pipeline evidence", ""]
    run_id = os.environ.get("GITHUB_RUN_ID")
    repo = os.environ.get("GITHUB_REPOSITORY")
    if run_id and repo:
        lines.append(f"Actions run: https://github.com/{repo}/actions/runs/{run_id}")
        lines.append("")
    lines.append("| Trial | Status | Prompt | Gen s | Encode s | Verify s | Total s | Encode fps | Peak MB | Cap MB | Frames | Direction delta px | Clip SHA256 |")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for name, t in summary.get("trials", {}).items():
        m = t.get("manifest")
        cg = t.get("cgroup") or {}
        if m:
            tim = m.get("timings", {})
            mem = m.get("memory", {})
            obs = (m.get("verification") or {}).get("observed", {})
            peak = mem.get("memory_peak_bytes")
            peak_mb = f"{peak/1_000_000:.1f}" if isinstance(peak, int) else "n/a"
            clip_sha = (m.get("clip") or {}).get("sha256", "")[:12]
            lines.append(
                f"| {name} | PASS | {m.get('prompt', {}).get('normalized')} | "
                f"{tim.get('generation_seconds', 0):.3f} | {tim.get('encode_seconds', 0):.3f} | "
                f"{tim.get('verification_seconds', 0):.3f} | {tim.get('total_seconds_to_verified', 0):.3f} | "
                f"{m.get('render_speed', {}).get('encode_fps', 0):.3f} | {peak_mb} | "
                f"{MEMORY_LIMIT_BYTES/1_000_000:.0f} | {obs.get('frames', 'n/a')} | "
                f"{obs.get('motion_delta_px', 'n/a')} | `{clip_sha}` |"
            )
        else:
            err = ((t.get("failed") or {}).get("error") or {}).get("category", "missing")
            lines.append(f"| {name} | FAIL | {err} | | | | | | | | | | |")
    lines.append("")
    reg = summary.get("regression")
    if reg:
        r = reg.get("result") or {}
        lines.append("## SVT-AV1 deterministic regression")
        lines.append("")
        lines.append(f"All pass: **{r.get('all_pass', False)}**; exit code: {reg.get('exit_code')}")
        for item in r.get("results", []):
            lines.append(f"- {item['frames']} frames: byte-identical={item['byte_identical']} sha256=`{item['sha256']}`")
        lines.append("")
    lines.append("## Notes")
    lines.append("")
    lines.append("- The referenced SVT-AV1 handoff and run 51711037245 were absent from the workspace and connected GitHub account. This run is a fresh self-contained reconstruction.")
    lines.append("- Mode: procedural image motion. Both source and export resolution are 3840x2160; no upscaling is used in the motion path.")
    lines.append("- Full per-control results are in each trial's controls/results.json and resource_controls/results.json.")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence", default="evidence")
    ap.add_argument("--output", default="evidence/SUMMARY.json")
    ap.add_argument("--markdown", default="evidence/SUMMARY.md")
    ap.add_argument("--trials", default=None, help="Comma-separated trial names to collect")
    args = ap.parse_args()
    evidence = Path(args.evidence)
    only = [x.strip() for x in args.trials.split(",") if x.strip()] if args.trials else None
    summary = collect(evidence, only_trials=only)
    write_json(args.output, summary)
    md = to_markdown(summary)
    Path(args.markdown).write_text(md)
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
