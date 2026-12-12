"""Generate royalty-free procedural SFX WAV files for the Shorts pipeline."""

from __future__ import annotations

import math
import os
import wave
from pathlib import Path
import numpy as np

SAMPLE_RATE = 44100


def _write_wav(path: Path, samples: np.ndarray) -> None:
    """Normalize safely and write a 16-bit mono PCM WAV file."""
    peak = float(np.max(np.abs(samples))) if samples.size else 1.0
    if peak > 0:
        samples = samples / max(peak, 1.0) * 0.92
    pcm = np.clip(samples * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())


def make_whoosh(duration: float = 0.45) -> np.ndarray:
    """Airy swept noise transition."""
    rng = np.random.default_rng(42)
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, 1.0, n)
    noise = rng.normal(0.0, 1.0, n)
    # Simple moving-average low-pass sweep blended with body tone
    kernel_sizes = np.linspace(40, 6, n)
    filtered = np.zeros(n)
    cs = np.cumsum(np.insert(noise, 0, 0.0))
    for i in range(n):
        w = max(2, int(kernel_sizes[i]))
        start = max(0, i - w)
        filtered[i] = (cs[i + 1] - cs[start]) / (i + 1 - start)
    env = np.sin(np.pi * t) ** 1.6
    tone = 0.25 * np.sin(2 * np.pi * (90 + 180 * t) * (t * duration))
    return (filtered * 1.4 + tone) * env * 0.75


def make_pop(duration: float = 0.14) -> np.ndarray:
    """Crisp UI/callout pop."""
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, duration, n)
    freq = 220.0 + 520.0 * np.exp(-t * 35.0)
    phase = 2 * np.pi * np.cumsum(freq) / SAMPLE_RATE
    env = np.exp(-t * 28.0) * (1.0 - np.exp(-t * 250.0))
    return np.sin(phase) * env * 0.85


def make_thud(duration: float = 0.40) -> np.ndarray:
    """Deep sub-bass impact thud."""
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, duration, n)
    freq = 42.0 + 110.0 * np.exp(-t * 22.0)
    phase = 2 * np.pi * np.cumsum(freq) / SAMPLE_RATE
    body = np.sin(phase) * np.exp(-t * 9.5)
    rng = np.random.default_rng(7)
    punch = rng.normal(0.0, 0.35, n) * np.exp(-t * 45.0)
    return (body + punch) * 0.9


def make_riser(duration: float = 1.2) -> np.ndarray:
    """Rising suspense sweep."""
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, duration, n)
    norm = t / duration
    freq = 110.0 * (2.0 ** (norm * 2.5))
    phase = 2 * np.pi * np.cumsum(freq) / SAMPLE_RATE
    rng = np.random.default_rng(99)
    air = rng.normal(0.0, 0.25, n) * (norm ** 2)
    env = (norm ** 1.8) * np.exp(-np.maximum(0.0, norm - 0.92) * 30.0)
    return (0.65 * np.sin(phase) + air) * env * 0.8


def make_tick(duration: float = 0.08) -> np.ndarray:
    """Sharp clock/HUD tick."""
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, duration, n)
    click = (np.sin(2 * np.pi * 1400 * t) + 0.5 * np.sin(2 * np.pi * 2800 * t))
    env = np.exp(-t * 75.0)
    return click * env * 0.65


def make_ding(duration: float = 0.55) -> np.ndarray:
    """Clean bright payoff chime."""
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, duration, n)
    sig = (
        0.7 * np.sin(2 * np.pi * 880 * t)
        + 0.35 * np.sin(2 * np.pi * 1318.5 * t)
        + 0.2 * np.sin(2 * np.pi * 1760 * t)
    )
    env = (1.0 - np.exp(-t * 180.0)) * np.exp(-t * 6.5)
    return sig * env * 0.75


def make_ambient_tension(duration: float = 12.0) -> np.ndarray:
    """Loopable dark sub-drone + subtle pulse for background tension."""
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, duration, n, endpoint=False)
    # Integer cycles over 12s for seamless looping
    drone = (
        0.55 * np.sin(2 * np.pi * 55.0 * t)
        + 0.28 * np.sin(2 * np.pi * 82.5 * t)
        + 0.15 * np.sin(2 * np.pi * 110.0 * t)
    )
    pulse = 0.55 + 0.45 * np.sin(2 * np.pi * (1.0 / 1.5) * t)
    return drone * pulse * 0.35


def generate_all(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    generators = {
        "whoosh.wav": make_whoosh(),
        "pop.wav": make_pop(),
        "thud.wav": make_thud(),
        "riser.wav": make_riser(),
        "tick.wav": make_tick(),
        "ding.wav": make_ding(),
        "ambient_tension.wav": make_ambient_tension(),
    }
    for name, audio in generators.items():
        _write_wav(out_dir / name, audio)
        print(f"Generated {out_dir / name}")


if __name__ == "__main__":
    default_dir = Path(__file__).resolve().parent
    generate_all(default_dir)
