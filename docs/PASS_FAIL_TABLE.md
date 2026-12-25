# PASS / FAIL / UNVERIFIED table

Final preset 10 Actions run (historical baseline): https://github.com/lordwilsonDev/cpu-4k-video-lab/actions/runs/51740453524

Current default verified run (preset 11 + `lp=2`, all three trials): https://github.com/lordwilsonDev/cpu-4k-video-lab/actions/runs/51752123322. Evidence artifact: `cpu-4k-video-evidence-51752123322-1`. All three trials passed the same controls, cgroup boundary, full decode and motion checks; peak memory was 5,115,469,824 / 5,134,970,880 / 5,165,527,040 bytes. See [MAIN_PRESET11_RUN.md](MAIN_PRESET11_RUN.md).

Final evidence artifact for the preset 10 baseline: `cpu-4k-video-evidence-51740453524-1` on that run. The artifact root is the contents of `evidence/`.

| Requirement | Status | Evidence |
|---|---|---|
| Silent 3840×2160, 24 fps, exactly 240 decoded frames, 10.000 s playable clip | **PASS** | Three clips, each `verification.ok=true`: 3840×2160, 24/1 fps, 240 decoded frame hashes, format and stream duration 10.0 s, no audio stream, AV1. See each `<trial>/run/verification.json`. |
| Peak memory below 6,000,000,000 bytes across generation, rendering, children, encode, mux, verify | **PASS** | One cgroup per trial: peaks 5,720,133,632 / 5,692,030,976 / 5,728,964,608 bytes. All below 6,000,000,000. `memory.events` all zero. |
| Swap disabled for measured process group | **PASS** | `memory.swap.max = 0`; `memory.swap.current = 0` in all measured `cgroup.json` files. |
| One enforced cgroup v2 boundary containing the full measured process tree | **PASS** | `memory.max` requested 6,000,000,000, kernel effective 5,999,996,928; child writes its PID to `cgroup.procs` before exec; `cgroup.procs` empty after exit; outcome `ok`. |
| Capture `memory.max`, `memory.swap.max`, `memory.peak`, `memory.events` | **PASS** | All four are in every measured `run/cgroup.json`; `runner_info.json` records cgroup v2 mount and root files. |
| Low-cap control demonstrates enforcement | **PASS** | `resource_low_cap_enforced`: 300 MB allocation under 120,000,000 byte cap; outcome `oom_killed`; `memory.events.oom_kill=2`, `oom_group_kill=1`; exit 8. |
| Start from one approved 4K image, then a second visually different approved 4K image; confirm dimensions and hashes | **PASS** | `assets/manifest.json` and `assets/source_a.png`, `assets/source_b.png` in artifact. Both 3840×2160. Source A SHA-256 `343444e59bd7f900bb7813971a7d0b61ca2fe86edd1c7afdc3af49effc6b0a5e`; Source B `0c78b9bac089155c1e45d427d0516c79901676ab3d10fdad16e556984431c11b`. The cards are visually different public-safe synthetic test cards generated deterministically by `pipeline/make_assets.py`. |
| Hold first image fixed; run two motion prompts on the same input | **PASS** | `source_a_push` and `source_a_pull` both use Source A hash above. Push: zoom 1.00→1.15. Pull: zoom 1.15→1.00. |
| Show decoded motion matches each requested direction | **PASS** | Sampled green-ring radius at 960×540: push `150.241→172.808` px (delta `+22.567`, slope `+0.094434` px/frame); pull `172.779→150.228` px (delta `−22.551`, slope `−0.094277`). `source_b_push`: `150.255→172.808`, delta `+22.553`. 240 unique decoded frame hashes per clip. |
| Record generation time, encode time, verification time, elapsed time to verified file separately; render speed separately | **PASS** | `manifest.json.timings` and `render_speed`: see table below. Elapsed total is measured from validation start through verification completion. |
| Keep byte-for-byte SVT-AV1 regression check | **PASS** | `regression/run/regression.json`: 7-frame and 120-frame streams each encoded twice with `libsvtav1 lp=1`; both pairs byte-identical. Hashes listed in EVIDENCE.md. |
| Measure encoding speedup separately | **UNVERIFIED** | Encode speed is recorded per clip (15.843–20.211 fps), but no upstream/candidate pair exists to compare, so no speedup is claimed. |
| Start from existing SVT-AV1 handoff, workflow/evidence run 51711037245, pinned upstream/candidate revisions, earlier 7/120 baseline | **FAIL** | Handoff, repository, run 51711037245 and pinned revisions were not found in workspace or connected GitHub account. This is a fresh self-contained reconstruction. The earlier baseline is not available. |
| Pass 1: follow only START-HERE.md; preserve first attempt, first confusion, recovery | **PASS** | `docs/NOVICE_LOG.md`; failed runs 51737851915 and 51738339428 preserved; first confusion was missing `GATE.json` in the failed artifact, fixed by gating before upload. |
| Run negative controls and intact control before each measured trial | **PASS** | Each trial has `controls/results.json` (15/15 pass, including `video_intact_control`) and `resource_controls/results.json` (4/4 pass) written before the measured run. |
| Input cases: missing, truncated, misleading extension, spaces/Unicode, portrait 4K, below 4K | **PASS** | `input_missing_file`, `input_truncated_image`, `input_misleading_extension`, `input_spaces_unicode_filename`, `input_portrait_4k`, `input_below_4k` all pass in every trial's controls. |
| Prompt cases: blank, unsupported, two distinct supported motions on same input | **PASS** | `prompt_blank`, `prompt_unsupported`, `prompt_supported_pair` pass; measured push/pull produce opposite ring slopes on the same Source A. |
| Video cases: 239 frames, wrong resolution, wrong fps, truncated output, repeated still frames | **PASS** | `video_239_frames` → `frame_count_mismatch`; `video_wrong_resolution` → `resolution_mismatch`; `video_wrong_fps` → `fps_mismatch`; `video_truncated_output` → decode/frame-count failure; `video_repeated_still_frames` → `motion_missing`. None reported as success. |
| Resource cases: low cap OOM, interrupted run, unwritable output; distinct outcomes; partial/stale cannot pass | **PASS** | `resource_low_cap_enforced` (OOM, exit 8), `resource_interrupted_run` (SIGINT via wrapper, no success manifest, failure manifest written), `resource_unwritable_output` (exit 4, `output_error`), `resource_stale_output` (stale manifest/clip removed, exit 3 `unsupported_prompt`). |
| Delivery manifest identifies playable file, version, image, prompt, mode | **PASS** | `manifest.json` includes `pipeline_version`, `clip.filename`, `source.sha256` + dimensions, `prompt.normalized` + direction + zoom, `mode_label="procedural image motion"`, timings, memory, verification, runner. |
| Pass 2: stable IDs, connected components/controls/connections, passing and broken example, prediction check | **PASS** | `docs/EXPERT_MAP.md` with C1–C7, R1, M1, K1–K8, arrows, two examples and prediction checks. |
| Pass 3: reconstruct every block with entry point, dependencies, formats, limits, errors, tests | **PASS** | `docs/DEVELOPER_RECONSTRUCTION.md` block contract table, commands, exit codes, cgroup, regression, bottleneck and next test. |
| Manual bounded Actions workflow | **PASS** | `.github/workflows/cpu-4k-video.yml`, `workflow_dispatch`, job `timeout-minutes: 45`; passing run link above. |
| Record runner, CPU backend, tool versions, commit IDs, input hashes | **PASS** | `runner_info.json` and each `manifest.json.runner`; ffmpeg 8.0.1-3ubuntu2 with `libsvtav1`; Python 3.14.4; Pillow 12.1.1; numpy 2.3.5; GitHub SHA recorded. |
| Prove CPU-only execution and no remote service | **PASS** | No `/dev/nvidia*`, no `nvidia-smi`, no model-service-like env names, no model SDK import; only ffmpeg/ffprobe/Python/OS tools; `remote_services="none"`. `/dev/dri/card1` exists but is not used. |
| Stream frames through bounded buffers; producer/encoder backpressure | **PASS (sequential design)** | Generation streams 240 frames to a raw yuv420p file, checks exact 2,985,984,000 bytes, then encoder reads it. No all-frames-in-RAM buffer. Stages are sequential, so there is no concurrent producer to wait; the bounded transport is the disk buffer. |
| Label actual mode; record generation and export resolutions | **PASS** | `mode_label="procedural image motion"`; generation resolution 3840×2160; export resolution 3840×2160; no upscaling. |
| Full decode checks dimensions, frame rate, frame count, duration, motion | **PASS** | `verify.py` runs ffprobe `-count_frames`, full `framemd5` decode, audio-stream check, sampled ring radius and direction. All checks true for all three clips. |
| Genuine model-generated motion under CPU/memory limits | **UNVERIFIED (not attempted)** | This milestone is explicitly procedural image motion. No local generative video model was tested, so no blocker for a model backend is claimed. |
| Final handoff: clips, beginner steps, novice log, diagrams, reconstruction, table, run link, filenames, prompts, commands, timings, peak memory, manifests, first bottleneck, next test, regressions | **PASS** | This repo's `START-HERE.md`, `docs/`, and the artifact linked above. |

