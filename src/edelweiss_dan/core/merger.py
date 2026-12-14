"""End-to-end Dan course planning and .osz merging orchestrator."""

from __future__ import annotations

import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

from edelweiss_dan.core.audio_engine import (
    decode_to_pcm_int16,
    encode_pcm_single_pass,
    get_default_wind_path,
    probe_audio_duration_ms,
    render_merged_pcm,
    samples_to_ms,
)
from edelweiss_dan.core.cover import process_cover_image
from edelweiss_dan.core.osu_writer import build_osu_filename, serialize_osu_v14
from edelweiss_dan.core.sv_normalizer import merge_charts_and_normalize_sv
from edelweiss_dan.core.timeline import plan_timeline
from edelweiss_dan.core.validator import validate_and_analyze
from edelweiss_dan.models import HealthReport, MergeConfig, TrackPlan
from edelweiss_dan.parsers.archive import extract_chart_and_assets


@dataclass
class MergeResult:
    """Outputs of a completed Dan course merge."""

    osz_path: Path
    osu_filename: str
    audio_filename: str
    cover_filename: str | None
    plans: list[TrackPlan]
    report: HealthReport


def plan_dan_course(config: MergeConfig) -> tuple[list[TrackPlan], HealthReport]:
    """Dry-run timeline planning, SV normalization & pre-export health check without encoding audio."""
    if not config.tracks:
        raise ValueError("Please provide at least one track.")

    with tempfile.TemporaryDirectory(prefix="edelweiss_plan_") as tmp:
        tmp_dir = Path(tmp)
        charts = []
        durations = []
        extra_warnings: list[str] = []

        for idx, ti in enumerate(config.tracks):
            t_dir = tmp_dir / f"track_{idx:02d}"
            chart, _, audio_path, _, warns = extract_chart_and_assets(
                ti.archive_path, t_dir, ti.chart_entry
            )
            extra_warnings.extend(warns)
            dur_ms = probe_audio_duration_ms(audio_path)
            charts.append(chart)
            durations.append(dur_ms)

        plans = plan_timeline(charts, durations, config)
        hit_objects, timing_points, base_bpm, track_primary_bpms, sv_warns = (
            merge_charts_and_normalize_sv(charts, plans, config)
        )
        extra_warnings.extend(sv_warns)

        report = validate_and_analyze(
            hit_objects=hit_objects,
            timing_points=timing_points,
            plans=plans,
            base_bpm=base_bpm,
            track_primary_bpms=track_primary_bpms,
            config=config,
            extra_warnings=extra_warnings,
        )
        return plans, report


