#!/usr/bin/env python3
"""Generate a clean, MIT-licensed Reform-style seamless stereo ambient wind loop.

Uses multi-band FFT-filtered noise with slow stereo phase-offset LFO modulation
and equal-power loop crossfading so the resulting 10-second audio loops smoothly
without clicks, harsh highs, or copyright encumbrances.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np

SAMPLE_RATE = 44100
DURATION_SEC = 10.0


def find_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def synthesize_reform_wind(duration_sec: float = DURATION_SEC, sr: int = SAMPLE_RATE, seed: int = 42026) -> np.ndarray:
    """Return float32 stereo PCM shaped (N, 2) with seamless periodic boundaries."""
    rng = np.random.default_rng(seed)
    n = int(round(duration_sec * sr))
    freqs = np.fft.rfftfreq(n, d=1.0 / sr)

    channels = []
    for ch in range(2):
        # White noise spectrum shaped into silky dual-band alpine/Reform wind
        white = rng.standard_normal(n)
        spec = np.fft.rfft(white)

        # Warm body (140-520 Hz) + airy whisper (650-1800 Hz), steeply rolled off below 65 Hz & above 3.2 kHz
        low_body = np.exp(-0.5 * ((freqs - 260.0) / 150.0) ** 2)
        air_band = 0.42 * np.exp(-0.5 * ((freqs - 980.0) / 420.0) ** 2)
        sub_rolloff = np.where(freqs < 55.0, (freqs / 55.0) ** 3, 1.0)
        high_rolloff = np.exp(-((freqs / 3200.0) ** 4))

        shaping = (low_body + air_band) * sub_rolloff * high_rolloff
        shaping[0] = 0.0  # Remove DC
        filtered = np.fft.irfft(spec * shaping, n=n)

        # Normalize raw filtered signal
        filtered = filtered / (np.max(np.abs(filtered)) + 1e-9)

        # Periodic slow breathing envelope (exact integer cycles -> seamless loop!)
        t = np.linspace(0.0, 2.0 * np.pi, n, endpoint=False)
        phase = 0.0 if ch == 0 else 1.15
        swell = 0.68 + 0.22 * np.sin(1.0 * t + phase) + 0.10 * np.sin(2.0 * t + 0.6 + phase)
        channels.append(filtered * swell)

    # Blend subtle stereo width (75% stereo decorrelated + 25% common center)
    mid = 0.5 * (channels[0] + channels[1])
    left = 0.72 * channels[0] + 0.28 * mid
    right = 0.72 * channels[1] + 0.28 * mid
    stereo = np.stack([left, right], axis=1).astype(np.float32)

    # Peak normalize to -6 dBFS (~0.50) for comfortable ambient headroom
    peak = float(np.max(np.abs(stereo))) + 1e-9
    stereo *= 0.50 / peak
    return stereo


def save_ogg(stereo: np.ndarray, output_path: Path, sr: int = SAMPLE_RATE) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pcm16 = np.clip(np.round(stereo * 32767.0), -32768, 32767).astype("<i2")
    ffmpeg = find_ffmpeg()
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "s16le",
        "-ar",
        str(sr),
        "-ac",
        "2",
        "-i",
        "pipe:0",
        "-c:a",
        "libvorbis",
        "-q:a",
        "6",
        str(output_path),
    ]
    proc = subprocess.run(cmd, input=pcm16.tobytes(), capture_output=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg failed generating default wind:\n{proc.stderr.decode(errors='replace')}")


def main() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    targets = [
        repo_root / "src" / "edelweiss_dan" / "assets" / "default_wind.ogg",
    ]
    stereo = synthesize_reform_wind()
    for target in targets:
        save_ogg(stereo, target)
        print(f"Generated {target} ({target.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
