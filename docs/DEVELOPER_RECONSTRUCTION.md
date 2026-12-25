# Developer reconstruction — CPU-only 4K video pipeline

This is the expert handoff of the implementation that actually ran on GitHub Actions. The passing measured run is linked from [PASS_FAIL_TABLE.md](PASS_FAIL_TABLE.md) and [EVIDENCE.md](EVIDENCE.md).

## Missing starting point

The requested earlier SVT-AV1 handoff, workflow run `51711037245`, and its pinned upstream/candidate revisions were not present in the workspace, local git history, or the connected GitHub account. The repository therefore starts from a fresh reconstruction. The earlier 7-frame/120-frame encoder baseline is **UNVERIFIED**; this repo supplies a new deterministic SVT-AV1 regression on the installed encoder instead of claiming the missing comparison.

## Entry points

| Entry point | Purpose |
|---|---|
| `.github/workflows/cpu-4k-video.yml` | Manual `workflow_dispatch` job, 45-minute timeout, `ubuntu-latest`. Inputs: `trial` (`all`, `source_a_push`, `source_a_pull`, `source_b_push`), `run_regression` (boolean), `preset` (default `11`), and `svtav1_params` (default `lp=2`). |
| `scripts/run_trial.sh <trial> <source> <prompt> [preset] [svtav1_params]` | Runs the 15 normal controls and 4 resource controls, then the measured trial under `cgroup_run.py`. Preset defaults to 11 and params to `lp=2`; explicit empty params disable extras. |
| `pipeline/run_pipeline.py --source ... --prompt ... --outdir ...` | Measured pipeline: validate → generate → encode → mux → verify → manifest. |
| `pipeline/cgroup_run.py --outdir ... --limit-bytes 6000000000 --swap-max 0 -- <command>` | Creates the cgroup v2 boundary, runs the command tree inside it, records memory files, classifies outcome. |
| `pipeline/regression_svt.py` | Two independent SVT-AV1 encodes of identical 7-frame and 120-frame 4K streams; byte-for-byte hash comparison. |
| `pipeline/controls.py` | 15 input, prompt and video controls including one intact small AV1 clip. |
| `pipeline/resource_controls.py` | Low-cap OOM, interrupted run, unwritable output, stale output. |
| `pipeline/gate.py` | Fails the job unless every required trial, control, cgroup field, encoder setting and regression result passes. By default it expects preset 11 with `lp=2`; the experiment workflow passes `--skip-encoder-expectation`. |

## Block contracts

| ID | Block | Entry point | Dependencies | Input format | Output format | Limits | Errors | Reproducible test |
|---|---|---|---|---|---|---|---|---|
| C1 | Image reader | `validate_input.py:validate_source` | Pillow | PNG/JPEG path | dict: SHA-256, bytes, WxH, format | Exists; full decode; extension matches content; exactly 3840×2160; portrait 4K and below-4K rejected | `missing_file`, `truncated_or_invalid_image`, `extension_mismatch`, `portrait_4k`, `below_required_resolution`, `wrong_dimensions`; exit 2 | `python3 pipeline/validate_input.py --source assets/source_a.png`; negative cases in `controls.py` |
| C2 | Prompt interpreter | `prompts.py:interpret_prompt` | stdlib | text | dict: prompt_id, direction, zoom_start, zoom_end | Only the two exact prompts (case/space normalized) | `blank_prompt`, `unsupported_prompt`; exit 3 | `python3 pipeline/prompts.py --prompt "slow push in toward the center"`; negative cases in `controls.py` |
| C3 | Motion / frame generator | `render.py:generate_frames` | ffmpeg `zoompan` | 4K PNG + zoom spec | raw yuv420p stream file | 3840×2160; 24 fps; 240 frames; 2,985,984,000 raw bytes | `tool_error`, `generation_size_mismatch`; exit 5 | `run_pipeline.py`; `video_intact_control`; `video_239_frames` |
| C4 | Frame transport | raw file written by C3, read by C5 | filesystem | 4K yuv420p frames | same bytes to encoder | Disk buffer only; no all-frames-in-RAM list; stages are sequential | Same size check as C3 | Inspect `raw.yuv` size before cleanup; `run_pipeline.py` checks exact bytes |
| C5 | Encoder | `render.py:encode_ivf`, `mux_mp4` | ffmpeg + `libsvtav1` | raw yuv420p | IVF AV1 → MP4 (stream copy) | preset 11, CRF 42, GOP 24, `-svtav1-params lp=2`; silent; fast-start | `encoder_missing`, `tool_error`; exit 5 | `python3 pipeline/regression_svt.py`; measured clips |
| C6 | Verifier | `verify.py:verify_video` | ffprobe, ffmpeg, Pillow, numpy | MP4 | dict of checks, failures, observed values | AV1; 3840×2160; 24/1 fps; 240 decoded frames; 10.000 s; no audio; 240 unique frame hashes; ring radius delta ≥ 5 px with correct slope sign | `decode_error`, `codec_mismatch`, `resolution_mismatch`, `fps_mismatch`, `frame_count_mismatch`, `duration_mismatch`, `audio_stream_present`, `motion_missing`, `motion_direction_mismatch`; exit 6 | `python3 pipeline/verify.py --video <clip> --direction in`; negative fixtures in `controls.py` |
| C7 | Artifact uploader | `actions/upload-artifact@v4` | Actions | `evidence/` directory | ZIP artifact | `if: always()`; 30-day retention | Upload step fails if no files found | Run artifact download and inspect `<trial>/run/clip.mp4` + `GATE.json` |
| R1 | Runner | GitHub Actions | `ubuntu-latest` | workflow dispatch | logs/artifact | Manual only; job timeout 45 min; CPU-only | Job fails on gate failure | `runner_info.json` in artifact |
| M1 | Memory guard | `cgroup_run.py` | cgroup v2 + passwordless sudo | command tree | `cgroup.json` | `memory.max` requested 6,000,000,000 → kernel 5,999,996,928; `memory.swap.max=0`; `memory.oom.group=1`; child moved into `cgroup.procs` in `preexec`; process group `setsid` for interrupt | OOM kill = exit 8, timed out = exit 7, child failure = child code | Resource controls; passing `cgroup.json` files |

