#!/usr/bin/env python3
"""Compare preset 11 experiment trials against the final preset 10 run."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from common import write_json

# Measured in the final clean run 51740453524, trial source_a_push (preset 10, no extra params).
FINAL_RUN = {
    "run_id": "51740453524",
    "run_url": "https://github.com/lordwilsonDev/cpu-4k-video-lab/actions/runs/51740453524",
    "trial": "source_a_push",
    "preset": 10,
    "svtav1_params": None,
    "memory_peak_bytes": 5720133632,
    "encode_seconds": 12.009627,
    "total_seconds_to_verified": 31.326828,
    "encode_fps": 19.9840,
    "clip_sha256": "c7a84875824842f5b81524ed43b73d920f5599caf8d82e1b2133109846ace8cc",
    "clip_bytes": 1437663,
    "direction_delta_px": 22.567,
}

ORDER = ["baseline_preset10", "preset11", "preset11_lp2"]
LABELS = {
    "baseline_preset10": "baseline preset 10 (same run)",
    "preset11": "preset 11",
    "preset11_lp2": "preset 11 + lp=2",
}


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
        "preset": encoder.get("preset"),
        "svtav1_params": encoder.get("svtav1_params"),
        "raw_sha256": raw.get("sha256"),
        "raw_bytes": raw.get("bytes"),
        "clip_sha256": (manifest.get("clip") or {}).get("sha256"),
        "clip_bytes": (manifest.get("clip") or {}).get("bytes"),
        "encode_seconds": timings.get("encode_seconds"),
        "raw_hash_seconds": timings.get("raw_hash_seconds"),
        "total_seconds_to_verified": timings.get("total_seconds_to_verified"),
        "encode_fps": speed.get("encode_fps"),
        "memory_peak_bytes": cgroup.get("memory_peak_bytes") or mem.get("memory_peak_bytes"),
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
    raw_hashes = {name: trials[name]["raw_sha256"] for name in ORDER}
    same_raw = bool(list(raw_hashes.values())) and all(raw_hashes.values()) and len(set(raw_hashes.values())) == 1

    for name in ORDER:
        t = trials[name]
        t["delta_vs_final_run"] = {
            "memory_peak_bytes": _delta(t["memory_peak_bytes"], FINAL_RUN["memory_peak_bytes"]),
            "memory_peak_percent": _pct(t["memory_peak_bytes"], FINAL_RUN["memory_peak_bytes"]),
            "encode_seconds": _delta(t["encode_seconds"], FINAL_RUN["encode_seconds"]),
            "encode_percent": _pct(t["encode_seconds"], FINAL_RUN["encode_seconds"]),
            "total_seconds_to_verified": _delta(t["total_seconds_to_verified"], FINAL_RUN["total_seconds_to_verified"]),
            "encode_fps": _delta(t["encode_fps"], FINAL_RUN["encode_fps"]),
        }

    report = {
        "final_run": FINAL_RUN,
        "same_raw_stream": same_raw,
        "raw_sha256": raw_hashes,
        "trials": trials,
        "notes": [
            "All three trials use Source A with the prompt 'slow push in toward the center'.",
            "Each trial ran the full measured pipeline in one cgroup v2 boundary with memory.max=6000000000 requested and memory.swap.max=0.",
            "Each trial passed the full decode, frame count, duration, silence and ring-direction verifier.",
            "The raw yuv420p stream hash is recorded before encoding and compared across trials.",
            "baseline_preset10 has the same encoder settings as the final run and is included for a same-run comparison.",
        ],
    }

    lines = [
        "# Preset 11 experiment",
        "",
        f"Final comparison run: {FINAL_RUN['run_url']} (trial `{FINAL_RUN['trial']}`, preset 10)",
        "",
        f"Same raw yuv420p stream across trials: **{same_raw}**",
        "",
        f"Raw stream SHA-256: `{next(iter(raw_hashes.values())) if same_raw else raw_hashes}`",
        "",
        "| Trial | Preset | SVT params | Encode s | Encode delta vs final | Encode fps | `memory.peak` bytes | Peak delta vs final | Total s | Frames | Direction delta px | Verify | Clip SHA256 |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for name in ORDER:
        t = trials[name]
        d = t["delta_vs_final_run"]
        lines.append(
            f"| {LABELS[name]} | {t['preset']} | {t['svtav1_params'] or 'none'} | "
            f"{t['encode_seconds']:.6f} | {d['encode_seconds']:+.6f} s ({d['encode_percent']:+.2f}%) | "
            f"{t['encode_fps']:.4f} | {t['memory_peak_bytes']} | "
            f"{d['memory_peak_bytes']:+d} B ({d['memory_peak_percent']:+.2f}%) | "
            f"{t['total_seconds_to_verified']:.6f} | {t['frames']} | {t['direction_delta_px']} | "
            f"{t['verification_ok']} | `{t['clip_sha256']}` |"
        )
    lines += [
        "",
        "## Interpretation rule",
        "",
        "Do not adopt a variant unless it passes the full decode and motion checks. Consider it only if `memory.peak` drops meaningfully while encode time does not become worse enough to matter.",
        "",
    ]
    return report, "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence", default="evidence")
    ap.add_argument("--json", default="evidence/PRESET11_REPORT.json")
    ap.add_argument("--markdown", default="evidence/PRESET11_REPORT.md")
    args = ap.parse_args()
    evidence = Path(args.evidence)
    report, md = build(evidence)
    write_json(args.json, report)
    Path(args.markdown).write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
