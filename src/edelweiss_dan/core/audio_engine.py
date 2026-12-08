"""0ms sample-exact PCM audio engine powered by FFmpeg + NumPy.

Every track and transition wind sound is decoded once to 44100 Hz / 16-bit / Stereo PCM,
sliced and mixed at exact sample indices (resolution: 0.0227 ms), and encoded in a single
pass to 192kbps MP3 or OGG to eliminate multi-pass encoder priming drift.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np

from edelweiss_dan.models import AudioFormat, MergeConfig, TrackPlan

SAMPLE_RATE = 44100
CHANNELS = 2

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


def find_ffmpeg() -> str:
    """Locate FFmpeg binary: EDELWEISS_FFMPEG env -> system PATH -> imageio-ffmpeg fallback."""
    env_bin = os.environ.get("EDELWEISS_FFMPEG")
    if env_bin and Path(env_bin).is_file():
        return env_bin

    sys_bin = shutil.which("ffmpeg")
    if sys_bin:
        return sys_bin

    try:
        import imageio_ffmpeg

        bundled = imageio_ffmpeg.get_ffmpeg_exe()
        if bundled and Path(bundled).is_file():
            return bundled
    except Exception:
        pass

    raise RuntimeError(
        "FFmpeg not found. Install FFmpeg (e.g. `brew install ffmpeg` / `apt install ffmpeg`) "
        "or install the `imageio-ffmpeg` Python package."
    )


def find_ffprobe() -> str | None:
    """Locate ffprobe if available on PATH."""
    return shutil.which("ffprobe")


def get_default_wind_path() -> Path:
    """Return path to the bundled MIT-licensed Reform ambient wind asset."""
    return Path(__file__).resolve().parents[1] / "assets" / "default_wind.ogg"


def ms_to_samples(ms: float) -> int:
    """Convert milliseconds to exact 44100 Hz sample index."""
    return int(round(ms * SAMPLE_RATE / 1000.0))


def samples_to_ms(samples: int) -> float:
    """Convert 44100 Hz sample count to milliseconds."""
    return samples * 1000.0 / SAMPLE_RATE


def probe_audio_duration_ms(audio_path: Path) -> int:
    """Fast audio duration probe in milliseconds."""
    audio_path = Path(audio_path)
    ffprobe = find_ffprobe()
    if ffprobe:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            try:
                sec = float(proc.stdout.strip())
                if sec > 0:
                    return int(round(sec * 1000.0))
            except ValueError:
                pass

    ffmpeg = find_ffmpeg()
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(audio_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    match = _DURATION_RE.search(proc.stderr)
    if match:
        h, m, s = int(match.group(1)), int(match.group(2)), float(match.group(3))
        total_sec = h * 3600 + m * 60 + s
        if total_sec > 0:
            return int(round(total_sec * 1000.0))

    # Ultimate fallback: exact PCM decode length
    pcm = decode_to_pcm_int16(audio_path)
    return int(round(samples_to_ms(len(pcm))))


def decode_to_pcm_int16(audio_path: Path) -> np.ndarray:
    """Decode any audio file via FFmpeg to unified 44100 Hz / 16-bit / Stereo PCM.

    Returns:
        np.ndarray of shape (num_samples, 2) and dtype int16.
    """
    ffmpeg = find_ffmpeg()
    cmd = [
        ffmpeg,
        "-v",
        "error",
        "-i",
        str(audio_path),
        "-vn",
        "-sn",
        "-dn",
        "-ar",
        str(SAMPLE_RATE),
        "-ac",
        str(CHANNELS),
        "-f",
        "s16le",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"FFmpeg decode failed for '{audio_path.name}': {err}")

    raw = proc.stdout
    # Ensure exact multiple of 4 bytes (2 channels * 2 bytes/sample)
    usable = (len(raw) // 4) * 4
    if usable == 0:
        return np.zeros((0, 2), dtype=np.int16)
    pcm = np.frombuffer(raw[:usable], dtype="<i2").reshape((-1, 2)).copy()
    return pcm


def _raised_cosine_fade_in(length: int) -> np.ndarray:
    if length <= 0:
        return np.empty(0, dtype=np.float32)
    t = np.linspace(0.0, np.pi, length, dtype=np.float32)
    return 0.5 * (1.0 - np.cos(t))


def _raised_cosine_fade_out(length: int) -> np.ndarray:
    if length <= 0:
        return np.empty(0, dtype=np.float32)
    t = np.linspace(0.0, np.pi, length, dtype=np.float32)
    return 0.5 * (1.0 + np.cos(t))


def prepare_wind_segment(wind_f32: np.ndarray, target_samples: int) -> np.ndarray:
    """Trim or seamlessly equal-power-crossfade-extend wind audio to exact target_samples."""
    if target_samples <= 0 or len(wind_f32) == 0:
        return np.zeros((max(0, target_samples), 2), dtype=np.float32)

    src_len = len(wind_f32)
    if target_samples <= src_len:
        return wind_f32[:target_samples].copy()

    # Crossfade overlap between loop tiles: up to 1.0s or 1/3 of clip length
    xfade = min(SAMPLE_RATE, src_len // 3)
    if xfade < 64:
        # Very short clip fallback: simple repeat
        reps = (target_samples + src_len - 1) // src_len
        return np.tile(wind_f32, (reps, 1))[:target_samples].copy()

    step = src_len - xfade
    out = np.zeros((target_samples, 2), dtype=np.float32)
    t = np.linspace(0.0, 0.5 * np.pi, xfade, dtype=np.float32)[:, None]
    fade_out_eq = np.cos(t)
    fade_in_eq = np.sin(t)

    # First tile
    first_n = min(src_len, target_samples)
    out[:first_n] = wind_f32[:first_n]
    pos = step

    while pos < target_samples:
        rem = target_samples - pos
        take = min(src_len, rem)
        tile = wind_f32[:take].copy()

        # Equal-power crossfade over overlap region
        ov = min(xfade, take, target_samples - pos)
        if ov > 0:
            out[pos : pos + ov] = out[pos : pos + ov] * fade_out_eq[:ov] + tile[:ov] * fade_in_eq[:ov]
        if take > ov:
            out[pos + ov : pos + take] = tile[ov:take]
        pos += step

    return out


def _soft_limit(mix: np.ndarray, threshold: float = 0.98) -> np.ndarray:
    """Gentle transparent soft-clipping knee only if overlapping peaks exceed 0.98."""
    peak = float(np.max(np.abs(mix))) if len(mix) > 0 else 0.0
    if peak <= threshold:
        return mix
    # Smooth tanh saturation above threshold, preserving normal regions untouched
    knee = 1.0 - threshold
    over = np.abs(mix) > threshold
    sign = np.sign(mix[over])
    excess = (np.abs(mix[over]) - threshold) / knee
    mix[over] = sign * (threshold + knee * np.tanh(excess))
    return mix


def render_merged_pcm(
    track_pcms: list[np.ndarray],
    plans: list[TrackPlan],
    config: MergeConfig,
    wind_pcm: np.ndarray | None = None,
    track_audio_offsets_ms: list[int] | None = None,
) -> np.ndarray:
    """Sample-exact mixing of all tracks and Reform wind transitions into int16 stereo PCM."""
    if not plans:
        return np.zeros((0, 2), dtype=np.int16)

    offsets = track_audio_offsets_ms or [0] * len(plans)

    # Determine total length in samples
    max_end_sample = 0
    for plan, off in zip(plans, offsets):
        end_s = ms_to_samples(plan.dest_end_ms + off)
        max_end_sample = max(max_end_sample, end_s)
        if plan.wind_after_end_ms is not None:
            max_end_sample = max(max_end_sample, ms_to_samples(plan.wind_after_end_ms))

    mix = np.zeros((max_end_sample, 2), dtype=np.float32)

    # 1. Place every track at its exact sample index
    for pcm_i16, plan, off_ms in zip(track_pcms, plans, offsets):
        cut_s = max(0, ms_to_samples(plan.cut_start_ms))
        cut_e = max(cut_s, ms_to_samples(plan.cut_end_ms))
        seg_len = cut_e - cut_s
        if seg_len <= 0:
            continue

        seg = np.zeros((seg_len, 2), dtype=np.float32)
        if cut_s < len(pcm_i16):
            avail_e = min(cut_e, len(pcm_i16))
            avail_n = avail_e - cut_s
            if avail_n > 0:
                seg[:avail_n] = pcm_i16[cut_s:avail_e].astype(np.float32) / 32768.0

        # Apply smooth raised-cosine fade-in / fade-out ONLY when flagged by timeline plan
        if plan.apply_fade_in and plan.fade_in_ms > 0:
            n_in = min(ms_to_samples(plan.fade_in_ms), seg_len)
            if n_in > 0:
                seg[:n_in] *= _raised_cosine_fade_in(n_in)[:, None]

        if plan.apply_fade_out and plan.fade_out_ms > 0:
            n_out = min(ms_to_samples(plan.fade_out_ms), seg_len)
            if n_out > 0:
                seg[seg_len - n_out :] *= _raised_cosine_fade_out(n_out)[:, None]

        dest_s = ms_to_samples(plan.dest_start_ms + off_ms)
        if dest_s < 0:
            # Trim negative leading samples safely if a negative manual audio offset was applied
            trim = -dest_s
            if trim >= seg_len:
                continue
            seg = seg[trim:]
            dest_s = 0

        dest_e = dest_s + len(seg)
        if dest_e > len(mix):
            # Grow buffer if offset pushed past initial estimate
            extra = np.zeros((dest_e - len(mix), 2), dtype=np.float32)
            mix = np.concatenate([mix, extra], axis=0)
        mix[dest_s:dest_e] += seg

    # 2. Mix Reform transition wind segments with smooth crossfade envelopes
    if config.wind_enabled and wind_pcm is not None and len(wind_pcm) > 0:
        wind_f32 = wind_pcm.astype(np.float32) / 32768.0
        wind_gain = float(10.0 ** (config.wind_gain_db / 20.0))
        overlap_samples = ms_to_samples(config.wind_overlap_sec * 1000.0)

        for idx in range(len(plans) - 1):
            plan = plans[idx]
            nxt = plans[idx + 1]
            if plan.wind_after_start_ms is None or plan.wind_after_end_ms is None:
                continue

            w_start = max(0, ms_to_samples(plan.wind_after_start_ms))
            w_end = max(w_start, ms_to_samples(plan.wind_after_end_ms))
            w_len = w_end - w_start
            if w_len <= 0:
                continue

            w_seg = prepare_wind_segment(wind_f32, w_len) * wind_gain

            # Wind fade-in overlaps the tail of track i; fade-out overlaps the intro of track i+1
            ov_in = max(ms_to_samples(plan.dest_end_ms) - w_start, min(overlap_samples, w_len // 3))
            ov_out = max(w_end - ms_to_samples(nxt.dest_start_ms), min(overlap_samples, w_len // 3))
            # Prevent fade-in + fade-out from exceeding wind length
            if ov_in + ov_out > w_len:
                scale = w_len / float(ov_in + ov_out)
                ov_in = int(ov_in * scale)
                ov_out = w_len - ov_in

            if ov_in > 0:
                w_seg[:ov_in] *= _raised_cosine_fade_in(ov_in)[:, None]
            if ov_out > 0:
                w_seg[w_len - ov_out :] *= _raised_cosine_fade_out(ov_out)[:, None]

            if w_end > len(mix):
                extra = np.zeros((w_end - len(mix), 2), dtype=np.float32)
                mix = np.concatenate([mix, extra], axis=0)
            mix[w_start:w_end] += w_seg

    mix = _soft_limit(mix, threshold=0.985)
    pcm_out = np.clip(np.round(mix * 32767.0), -32768, 32767).astype("<i2")
    return pcm_out


def encode_pcm_single_pass(
    pcm_i16: np.ndarray,
    output_path: Path,
    audio_format: AudioFormat = "mp3",
    bitrate_kbps: int = 192,
) -> Path:
    """Encode final stereo 44.1kHz int16 PCM in ONE single FFmpeg pass."""
    ffmpeg = find_ffmpeg()
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if audio_format == "mp3":
        codec_args = ["-c:a", "libmp3lame", "-b:a", f"{bitrate_kbps}k"]
    elif audio_format == "ogg":
        codec_args = ["-c:a", "libvorbis", "-b:a", f"{bitrate_kbps}k"]
    else:
        raise ValueError(f"Unsupported output audio format: {audio_format}")

    cmd = [
        ffmpeg,
        "-y",
        "-v",
        "error",
        "-f",
        "s16le",
        "-ar",
        str(SAMPLE_RATE),
        "-ac",
        str(CHANNELS),
        "-i",
        "pipe:0",
        *codec_args,
        str(output_path),
    ]
    pcm_bytes = np.ascontiguousarray(pcm_i16, dtype="<i2").tobytes()
    proc = subprocess.run(cmd, input=pcm_bytes, capture_output=True, check=False)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"FFmpeg encode failed ({audio_format}): {err}")

    return output_path
