"""Tests for pre-export health validator, cover tone processing, and FastAPI Web UI workflow."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from edelweiss_dan.core.cover import process_cover_image
from edelweiss_dan.core.validator import validate_and_analyze
from edelweiss_dan.models import HitObject, MergeConfig, TimingPoint, TrackInput, TrackPlan
from edelweiss_dan.web.app import app
from tests.conftest import build_synthetic_mcz, build_synthetic_osz, write_sample_cover


def test_validator_catches_negative_bad_ln_and_same_column_overlap():
    plans = [
        TrackPlan(
            index=0,
            label="01",
            title="BadChart",
            artist="A",
            version="4K",
            source_format="osu",
            audio_duration_ms=5000,
            first_note_orig_ms=-10,
            last_note_orig_ms=2000,
            cut_start_ms=0,
            cut_end_ms=5000,
            dest_start_ms=0,
            dest_end_ms=5000,
            shift_ms=0,
            apply_fade_in=False,
            fade_in_ms=0,
            apply_fade_out=False,
            fade_out_ms=0,
            first_note_global_ms=-10,
            last_note_global_ms=2000,
            measured_gap_from_prev_ms=None,
        )
    ]
    bad_notes = [
        HitObject(column=0, start_ms=-10),                # Negative timestamp!
        HitObject(column=1, start_ms=1000, end_ms=1000),  # Bad LN (end <= start)!
        HitObject(column=2, start_ms=1500),               # Same-column same-ms overlap!
        HitObject(column=2, start_ms=1500),
    ]
    tps = [
        TimingPoint(time_ms=0.0, beat_length=500.0, uninherited=True),
        TimingPoint(time_ms=0.0, beat_length=-100.0, uninherited=False),
    ]
    cfg = MergeConfig(tracks=[TrackInput(Path("dummy.osz"))])
    report = validate_and_analyze(bad_notes, tps, plans, 120.0, [120.0], cfg)

    assert report.passed is False
    assert report.negative_timestamps == 1
    assert report.bad_lns == 1
    assert report.same_column_overlaps == 1
    assert len(report.errors) >= 3


def test_cover_desaturate_and_brightness(tmp_path: Path):
    src = write_sample_cover(tmp_path / "vivid.png", color=(40, 120, 240))
    out_bytes = process_cover_image(src, desaturate=1.0, brightness=0.5)
    img = Image.open(BytesIO(out_bytes))
    r, g, b = img.getpixel((10, 10))
    # Full desaturation => R == G == B (within JPEG quantization tolerance <= 2)
    assert abs(r - g) <= 2 and abs(g - b) <= 2
    # Brightness halved => noticeably darker than original luminance (~108)
    assert r < 75


def test_fastapi_web_full_workflow(tmp_path: Path):
    osz = build_synthetic_osz(
        tmp_path / "web_t1.osz",
        charts_spec=[
            {
                "filename": "song [1.02x Rate].osu",
                "version": "[1.02x Rate] 4K",
                "title": "WebTrack1",
                "artist": "Artist1",
                "audio_name": "a.ogg",
                "duration_ms": 6000,
                "timing_points": [(0.0, 60000.0 / 180.0, True)],
                "notes": [(0, 1000, None), (3, 3000, 3800)],
            }
        ],
        tmp_dir=tmp_path,
    )
    mcz, _ = build_synthetic_mcz(
        tmp_path / "web_t2.mcz",
        tmp_dir=tmp_path,
        bpm=160.0,
        sound_offset=80.0,
        duration_ms=7000,
        notes_beats=[
            {"beat": [4, 0, 1], "column": 1},
            {"beat": [8, 0, 1], "column": 2},
        ],
    )
    cover = write_sample_cover(tmp_path / "custom_cover.png")

    client = TestClient(app)

    # 1. Health check & homepage
    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "edelweissstore.com" in r_home.text
    assert "GitHub" in r_home.text

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["ffmpeg_available"] is True

    # 2. Session creation
    sid = client.post("/api/sessions").json()["session_id"]

    # 3. Upload .osz & .mcz tracks
    r_t1 = client.post(
        f"/api/sessions/{sid}/tracks",
        files={"file": ("web_t1.osz", osz.read_bytes(), "application/octet-stream")},
    )
    assert r_t1.status_code == 200
    t1 = r_t1.json()
    assert t1["has_valid_4k"] is True

    r_t2 = client.post(
        f"/api/sessions/{sid}/tracks",
        files={"file": ("web_t2.mcz", mcz.read_bytes(), "application/octet-stream")},
    )
    assert r_t2.status_code == 200
    t2 = r_t2.json()
    assert t2["has_valid_4k"] is True

    # 4. Upload cover & fetch processed preview
    r_cov = client.post(
        f"/api/sessions/{sid}/cover",
        files={"file": ("cover.png", cover.read_bytes(), "image/png")},
    )
    assert r_cov.status_code == 200
    r_prev = client.get(f"/api/sessions/{sid}/cover/preview?desaturate=0.8&brightness=0.7")
    assert r_prev.status_code == 200
    assert r_prev.headers["content-type"] == "image/jpeg"

    # 5. Dry-run plan preview
    payload = {
        "tracks": [
            {"track_id": t1["track_id"], "chart_entry": t1["default_entry"]},
            {"track_id": t2["track_id"], "chart_entry": t2["default_entry"]},
        ],
        "mode": "gap",
        "gap_sec": 5.0,
        "title": "Web API Dan",
        "artist": "Various Artists",
        "creator": "Edelweiss",
        "version": "8th Dan",
        "audio_format": "mp3",
        "cover_desaturate": 0.75,
        "cover_brightness": 0.65,
    }
    r_plan = client.post(f"/api/sessions/{sid}/plan", json=payload)
    assert r_plan.status_code == 200
    plan_data = r_plan.json()
    assert plan_data["report"]["passed"] is True
    assert plan_data["report"]["tracks"][1]["measured_gap_ms"] == 5000

    # 6. Execute full merge & download .osz
    r_merge = client.post(f"/api/sessions/{sid}/merge", json=payload)
    assert r_merge.status_code == 200
    merge_data = r_merge.json()
    assert merge_data["audio_filename"] == "audio.mp3"
    assert merge_data["report"]["passed"] is True

    r_dl = client.get("/" + merge_data["download_url"])
    assert r_dl.status_code == 200
    assert len(r_dl.content) > 5000
