# CPU 4K video lab

A CPU-only 4K image-to-video milestone on a standard GitHub-hosted Linux runner.

- Mode: **procedural image motion** (prompt-controlled camera zoom, no model inference).
- Output: 3840 × 2160, 24 fps, 240 decoded frames, 10.000 s, silent AV1 MP4.
- Memory: one cgroup v2 boundary, `memory.max = 6000000000` bytes, `memory.swap.max = 0`.
- Prompt pair: `slow push in toward the center` and `slow pull back from the center`.
- Sources: two public-safe synthetic 4K PNG test cards generated deterministically by `pipeline/make_assets.py`; dimensions and SHA-256 hashes are recorded before use and copied into the evidence artifact.
- Encoder default: SVT-AV1 preset 11, CRF 42, GOP 24, with `-svtav1-params lp=2`. The gate checks this default unless a dispatch overrides it.

Default verified run: https://github.com/lordwilsonDev/cpu-4k-video-lab/actions/runs/51752123322 (preset 11 + `lp=2`, all three trials)

Earlier preset 10 final run: https://github.com/lordwilsonDev/cpu-4k-video-lab/actions/runs/51740453524

Start with [START-HERE.md](START-HERE.md).

Documentation:

- [Novice test log](docs/NOVICE_LOG.md)
- [Connected block map](docs/EXPERT_MAP.md)
- [Developer reconstruction](docs/DEVELOPER_RECONSTRUCTION.md)
- [Pass/FAIL/UNVERIFIED table](docs/PASS_FAIL_TABLE.md)
- [Evidence notes](docs/EVIDENCE.md)
- [Preset 11 experiment](docs/PRESET11_EXPERIMENT.md)
- [Main workflow with preset 11 + lp=2](docs/MAIN_PRESET11_RUN.md)

The earlier SVT-AV1 handoff and run 51711037245 were unavailable. This repo records that gap and provides a fresh deterministic SVT-AV1 regression instead.
