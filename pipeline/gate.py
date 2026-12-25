#!/usr/bin/env python3
"""Fail the Actions job unless measured trials, controls, cgroup boundary and regression pass."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from common import write_json, MEMORY_LIMIT_BYTES
from summarize import collect, ALL_TRIALS, EXPECTED_DIRECTION


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence", default="evidence")
    ap.add_argument("--trial", default="all")
    ap.add_argument("--trials", default=None, help="Comma-separated trial names for an experiment")
    ap.add_argument("--regression", default="true")
    ap.add_argument("--require-same-raw", action="store_true")
    ap.add_argument("--expect-preset", type=int, default=11)
    ap.add_argument("--expect-svtav1-params", default="lp=2")
    ap.add_argument("--skip-encoder-expectation", action="store_true", help="Skip preset/params check (for the preset 11 experiment with mixed encoders)")
    args = ap.parse_args()
    evidence = Path(args.evidence)
    only = [x.strip() for x in args.trials.split(",") if x.strip()] if args.trials else None
    summary = collect(evidence, only_trials=only)
    expected = only if only else (ALL_TRIALS if args.trial == "all" else [args.trial])
    failures: list[str] = []
    raw_hashes: dict[str, str | None] = {}

    for name in expected:
        t = summary["trials"].get(name)
        if not t:
            failures.append(f"{name}: trial directory missing")
            continue
        if t.get("exit_code") != 0:
            failures.append(f"{name}: exit_code={t.get('exit_code')}")
        manifest = t.get("manifest")
        raw_hashes[name] = ((manifest or {}).get("raw") or {}).get("sha256")
        if not manifest or manifest.get("status") != "pass":
            failures.append(f"{name}: success manifest missing")
            continue
        if not t.get("controls_all_pass"):
            failures.append(f"{name}: controls did not all pass")
        if not t.get("resource_controls_all_pass"):
            failures.append(f"{name}: resource controls did not all pass")
        cg = t.get("cgroup") or {}
        mem = manifest.get("memory") or {}
        if cg.get("outcome") != "ok":
            failures.append(f"{name}: cgroup outcome={cg.get('outcome')}")
        if not cg.get("enforced") or not mem.get("enforced"):
            failures.append(f"{name}: cgroup not enforced")
        if cg.get("requested_limit_bytes") != MEMORY_LIMIT_BYTES:
            failures.append(f"{name}: cgroup limit={cg.get('requested_limit_bytes')} != {MEMORY_LIMIT_BYTES}")
        try:
            effective_limit = int(cg.get("memory_max_raw"))
        except (TypeError, ValueError):
            effective_limit = None
        if effective_limit is None or not (MEMORY_LIMIT_BYTES - 4096) <= effective_limit <= MEMORY_LIMIT_BYTES:
            failures.append(f"{name}: effective memory.max={cg.get('memory_max_raw')} is not the requested cap after page rounding")
        peak = cg.get("memory_peak_bytes")
        if not isinstance(peak, int) or peak >= MEMORY_LIMIT_BYTES:
            failures.append(f"{name}: memory peak={peak} is not strictly below {MEMORY_LIMIT_BYTES}")
        if cg.get("memory_swap_max_raw") != "0":
            failures.append(f"{name}: memory.swap.max={cg.get('memory_swap_max_raw')} != 0")
        if not cg.get("procs_empty_after_exit"):
            failures.append(f"{name}: cgroup had processes left after exit: {cg.get('cgroup_procs_after_exit')}")
        ver = manifest.get("verification") or {}
        if not ver.get("ok"):
            failures.append(f"{name}: verification not ok")
        encoder = manifest.get("encoder") or {}
        if not args.skip_encoder_expectation:
            if args.expect_preset is not None and encoder.get("preset") != args.expect_preset:
                failures.append(f"{name}: encoder preset={encoder.get('preset')} != {args.expect_preset}")
            if args.expect_svtav1_params is not None:
                expected_params = args.expect_svtav1_params.strip() or None
                if encoder.get("svtav1_params") != expected_params:
                    failures.append(f"{name}: encoder svtav1_params={encoder.get('svtav1_params')!r} != {expected_params!r}")
        expected_dir = EXPECTED_DIRECTION.get(name)
        actual_dir = (manifest.get("prompt") or {}).get("direction")
        if expected_dir and actual_dir != expected_dir:
            failures.append(f"{name}: expected direction {expected_dir}, got {actual_dir}")
        obs = ver.get("observed") or {}
        if obs.get("width") != 3840 or obs.get("height") != 2160:
            failures.append(f"{name}: output not 3840x2160")
        if obs.get("frames") != 240:
            failures.append(f"{name}: decoded frames={obs.get('frames')}")
        if abs(float(obs.get("format_duration") or 0) - 10.0) > 0.02:
            failures.append(f"{name}: duration={obs.get('format_duration')}")

    if args.require_same_raw:
        values = list(raw_hashes.values())
        if not values or any(not v for v in values):
            failures.append(f"same raw stream: missing raw sha256: {raw_hashes}")
        elif len(set(values)) != 1:
            failures.append(f"same raw stream: raw sha256 values differ: {raw_hashes}")

    if str(args.regression).lower() == "true":
        reg = summary.get("regression") or {}
        result = reg.get("result") or {}
        cg = reg.get("cgroup") or {}
        if reg.get("exit_code") != 0:
            failures.append(f"regression: exit_code={reg.get('exit_code')}")
        if not result.get("all_pass"):
            failures.append("regression: byte-for-byte checks did not all pass")
        if cg.get("outcome") != "ok":
            failures.append(f"regression: cgroup outcome={cg.get('outcome')}")
        peak = cg.get("memory_peak_bytes")
        if not isinstance(peak, int) or peak >= MEMORY_LIMIT_BYTES:
            failures.append(f"regression: memory peak={peak} not strictly below limit")

    report = {
        "trial_input": args.trial if not only else "experiment",
        "regression_required": str(args.regression).lower() == "true",
        "require_same_raw": bool(args.require_same_raw),
        "encoder_expectation_checked": not args.skip_encoder_expectation,
        "expected_preset": None if args.skip_encoder_expectation else args.expect_preset,
        "expected_svtav1_params": None if args.skip_encoder_expectation else ((args.expect_svtav1_params.strip() or None) if args.expect_svtav1_params is not None else None),
        "raw_sha256": raw_hashes,
        "expected_trials": expected,
        "pass": len(failures) == 0,
        "failures": failures,
    }
    write_json(evidence / "GATE.json", report)
    print(report)
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
