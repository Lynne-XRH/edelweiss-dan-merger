"""Core data structures for Edelweiss 4K Dan Merger."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

AlignmentMode = Literal["gap", "manual"]
AudioFormat = Literal["mp3", "ogg"]

COLUMN_TO_OSU_X = (64, 192, 320, 448)


def osu_x_to_column(x: float, keys: int = 4) -> int:
    """Map osu!mania X coordinate [0..512) to 0-based column index."""
    col = int(x * keys / 512.0)
    return max(0, min(keys - 1, col))


def column_to_osu_x(column: int, keys: int = 4) -> int:
    """Map 0-based 4K column index to canonical osu!mania X center."""
    if keys == 4 and 0 <= column < 4:
        return COLUMN_TO_OSU_X[column]
    return int((column + 0.5) * 512.0 / keys)


@dataclass
class HitObject:
    """A 4K mania note (tap or long note)."""

    column: int  # 0..3
    start_ms: int
    end_ms: int | None = None  # None for tap, int for LN
    hitsound: int = 0
    hit_sample: str = "0:0:0:0:"

    @property
    def is_ln(self) -> bool:
        return self.end_ms is not None

    @property
    def tail_ms(self) -> int:
        return self.end_ms if self.end_ms is not None else self.start_ms


@dataclass
class TimingPoint:
    """An osu! TimingPoint (redline if uninherited=True, greenline SV if False)."""

    time_ms: float
    beat_length: float  # >0: ms per beat (redline); <0: -100/sv (greenline)
    meter: int = 4
    sample_set: int = 2
    sample_index: int = 0
    volume: int = 100
    uninherited: bool = True
    effects: int = 0

    @property
    def bpm(self) -> float | None:
        if not self.uninherited or self.beat_length <= 0:
            return None
        return 60000.0 / self.beat_length

    @property
    def sv(self) -> float:
        if self.uninherited:
            return 1.0
        if self.beat_length >= 0:
            return 1.0
        return -100.0 / self.beat_length


@dataclass
class Chart:
    """Unified 4K chart representation parsed from .osu or .mc."""

    source_format: Literal["osu", "mc"]
    title: str
    artist: str
    creator: str
    version: str
    audio_filename: str
    background_filename: str | None = None
    keys: int = 4
    od: float = 8.0
    hp: float = 8.0
    preview_time_ms: int = 0
    timing_points: list[TimingPoint] = field(default_factory=list)
    hit_objects: list[HitObject] = field(default_factory=list)
    sound_offset_ms: float = 0.0  # Informational (from .mc cue offset)

    @property
    def redlines(self) -> list[TimingPoint]:
        return sorted(
            [tp for tp in self.timing_points if tp.uninherited and tp.beat_length > 0],
            key=lambda t: t.time_ms,
        )

    @property
    def greenlines(self) -> list[TimingPoint]:
        return sorted(
            [tp for tp in self.timing_points if not tp.uninherited],
            key=lambda t: t.time_ms,
        )

    @property
    def first_note_ms(self) -> int:
        if not self.hit_objects:
            return 0
        return min(h.start_ms for h in self.hit_objects)

    @property
    def last_note_ms(self) -> int:
        if not self.hit_objects:
            return 0
        return max(h.tail_ms for h in self.hit_objects)

    @property
    def rice_count(self) -> int:
        return sum(1 for h in self.hit_objects if not h.is_ln)

    @property
    def ln_count(self) -> int:
        return sum(1 for h in self.hit_objects if h.is_ln)

    @property
    def primary_bpm(self) -> float:
        reds = self.redlines
        if not reds:
            return 120.0
        if len(reds) == 1:
            return reds[0].bpm or 120.0
        end_bound = max(self.last_note_ms, reds[-1].time_ms + 1000.0)
        durations: dict[float, float] = {}
        for idx, tp in enumerate(reds):
            bpm = round(tp.bpm or 120.0, 3)
            nxt = reds[idx + 1].time_ms if idx + 1 < len(reds) else end_bound
            dur = max(0.0, nxt - tp.time_ms)
            durations[bpm] = durations.get(bpm, 0.0) + dur
        return max(durations.items(), key=lambda kv: kv[1])[0]

    @property
    def bpm_range(self) -> tuple[float, float]:
        bpms = [tp.bpm for tp in self.redlines if tp.bpm is not None]
        if not bpms:
            return (120.0, 120.0)
        return (min(bpms), max(bpms))


@dataclass
class ArchiveChartEntry:
    """Metadata summary for one selectable 4K chart inside an .osz/.mcz archive."""

    entry_id: str  # Exact member path inside the archive
    source_format: Literal["osu", "mc"]
    title: str
    artist: str
    creator: str
    version: str
    keys: int
    is_valid_4k: bool
    audio_entry: str | None
    background_entry: str | None
    audio_duration_ms: int
    first_note_ms: int
    last_note_ms: int
    note_count: int
    ln_count: int
    primary_bpm: float
    bpm_min: float
    bpm_max: float
    sound_offset_ms: float = 0.0
    warning: str | None = None

    def to_dict(self) -> dict:
        return {
            "entry_id": self.entry_id,
            "source_format": self.source_format,
            "title": self.title,
            "artist": self.artist,
            "creator": self.creator,
            "version": self.version,
            "keys": self.keys,
            "is_valid_4k": self.is_valid_4k,
            "audio_entry": self.audio_entry,
            "background_entry": self.background_entry,
            "audio_duration_ms": self.audio_duration_ms,
            "first_note_ms": self.first_note_ms,
            "last_note_ms": self.last_note_ms,
            "note_count": self.note_count,
            "ln_count": self.ln_count,
            "primary_bpm": round(self.primary_bpm, 3),
            "bpm_min": round(self.bpm_min, 3),
            "bpm_max": round(self.bpm_max, 3),
            "sound_offset_ms": round(self.sound_offset_ms, 3),
            "warning": self.warning,
        }


@dataclass
class TrackInput:
    """User configuration for one song slot in the Dan course."""

    archive_path: Path
    chart_entry: str | None = None  # Exact member path or substring filter; None -> auto first 4K
    label: str | None = None  # e.g. "01 叠"
    # Manual-mode overrides (ignored in gap mode unless explicitly used)
    cut_start_ms: int | None = None
    cut_end_ms: int | None = None
    fade_in_ms: int | None = None
    fade_out_ms: int | None = None
    wind_after_ms: int | None = None
    # Advanced fine-tuning (default 0ms)
    audio_offset_ms: int = 0


@dataclass
class MergeConfig:
    """Complete configuration for a Dan course merge job."""

    tracks: list[TrackInput]
    mode: AlignmentMode = "gap"
    # Gap-mode parameters
    gap_sec: float = 5.0
    max_intro_sec: float = 3.0
    keep_intro_sec: float = 2.0
    keep_outro_sec: float = 2.0
    fade_in_sec: float = 1.5
    fade_out_sec: float = 1.5
    # Reform wind transition
    wind_enabled: bool = True
    wind_path: Path | None = None  # None -> built-in default Reform wind
    wind_overlap_sec: float = 0.7
    wind_gain_db: float = -6.0
    # SV / BPM normalization
    base_bpm: float | None = None  # None -> auto longest-duration redline BPM
    preserve_original_sv: bool = True
    # Cover processing
    cover_path: Path | None = None
    cover_desaturate: float = 0.0  # 0.0 (original) .. 1.0 (full grayscale)
    cover_brightness: float = 1.0  # 0.15 .. 1.5
    # Beatmap metadata
    title: str = "Edelweiss 4K Dan Course"
    artist: str = "Various Artists"
    creator: str = "Edelweiss"
    version: str = "4K Dan (Marathon)"
    source: str = ""
    tags: str = "4k dan marathon edelweiss"
    od: float = 8.0
    hp: float = 8.0
    # Output audio encoding & loudness normalization
    audio_format: AudioFormat = "mp3"
    audio_bitrate_kbps: int = 192
    normalize_loudness: bool = True
    target_lufs: float = -12.0
    include_breaks: bool = False


@dataclass
class TrackPlan:
    """Sample-exact computed timeline plan for a single track."""

    index: int
    label: str
    title: str
    artist: str
    version: str
    source_format: Literal["osu", "mc"]
    audio_duration_ms: int
    first_note_orig_ms: int
    last_note_orig_ms: int
    cut_start_ms: int
    cut_end_ms: int
    dest_start_ms: int
    dest_end_ms: int
    shift_ms: int
    apply_fade_in: bool
    fade_in_ms: int
    apply_fade_out: bool
    fade_out_ms: int
    first_note_global_ms: int
    last_note_global_ms: int
    measured_gap_from_prev_ms: int | None
    wind_after_start_ms: int | None = None
    wind_after_end_ms: int | None = None
    dropped_notes_count: int = 0
    notes_kept_count: int = 0
    ln_kept_count: int = 0
    warnings: list[str] = field(default_factory=list)


@dataclass
class TrackReport:
    """Post-merge audit statistics for a single track."""

    index: int
    label: str
    title: str
    artist: str
    version: str
    source_format: str
    audio_start_ms: int
    audio_end_ms: int
    first_note_ms: int
    last_note_ms: int
    measured_gap_ms: int | None
    gap_error_ms: int | None
    trimmed_intro: bool
    trimmed_outro: bool
    apply_fade_in: bool
    apply_fade_out: bool
    primary_bpm: float
    compensation_sv: float
    effective_bpm: float
    note_count: int
    rice_count: int
    ln_count: int
    avg_kps: float
    peak_kps: float
    measured_lufs: float | None = None
    applied_gain_db: float | None = None

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "label": self.label,
            "title": self.title,
            "artist": self.artist,
            "version": self.version,
            "source_format": self.source_format,
            "audio_start_ms": self.audio_start_ms,
            "audio_end_ms": self.audio_end_ms,
            "first_note_ms": self.first_note_ms,
            "last_note_ms": self.last_note_ms,
            "measured_gap_ms": self.measured_gap_ms,
            "gap_error_ms": self.gap_error_ms,
            "trimmed_intro": self.trimmed_intro,
            "trimmed_outro": self.trimmed_outro,
            "apply_fade_in": self.apply_fade_in,
            "apply_fade_out": self.apply_fade_out,
            "primary_bpm": round(self.primary_bpm, 4),
            "compensation_sv": round(self.compensation_sv, 6),
            "effective_bpm": round(self.effective_bpm, 4),
            "note_count": self.note_count,
            "rice_count": self.rice_count,
            "ln_count": self.ln_count,
            "avg_kps": round(self.avg_kps, 2),
            "peak_kps": round(self.peak_kps, 2),
            "measured_lufs": round(self.measured_lufs, 2) if self.measured_lufs is not None else None,
            "applied_gain_db": round(self.applied_gain_db, 2) if self.applied_gain_db is not None else None,
        }


@dataclass
class HealthReport:
    """Pre-export verification report & full course summary."""

    passed: bool
    negative_timestamps: int
    bad_lns: int
    same_column_overlaps: int
    ln_body_overlaps: int
    base_bpm: float
    max_sv_drift_bpm: float
    total_duration_ms: int
    total_objects: int
    rice_count: int
    ln_count: int
    ln_ratio_pct: float
    avg_kps: float
    peak_kps: float
    nps_timeline: list[float]  # 1-second buckets (or resampled for UI sparkline)
    tracks: list[TrackReport] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "negative_timestamps": self.negative_timestamps,
            "bad_lns": self.bad_lns,
            "same_column_overlaps": self.same_column_overlaps,
            "ln_body_overlaps": self.ln_body_overlaps,
            "base_bpm": round(self.base_bpm, 4),
            "max_sv_drift_bpm": round(self.max_sv_drift_bpm, 6),
            "total_duration_ms": self.total_duration_ms,
            "total_objects": self.total_objects,
            "rice_count": self.rice_count,
            "ln_count": self.ln_count,
            "ln_ratio_pct": round(self.ln_ratio_pct, 2),
            "avg_kps": round(self.avg_kps, 2),
            "peak_kps": round(self.peak_kps, 2),
            "nps_timeline": [round(x, 2) for x in self.nps_timeline],
            "tracks": [t.to_dict() for t in self.tracks],
            "errors": list(self.errors),
            "warnings": list(self.warnings),
        }