def merge_dan_course(
    config: MergeConfig,
    output_osz_path: Path,
    strict: bool = True,
) -> MergeResult:
    """Execute full sample-exact PCM merge, SV normalization, health check, and .osz packaging."""
    if not config.tracks:
        raise ValueError("Please provide at least one track.")

    output_osz_path = Path(output_osz_path)
    output_osz_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="edelweiss_merge_") as tmp:
        tmp_dir = Path(tmp)
        charts = []
        track_pcms = []
        exact_durations_ms = []
        fallback_bg_path: Path | None = None
        extra_warnings: list[str] = []

        # 1. Extract & decode every track once to exact 44100 Hz / 16-bit / Stereo PCM
        for idx, ti in enumerate(config.tracks):
            t_dir = tmp_dir / f"track_{idx:02d}"
            chart, _, audio_path, bg_path, warns = extract_chart_and_assets(
                ti.archive_path, t_dir, ti.chart_entry
            )
            extra_warnings.extend(warns)
            if fallback_bg_path is None and bg_path is not None:
                fallback_bg_path = bg_path

            pcm = decode_to_pcm_int16(audio_path)
            dur_ms = int(round(samples_to_ms(len(pcm))))
            charts.append(chart)
            track_pcms.append(pcm)
            exact_durations_ms.append(dur_ms)

        # 2. Compute sample-exact timeline plans
        plans = plan_timeline(charts, exact_durations_ms, config)

        # 3. Merge HitObjects & TimingPoints with 100% unified BPM*SV
        hit_objects, timing_points, base_bpm, track_primary_bpms, sv_warns = (
            merge_charts_and_normalize_sv(charts, plans, config)
        )
        extra_warnings.extend(sv_warns)

        # 4. Run strict pre-export health check BEFORE encoding/packaging
        report = validate_and_analyze(
            hit_objects=hit_objects,
            timing_points=timing_points,
            plans=plans,
            base_bpm=base_bpm,
            track_primary_bpms=track_primary_bpms,
            config=config,
            extra_warnings=extra_warnings,
        )
        if strict and not report.passed:
            err_lines = "\n  - ".join(report.errors)
            raise ValueError(f"Pre-export health check failed:\n  - {err_lines}")

        # 5. Decode wind audio if enabled
        wind_pcm = None
        if config.wind_enabled and len(plans) > 1:
            wind_src = config.wind_path if config.wind_path is not None else get_default_wind_path()
            if wind_src.is_file():
                wind_pcm = decode_to_pcm_int16(wind_src)
            else:
                report.warnings.append(f"Wind audio file not found ({wind_src}); continuing without wind.")

        # 6. Mix all tracks + wind in sample-exact PCM & encode in ONE single FFmpeg pass
        loudness_stats: list[tuple[float | None, float]] = []
        merged_pcm = render_merged_pcm(
            track_pcms=track_pcms,
            plans=plans,
            config=config,
            wind_pcm=wind_pcm,
            track_audio_offsets_ms=[t.audio_offset_ms for t in config.tracks],
            out_loudness_stats=loudness_stats,
        )
        for tr, (meas_lufs, gain_db) in zip(report.tracks, loudness_stats):
            tr.measured_lufs = meas_lufs
            tr.applied_gain_db = gain_db if config.normalize_loudness else None

        audio_ext = "mp3" if config.audio_format == "mp3" else "ogg"
        audio_filename = f"audio.{audio_ext}"
        encoded_audio_path = tmp_dir / audio_filename
        encode_pcm_single_pass(
            merged_pcm,
            encoded_audio_path,
            audio_format=config.audio_format,
            bitrate_kbps=config.audio_bitrate_kbps,
        )

        # 7. Process cover image (user cover or fallback to first track's BG)
        cover_bytes: bytes | None = None
        cover_filename: str | None = None
        effective_cover = config.cover_path if config.cover_path is not None else fallback_bg_path
        if effective_cover is not None and effective_cover.is_file():
            try:
                cover_bytes = process_cover_image(
                    effective_cover,
                    desaturate=config.cover_desaturate,
                    brightness=config.cover_brightness,
                )
                cover_filename = "bg.jpg"
            except Exception as exc:
                report.warnings.append(f"Failed to process cover image ({effective_cover.name}): {exc}")

        # 8. Serialize standard UTF-8 v14 .osu file
        osu_filename = build_osu_filename(config)
        osu_text = serialize_osu_v14(
            hit_objects=hit_objects,
            timing_points=timing_points,
            plans=plans,
            config=config,
            audio_filename=audio_filename,
            cover_filename=cover_filename,
        )

        # 9. Package standard .osz archive (ZIP_DEFLATED for .osu, ZIP_STORED for already-compressed media)
        with zipfile.ZipFile(output_osz_path, "w") as zf:
            zf.writestr(osu_filename, osu_text.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
            zf.write(encoded_audio_path, arcname=audio_filename, compress_type=zipfile.ZIP_STORED)
            if cover_bytes is not None and cover_filename is not None:
                zf.writestr(cover_filename, cover_bytes, compress_type=zipfile.ZIP_STORED)

        return MergeResult(
            osz_path=output_osz_path,
            osu_filename=osu_filename,
            audio_filename=audio_filename,
            cover_filename=cover_filename,
            plans=plans,
            report=report,
        )
