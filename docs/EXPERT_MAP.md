# Connected block map — explained simply, with exact rules

The pipeline is a chain of small machines. Each machine receives something, changes it, and passes it on. A control is a rule that can stop the chain.

## Stable IDs

| ID | Block | One simple sentence | Exact rule beside it |
|---|---|---|---|
| C1 | Image reader | It opens the picture and checks that it is a real 4K landscape image. | File must exist, decode fully, match its extension, and be exactly 3840×2160 RGB PNG/JPEG. |
| C2 | Prompt interpreter | It turns the sentence into a camera move, or refuses. | Only `slow push in toward the center` (zoom 1.00→1.15) and `slow pull back from the center` (zoom 1.15→1.00) are accepted. Blank/other prompts exit 3. |
| C3 | Motion / frame generator | It draws 240 4K pictures by zooming the source image. | ffmpeg `zoompan` with `d=1`, 24 fps, output 3840×2160, exactly 240 frames, then `format=yuv420p`. |
| C4 | Frame transport | It carries each raw picture to the encoder one at a time. | Raw yuv420p stream file; exact size `3840×2160×1.5×240 = 2,985,984,000` bytes. Stages run sequentially, so the encoder waits for generation to finish. |
| C5 | Encoder | It squeezes the pictures into an AV1 stream. | ffmpeg `libsvtav1`, preset 11, CRF 42, GOP 24, `-svtav1-params lp=2`, then stream-copy mux to silent MP4. |
| C6 | Verifier | It opens the finished movie and checks every picture and the motion. | Full decode; AV1; 3840×2160; 24/1 fps; 240 decoded frame hashes; 10.000 s; no audio; green-ring radius trend matches direction. |
| C7 | Artifact uploader | It saves the clips, manifests and logs for the viewer. | `actions/upload-artifact@v4`, path `evidence/`, always runs, 30-day retention. |
| R1 | Runner | It is the CPU computer that runs the job. | GitHub-hosted `ubuntu-latest` (Ubuntu 26.04, 4 vCPU, no GPU). Manual workflow, 45-minute job timeout. |
| M1 | Memory guard | It puts the whole measured work tree in one cgroup and records the memory. | Fresh cgroup v2; `memory.max = 6000000000` requested (kernel stores 5,999,996,928 after page rounding); `memory.swap.max = 0`; `memory.oom.group = 1`; reads `memory.peak` and `memory.events`. |

## Controls and who can stop the run

| ID | Rule | Owner | Stop power |
|---|---|---|---|
| K1 | Input must be a full 4K landscape image with matching extension. | `validate_input.py` (C1) | Raises input error, exit 2, no generation. |
| K2 | Prompt must be one of the two supported motions. | `prompts.py` (C2) | Raises prompt error, exit 3, no generation. |
| K3 | Generation must produce exactly 240 raw 4K yuv420p frames. | `render.py` (C3/C4) | Raw byte count must equal 2,985,984,000; otherwise tool error, exit 5. |
| K4 | Encoder must be available and complete. | `render.py` (C5) | Nonzero ffmpeg exit becomes tool error, exit 5. |
| K5 | Output must fully decode as 240 frames, 3840×2160, 24 fps, 10.000 s, no audio. | `verify.py` (C6) | Any failure blocks the success manifest; exit 6. |
| K6 | Motion must be present and in the requested direction. | `verify.py` (C6) | 240 unique frame hashes; sampled green ring radius delta at least 5 px at 960×540 and slope sign must match. Static or opposite motion is rejected. |
| K7 | Peak memory must be strictly below 6,000,000,000 bytes with swap disabled. | `cgroup_run.py` (M1) | Kernel enforces `memory.max`; OOM kills the group (`exit 8`). Gate requires `memory.peak < 6,000,000,000`, `memory.swap.max = 0`, empty `cgroup.procs` after exit. |
| K8 | Only a passing, matching manifest can be delivered. | `run_pipeline.py` + `gate.py` | Stale `manifest.json`/`clip.mp4` are deleted at start. Failure writes only `manifest.failed.json`. Gate must pass before the job is green. The gate expects preset 11 + `lp=2` by default; the experiment workflow skips this check because it compares mixed encoders. |

## Connections — what moves on each arrow

