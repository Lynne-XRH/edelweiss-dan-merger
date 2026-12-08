"""Tests for redline integer-beat advancement, base BPM selection, and 100% BPM*SV unification."""

from __future__ import annotations

from pathlib import Path

import pytest

from edelweiss_dan.core.sv_normalizer import merge_charts_and_normalize_sv
from edelweiss_dan.core.timeline import plan_timeline
from edelweiss_dan.models import Chart, HitObject, MergeConfig, TimingPoint, TrackInput


def _make_chart(
    title: str,
    bpm: float,
    first_note_ms: int,
    last_note_ms: int,
    redline_time_ms: float = 0.0,
    extra_greens: list[tuple[float, float]] | None = None,
) -> Chart:
    tps = [TimingPoint(time_ms=redline_time_ms, beat_length=60000.0 / bpm, uninherited=True)]
    for t_ms, sv in extra_greens or []:
        tps.append(TimingPoint(time_ms=t_ms, beat_length=-100.0 / sv, uninherited=False))
    notes = [
        HitObject(column=0, start_ms=first_note_ms),
        HitObject(column=1, start_ms=(first_note_ms + last_note_ms) // 2),
        HitObject(column=2, start_ms=last_note_ms - 500, end_ms=last_note_ms),
    ]
    return Chart(
        source_format="osu",
        title=title,
        artist="Test",
        creator="Test",
        version="4K",
        audio_filename="a.ogg",
        timing_points=tps,
        hit_objects=notes,
    )


def test_sv_unification_and_integer_beat_redline_shift():
    """Verify longest redline chooses base_bpm, cut redlines advance by exact integer beats, and BPM*SV == base_bpm."""
    # Track 1: 150 BPM (beat=400ms), 10s
    c1 = _make_chart("Jack", bpm=150.0, first_note_ms=1000, last_note_ms=9000, redline_time_ms=200.0)
    # Track 2: 200 BPM (beat=300ms), 40s (LONGEST -> must become base_bpm = 200.0!)
    # Has 6.0s long intro (first note at 6000ms) -> will be trimmed to cut_start = 4000ms!
    # Redline at 150ms + k * 300ms -> k = ceil((4000 - 150)/300) = 13 -> 4050ms!
    c2 = _make_chart(
        "Tech",
        bpm=200.0,
        first_note_ms=6000,
        last_note_ms=44000,
        redline_time_ms=150.0,
        extra_greens=[(10000.0, 1.5), (15000.0, 0.75)],
    )
    # Track 3: 160 BPM (beat=375ms), 15s, with an original 0.8x greenline
    c3 = _make_chart(
        "Stream",
        bpm=160.0,
        first_note_ms=1500,
        last_note_ms=13500,
        redline_time_ms=0.0,
        extra_greens=[(5000.0, 0.8)],
    )

    cfg = MergeConfig(
        tracks=[TrackInput(Path(f"t{i}.osz")) for i in range(3)],
        mode="gap",
        gap_sec=5.0,
        max_intro_sec=3.0,
        keep_intro_sec=2.0,
        keep_outro_sec=2.0,
        preserve_original_sv=True,
    )
    plans = plan_timeline([c1, c2, c3], [11000, 46000, 15000], cfg)

    # Track 2 intro (6000ms > 3000ms) MUST be trimmed to cut_start = 4000ms with fade-in
    assert plans[1].cut_start_ms == 4000
    assert plans[1].apply_fade_in is True

    notes, tps, base_bpm, primary_bpms, warns = merge_charts_and_normalize_sv([c1, c2, c3], plans, cfg)
    assert not warns
    assert base_bpm == pytest.approx(200.0, abs=1e-6)
    assert primary_bpms == pytest.approx([150.0, 200.0, 160.0], abs=1e-6)

    # Check Track 2's redline was advanced by an EXACT integer number of beats from orig 150ms
    redlines = [tp for tp in tps if tp.uninherited]
    assert len(redlines) == 3
    t2_red = redlines[1]
    t2_orig_red_after_advance = t2_red.time_ms - plans[1].shift_ms
    beat_len_200 = 60000.0 / 200.0
    beats_advanced = (t2_orig_red_after_advance - 150.0) / beat_len_200
    assert beats_advanced == pytest.approx(round(beats_advanced), abs=1e-6)
    assert t2_orig_red_after_advance >= plans[1].cut_start_ms

    # Check every redline has an immediately following compensating greenline at identical timestamp
    # such that section_bpm * sv == base_bpm (100% unified velocity!)
    for idx, tp in enumerate(tps):
        if tp.uninherited:
            nxt = tps[idx + 1]
            assert not nxt.uninherited
            assert nxt.time_ms == pytest.approx(tp.time_ms, abs=1e-6)
            assert (tp.bpm * nxt.sv) == pytest.approx(base_bpm, abs=1e-5)

    # Check Track 3's original 0.8x greenline was multiplied by comp_sv = 200/160 = 1.25 -> 1.0x!
    t3_green_expected_time = 5000.0 + plans[2].shift_ms
    t3_greens = [tp for tp in tps if not tp.uninherited and abs(tp.time_ms - t3_green_expected_time) < 1.0]
    assert len(t3_greens) == 1
    assert t3_greens[0].sv == pytest.approx((200.0 / 160.0) * 0.8, abs=1e-6)
    assert (160.0 * t3_greens[0].sv) == pytest.approx(200.0 * 0.8, abs=1e-5)
