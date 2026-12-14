"""End-to-end 0ms audio-to-chart synchronization & natural fade preservation tests.

Embeds sharp symmetric impulses at EVERY note timestamp in mixed .osz and .mcz archives,
runs the full merge pipeline (both MP3 and OGG), decodes the final audio back to 44.1kHz PCM,
and verifies every single impulse aligns with its final .osu HitObject timestamp with <1ms error
and 0ms cumulative drift across all 4 tracks.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import numpy as np
import pytest

from edelweiss_dan.core.audio_engine import SAMPLE_RATE, decode_to_pcm_int16, ms_to_samples, samples_to_ms
from edelweiss_dan.core.merger import merge_dan_course
from edelweiss_dan.models import MergeConfig, TrackInput
from edelweiss_dan.parsers.archive import inspect_archive
from edelweiss_dan.parsers.osu_parser import parse_osu_bytes
from tests.conftest import build_synthetic_mcz, build_synthetic_osz


def _measure_peak_error_ms(pcm_i16: np.ndarray, expected_ms: int, window_ms: int = 35) -> float:
    """Return signed offset (measured_ms - expected_ms) of the impulse peak near expected_ms."""
    mono = np.abs(pcm_i16.mean(axis=1))
    center = ms_to_samples(expected_ms)
    half_w = ms_to_samples(window_ms)
    lo = max(0, center - half_w)
    hi = min(len(mono), center + half_w)
    seg = mono[lo:hi]
    assert len(seg) > 0 and float(np.max(seg)) > 5000.0, f"No impulse found near {expected_ms}ms (max={np.max(seg) if len(seg) else 0})"
    peak_idx = lo + int(np.argmax(seg))
    return samples_to_ms(peak_idx) - expected_ms


@pytest.mark.parametrize("audio_format", ["mp3", "ogg"])
def test_end_to_end_4k_dan_0ms_sync_and_fades(tmp_path: Path, audio_format: str):
    """Full 4-track mixed .osz + .mcz Dan merge verifying 0ms sync, rate selection, gaps, and fades."""
    # Track 1 (.osz, multi-rate pack!): natural short intro (1000ms), long outro (5000ms -> trimmed to 2000ms + fade-out)
    t1_osz = build_synthetic_osz(
        tmp_path / "01_jack_pack.osz",
        charts_spec=[
            {
                "filename": "jack [1.00x].osu",
                "version": "[1.00x] Jack",
                "title": "Jack Song",
                "artist": "A1",
                "audio_name": "audio_100.ogg",
                "duration_ms": 9000,
                "timing_points": [(0.0, 60000.0 / 150.0, True)],
                "notes": [(0, 1000, None), (1, 2000, None), (2, 3000, 4000)],
            },
            {
                "filename": "jack [1.05x Rate].osu",
                "version": "[1.05x Rate] Jack",
                "title": "Jack Song",
                "artist": "A1",
                "audio_name": "audio_105.ogg",
                "duration_ms": 9500,
                "timing_points": [(0.0, 60000.0 / 157.5, True)],
                # Last note is an LN ending at 4500ms -> outro = 5000ms (>2s -> trimmed!)
                "notes": [(0, 1000, None), (1, 2200, None), (2, 3400, 4500)],
            },
        ],
        tmp_dir=tmp_path,
    )

    # Confirm multi-rate inspector exposes both rates cleanly
    entries = inspect_archive(t1_osz)
    assert len(entries) == 2
    assert any("1.05x Rate" in e.version for e in entries)

    # Track 2 (.mcz with sound_offset=120ms): long intro (~4680ms > 3s -> trimmed to 2s + fade-in), short natural outro (1000ms -> NO fade-out!)
    t2_mcz, _ = build_synthetic_mcz(
        tmp_path / "02_tech.mcz",
        tmp_dir=tmp_path,
        bpm=150.0,  # 400ms/beat -> beat 12 = 4800 - 120 = 4680ms!
        sound_offset=120.0,
        duration_ms=9100,  # last note at beat 20 = 8000 - 120 = 7880ms -> outro = 1220ms <= 2000ms (uncut!)
        notes_beats=[
            {"beat": [12, 0, 4], "column": 0},  # 4680ms
            {"beat": [15, 0, 4], "column": 1},  # 5880ms
            {"beat": [17, 0, 4], "endbeat": [20, 0, 4], "column": 3},  # 6680..7880ms
        ],
    )

    # Track 3 (.osz): short natural intro (1500ms <= 3s -> NO fade-in!), long outro (6000ms -> trimmed + fade-out)
    t3_osz = build_synthetic_osz(
        tmp_path / "03_stream.osz",
        charts_spec=[
            {
                "filename": "stream.osu",
                "version": "Stream 4K",
                "title": "Stream Song",
                "artist": "A3",
                "audio_name": "stream.ogg",
                "duration_ms": 14000,  # Longest track -> 200 BPM becomes base_bpm!
                "timing_points": [(0.0, 60000.0 / 200.0, True)],
                "notes": [(0, 1500, None), (2, 4000, None), (3, 7000, 8000)],
            }
        ],
        tmp_dir=tmp_path,
    )

    # Track 4 (.osz): final track, short intro (1800ms -> NO fade-in), long natural outro (5000ms -> LAST TRACK so NO fade-out!)
    t4_osz = build_synthetic_osz(
        tmp_path / "04_speed.osz",
        charts_spec=[
            {
                "filename": "speed.osu",
                "version": "Speed 4K",
                "title": "Speed Finale",
                "artist": "A4",
                "audio_name": "speed.ogg",
                "duration_ms": 10000,
                "timing_points": [(0.0, 60000.0 / 220.0, True)],
                "notes": [(1, 1800, None), (2, 3500, None), (0, 5000, None)],
            }
        ],
        tmp_dir=tmp_path,
    )

    out_osz = tmp_path / f"Edelweiss_Test_{audio_format}.osz"
    config = MergeConfig(
        tracks=[
            TrackInput(t1_osz, chart_entry="1.05x Rate"),
            TrackInput(t2_mcz),
            TrackInput(t3_osz),
            TrackInput(t4_osz),
        ],
        mode="gap",
        gap_sec=5.0,
        max_intro_sec=3.0,
        keep_intro_sec=2.0,
        keep_outro_sec=2.0,
        wind_enabled=True,
        wind_overlap_sec=0.7,
        wind_gain_db=-12.0,  # Keep wind subtle so impulse detection stays unambiguous
        title="Edelweiss Sync Test",
        artist="Various Artists",
        creator="Edelweiss",
        version="~ EXTRA - DELTA ~ (Marathon)",
        od=8.0,
        hp=8.0,
        audio_format=audio_format,
    )

    result = merge_dan_course(config, out_osz, strict=True)
    report = result.report

    # 1. Pre-export health check strictly passed
    assert report.passed is True
    assert report.negative_timestamps == 0
    assert report.bad_lns == 0
    assert report.same_column_overlaps == 0
    assert report.max_sv_drift_bpm < 1e-4

    # 2. Exact 5000ms inter-note gaps (0ms error) across all 3 boundaries (including LN tails!)
    assert report.tracks[0].measured_gap_ms is None
    for idx in (1, 2, 3):
        assert report.tracks[idx].measured_gap_ms == 5000
        assert report.tracks[idx].gap_error_ms == 0

    # 3. Natural start/end fade preservation rules strictly respected!
    assert report.tracks[0].apply_fade_in is False   # Track 1 start: NEVER forced fade-in
    assert report.tracks[0].apply_fade_out is True   # Track 1 outro 5s > 2s -> trimmed + fade-out
    assert report.tracks[1].apply_fade_in is True    # Track 2 intro 4.68s > 3s -> trimmed + fade-in
    assert report.tracks[1].apply_fade_out is False  # Track 2 outro 1.22s <= 2s -> uncut -> NO fade-out
    assert report.tracks[2].apply_fade_in is False   # Track 3 intro 1.5s <= 3s -> uncut -> NO fade-in
    assert report.tracks[2].apply_fade_out is True   # Track 3 outro 6s > 2s -> trimmed + fade-out
    assert report.tracks[3].apply_fade_in is False   # Track 4 intro 1.8s <= 3s -> uncut -> NO fade-in
    assert report.tracks[3].apply_fade_out is False  # Track 4 end: NEVER forced fade-out

    # 4. Inspect exported .osz contents & verify 0ms audio-to-chart impulse sync on EVERY single note!
    with zipfile.ZipFile(out_osz, "r") as zf:
        names = zf.namelist()
        assert result.osu_filename in names
        assert result.audio_filename in names
        assert result.cover_filename in names

        osu_bytes = zf.read(result.osu_filename)
        merged_chart, mode, _ = parse_osu_bytes(osu_bytes)
        assert mode == 3
        assert merged_chart.keys == 4
        assert len(merged_chart.hit_objects) == 12

        extracted_audio = tmp_path / f"decoded_{audio_format}_{result.audio_filename}"
        extracted_audio.write_bytes(zf.read(result.audio_filename))

    decoded_pcm = decode_to_pcm_int16(extracted_audio)
    errors_ms = [_measure_peak_error_ms(decoded_pcm, h.start_ms) for h in merged_chart.hit_objects]
    max_abs_err = max(abs(e) for e in errors_ms)

    # Verify sub-millisecond alignment (< 1.0 ms) across ALL 12 notes from all 4 tracks (zero cumulative drift!)
    assert max_abs_err < 1.0, f"Audio-chart sync drift exceeded 1.0ms ({audio_format}): errors={errors_ms}"


def test_lufs_loudness_normalization_matches_target() -> None:
    """Verify per-track BS.1770-4 LUFS linear gain equalizes loud (-6 LUFS) and quiet (-18 LUFS) tracks."""
    from edelweiss_dan.core.audio_engine import (
        SAMPLE_RATE,
        measure_integrated_lufs,
        render_merged_pcm,
    )
    from edelweiss_dan.models import TrackPlan

    sr = SAMPLE_RATE
    t = np.arange(sr * 3, dtype=np.float32) / sr
    # Track 1: 1 kHz stereo sine at 0.5 peak (~ -6.0 LUFS)
    loud_f32 = np.stack([np.sin(2 * np.pi * 1000 * t), np.sin(2 * np.pi * 1000 * t)], axis=1) * 0.5
    # Track 2: 1 kHz stereo sine at 0.125 peak (~ -18.0 LUFS, 12 dB quieter)
    quiet_f32 = loud_f32 * 0.25

    pcm_loud = np.round(loud_f32 * 32767.0).astype(np.int16)
    pcm_quiet = np.round(quiet_f32 * 32767.0).astype(np.int16)

    def _plan(idx: int, dest_s: int, dest_e: int) -> TrackPlan:
        return TrackPlan(
            index=idx,
            label=f"0{idx + 1}",
            title=f"T{idx + 1}",
            artist="A",
            version="V",
            source_format="osu",
            audio_duration_ms=3000,
            first_note_orig_ms=500,
            last_note_orig_ms=2500,
            cut_start_ms=0,
            cut_end_ms=3000,
            dest_start_ms=dest_s,
            dest_end_ms=dest_e,
            shift_ms=dest_s,
            apply_fade_in=False,
            fade_in_ms=0,
            apply_fade_out=False,
            fade_out_ms=0,
            first_note_global_ms=dest_s + 500,
            last_note_global_ms=dest_s + 2500,
            measured_gap_from_prev_ms=None if idx == 0 else 1000,
        )

    plans = [_plan(0, 0, 3000), _plan(1, 4000, 7000)]
    cfg = MergeConfig(tracks=[], wind_enabled=False, normalize_loudness=True, target_lufs=-12.0)
    stats: list[tuple[float | None, float]] = []
    out_i16 = render_merged_pcm([pcm_loud, pcm_quiet], plans, cfg, out_loudness_stats=stats)

    assert len(stats) == 2
    assert stats[0][0] is not None and abs(stats[0][0] - (-6.0)) < 0.2
    assert stats[1][0] is not None and abs(stats[1][0] - (-18.0)) < 0.2
    assert stats[0][1] < -5.5  # Attenuated ~ -6 dB
    assert stats[1][1] > +5.5  # Boosted ~ +6 dB

    out_f32 = out_i16.astype(np.float32) / 32768.0
    seg1_lufs = measure_integrated_lufs(out_f32[: 3 * sr])
    seg2_lufs = measure_integrated_lufs(out_f32[4 * sr : 7 * sr])
    assert seg1_lufs is not None and abs(seg1_lufs - (-12.0)) < 0.2
    assert seg2_lufs is not None and abs(seg2_lufs - (-12.0)) < 0.2
    assert abs(seg1_lufs - seg2_lufs) < 0.1