```text
                +-------------------+
source image -->| C1 image reader   |--validated bytes + SHA-256-->+
                +-------------------+                              |
                | error: exit 2                                    v
prompt -------->| C2 prompt interp. |--zoom spec (direction)-->+----+----+
                +-------------------+                         |         |
                | error: exit 3                              v         |
                                                       +-----------------+
                                                       | C3 generator    |
                                                       | ffmpeg zoompan  |
                                                       +-----------------+
                                                              | 240 raw 4K frames
                                                              v
                                                       +-----------------+
                                                       | C4 transport    |
                                                       | raw.yuv (2.99GB)|
                                                       +-----------------+
                                                              | yuv420p stream
                                                              v
                                                       +-----------------+
                                                       | C5 encoder      |
                                                       | libsvtav1 -> IVF|
                                                       | mux -> MP4      |
                                                       +-----------------+
                                                              | clip.mp4
                                                              v
                                                       +-----------------+
                                                       | C6 verifier     |
                                                       | full decode +   |
                                                       | ring trajectory |
                                                       +-----------------+
                                                          | pass          | fail
                                                          v               v
                                                   manifest.json    manifest.failed.json
                                                          |               |
                                                          +-------+-------+
                                                                  v
                                                          +-----------------+
                                                          | C7 artifact     |
                                                          | uploader        |
                                                          +-----------------+
                                                                  ^
                                      +---------------------------+---------------------------+
                                      |                                                       |
                               +-------------+                                         +-------------+
                               | R1 runner   |                                         | M1 guard    |
                               | CPU + clock |                                         | cgroup v2   |
                               +-------------+                                         +-------------+

Error return to the beginner: failed manifest + job log + GATE.json + controls/results.json.
Verified correction saved: the new commit, the passing manifest, and the artifact from the new run.
```

## Passing example through the map

Trial `source_a_push` on Run 3 (preset 10 history; the current default is preset 11 + `lp=2`, measured in run 51752123322):

1. C1 reads `assets/source_a.png`: 3840×2160 PNG, SHA-256 `343444e5…c6b0a5e`, 105,979 bytes.
2. C2 reads `slow push in toward the center` → direction `in`, zoom 1.00→1.15.
3. C3/C4 writes exactly `2,985,984,000` raw bytes (240 frames).
4. C5 encodes 240 frames at 25.199 fps; MP4 size 1,437,663 bytes.
5. C6 full-decodes 240 frames, 240 unique hashes, 10.000 s, 3840×2160, 24/1 fps, no audio. Ring radius at sample frames 0/60/120/180/239: `150.241 → 155.925 → 161.594 → 167.262 → 172.808` px, delta `+22.567`, slope `+0.094434` px/frame. Direction `in` matches.
6. M1 records peak `5,656,227,840` bytes, `memory.max = 5,999,996,928`, swap max 0, no OOM events, empty process list after exit.
7. C7 uploads clip + manifest + evidence. Gate passes.

## Broken example through the same map

Control `video_239_frames`:

1. C1/C2 are not the divergent point; the control fixture is a valid small push clip.
2. The fixture generator deliberately asks for 239 frames.
3. C6 full-decodes and counts 239 frames, not 240. First divergence: **C6 frame count check**. It records `frame_count_mismatch` (and duration is also short). The control passes only because the verifier rejects; it is not reported as a successful 10-second render.
4. If this happened on a measured trial, `run_pipeline.py` would write `manifest.failed.json`, remove the success path, and the gate would fail.

Second broken example: opposite prompt. On source A the same frames requested with `slow pull back from the center` give ring radius `172.779 → 150.228` px, delta `−22.551`, slope `−0.094277`. If the clip had push direction but the prompt asked for pull, C6 would record `motion_direction_mismatch`. The first divergence is **C6 direction check**.

## Prediction check before teaching

- Prediction: if a frame is missing, the frame count check should fail before the motion claim is trusted. Run: `video_239_frames` fails with `frame_count_mismatch`; the 239-frame clip is rejected.
- Prediction: if the prompt asks for the opposite motion, the ring slope should have the wrong sign. Run: source A push has slope `+0.094434`, source A pull has slope `−0.094277`; forcing the wrong direction would fail `motion_direction_mismatch`.
- Prediction: if one stage runs outside the cgroup, the peak would not represent the whole tree. Run: `cgroup_run.py` moves the child into `cgroup.procs` in `preexec`, before exec; all descendants inherit it. The gate checks `cgroup_procs_after_exit` is empty and the cgroup outcome is `ok`.
- Correction made after evidence: the first map draft put the artifact upload before the gate, so the artifact had no `GATE.json`. The evidence showed that gap. The map and workflow now put **gate before upload**.
