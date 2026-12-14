---
name: edelweiss-dan-merger
description: >-
  Merge 4K rhythm game Dan courses (osu!mania .osz and Malody .mcz) with 0ms
  sample-exact FFmpeg PCM audio alignment, Reform wind transitions, 100% unified
  BPM*SV scroll velocity, cover dimming/desaturation, and pre-export health checks.
  Use when the user asks to merge 4K charts into a Dan marathon, combine .osz/.mcz
  packs, inspect multi-rate beatmap archives, or launch the Edelweiss 4K Dan Merger UI.
---

# Edelweiss 4K Dan Merger — Agent Skill

Repository: `https://github.com/Lynne-XRH/edelweiss-dan-merger`  
Showcase: `https://edelweissstore.com/tools/dan-merger`

## 1. Check / Install the CLI

First check whether `edelweiss-dan` is available:

```bash
which edelweiss-dan || edelweiss-dan --version
```

If not installed, install into a Python 3.10+ virtual environment (bundles `imageio-ffmpeg` fallback automatically if system `ffmpeg` is absent):

```bash
pip install "git+https://github.com/Lynne-XRH/edelweiss-dan-merger.git"
```

Or from a local clone:

```bash
python3 -m venv .venv && .venv/bin/pip install -e .
```

## 2. Mandatory Agent Workflow (Inspect → Confirm Rates → Merge → Audit)

Follow these 4 steps whenever a user asks you to build a 4K Dan course:

### Step 1: Always Inspect Archives First (Structured JSON)

Never guess `.osu`/`.mc` filenames or rate difficulties inside `.osz`/`.mcz` files. Run:

```bash
edelweiss-dan inspect --json track1.osz track2.mcz track3.osz track4.osz
```

Inspect the returned `entries[]`:
- Keep only entries with `"is_valid_4k": true`.
- If an archive contains **multiple valid 4K charts** (for example `[1.00x]`, `[1.02x Rate]`, `[1.1x]`) and the user did not specify which one, **ask the user** which difficulty/rate to pick before merging.
- Note track order: traditional 4K Dan order is **Jack (叠) → Tech (技) → Stream (乱) → Speed (切)** unless the user specifies another order or song count.

### Step 2: Execute Merge (`gap` Mode Default or `manual` Mode)

#### A. Standard Exact Inter-Note Gap Mode (Recommended Default)
Guarantees `(next_first_note - prev_last_note_including_LN_tail) == gap_sec` with `0 ms` drift, trims overly long intros (`> 3.0s` → `2.0s` + fade-in) and outros (`> 2.0s` → `2.0s` + fade-out), and **never forces fades** on Track 1 start, last track end, or uncut natural intros/outros:

```bash
edelweiss-dan merge \
  --track "01_jack.osz::1.05x Rate" \
  --track "02_tech.mcz" \
  --track "03_stream.osz" \
  --track "04_speed.osz::Extra" \
  --gap 5.0 \
  --cover "cover.png" --desaturate 0.75 --brightness 0.65 \
  --title "Edelweiss 8th Dan" \
  --artist "Various Artists" \
  --creator "Lynne" \
  --version "8th Dan (Marathon)" \
  --od 8 --hp 8 \
  --format mp3 \
  --report-json merge_report.json \
  --output "Edelweiss_8th_Dan.osz"
```

Key optional flags:
- `--format mp3` (default, LAME `-q:a 0`) or `--format ogg` (Vorbis VBR, strict 0 priming delay across all clients)
- `--bitrate 192` (default; supports `192`, `256`, `320` kbps unified output encoding)
- `--target-lufs -12.0` (BS.1770-4 per-track linear loudness normalization, enabled by default; pass `--no-normalize` to disable)
- `--wind path/to/wind.ogg` (custom Reform wind; omit to use built-in MIT Reform ambient wind) or `--no-wind`
- `--wind-overlap 0.7` (seconds of crossfade overlap, typically `0.6`–`0.8`)
- `--base-bpm 190` (optional manual override; omit to auto-pick the longest-duration redline BPM)
- `--strip-sv` (omit by default so original greenline SVs are preserved and multiplied)
- `--dry-run` (instant timeline + health check preview without encoding audio)

#### B. Manual Range Mode (`--config-json`)
When the user specifies exact cut start/end timestamps or per-gap wind lengths, write a JSON config and invoke:

```bash
edelweiss-dan merge --config-json dan_config.json --output "Custom_Dan.osz" --report-json merge_report.json
```

`dan_config.json` schema:

```json
{
  "mode": "manual",
  "wind_enabled": true,
  "wind_overlap_sec": 0.7,
  "wind_gain_db": -6.0,
  "title": "Custom 4K Dan",
  "artist": "Various Artists",
  "creator": "Edelweiss",
  "version": "~ EXTRA - DELTA ~ (Marathon)",
  "od": 8.0,
  "hp": 8.0,
  "audio_format": "mp3",
  "cover_path": "/abs/path/cover.png",
  "cover_desaturate": 0.75,
  "cover_brightness": 0.65,
  "tracks": [
    {
      "archive_path": "/abs/path/01.osz",
      "chart_entry": "1.05x",
      "label": "01 叠",
      "cut_start_ms": 0,
      "cut_end_ms": 112000,
      "fade_in_ms": 0,
      "fade_out_ms": 1500,
      "wind_after_ms": 2800
    }
  ]
}
```

### Step 3: Verify Health Report Before Reporting Success

Always read `merge_report.json` (or stdout summary) and confirm:
- `passed === true`
- `negative_timestamps === 0`, `bad_lns === 0`, `same_column_overlaps === 0`
- `max_sv_drift_bpm < 0.001`
- Every `tracks[i].gap_error_ms === 0` (in `gap` mode)
- Ensure `version` does **not** contain `/` or `\` (osu! treats `/` in Version as a path separator and hides the difficulty).

Report to the user: output `.osz` path, per-track start/end timestamps, measured inter-note gaps, `base_bpm` & per-track SV multipliers, total objects (Rice / LN %), average & peak KPS, and any warnings.

### Step 4: Launching the Local Web UI (Optional)

If the user prefers a visual interface:

```bash
edelweiss-dan web --host 127.0.0.1 --port 8765
```
