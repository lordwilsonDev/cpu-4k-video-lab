#!/usr/bin/env bash
# Run controls before one measured 4K trial.
set -euo pipefail

TRIAL="${1:?trial name}"
SOURCE="${2:?source filename in assets/}"
PROMPT="${3:?motion prompt}"
# Default encoder settings for measured trials: SVT-AV1 preset 11 with lp=2.
# An explicit empty 5th argument disables extra SVT-AV1 params.
PRESET="${4:-11}"
if [ "$#" -ge 5 ]; then
  SVT_PARAMS="$5"
else
  SVT_PARAMS="lp=2"
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
BASE="evidence/${TRIAL}"
mkdir -p "$BASE"

echo "=== controls: ${TRIAL} ==="
python3 pipeline/controls.py --outdir "${BASE}/controls" > "${BASE}/controls_stdout.json"
python3 pipeline/resource_controls.py --outdir "${BASE}/resource_controls" > "${BASE}/resource_controls_stdout.json"

echo "=== measured trial: ${TRIAL} ==="
set +e
python3 pipeline/cgroup_run.py \
  --outdir "${BASE}/run" \
  --limit-bytes 6000000000 \
  --swap-max 0 \
  --label "${TRIAL}" \
  -- \
  python3 pipeline/run_pipeline.py \
    --source "assets/${SOURCE}" \
    --prompt "${PROMPT}" \
    --outdir "${BASE}/run" \
    --run-id "${TRIAL}" \
    --preset "${PRESET}" \
    --svtav1-params "${SVT_PARAMS}" \
  > "${BASE}/run_stdout.json" 2> "${BASE}/run_stderr.txt"
CODE=$?
set -e
echo "$CODE" > "${BASE}/exit_code.txt"
echo "measured exit code: ${CODE}"

python3 - <<PY
import json, pathlib, sys
base = pathlib.Path("${BASE}")
code = int("${CODE}")
manifest = base / "run" / "manifest.json"
ctrl = json.loads((base / "controls" / "results.json").read_text())
res = json.loads((base / "resource_controls" / "results.json").read_text())
ok = code == 0 and manifest.exists() and json.loads(manifest.read_text()).get("status") == "pass"
print(f"trial=${TRIAL} exit_code={code} measured_pass={ok} controls_pass={ctrl['all_pass']} resource_controls_pass={res['all_pass']}")
if not (ok and ctrl["all_pass"] and res["all_pass"]):
    sys.exit(1)
PY