## Raw timings (final run)

| Trial | Validation s | Generation s | Encode s | Mux s | Verification s | Total to verified s | Generation fps | Encode fps | End-to-end fps |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| source_a_push | 0.109341 | 10.613477 | 12.009627 | 0.069513 | 8.484226 | 31.326828 | 22.6128 | 19.9840 | 7.6612 |
| source_a_pull | 0.111244 | 12.086302 | 11.874460 | 0.071903 | 8.433132 | 32.618219 | 19.8572 | 20.2114 | 7.3579 |
| source_b_push | 0.087370 | 10.931814 | 15.148729 | 0.082181 | 9.122712 | 35.413037 | 21.9543 | 15.8429 | 6.7772 |

## First bottleneck and next test

- **First bottleneck:** memory. In the preset 10 baseline, highest peak 5,728,964,608 bytes was about 95.5% of the 6,000,000,000 byte limit (271,035,392 bytes headroom).
- **Follow-up completed:** SVT-AV1 preset 11 + `lp=2` was tested on the same raw stream, then run across all three trials in the main workflow (51752123322). It passed full decode and motion checks and lowered peak memory on every trial. Highest peak is now 5,165,527,040 bytes (834,472,960 bytes headroom). It is the default for measured trials; the gate expects preset 11 with `lp=2` unless a dispatch overrides it.

## Regression check and retrieval

Controls and the 7/120-frame byte-for-byte regression must be rerun before trusting a measured clip after any change to ffmpeg/libsvtav1, source generator, prompt mapping, zoom/fps/frame settings, cgroup wrapper, verifier thresholds, or runner image.
