# Novice test log — following only START-HERE.md

This is the first-person record of running the workflow from a clean checkout as a beginner. Failed runs and their artifacts are preserved.

## Run 1 — first attempt (preserved failed run)

- Run: https://github.com/lordwilsonDev/cpu-4k-video-lab/actions/runs/51737851915
- Commit: `e456e2c7c173c75e2c04a4b95482bbfea37bd269`
- Result: **FAIL** at step 6, "Run controls before each measured trial".

What worked:

1. The workflow appeared under **Actions → CPU 4K video pipeline**.
2. The `all` and regression-checked defaults were accepted.
3. The runner installed `ffmpeg` 8.0.1 with `libsvtav1`.
4. `runner_info.json` was written.
5. `pipeline/make_assets.py` created both 3840×2160 test cards and `check_assets.py` passed.

First failure message in the job log:

```text
subprocess.SubprocessError: Exception occurred in preexec_fn.
```

What the artifact showed:

- All 15 input, prompt and video controls passed.
- `resource_low_cap_enforced` and `resource_interrupted_run` failed.
- The measured trial never ran.
- The artifact did **not** contain `GATE.json`.

## First point of confusion, and whether START-HERE got me unstuck

START-HERE says: "Open `evidence/GATE.json`. It lists every gate that did not pass."

I could not follow that step after Run 1 because `GATE.json` was written by the gate step **after** the artifact upload step. The artifact contained `source_a_push/controls/results.json`, but no `GATE.json`.

Recovery: I opened the failing control's `results.json` and the job log instead. That identified the real failure: the cgroup wrapper could not move the child process into the cgroup from the non-root runner user. START-HERE was only partly enough; the instruction to read `GATE.json` was wrong for failed runs.

Fix: the cgroup wrapper now re-executes itself under `sudo` and chowns the evidence back to the runner user. The workflow now runs the gate **before** upload, so later artifacts contain `GATE.json` even for failed runs.

## Run 2 — second attempt (preserved failed run)

- Run: https://github.com/lordwilsonDev/cpu-4k-video-lab/actions/runs/51738339428
- Commit: `dcd8acdaae4bb8147ef6285bc96498bcf3f23d90`
- Result: **FAIL** at step 6.

What improved:

- The cgroup boundary was created and enforced.
- All 15 normal controls passed again.
- The low-cap control was correctly killed with `oom_kill = 2`, `oom_group_kill = 1`, peak `119,996,416` bytes under the requested `120,000,000` byte cap.
- The stale-output and unwritable-output controls passed.

Two control bugs remained:

1. My low-cap pass condition wrongly required peak ≥ cap. The kernel killed the process at a peak just below the requested cap because of page granularity. The OOM event is the correct proof, not `peak >= cap`.
2. The interrupted control used the external `timeout` command. It killed the process before `manifest.failed.json` was written, and cgroup outcome was misread as OOM because the return code was 137 even though `memory_events.oom_kill` was 0.

Fix: the low-cap control now passes on `outcome == oom_killed` and `oom_kill > 0`. Interruption now uses the wrapper's own `--timeout-seconds`, which sends SIGINT to the child process group. OOM is classified only from the cgroup's `memory_events.oom_kill`, not from an arbitrary signal return code. cgroup v2 page-size rounding of `memory.max` is also recorded and accepted.

## Run 3 — first successful measured run

- Run: https://github.com/lordwilsonDev/cpu-4k-video-lab/actions/runs/51738890114
- Commit: `4eacbe32f207366005b04697302934da4694c4ad`
- Result: **PASS**

All steps passed:

- Step 6 controls and measured trials: **success**.
- Step 7 deterministic SVT-AV1 regression: **success**.
- Step 8 summary: **success**.
- Step 9 artifact upload: **success**.
- Step 10 gate: **success**.

Measured results:

| Trial | Clip bytes | Peak memory bytes | Total seconds | Direction delta (960×540 ring radius) |
|---|---:|---:|---:|---:|
| source_a_push | 1,437,663 | 5,656,227,840 | 29.834 | +22.567 px |
| source_a_pull | 1,484,344 | 5,663,105,024 | 29.357 | −22.551 px |
| source_b_push | 2,068,308 | 5,722,517,504 | 32.519 | +22.553 px |

Remaining delivery defect found by this novice test: the artifact still lacked `GATE.json` because the gate step still ran after upload. The summary also listed the regression folder as a failed trial because it has a `run/` directory.

Fix: gate now runs before upload; summary ignores the `regression` folder when collecting trials.

## Final clean run

- Run: https://github.com/lordwilsonDev/cpu-4k-video-lab/actions/runs/51740453524
- Commit: `2c41fa2249f0629460da7f0acaeafdc2b15005c8`
- Result: **PASS**

All steps passed, including gate before upload. The artifact contains `GATE.json` with `pass: true` and all three clips. Clip SHA-256 values are identical to Run 3.

| Trial | Clip bytes | Peak memory bytes | Total seconds | Direction delta (960×540 ring radius) |
|---|---:|---:|---:|---:|
| source_a_push | 1,437,663 | 5,720,133,632 | 31.327 | +22.567 px |
| source_a_pull | 1,484,344 | 5,692,030,976 | 32.618 | −22.551 px |
| source_b_push | 2,068,308 | 5,728,964,608 | 35.413 | +22.553 px |

First bottleneck remains memory headroom: highest peak is 5,728,964,608 bytes, about 95.5% of 6,000,000,000.

## What I would tell the next beginner

1. Follow START-HERE.md. Use `trial = all` and keep regression checked.
2. If the job fails, open the job log first, then download the artifact anyway.
3. Open `GATE.json` for the list of failed gates, then the trial's `controls/results.json` or `run/manifest.failed.json`.
4. If an artifact's folder layout looks different from the docs, the archive root is the contents of `evidence/`; the clips are under `<trial>/run/clip.mp4`.
5. Do not edit old evidence. Rerun after a fix. Failed runs 51737851915 and 51738339428 stay in the history.

## Later default change

The measured trials above used preset 10. A later experiment and main-workflow run (https://github.com/lordwilsonDev/cpu-4k-video-lab/actions/runs/51752123322) verified preset 11 with `lp=2` on all three trials. It is now the workflow default, so a new run with the default inputs encodes with preset 11 + `lp=2`. See [MAIN_PRESET11_RUN.md](MAIN_PRESET11_RUN.md).
