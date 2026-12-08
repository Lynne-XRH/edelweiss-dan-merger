"""Tests for Manual Range Mode, wind seamless extension, and CLI inspect/merge commands."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import numpy as np
import pytest

from edelweiss_dan.cli import main as cli_main
from edelweiss_dan.core.audio_engine import SAMPLE_RATE, prepare_wind_segment
from edelweiss_dan.core.merger import merge_dan_course
from edelweiss_dan.models import MergeConfig, TrackInput
from tests.conftest import build_synthetic_osz


def test_prepare_wind_segment_trims_and_seamlessly_extends():
    """Verify wind segment trimming and equal-power crossfade extension without clipping or NaN."""
    rng = np.random.default_rng(7)
    short_wind = np.clip(rng.standard_normal((SAMPLE_RATE * 2, 2)) * 0.15, -0.5, 0.5).astype(np.float32)

    trimmed = prepare_wind_segment(short_wind, SAMPLE_RATE)
    assert trimmed.shape == (SAMPLE_RATE, 2)

    extended = prepare_wind_segment(short_wind, SAMPLE_RATE * 7)
    assert extended.shape == (SAMPLE_RATE * 7, 2)
    assert np.all(np.isfinite(extended))
    assert float(np.max(np.abs(extended))) <= 1.0

    # Verify equal-power crossfade keeps steady RMS energy across seam (no volume dip)
    rms_body = float(np.sqrt(np.mean(extended[10000:30000] ** 2)))
    xfade = SAMPLE_RATE * 2 // 3
    seam = SAMPLE_RATE * 2 - xfade
    rms_seam = float(np.sqrt(np.mean(extended[seam : seam + xfade] ** 2)))
    assert abs(rms_seam - rms_body) / rms_body < 0.12


def test_manual_mode_cuts_and_cli_smoke(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    t1 = build_synthetic_osz(
        tmp_path / "m1.osz",
        charts_spec=[
            {
                "filename": "m1.osu",
                "version": "Manual1",
                "title": "Song One",
                "artist": "Art1",
                "audio_name": "a1.ogg",
                "duration_ms": 10000,
                "timing_points": [(0.0, 500.0, True)],
                "notes": [
                    (0, 500, None),   # Will be dropped by cut_start=1000
                    (1, 2000, None),
                    (2, 4000, None),
                    (3, 8500, None),  # Will be dropped by cut_end=6000
                ],
            }
        ],
        tmp_dir=tmp_path,
    )
    t2 = build_synthetic_osz(
        tmp_path / "m2.osz",
        charts_spec=[
            {
                "filename": "m2.osu",
                "version": "Manual2",
                "title": "Song Two",
                "artist": "Art2",
                "audio_name": "a2.ogg",
                "duration_ms": 8000,
                "timing_points": [(0.0, 400.0, True)],
                "notes": [(0, 1500, None), (2, 4500, 5200)],
            }
        ],
        tmp_dir=tmp_path,
    )

    cfg = MergeConfig(
        tracks=[
            TrackInput(t1, cut_start_ms=1000, cut_end_ms=6000, fade_in_ms=500, fade_out_ms=800, wind_after_ms=3000),
            TrackInput(t2, cut_start_ms=500, cut_end_ms=6500, fade_in_ms=600, fade_out_ms=0),
        ],
        mode="manual",
        wind_enabled=True,
        wind_overlap_sec=0.6,
        audio_format="mp3",
    )
    out_osz = tmp_path / "manual_out.osz"
    res = merge_dan_course(cfg, out_osz, strict=True)
    assert res.report.passed is True
    assert res.plans[0].dropped_notes_count == 2
    assert res.report.total_objects == 4  # 2 kept from t1 + 2 kept from t2
    assert res.plans[0].wind_after_end_ms is not None
    assert (res.plans[0].wind_after_end_ms - res.plans[0].wind_after_start_ms) == 3000

    # CLI inspect (human & --json for AI Agents) + CLI merge smoke test
    rc_ins = cli_main(["inspect", str(t1), str(t2)])
    assert rc_ins == 0
    captured = capsys.readouterr().out
    assert "Manual1" in captured and "Manual2" in captured

    rc_ins_json = cli_main(["inspect", "--json", str(t1), str(t2)])
    assert rc_ins_json == 0
    inspected = json.loads(capsys.readouterr().out)
    assert len(inspected) == 2
    assert inspected[0]["entries"][0]["is_valid_4k"] is True
    assert inspected[0]["entries"][0]["version"] == "Manual1"

    cli_out = tmp_path / "cli_out.osz"
    report_json = tmp_path / "report.json"
    rc_merge = cli_main(
        [
            "merge",
            "-t",
            str(t1),
            "-t",
            str(t2),
            "--gap",
            "5.0",
            "--title",
            "CLI Dan",
            "--version",
            "8th Dan",
            "--format",
            "mp3",
            "-o",
            str(cli_out),
            "--report-json",
            str(report_json),
        ]
    )
    assert rc_merge == 0
    assert cli_out.is_file()
    with zipfile.ZipFile(cli_out, "r") as zf:
        assert "audio.mp3" in zf.namelist()
    saved_report = json.loads(report_json.read_text(encoding="utf-8"))
    assert saved_report["passed"] is True
    assert saved_report["tracks"][1]["measured_gap_ms"] == 5000
