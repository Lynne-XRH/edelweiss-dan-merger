"""Tests for Malody .mc -> .osu exact timing formula, LN conversion, multi-BPM, and effect SVs."""

from __future__ import annotations

import pytest

from edelweiss_dan.parsers.mc_parser import parse_mc_dict


def test_mc_ironclad_single_bpm_formula_and_ln():
    """Verify exact formula: osu_time_ms = (beat[0] + beat[1]/beat[2]) * (60000/bpm) - sound_offset."""
    bpm = 180.0
    sound_offset = 135.0
    mc = {
        "meta": {
            "mode": 0,
            "mode_ext": {"column": 4},
            "version": "4K Regular",
            "creator": "Test",
            "song": {"title": "FormulaCheck", "artist": "Unit"},
        },
        "time": [{"beat": [0, 0, 1], "bpm": bpm}],
        "effect": [
            {"beat": [4, 0, 1], "scroll": 1.25},
            {"beat": [8, 0, 1], "scroll": 0.5},
        ],
        "note": [
            {"beat": [4, 0, 4], "column": 0},  # beat 4.0 -> 1333.333 - 135 = 1198
            {"beat": [5, 1, 2], "column": 1},  # beat 5.5 -> 1833.333 - 135 = 1698
            {"beat": [6, 1, 4], "endbeat": [8, 3, 4], "column": 2},  # 6.25 -> 1948, 8.75 -> 2782
            {"beat": [10, 0, 1], "column": 3},  # beat 10.0 -> 3333.333 - 135 = 3198
            {"beat": [0, 0, 1], "sound": "song.ogg", "offset": sound_offset, "type": 1},
        ],
    }

    chart, mode, warns = parse_mc_dict(mc)
    assert mode == 0
    assert chart.keys == 4
    assert not warns

    def formula(b):
        return int(round((b[0] + b[1] / b[2]) * (60000.0 / bpm) - sound_offset))

    assert len(chart.hit_objects) == 4
    assert chart.hit_objects[0].start_ms == formula([4, 0, 4])
    assert chart.hit_objects[0].column == 0
    assert chart.hit_objects[0].end_ms is None

    assert chart.hit_objects[1].start_ms == formula([5, 1, 2])
    assert chart.hit_objects[1].column == 1

    ln = chart.hit_objects[2]
    assert ln.is_ln
    assert ln.start_ms == formula([6, 1, 4])
    assert ln.end_ms == formula([8, 3, 4])
    assert ln.column == 2

    assert chart.hit_objects[3].start_ms == formula([10, 0, 1])

    # Verify redline & effect greenlines are all preserved
    assert len(chart.redlines) == 1
    assert chart.redlines[0].time_ms == pytest.approx(-sound_offset, abs=1e-6)
    assert chart.redlines[0].bpm == pytest.approx(bpm, abs=1e-6)

    assert len(chart.greenlines) == 2
    assert chart.greenlines[0].sv == pytest.approx(1.25, abs=1e-6)
    assert chart.greenlines[0].time_ms == pytest.approx(4.0 * (60000.0 / bpm) - sound_offset, abs=1e-6)
    assert chart.greenlines[1].sv == pytest.approx(0.5, abs=1e-6)


def test_mc_negative_sound_offset_and_multi_bpm():
    """Verify negative sound_offset and multi-BPM cumulative conversion."""
    mc = {
        "meta": {"mode": 0, "mode_ext": {"column": 4}, "song": {"title": "Multi", "artist": "A"}},
        "time": [
            {"beat": [0, 0, 1], "bpm": 120.0},  # 500ms/beat for beats 0..4 => 2000ms
            {"beat": [4, 0, 1], "bpm": 240.0},  # 250ms/beat from beat 4 onward
        ],
        "note": [
            {"beat": [2, 0, 1], "column": 0},  # 1000 - (-50) = 1050
            {"beat": [6, 0, 1], "column": 3},  # 2000 + 2*250 - (-50) = 2550
            {"beat": [0, 0, 1], "sound": "a.ogg", "offset": -50, "type": 1},
        ],
    }

    chart, mode, _ = parse_mc_dict(mc)
    assert mode == 0
    assert len(chart.redlines) == 2
    assert chart.redlines[0].time_ms == pytest.approx(50.0, abs=1e-6)
    assert chart.redlines[1].time_ms == pytest.approx(2050.0, abs=1e-6)
    assert [h.start_ms for h in chart.hit_objects] == [1050, 2550]
