# Main workflow run with preset 11 + `lp=2`

Run: https://github.com/lordwilsonDev/cpu-4k-video-lab/actions/runs/51752123322

Commit: `5812acd8420ec0726b5e0a46696a146eba4ab575`

Evidence artifact: `cpu-4k-video-evidence-51752123322-1` (artifact ID 17834833914, 8,883,837 bytes).

Final comparison run: https://github.com/lordwilsonDev/cpu-4k-video-lab/actions/runs/51740453524 (preset 10, no extra params).

## Setup

- Manual dispatch of `.github/workflows/cpu-4k-video.yml` with `trial=all`, `run_regression=true`, `preset=11`, `svtav1_params=lp=2`. These are now the workflow defaults.
- All three measured trials used Source A push, Source A pull, and Source B push with the same prompts as the final run.
- Each trial ran 15/15 normal controls and 4/4 resource controls, then one cgroup v2 boundary with `memory.max = 6000000000` requested and `memory.swap.max = 0`.
- The gate now also checks the encoder preset and `-svtav1-params` recorded in each trial manifest. `GATE.json` shows `expected_preset: 11`, `expected_svtav1_params: "lp=2"`, `pass: true`, `failures: []`.
- All workflow steps succeeded.

## Results compared with the final run

| Trial | Prompt | Final run `memory.peak` bytes | New `memory.peak` bytes | Peak delta | Final encode s | New encode s | Encode delta | Final total s | New total s | Encode fps |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| source_a_push | slow push in toward the center | 5,720,133,632 | 5,115,469,824 | −604,663,808 B (−10.57%) | 12.009627 | 9.043143 | −2.966484 s (−24.70%) | 31.326828 | 31.375178 | 26.5394 |
| source_a_pull | slow pull back from the center | 5,692,030,976 | 5,134,970,880 | −557,060,096 B (−9.79%) | 11.874460 | 8.966162 | −2.908298 s (−24.49%) | 32.618219 | 30.205479 | 26.7673 |
| source_b_push | slow push in toward the center | 5,728,964,608 | 5,165,527,040 | −563,437,568 B (−9.84%) | 15.148729 | 11.293268 | −3.855461 s (−25.45%) | 35.413037 | 33.793862 | 21.2516 |

Highest `memory.peak` in this run: **5,165,527,040** bytes (86.1% of the 6,000,000,000-byte cap). Headroom: **834,472,960** bytes.

Final run highest peak was 5,728,964,608 bytes (271,035,392 bytes headroom).

The final run and this run used different runner instances. The earlier same-run experiment showed that preset 11 + `lp=2` keeps encode time about the same as preset 10 (−0.11%) while lowering peak memory by 9.59%. This run confirms the memory drop on all three trials.

## Raw stream hashes

- `source_a_push`: `15bc20d1fb3f9270791eb09fe691072b7537e1d5e45ad4e3c4c9ba3cad315c02` (same as the preset 11 experiment stream).
- `source_a_pull`: `145422cbe8ca45157c361a40024b1dbf7e9f0a63ff94ff9213cad65c4a85d92a`.
- `source_b_push`: `c886a2e0629cfc56b5d1af131277f6e05b632f060f1d8a6003c73d09973a5af6`.

## Verification and regression

All three trials passed the full verifier:

- AV1, 3840×2160, 24/1 fps, 240 decoded frames, 10.000 s, no audio stream.
- 240 unique frame hashes per clip.
- Ring delta: push `+22.567` px (slope `+0.094434`), pull `−22.551` px (slope `−0.094277`), Source B push `+22.553` px (slope `+0.094395`). The pull-direction check passed.
- `memory.swap.max = 0`, `memory.events` all zero, cgroup outcome `ok`.

Observed result: all three clips are byte-for-byte identical to the final run clips, with the same SHA-256 values:

- `source_a_push`: `c7a84875824842f5b81524ed43b73d920f5599caf8d82e1b2133109846ace8cc`
- `source_a_pull`: `f1c1d01f19c8a891a22070897223cf08a8342877ee703b32597c7f54f9be6ee8`
- `source_b_push`: `b4cf46f96d8dfb3eb8b598867ffbf98e1491a55459c6dbc2725062d4b06a57f5`

Commands in each manifest show `-preset 11 -svtav1-params lp=2`. The earlier preset 11 experiment produced a different clip hash on a different runner, so byte identity with the final run is not guaranteed across runs.

Deterministic regression still passed:

- 7 frames: byte-identical, SHA-256 `a0c42a997a9061c7e752830c1fde71a20568709f6c916047fb60c34a924b0984`.
- 120 frames: byte-identical, SHA-256 `8576ff2e36f4fba1ee80fa7910fe110021c18a6da2005fce28b3a35377cd0a0d`.
- Regression cgroup peak: 3,261,177,856 bytes.

## Result

Preset 11 + `lp=2` passed the main workflow across all three trials, including the pull-direction check, with lower peak memory on every trial and 834 MB of headroom. It is now the default for all measured trials in the main workflow, `scripts/run_trial.sh`, `pipeline/run_pipeline.py`, and `pipeline/gate.py`. The gate expects preset 11 with `lp=2` unless a dispatch overrides the inputs or the experiment workflow skips this check. The deterministic regression intentionally stays on preset 10 with `lp=1`.

## Artifacts

- Evidence artifact: `cpu-4k-video-evidence-51752123322-1`.
- Local handoff copies: `handoff/main_preset11/MAIN_PRESET11_REPORT.md`, `handoff/main_preset11/MAIN_PRESET11_REPORT.json`, `handoff/main_preset11/GATE.json`, `handoff/main_preset11/SUMMARY.md`, and the three playable clips.
