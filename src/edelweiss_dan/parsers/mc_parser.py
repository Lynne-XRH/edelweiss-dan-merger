"""Parser & exact timing converter for Malody 4K (.mc) charts.

Ironclad offset formula (exact for single-BPM and piecewise-exact for multi-BPM):
    osu_time_ms = (beat[0] + beat[1] / beat[2]) * (60000.0 / bpm) - sound_offset

When a .mc file has multiple BPM segments in `time`, the piecewise cumulative
timeline reduces algebraically to the exact formula above for any single-BPM chart
while remaining drift-free across BPM changes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from edelweiss_dan.models import Chart, HitObject, TimingPoint


@dataclass
class _BeatSegment:
    beat: float
    bpm: float
    raw_ms: float


def beat_to_float(beat: Any) -> float:
    """Convert Malody [whole, numerator, denominator] beat tuple to float beats."""
    if not isinstance(beat, (list, tuple)) or len(beat) == 0:
        return 0.0
    whole = float(beat[0]) if len(beat) > 0 and beat[0] is not None else 0.0
    num = float(beat[1]) if len(beat) > 1 and beat[1] is not None else 0.0
    den = float(beat[2]) if len(beat) > 2 and beat[2] not in (None, 0) else 1.0
    return whole + (num / den)


def build_mc_timeline(time_entries: list[dict[str, Any]] | None) -> list[_BeatSegment]:
    """Expand Malody `time` BPM entries into cumulative raw millisecond segments."""
    cleaned: list[tuple[float, float]] = []
    for entry in time_entries or []:
        if not isinstance(entry, dict):
            continue
        bpm = float(entry.get("bpm", 0) or 0)
        if bpm <= 0:
            continue
        b = beat_to_float(entry.get("beat", [0, 0, 1]))
        cleaned.append((b, bpm))

    if not cleaned:
        cleaned = [(0.0, 120.0)]

    cleaned.sort(key=lambda pair: pair[0])

    # Deduplicate identical beat positions (later entry overrides earlier, matching Malody)
    deduped: list[tuple[float, float]] = []
    for b, bpm in cleaned:
        if deduped and abs(deduped[-1][0] - b) < 1e-9:
            deduped[-1] = (b, bpm)
        else:
            deduped.append((b, bpm))

    # If the first BPM point starts after beat 0, extrapolate back to beat 0 using its BPM
    if deduped[0][0] > 1e-9:
        deduped.insert(0, (0.0, deduped[0][1]))

    segments: list[_BeatSegment] = []
    acc_ms = 0.0
    for idx, (b, bpm) in enumerate(deduped):
        if idx > 0:
            prev_b, prev_bpm = deduped[idx - 1]
            acc_ms += (b - prev_b) * (60000.0 / prev_bpm)
        elif b < 0:
            acc_ms = b * (60000.0 / bpm)
        segments.append(_BeatSegment(beat=b, bpm=bpm, raw_ms=acc_ms))

    return segments


def beat_to_raw_ms(segments: list[_BeatSegment], beat: float) -> float:
    """Map any beat coordinate to raw millisecond time before subtracting sound_offset."""
    active = segments[0]
    for seg in segments:
        if seg.beat <= beat + 1e-9:
            active = seg
        else:
            break
    return active.raw_ms + (beat - active.beat) * (60000.0 / active.bpm)


def parse_mc_bytes(raw: bytes) -> tuple[Chart, int, list[str]]:
    """Parse raw .mc JSON bytes. Returns (Chart, malody_mode, warnings)."""
    text: str | None = None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = raw.decode("utf-8", errors="replace")
    data = json.loads(text)
    return parse_mc_dict(data)


def parse_mc_dict(data: dict[str, Any]) -> tuple[Chart, int, list[str]]:
    """Convert a parsed Malody .mc dictionary to a unified Chart.

    Returns:
        (chart, malody_mode, warnings) where malody_mode == 0 is Key mode.
    """
    warnings: list[str] = []
    meta = data.get("meta") or {}
    song = meta.get("song") or {}
    mode = int(meta.get("mode", 0) or 0)
    mode_ext = meta.get("mode_ext") or {}
    keys = int(mode_ext.get("column", 4) or 4)

    segments = build_mc_timeline(data.get("time"))

    # Locate audio cue note (typically type == 1 with "sound" and "offset")
    notes_raw = data.get("note") or []
    sound_cue: dict[str, Any] | None = None
    for n in notes_raw:
        if isinstance(n, dict) and isinstance(n.get("sound"), str) and n.get("sound", "").strip():
            sound_cue = n
            break

    audio_filename = ""
    sound_offset = 0.0
    origin_shift_ms = 0.0
    if sound_cue is not None:
        audio_filename = str(sound_cue["sound"]).strip()
        sound_offset = float(sound_cue.get("offset", 0) or 0)
        cue_beat = beat_to_float(sound_cue.get("beat", [0, 0, 1]))
        # When cue_beat == 0 (standard), origin_shift_ms == sound_offset exactly.
        origin_shift_ms = beat_to_raw_ms(segments, cue_beat) + sound_offset
    else:
        warnings.append("Malody .mc chart has no audio cue note (sound/offset); assuming offset = 0ms.")

    def mc_beat_to_osu_ms(b: float) -> float:
        return beat_to_raw_ms(segments, b) - origin_shift_ms

    # 1. Convert all redlines (preserve every original BPM point)
    timing_points: list[TimingPoint] = []
    for seg in segments:
        t_ms = mc_beat_to_osu_ms(seg.beat)
        timing_points.append(
            TimingPoint(
                time_ms=t_ms,
                beat_length=60000.0 / seg.bpm,
                meter=4,
                sample_set=2,
                sample_index=0,
                volume=100,
                uninherited=True,
                effects=0,
            )
        )

    # 2. Convert all Malody effect greenlines (scroll speed multipliers) if present
    for eff in data.get("effect") or []:
        if not isinstance(eff, dict):
            continue
        if "scroll" not in eff or eff["scroll"] is None:
            continue
        scroll = float(eff["scroll"])
        if scroll <= 0:
            warnings.append(f"Skipped non-positive Malody effect scroll={scroll} (unsupported in osu!mania).")
            continue
        eff_beat = beat_to_float(eff.get("beat", [0, 0, 1]))
        t_ms = mc_beat_to_osu_ms(eff_beat)
        timing_points.append(
            TimingPoint(
                time_ms=t_ms,
                beat_length=-100.0 / scroll,
                meter=4,
                sample_set=2,
                sample_index=0,
                volume=100,
                uninherited=False,
                effects=0,
            )
        )

    timing_points.sort(key=lambda tp: (tp.time_ms, 0 if tp.uninherited else 1))

    # 3. Convert all playable notes (taps & LNs)
    hit_objects: list[HitObject] = []
    for n in notes_raw:
        if not isinstance(n, dict):
            continue
        # Skip sound cue entries (they carry "sound" and lack a playable "column")
        if "column" not in n or n["column"] is None:
            continue
        col = int(n["column"])
        if col < 0 or col >= keys:
            warnings.append(f"Skipped out-of-range column {col} for {keys}K chart.")
            continue
        start_b = beat_to_float(n.get("beat", [0, 0, 1]))
        start_ms = int(round(mc_beat_to_osu_ms(start_b)))

        end_ms: int | None = None
        if "endbeat" in n and n["endbeat"] is not None:
            end_b = beat_to_float(n["endbeat"])
            end_ms = int(round(mc_beat_to_osu_ms(end_b)))

        hit_objects.append(
            HitObject(
                column=col,
                start_ms=start_ms,
                end_ms=end_ms,
                hitsound=0,
                hit_sample="0:0:0:0:",
            )
        )

    hit_objects.sort(key=lambda h: (h.start_ms, h.column, h.tail_ms))

    title = str(song.get("title") or song.get("titleorg") or "Untitled").strip()
    artist = str(song.get("artist") or song.get("artistorg") or "Unknown Artist").strip()
    creator = str(meta.get("creator") or "Unknown").strip()
    version = str(meta.get("version") or "4K").strip()
    bg_raw = meta.get("background")
    bg_name = str(bg_raw).strip() if isinstance(bg_raw, str) and bg_raw.strip() else None
    preview_ms = max(0, int(round(float(meta.get("preview", 0) or 0))))

    chart = Chart(
        source_format="mc",
        title=title,
        artist=artist,
        creator=creator,
        version=version,
        audio_filename=audio_filename,
        background_filename=bg_name,
        keys=keys,
        od=8.0,
        hp=8.0,
        preview_time_ms=preview_ms,
        timing_points=timing_points,
        hit_objects=hit_objects,
        sound_offset_ms=sound_offset,
    )
    return chart, mode, warnings