Stable exit codes are defined in `pipeline/errors.py`: 2 input, 3 prompt, 4 output, 5 tool, 6 verify, 7 interrupted, 8 memory, 9 regression.

## Measured execution path

For each trial the workflow runs:

```bash
python3 pipeline/controls.py --outdir evidence/<trial>/controls
python3 pipeline/resource_controls.py --outdir evidence/<trial>/resource_controls
python3 pipeline/cgroup_run.py \
  --outdir evidence/<trial>/run --limit-bytes 6000000000 --swap-max 0 \
  --label <trial> -- \
  python3 pipeline/run_pipeline.py \
    --source assets/<source>.png \
    --prompt "<prompt>" \
    --outdir evidence/<trial>/run --run-id <trial> \
    --preset 11 --svtav1-params lp=2
```

`run_pipeline.py`, `run_trial.sh` and the main workflow default to preset 11 with `--svtav1-params lp=2`; the workflow passes the values from its dispatch inputs.

Inside `run_pipeline.py`, stages are timed separately:

```bash
# generation (C3/C4)
ffmpeg -loop 1 -framerate 24 -i source.png -frames:v 240 \
  -vf "zoompan=z='1.0+(1.15-1.0)*on/239':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=3840x2160:fps=24,format=yuv420p" \
  -an -f rawvideo -pix_fmt yuv420p raw.yuv

# encode (C5)
ffmpeg -f rawvideo -pix_fmt yuv420p -s 3840x2160 -r 24 -i raw.yuv \
  -c:v libsvtav1 -preset 11 -crf 42 -g 24 -svtav1-params lp=2 -an -f ivf encoded.ivf

# mux
ffmpeg -r 24 -i encoded.ivf -c copy -an -movflags +faststart clip.mp4
```

The raw stream is sequential: generation finishes and its exact byte size is checked before the encoder starts. That is the bounded transport; no list of 240 full-resolution frames is held in Python memory. There is no concurrent producer/encoder pipeline, so there is no backpressure wait to test; the tradeoff is a temporary 2.99 GB file that is removed after encoding.

## cgroup v2 boundary

`cgroup_run.py`:

1. Re-executes itself under `sudo -n` because cgroup pseudo-files are root-owned.
2. Enables the memory controller at the root `cgroup.subtree_control` if needed.
3. Creates `/sys/fs/cgroup/cpu4k-<label>-<pid>-<time>`.
4. Writes `memory.max`, `memory.swap.max`, and `memory.oom.group`.
5. Starts the measured command with `preexec_fn` that calls `os.setsid()` and writes its own PID to `cgroup.procs` **before exec**, so the child and all descendants are inside the boundary.
6. Waits; optional `--timeout-seconds` sends SIGINT to the child process group.
7. Reads `memory.max`, `memory.swap.max`, `memory.peak`, `memory.events`, `memory.current`, `memory.swap.current`, and `cgroup.procs`.
8. Kills any leftover processes, chowns evidence back to the runner user, writes `cgroup.json`, and removes the cgroup.

