# AGENTS.md — Edelweiss 4K Dan Merger

This file helps AI coding and desktop agents understand, operate, and extend **Edelweiss 4K Dan Merger** (`https://github.com/Lynne-XRH/edelweiss-dan-merger`).

## For Agents Using This Tool to Merge 4K Dan Courses

Read [`skills/edelweiss-dan-merger/SKILL.md`](skills/edelweiss-dan-merger/SKILL.md) for the full runbook. Short summary:
1. Run `edelweiss-dan inspect --json <archives...>` to discover all 4K `.osu` / `.mc` entries and rate versions.
2. Run `edelweiss-dan merge ... --report-json report.json -o out.osz` (supports mixed `.osz` + `.mcz`, `gap` and `manual` modes, custom cover dimming/desaturation, and Reform wind transitions).
3. Verify `report.json` has `passed: true`, `0` negative timestamps, `0` bad LNs, `0` same-column overlaps, and `0ms` gap error.

## Core Algorithmic Invariants (Do Not Break)

- **Malody `.mc` timing formula**:
  `osu_time_ms = (beat[0] + beat[1] / beat[2]) * (60000.0 / bpm) - sound_offset`
  (piecewise cumulative for multi-BPM `.mc` charts; reduces identically for single-BPM).
- **0ms audio pipeline**: Decode all tracks & wind once to `44100 Hz / 16-bit / Stereo PCM` via FFmpeg, slice/mix in NumPy at exact sample indices, and encode in ONE single FFmpeg pass (`mp3` 192kbps default or `ogg` 192kbps). Never chain multi-pass lossy re-encodes.
- **Natural start/end fade protection**: In `gap` mode, never force fade-in on Track 0, never force fade-out on Track N-1, and never force fades on uncut natural intros/outros.
- **100% unified SV**: Advance trimmed redlines by exact integer beats, pick longest-duration redline BPM as `base_bpm` (unless overridden), emit compensating greenline `beatLength = -100.0 / (base_bpm / section_bpm)` immediately after each redline (same timestamp, redline sorted before greenline), and multiply any preserved original greenline SVs.
- **Relative web paths**: Keep frontend fetches relative (`api/...`, `static/...`) so the Web UI works at root, subdomain, and subpath deployments alike.

## Verification

Run the full automated test suite (including the end-to-end 0ms audio-impulse click test for both MP3 and OGG) after any code change:

```bash
pytest -v
```
