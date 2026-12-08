"""Shared synthetic chart/audio builders for automated 0ms sync & SV verification."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

from edelweiss_dan.core.audio_engine import SAMPLE_RATE, encode_pcm_single_pass, ms_to_samples


def make_impulse_pcm(
    duration_ms: int,
    impulse_times_ms: list[int],
    ambient_level: float = 0.0,
) -> np.ndarray:
    """Create 44.1kHz stereo int16 PCM with sharp isolated impulses at exact timestamps.

    Uses a 5-sample symmetric Hann-windowed impulse centered on each exact note timestamp
    so lossy codecs (MP3/OGG) preserve the exact center-of-energy peak within <0.5ms.
    """
    n = ms_to_samples(duration_ms)
    buf = np.zeros((n, 2), dtype=np.float32)
    if ambient_level > 0:
        t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
        tone = ambient_level * np.sin(2.0 * np.pi * 220.0 * t)
        buf[:, 0] = tone
        buf[:, 1] = tone

    # Symmetric 7-sample pulse centered strictly at `center` -> zero group delay!
    kernel = np.array([0.2, 0.55, 0.85, 1.0, 0.85, 0.55, 0.2], dtype=np.float32) * 0.88
    half = len(kernel) // 2
    for ms in impulse_times_ms:
        center = ms_to_samples(ms)
        lo = center - half
        hi = center + half + 1
        if 0 <= lo and hi <= n:
            buf[lo:hi, 0] = np.clip(buf[lo:hi, 0] + kernel, -0.98, 0.98)
            buf[lo:hi, 1] = np.clip(buf[lo:hi, 1] + kernel, -0.98, 0.98)

    return np.clip(np.round(buf * 32767.0), -32768, 32767).astype("<i2")


def write_sample_cover(path: Path, color: tuple[int, int, int] = (40, 140, 220)) -> Path:
    img = Image.new("RGB", (320, 180), color=color)
    img.save(path, format="PNG")
    return path


def build_synthetic_osz(
    out_osz: Path,
    charts_spec: list[dict],
    tmp_dir: Path,
    audio_format: str = "ogg",
) -> Path:
    """Create a valid .osz archive with one or multiple difficulties/rates and audio files.

    Each item in charts_spec:
      {
        "filename": "song [1.00x].osu",
        "version": "[1.00x] Normal",
        "title": "Song",
        "artist": "Artist",
        "audio_name": "audio.ogg",
        "duration_ms": 10000,
        "timing_points": [(time_ms, beat_len, uninherited), ...],
        "notes": [(col, start_ms, end_ms_or_None), ...],
        "impulse_audio": True,
        "ambient_level": 0.0,
        "mode": 3,
        "keys": 4,
      }
    """
    audio_files_written: dict[str, Path] = {}
    bg_path = write_sample_cover(tmp_dir / f"{out_osz.stem}_bg.png")

    with zipfile.ZipFile(out_osz, "w") as zf:
        zf.write(bg_path, arcname="bg.png")
        for idx, spec in enumerate(charts_spec):
            audio_name = spec.get("audio_name", f"audio_{idx}.{audio_format}")
            if audio_name not in audio_files_written:
                note_times = [n[1] for n in spec["notes"]] if spec.get("impulse_audio", True) else []
                pcm = make_impulse_pcm(
                    duration_ms=spec["duration_ms"],
                    impulse_times_ms=note_times,
                    ambient_level=spec.get("ambient_level", 0.0),
                )
                audio_tmp = tmp_dir / f"{out_osz.stem}_{audio_name}"
                fmt = "mp3" if audio_name.lower().endswith(".mp3") else "ogg"
                encode_pcm_single_pass(pcm, audio_tmp, audio_format=fmt, bitrate_kbps=192)
                audio_files_written[audio_name] = audio_tmp
                zf.write(audio_tmp, arcname=audio_name)

            mode = spec.get("mode", 3)
            keys = spec.get("keys", 4)
            col_x = (64, 192, 320, 448)
            tp_lines = [
                f"{t},{bl},4,2,0,100,{1 if uninh else 0},0"
                for (t, bl, uninh) in spec["timing_points"]
            ]
            ho_lines = []
            for col, s_ms, e_ms in spec["notes"]:
                x = col_x[col] if keys == 4 else int((col + 0.5) * 512 / keys)
                if e_ms is not None:
                    ho_lines.append(f"{x},192,{s_ms},128,0,{e_ms}:0:0:0:0:")
                else:
                    ho_lines.append(f"{x},192,{s_ms},1,0,0:0:0:0:")

            osu_text = "\r\n".join(
                [
                    "osu file format v14",
                    "",
                    "[General]",
                    f"AudioFilename: {audio_name}",
                    "AudioLeadIn: 0",
                    "PreviewTime: 0",
                    "Countdown: 0",
                    "SampleSet: Soft",
                    f"Mode: {mode}",
                    "",
                    "[Metadata]",
                    f"Title:{spec.get('title', 'Test Song')}",
                    f"Artist:{spec.get('artist', 'Test Artist')}",
                    f"Creator:{spec.get('creator', 'Tester')}",
                    f"Version:{spec.get('version', '4K')}",
                    "",
                    "[Difficulty]",
                    "HPDrainRate:8",
                    f"CircleSize:{keys}",
                    "OverallDifficulty:8",
                    "ApproachRate:5",
                    "SliderMultiplier:1.4",
                    "SliderTickRate:1",
                    "",
                    "[Events]",
                    '0,0,"bg.png",0,0',
                    "",
                    "[TimingPoints]",
                    *tp_lines,
                    "",
                    "[HitObjects]",
                    *ho_lines,
                    "",
                ]
            )
            zf.writestr(spec["filename"], osu_text.encode("utf-8"))

    return out_osz


def build_synthetic_mcz(
    out_mcz: Path,
    tmp_dir: Path,
    bpm: float = 150.0,
    sound_offset: float = 120.0,
    duration_ms: int = 12000,
    notes_beats: list[dict] | None = None,
    extra_time: list[dict] | None = None,
    effects: list[dict] | None = None,
    title: str = "Malody Tech",
    version: str = "4K Lv.25",
    impulse_audio: bool = True,
) -> tuple[Path, list[int]]:
    """Build a valid Malody .mcz archive and return (path, expected_osu_note_times_ms)."""
    if notes_beats is None:
        notes_beats = [
            {"beat": [12, 0, 4], "column": 0},
            {"beat": [14, 0, 4], "column": 1},
            {"beat": [16, 0, 4], "endbeat": [18, 0, 4], "column": 2},
            {"beat": [20, 0, 4], "column": 3},
        ]

    time_list = [{"beat": [0, 0, 1], "bpm": bpm}]
    if extra_time:
        time_list.extend(extra_time)

    # Calculate expected note start times for placing exact audio impulses
    from edelweiss_dan.parsers.mc_parser import parse_mc_dict

    mc_obj = {
        "meta": {
            "creator": "MalodyMapper",
            "background": "cover.png",
            "version": version,
            "mode": 0,
            "mode_ext": {"column": 4},
            "song": {"title": title, "artist": "MalodyArtist"},
        },
        "time": time_list,
        "effect": effects or [],
        "note": [
            *notes_beats,
            {"beat": [0, 0, 1], "sound": "music.ogg", "vol": 100, "offset": sound_offset, "type": 1},
        ],
    }

    parsed_chart, _, _ = parse_mc_dict(mc_obj)
    expected_times = [h.start_ms for h in parsed_chart.hit_objects]

    pcm = make_impulse_pcm(duration_ms, expected_times if impulse_audio else [])
    audio_tmp = tmp_dir / f"{out_mcz.stem}_music.ogg"
    encode_pcm_single_pass(pcm, audio_tmp, audio_format="ogg", bitrate_kbps=192)
    bg_tmp = write_sample_cover(tmp_dir / f"{out_mcz.stem}_cover.png", color=(200, 90, 110))

    with zipfile.ZipFile(out_mcz, "w") as zf:
        zf.writestr("0/chart.mc", json.dumps(mc_obj, ensure_ascii=False, indent=2).encode("utf-8"))
        zf.write(audio_tmp, arcname="0/music.ogg")
        zf.write(bg_tmp, arcname="0/cover.png")

    return out_mcz, expected_times