The kernel stores `memory.max` as `5,999,996,928` bytes because it rounds the requested `6,000,000,000` down to a page multiple. The gate accepts an effective cap within 4096 bytes below the requested cap and separately requires `memory.peak < 6,000,000,000`.

Measured peaks in the default run 51752123322 (preset 11 + `lp=2`):

| Trial | `memory.peak` bytes | `memory.max` | `memory.swap.max` | `memory.events` | Outcome |
|---|---:|---:|---:|---|---|
| source_a_push | 5,115,469,824 | 5,999,996,928 | 0 | all zero | ok |
| source_a_pull | 5,134,970,880 | 5,999,996,928 | 0 | all zero | ok |
| source_b_push | 5,165,527,040 | 5,999,996,928 | 0 | all zero | ok |
| regression | 3,261,177,856 | 5,999,996,928 | 0 | all zero | ok |

## CPU-only evidence

From `runner_info.json` in the passing artifact:

- Runner: GitHub Actions `ubuntu-latest`, image `ubuntu26`, version `20261214.36.1`, Linux 7.0.0-1024-azure, 4 vCPU.
- `/dev/nvidia*`: none. `nvidia-smi`: absent. `/dev/dri/card1`: present but not used by any pipeline command.
- Model-service-like environment variable names: none.
- ffmpeg 8.0.1-3ubuntu2 from `/usr/bin/ffmpeg`, built with `--enable-libsvtav1`; software encoder `libsvtav1`.
- Python 3.14.4, Pillow 12.1.1, numpy 2.3.5.
- No model SDK is imported. The only commands are Python, ffmpeg/ffprobe, and standard OS tools. `remote_services = none`.

## Mode label and resolution

- Mode: **procedural image motion**. The prompt changes a camera zoom; it does not generate new scene content.
- Generation resolution: 3840×2160. Export resolution: 3840×2160. No upscaling path is used.
- Supported prompts: only the two zoom directions. All other prompts are rejected with exit 3.

## SVT-AV1 regression

`regression_svt.py` generates 4K raw frames and encodes two independent runs for `7` and `120` frames with:

- ffmpeg `libsvtav1`, preset 10, CRF 42, GOP 24, `-svtav1-params lp=1`.
- Run 1 vs Run 2 SHA-256 must match byte-for-byte.

Passing result on Run 3:

- 7 frames: `a0c42a997a9061c7e752830c1fde71a20568709f6c916047fb60c34a924b0984`, 80,556 bytes, byte-identical.
- 120 frames: `8576ff2e36f4fba1ee80fa7910fe110021c18a6da2005fce28b3a35377cd0a0d`, 758,248 bytes, byte-identical.

This is a determinism check, not the missing upstream-vs-candidate check. The regression intentionally stays on preset 10 with `lp=1`. Encoding speed is measured for the main clips (21.252–26.767 encode fps in run 51752123322); no encoding speedup against an external candidate is claimed because no candidate revision exists.

## First bottleneck and next test

First bottleneck: **memory near the cap**. In the preset 10 final run 51740453524 the highest peak was 5,728,964,608 bytes, about 95.5% of the 6,000,000,000 byte limit (271 MB headroom). It was not an OOM, but it was the tightest constraint.

Next test: SVT-AV1 preset 11 with `lp=2` on the same raw stream, comparing `memory.peak` and `encode_seconds` separately while keeping full decode and motion checks. This was run in the experiment (51743930041) and then in the main workflow across all three trials (51752123322). It passed and lowered peak memory on every trial, so preset 11 + `lp=2` is now the default. Highest peak is 5,165,527,040 bytes, leaving 834,472,960 bytes of headroom. See [MAIN_PRESET11_RUN.md](MAIN_PRESET11_RUN.md).

## Regression retrieval conditions

Rerun the controls and regression whenever any of these changes:

- ffmpeg, `libsvtav1`, Pillow or numpy version;
- source image generator or its SHA-256;
- prompt mapping, zoom range, frame count, fps, resolution or CRF/preset/GOP;
- cgroup wrapper, verifier thresholds, or motion-marker geometry;
- runner image.

A later run should retrieve the 7-frame and 120-frame regression, the 15 normal controls and the 4 resource controls before trusting a new measured clip.

## Known contradictory / missing details corrected in this handoff

1. The referenced handoff pinned revisions were unavailable; the repo records that instead of claiming they were used.
2. The first artifact lacked `GATE.json` because gate ran after upload; the workflow now gates before upload.
3. The summary listed `regression/` as a failed trial; `summarize.py` now excludes it.
4. The cgroup cap is page-rounded by the kernel; the gate now checks the effective cap and the requested cap separately.
