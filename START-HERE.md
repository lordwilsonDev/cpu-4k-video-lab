# START HERE — run the CPU 4K video pipeline

This repository turns one approved 4K image plus one motion prompt into a silent 10-second 4K MP4 on a standard GitHub-hosted Linux CPU runner.

It uses **procedural image motion**: the prompt controls a camera zoom on the source image. It does not use a GPU, a remote model service, a paid runner, or the Mac Mini.

## What you get

- Output: 3840 × 2160, 24 fps, exactly 240 decoded frames, 10.000 seconds, AV1 in MP4, silent.
- Encoder: SVT-AV1 preset 11 with `-svtav1-params lp=2` by default for all measured trials.
- Memory boundary: one cgroup v2 group with `memory.max = 6000000000` bytes and `memory.swap.max = 0`.
- Evidence: clips, manifests, timings, memory files, control results, regression results, and a PASS/FAIL gate.

## Source images

The two public-safe synthetic 4K test cards are generated deterministically by `pipeline/make_assets.py`. The workflow generates them before use, checks their dimensions and hashes, and copies them into the evidence artifact under `evidence/assets/`.

## Supported prompts

Only these two prompts are supported:

- `slow push in toward the center` — the image expands toward the centre.
- `slow pull back from the center` — the image shrinks away from the centre.

Blank or unsupported prompts are rejected. They are never silently treated as a supported motion.

## Run it on GitHub (beginner steps)

1. Open the repository on GitHub.
2. Click **Actions**.
3. In the left list, click **CPU 4K video pipeline**.
4. Click **Run workflow**.
5. Keep these inputs for the full milestone:
   - **Which trial to run**: `all`
   - **Run deterministic SVT-AV1 7-frame and 120-frame regression**: checked
   - **SVT-AV1 preset**: `11` (default)
   - **Extra SVT-AV1 params**: `lp=2` (default)
6. Click the green **Run workflow** button.
7. Refresh the Actions page until the new run appears.
8. Click the run. Wait for the `cpu-4k-video` job to finish.
9. Download the artifact named `cpu-4k-video-evidence-<run id>-<attempt>`.

## What the run does, in order

For each trial, the workflow runs the negative controls and the intact small clip control **before** the measured 4K run:

1. Input controls: missing file, truncated image, misleading extension, spaces/Unicode filename, portrait 4K, below-4K image.
2. Prompt controls: blank, unsupported, and two distinct supported motions on the same input.
3. Video controls: intact small clip, wrong resolution, 239 frames, wrong frame rate, truncated output, repeated still frames.
4. Resource controls: deliberately low memory cap (OOM), interrupted run, unwritable output path, stale success output.
5. Measured trial under cgroup v2: generate 240 4K frames, encode with SVT-AV1 preset 11 + `lp=2`, mux to MP4, fully decode and verify dimensions, frame rate, frame count, duration, silence and motion direction.
6. Deterministic SVT-AV1 regression: 7-frame and 120-frame streams encoded twice each; hashes must match byte-for-byte.

## Files to look at in the artifact

- `evidence/<trial>/run/clip.mp4` — the playable clip.
- `evidence/<trial>/run/manifest.json` — source hash, prompt, mode, timings, peak memory, clip hash, verification.
- `evidence/<trial>/run/verification.json` — full verification result.
- `evidence/<trial>/run/cgroup.json` — `memory.max`, `memory.swap.max`, `memory.peak`, `memory.events`, outcome.
- `evidence/<trial>/controls/results.json` — input, prompt and video control results.
- `evidence/<trial>/resource_controls/results.json` — low-cap OOM, interrupted, unwritable and stale controls.
- `evidence/regression/run/regression.json` — 7-frame and 120-frame byte-for-byte SVT-AV1 results.
- `evidence/SUMMARY.md` and `evidence/GATE.json` — one-page results and the final pass/fail gate.
- `evidence/runner_info.json` — runner, CPU, ffmpeg, encoder and CPU-only facts.

## If the run fails

1. Open the failed run.
2. Read the red step log first. If a control failed, the log says which control and why.
3. Download the artifact anyway. It is uploaded even when the job fails.
4. Open `evidence/GATE.json`. It lists every gate that did not pass.
5. Open the failing trial's `run/manifest.failed.json` or `controls/results.json`.
6. Fix the cause, then run the workflow again. Do not edit old evidence to make it pass.

If a control failed for the wrong reason, fix the control and rerun before trusting the measured result.

## Local run (optional, same commands as the runner)

```bash
sudo apt-get update -qq
sudo apt-get install -y -qq ffmpeg python3-pil python3-numpy jq
python3 pipeline/check_assets.py
bash scripts/run_trial.sh source_a_push source_a.png "slow push in toward the center"
python3 pipeline/regression_svt.py --outdir evidence/regression/run
python3 pipeline/summarize.py --evidence evidence
python3 pipeline/gate.py --evidence evidence --trial all --regression true
```

`scripts/run_trial.sh` uses preset 11 with `lp=2` by default. Pass a 4th and 5th argument to override them; an empty 5th argument disables extra SVT-AV1 params. `pipeline/gate.py` also defaults to expecting preset 11 with `lp=2`; use `--expect-preset` and `--expect-svtav1-params` to check other settings.

You need passwordless `sudo` for the cgroup v2 boundary. Without it, the measured memory claim cannot be made.

## Known boundary

The referenced earlier SVT-AV1 handoff and workflow run `51711037245` were not present in the available workspace or connected GitHub account. This repository is a fresh, self-contained reconstruction. Its regression check records the installed encoder version and byte-for-byte determinism instead of claiming the missing pinned upstream/candidate comparison.
