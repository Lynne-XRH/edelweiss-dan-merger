"""Standard UTF-8 osu file format v14 beatmap serializer."""

from __future__ import annotations

import re

from edelweiss_dan.models import (
    HitObject,
    MergeConfig,
    TimingPoint,
    TrackPlan,
    column_to_osu_x,
)

_UNSAFE_FILENAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def sanitize_filename(name: str, fallback: str = "dan_course") -> str:
    cleaned = _UNSAFE_FILENAME_RE.sub("_", name or "").strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned or fallback


def _fmt_float(val: float, max_decimals: int = 6) -> str:
    if abs(val - round(val)) < 1e-6:
        return str(int(round(val)))
    s = f"{val:.{max_decimals}f}".rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def build_osu_filename(config: MergeConfig) -> str:
    artist = sanitize_filename(config.artist, "Various Artists")
    title = sanitize_filename(config.title, "Edelweiss 4K Dan Course")
    creator = sanitize_filename(config.creator, "Edelweiss")
    version = sanitize_filename(config.version, "4K Dan")
    return f"{artist} - {title} ({creator}) [{version}].osu"


def serialize_osu_v14(
    hit_objects: list[HitObject],
    timing_points: list[TimingPoint],
    plans: list[TrackPlan],
    config: MergeConfig,
    audio_filename: str,
    cover_filename: str | None = None,
) -> str:
    """Serialize merged 4K Dan course to standard UTF-8 (CRLF) osu! v14 text."""
    preview_ms = plans[0].first_note_global_ms if plans else 0

    # Auto-enrich tags with individual track titles while preserving user tags
    auto_tags = [config.tags.strip()] if config.tags.strip() else []
    for p in plans:
        tok = re.sub(r"\s+", "_", p.title.strip())
        if tok and tok.lower() not in " ".join(auto_tags).lower():
            auto_tags.append(tok)
    tags_str = " ".join(auto_tags).strip()

    lines: list[str] = [
        "osu file format v14",
        "",
        "[General]",
        f"AudioFilename: {audio_filename}",
        "AudioLeadIn: 0",
        f"PreviewTime: {max(0, int(preview_ms))}",
        "Countdown: 0",
        "SampleSet: Soft",
        "StackLeniency: 0.7",
        "Mode: 3",
        "LetterboxInBreaks: 0",
        "SpecialStyle: 0",
        "WidescreenStoryboard: 0",
        "",
        "[Editor]",
        "DistanceSpacing: 1",
        "BeatDivisor: 4",
        "GridSize: 4",
        "TimelineZoom: 1",
        "",
        "[Metadata]",
        f"Title:{config.title}",
        f"TitleUnicode:{config.title}",
        f"Artist:{config.artist}",
        f"ArtistUnicode:{config.artist}",
        f"Creator:{config.creator}",
        f"Version:{config.version}",
        f"Source:{config.source}",
        f"Tags:{tags_str}",
        "BeatmapID:0",
        "BeatmapSetID:-1",
        "",
        "[Difficulty]",
        f"HPDrainRate:{_fmt_float(config.hp, 2)}",
        "CircleSize:4",
        f"OverallDifficulty:{_fmt_float(config.od, 2)}",
        "ApproachRate:5",
        "SliderMultiplier:1.4",
        "SliderTickRate:1",
        "",
        "[Events]",
        "//Background and Video events",
    ]

    if cover_filename:
        lines.append(f'0,0,"{cover_filename}",0,0')

    lines.append("//Break Periods")
    if config.include_breaks:
        for i in range(len(plans) - 1):
            b_start = plans[i].last_note_global_ms + 400
            b_end = plans[i + 1].first_note_global_ms - 800
            if b_end - b_start >= 1000:
                lines.append(f"2,{b_start},{b_end}")

    lines.extend(
        [
            "//Storyboard Layer 0 (Background)",
            "//Storyboard Layer 1 (Fail)",
            "//Storyboard Layer 2 (Pass)",
            "//Storyboard Layer 3 (Foreground)",
            "//Storyboard Layer 4 (Overlay)",
            "//Storyboard Sound Samples",
            "",
            "[TimingPoints]",
        ]
    )

    for tp in timing_points:
        t_str = _fmt_float(tp.time_ms, 3)
        bl_str = _fmt_float(tp.beat_length, 6)
        uninh = 1 if tp.uninherited else 0
        lines.append(
            f"{t_str},{bl_str},{tp.meter},{tp.sample_set},{tp.sample_index},{tp.volume},{uninh},{tp.effects}"
        )

    lines.extend(["", "[HitObjects]"])

    for h in hit_objects:
        x = column_to_osu_x(h.column, keys=4)
        sample = h.hit_sample if h.hit_sample else "0:0:0:0:"
        if not sample.endswith(":"):
            sample += ":"
        if h.end_ms is not None:
            lines.append(f"{x},192,{h.start_ms},128,{h.hitsound},{h.end_ms}:{sample}")
        else:
            lines.append(f"{x},192,{h.start_ms},1,{h.hitsound},{sample}")

    # Standard osu! files use CRLF and trailing newline
    return "\r\n".join(lines) + "\r\n"
