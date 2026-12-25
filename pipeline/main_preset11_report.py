#!/usr/bin/env python3
"""Compare main-workflow trials (preset 11 + lp=2) against the final preset 10 run."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from common import write_json

# Measured in the final clean run 51740453524 (preset 10, no extra params).
FINAL_RUN = {
    "run_id": "51740453524",
    "run_url": "https://github.com/lordwilsonDev/cpu-4k-video-lab/actions/runs/51740453524",
    "trials": {
        "source_a_push": {
            "prompt": "slow push in toward the center",
            "direction": "in",
            "memory_peak_bytes": 5720133632,
            "encode_seconds": 12.009627,
            "generation_seconds": 10.613477,
            "verification_seconds": 8.484226,
            "total_seconds_to_verified": 31.326828,
            "encode_fps": 19.9840,
            "clip_sha256": "c7a84875824842f5b81524ed43b73d920f5599caf8d82e1b2133109846ace8cc",
            "direction_delta_px": 22.567,
        },
        "source_a_pull": {
            "prompt": "slow pull back from the center",
            "direction": "out",
            "memory_peak_bytes": 5692030976,
            "encode_seconds": 11.874460,
            "generation_seconds": 12.086302,
            "verification_seconds": 8.433132,
            "total_seconds_to_verified": 32.618219,
            "encode_fps": 20.2114,
            "clip_sha256": "f1c1d01f19c8a891a22070897223cf08a8342877ee703b32597c7f54f9be6ee8",
            "direction_delta_px": -22.551,
        },
        "source_b_push": {
            "prompt": "slow push in toward the center",
            "direction": "in",
            "memory_peak_bytes": 5728964608,
            "encode_seconds": 15.148729,
            "generation_seconds": 10.931814,
            "verification_seconds": 9.122712,
            "total_seconds_to_verified": 35.413037,
            "encode_fps": 15.8429,
            "clip_sha256": "b4cf46f96d8dfb3eb8b598867ffbf98e1491a55459c6dbc2725062d4b06a57f5",
            "direction_delta_px": 22.553,
        },
    },
}

ORDER = ["source_a_push", "source_a_pull", "source_b_push"]


def _load(path: Path):
    if path.exists():
        return json.loads(path.read_text())
    return None


def _trial(evidence: Path, name: str) -> dict:
    base = evidence / name
    manifest = _load(base / "run" / "manifest.json") or {}
    cgroup = _load(base / "run" / "cgroup.json") or {}
    timings = manifest.get("timings") or {}
    speed = manifest.get("render_speed") or {}
    ver = manifest.get("verification") or {}
    obs = ver.get("observed") or {}
    encoder = manifest.get("encoder") or {}
    raw = manifest.get("raw") or {}
    mem = manifest.get("memory") or {}
    return {
        "name": name,
        "status": manifest.get("status"),
        "prompt": (manifest.get("prompt") or {}).get("normalized"),
        "direction": (manifest.get("prompt") or {}).get("direction"),
        "preset": encoder.get("preset"),
        "svtav1_params": encoder.get("svtav1_params"),
        "raw_sha256": raw.get("sha256"),
        "clip_sha256": (manifest.get("clip") or {}).get("sha256"),
        "clip_bytes": (manifest.get("clip") or {}).get("bytes"),
        "generation_seconds": timings.get("generation_seconds"),
        "encode_seconds": timings.get("encode_seconds"),
        "verification_seconds": timings.get("verification_seconds"),
        "total_seconds_to_verified": timings.get("total_seconds_to_verified"),
        "encode_fps": speed.get("encode_fps"),
        "memory_peak_bytes": cgroup.get("memory_peak_bytes") or mem.get("memory_peak_bytes"),
        "memory_max_raw": cgroup.get("memory_max_raw"),
        "memory_swap_max_raw": cgroup.get("memory_swap_max_raw"),
        "memory_events": cgroup.get("memory_events"),
        "cgroup_outcome": cgroup.get("outcome"),
        "verification_ok": ver.get("ok"),
        "frames": obs.get("frames"),
        "unique_frame_hashes": obs.get("unique_frame_hashes"),
        "direction_delta_px": obs.get("motion_delta_px"),
        "motion_slope_px_per_frame": obs.get("motion_slope_px_per_frame"),
    }


def _delta(value, base):
    if isinstance(value, (int, float)) and isinstance(base, (int, float)):
        return round(value - base, 6)
    return None


def _pct(value, base):
    if isinstance(value, (int, float)) and isinstance(base, (int, float)) and base:
        return round((value - base) / base * 100.0, 3)
    return None


def build(evidence: Path) -> tuple[dict, str]:
    trials = {name: _trial(evidence, name) for name in ORDER}
    for name in ORDER:
        t = trials[name]
        base = FINAL_RUN["trials"][name]
        t["final_run"] = base
        t["delta_vs_final_run"] = {
            "memory_peak_bytes": _delta(t["memory_peak_bytes"], base["memory_peak_bytes"]),
            "memory_peak_percent": _pct(t["memory_peak_bytes"], base["memory_peak_bytes"]),
            "encode_seconds": _delta(t["encode_seconds"], base["encode_seconds"]),
            "encode_percent": _pct(t["encode_seconds"], base["encode_seconds"]),
            "total_seconds_to_verified": _delta(t["total_seconds_to_verified"], base["total_seconds_to_verified"]),
            "encode_fps": _delta(t["encode_fps"], base["encode_fps"]),
        }

    peaks = [trials[n]["memory_peak_bytes"] for n in ORDER if isinstance(trials[n]["memory_peak_bytes"], int)]
    report = {
        "final_run": FINAL_RUN,
        "trials": trials,
        "max_memory_peak_bytes": max(peaks) if peaks else None,
        "headroom_bytes": (6000000000 - max(peaks)) if peaks else None,
        "all_verification_ok": all(trials[n]["verification_ok"] for n in ORDER),
        "notes": [
            "All three main-workflow trials use the same prompts and sources as the final run 51740453524.",
            "Each trial ran the full measured pipeline in one cgroup v2 boundary with memory.max=6000000000 requested and memory.swap.max=0, after 15/15 normal controls and 4/4 resource controls.",
            "source_a_push and source_a_pull share Source A and test opposite motion directions; source_b_push uses visually different Source B.",
            "The final run and this run use different runner instances, so absolute timings differ. Compare each trial with its matching final-run trial.",
        ],
    }

    lines = [
        "# Main workflow with preset 11 + lp=2",
        "",
        f"Final comparison run: {FINAL_RUN['run_url']} (preset 10, no extra params)",
        "",
        "| Trial | Prompt | Preset | SVT params | Encode s | Encode delta vs final | Encode fps | `memory.peak` bytes | Peak delta vs final | Total s | Frames | Direction delta px | Verify | Clip SHA256 |",
        "|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for name in ORDER:
        t = trials[name]
        d = t["delta_vs_final_run"]
        enc = f"{t['encode_seconds']:.6f}" if isinstance(t["encode_seconds"], (int, float)) else "n/a"
        enc_delta = (
            f"{d['encode_seconds']:+.6f} s ({d['encode_percent']:+.2f}%)"
            if isinstance(d["encode_seconds"], (int, float)) else "n/a"
        )
        fps = f"{t['encode_fps']:.4f}" if isinstance(t["encode_fps"], (int, float)) else "n/a"
        peak = t["memory_peak_bytes"]
        peak_txt = f"{peak}" if isinstance(peak, int) else "n/a"
        peak_delta = (
            f"{d['memory_peak_bytes']:+d} B ({d['memory_peak_percent']:+.2f}%)"
            if isinstance(d["memory_peak_bytes"], int) else "n/a"
        )
        total = f"{t['total_seconds_to_verified']:.6f}" if isinstance(t["total_seconds_to_verified"], (int, float)) else "n/a"
        lines.append(
            f"| {name} | {t['prompt']} | {t['preset']} | {t['svtav1_params'] or 'none'} | "
            f"{enc} | {enc_delta} | {fps} | {peak_txt} | {peak_delta} | {total} | "
            f"{t['frames']} | {t['direction_delta_px']} | {t['verification_ok']} | `{t['clip_sha256']}` |"
        )
    lines += [
        "",
        f"Highest `memory.peak` in this run: **{report['max_memory_peak_bytes']}** bytes.",
        f"Headroom under 6,000,000,000 bytes: **{report['headroom_bytes']}** bytes.",
        f"All three clips passed full decode and motion checks: **{report['all_verification_ok']}**.",
        "",
    ]
    return report, "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence", default="evidence")
    ap.add_argument("--json", default="evidence/MAIN_PRESET11_REPORT.json")
    ap.add_argument("--markdown", default="evidence/MAIN_PRESET11_REPORT.md")
    args = ap.parse_args()
    evidence = Path(args.evidence)
    report, md = build(evidence)
    write_json(args.json, report)
    Path(args.markdown).write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
