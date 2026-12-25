# Preset 11 experiment

Experiment run: https://github.com/lordwilsonDev/cpu-4k-video-lab/actions/runs/51743930041

Final comparison run: https://github.com/lordwilsonDev/cpu-4k-video-lab/actions/runs/51740453524

## Setup

- Source A (`343444e59bd7f900bb7813971a7d0b61ca2fe86edd1c7afdc3af49effc6b0a5e`), prompt `slow push in toward the center`.
- Three full measured trials, each in one cgroup v2 boundary with `memory.max = 6000000000` requested and `memory.swap.max = 0`.
- Same raw yuv420p stream for all three trials: SHA-256 `15bc20d1fb3f9270791eb09fe691072b7537e1d5e45ad4e3c4c9ba3cad315c02`, 2,985,984,000 bytes.
- Each trial ran 15/15 normal controls and 4/4 resource controls, then the full decode, frame-count, duration, silence, and ring-direction verifier.
- Deterministic SVT-AV1 7-frame and 120-frame regression also passed byte-for-byte.

## Comparison against the final run (preset 10)

| Variant | Encode s | Encode delta | `memory.peak` bytes | Peak delta | Encode fps | Total s | Verify | Frames |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| Final run preset 10 (different runner instance) | 12.009627 | baseline | 5,720,133,632 | baseline | 19.9840 | 31.326828 | True | 240 |
| Same-run preset 10 baseline | 9.246881 | −2.762746 s (−23.00%) | 5,658,640,384 | −61,493,248 B (−1.07%) | 25.9547 | 31.220096 | True | 240 |
| Preset 11 | 9.307977 | −2.701650 s (−22.50%) | 5,686,304,768 | −33,828,864 B (−0.59%) | 25.7843 | 29.027286 | True | 240 |
| Preset 11 + `lp=2` | 9.236296 | −2.773331 s (−23.09%) | 5,115,916,288 | −604,217,344 B (−10.56%) | 25.9844 | 31.417968 | True | 240 |

The final run and this experiment ran on different runner instances, so absolute encode time was about 2.7 s faster in every experiment trial. The same-run preset 10 baseline is the fair comparison for the encoder change.

## Comparison against the same-run preset 10 baseline

| Variant | `memory.peak` delta | Peak % | Encode time delta | Encode % | Total time delta |
|---|---:|---:|---:|---:|---:|
| Preset 11 | +27,664,384 B | +0.49% | +0.061096 s | +0.66% | −2.192810 s |
| Preset 11 + `lp=2` | −542,724,096 B | −9.59% | −0.010585 s | −0.11% | +0.197872 s |

## Verification

All three experiment clips passed the same verifier:

- AV1, 3840×2160, 24/1 fps, 240 decoded frames, 10.000 s, no audio.
- 240 unique frame hashes per clip.
- Ring-radius delta `+22.567` px for the push direction.
- cgroup outcome `ok`, swap max `0`, all `memory.events` zero.

Clip SHA-256 values differ from the final run and from each other. SVT-AV1 without `lp=1` does not produce byte-identical output across runs on this runner. The deterministic regression still uses `lp=1` and remains byte-identical.

## Result

Adopt **preset 11 with `lp=2`**. It lowers peak memory by about 543 MB (9.59%) versus the same-run preset 10 baseline and keeps encode time about the same. It also keeps 884,083,712 bytes of headroom under the 6,000,000,000-byte cap. Preset 11 alone does not lower peak memory. This is now the default for measured trials in the main workflow, `scripts/run_trial.sh`, `pipeline/run_pipeline.py`, and `pipeline/gate.py`.

Follow-up: the main workflow ran with preset 11 and `lp=2` across all three trials, including the pull-direction check, in run https://github.com/lordwilsonDev/cpu-4k-video-lab/actions/runs/51752123322. All three trials passed and peak memory dropped on every trial; see [MAIN_PRESET11_RUN.md](MAIN_PRESET11_RUN.md).

## Artifacts

- Evidence artifact: `cpu-4k-preset11-evidence-51743930041-1`.
- Local handoff copies: `handoff/preset11/PRESET11_REPORT.md`, `handoff/preset11/PRESET11_REPORT.json`, and the three playable clips.
