"""Parser for osu!mania (.osu v14 and earlier) beatmap files."""

from __future__ import annotations

from edelweiss_dan.models import Chart, HitObject, TimingPoint, osu_x_to_column


def _decode_text(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "shift_jis", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def parse_osu_bytes(raw: bytes) -> tuple[Chart, int, list[str]]:
    """Parse raw .osu bytes. Returns (Chart, osu_mode, warnings)."""
    return parse_osu_text(_decode_text(raw))


def parse_osu_text(text: str) -> tuple[Chart, int, list[str]]:
    """Parse .osu text into a unified Chart model.

    Returns:
        (chart, mode, warnings) where mode == 3 means osu!mania.
    """
    section = ""
    general: dict[str, str] = {}
    metadata: dict[str, str] = {}
    difficulty: dict[str, str] = {}
    background_filename: str | None = None
    timing_points: list[TimingPoint] = []
    hit_objects: list[HitObject] = []
    warnings: list[str] = []

    raw_hit_lines: list[str] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("//"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            continue

        if section in ("General", "Metadata", "Difficulty"):
            if ":" in line:
                key, val = line.split(":", 1)
                target = (
                    general
                    if section == "General"
                    else metadata
                    if section == "Metadata"
                    else difficulty
                )
                target[key.strip()] = val.strip()
        elif section == "Events":
            # Background event format: 0,0,"filename.jpg",0,0 (quotes optional in legacy)
            if background_filename is None and (line.startswith("0,0,") or line.startswith("0, 0,")):
                parts = line.split(",")
                if len(parts) >= 3:
                    bg = parts[2].strip().strip('"').strip("'")
                    if bg and not bg.lower().endswith((".avi", ".mp4", ".flv", ".wmv", ".mkv")):
                        background_filename = bg
        elif section == "TimingPoints":
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 2:
                continue
            try:
                time_ms = float(parts[0])
                beat_len = float(parts[1])
                meter = int(float(parts[2])) if len(parts) > 2 and parts[2] else 4
                sample_set = int(float(parts[3])) if len(parts) > 3 and parts[3] else 2
                sample_index = int(float(parts[4])) if len(parts) > 4 and parts[4] else 0
                volume = int(float(parts[5])) if len(parts) > 5 and parts[5] else 100
                if len(parts) > 6 and parts[6] != "":
                    uninherited = int(float(parts[6])) == 1
                else:
                    uninherited = beat_len > 0
                effects = int(float(parts[7])) if len(parts) > 7 and parts[7] else 0
            except ValueError:
                warnings.append(f"Skipped malformed timing point: {line}")
                continue

            if uninherited and beat_len <= 0:
                warnings.append(f"Skipped invalid redline with non-positive beatLength: {line}")
                continue
            if not uninherited and beat_len >= 0:
                warnings.append(f"Skipped invalid greenline with non-negative beatLength: {line}")
                continue

            timing_points.append(
                TimingPoint(
                    time_ms=time_ms,
                    beat_length=beat_len,
                    meter=max(1, meter),
                    sample_set=sample_set,
                    sample_index=sample_index,
                    volume=max(0, min(100, volume)),
                    uninherited=uninherited,
                    effects=effects,
                )
            )
        elif section == "HitObjects":
            raw_hit_lines.append(line)

    mode = int(float(general.get("Mode", "0") or 0))
    keys = int(round(float(difficulty.get("CircleSize", "4") or 4)))
    od = float(difficulty.get("OverallDifficulty", "8") or 8)
    hp = float(difficulty.get("HPDrainRate", "8") or 8)
    preview_time = int(round(float(general.get("PreviewTime", "0") or 0)))

    for line in raw_hit_lines:
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            continue
        try:
            x = float(parts[0])
            start_ms = int(round(float(parts[2])))
            obj_type = int(parts[3])
            hitsound = int(parts[4])
        except ValueError:
            warnings.append(f"Skipped malformed hit object: {line}")
            continue

        col = osu_x_to_column(x, keys=max(1, keys))
        is_ln = bool(obj_type & 128)
        end_ms: int | None = None
        hit_sample = "0:0:0:0:"

        if is_ln and len(parts) >= 6:
            extra = parts[5]
            if ":" in extra:
                end_str, rest = extra.split(":", 1)
                end_ms = int(round(float(end_str)))
                hit_sample = rest if rest else "0:0:0:0:"
            else:
                end_ms = int(round(float(extra)))
        elif len(parts) >= 6:
            hit_sample = parts[5] or "0:0:0:0:"

        hit_objects.append(
            HitObject(
                column=col,
                start_ms=start_ms,
                end_ms=end_ms,
                hitsound=hitsound,
                hit_sample=hit_sample,
            )
        )

    hit_objects.sort(key=lambda h: (h.start_ms, h.column, h.tail_ms))
    timing_points.sort(key=lambda tp: (tp.time_ms, 0 if tp.uninherited else 1))

    title = metadata.get("Title") or metadata.get("TitleUnicode") or "Untitled"
    artist = metadata.get("Artist") or metadata.get("ArtistUnicode") or "Unknown Artist"
    creator = metadata.get("Creator") or "Unknown"
    version = metadata.get("Version") or "Normal"
    audio_filename = general.get("AudioFilename", "").strip()

    chart = Chart(
        source_format="osu",
        title=title,
        artist=artist,
        creator=creator,
        version=version,
        audio_filename=audio_filename,
        background_filename=background_filename,
        keys=keys,
        od=od,
        hp=hp,
        preview_time_ms=max(0, preview_time),
        timing_points=timing_points,
        hit_objects=hit_objects,
        sound_offset_ms=0.0,
    )
    return chart, mode, warnings
