"""Small, dependency-light audio utilities for NEXA (16 kHz mono).

These utilities reduce *some* low-frequency noise and trim quiet edges.
They do not separate simultaneous speakers, cancel an external TV, or identify
who spoke. Owner identity must be checked using speaker_verification.py.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

import numpy as np

SAMPLE_RATE = 16000


@dataclass(frozen=True)
class SpeechRegion:
    """A conservative energy-selected region; NOT speaker diarization."""

    audio: np.ndarray
    active_seconds: float
    total_seconds: float
    rms: float
    noise_floor: float
    gate: float


def _safe_audio(audio: np.ndarray) -> np.ndarray:
    data = np.asarray(audio, dtype=np.float32).reshape(-1)
    return np.ascontiguousarray(
        np.clip(np.nan_to_num(data, nan=0.0, posinf=0.0, neginf=0.0), -1.0, 1.0)
    )


def speech_region(audio: np.ndarray, rate: int = SAMPLE_RATE) -> SpeechRegion:
    """Trim silence at utterance edges, keeping pauses *inside* speech.

    Works best when the owner is noticeably louder than the background.
    A television voice is still speech and cannot reliably be filtered by
    energy alone; speaker verification must reject non-owner audio.
    """
    data = _safe_audio(audio)
    if rate <= 0:
        raise ValueError("Sample rate must be positive.")
    if not data.size:
        return SpeechRegion(data, 0.0, 0.0, 0.0, 0.0, 0.0)

    hop = max(1, int(rate * 0.030))  # 30 ms frames
    count = len(data) // hop
    volume = float(np.sqrt(np.mean(data * data, dtype=np.float64)))
    if count < 8:
        return SpeechRegion(data, 0.0, len(data) / rate, volume, volume, 0.0)

    frames = data[:count * hop].reshape(count, hop)
    levels = np.sqrt(np.mean(frames * frames, axis=1, dtype=np.float64))
    floor = float(np.percentile(levels, 20))
    # The modest gate removes room silence and fans but not loud TV dialogue.
    gate = max(0.005, min(0.055, floor * 1.42))
    active = np.flatnonzero(levels >= gate)

    if len(active) == 0:
        return SpeechRegion(data, 0.0, len(data) / rate, volume, floor, gate)

    active_seconds = len(active) * hop / rate
    lead = max(0, int(active[0]) * hop - int(0.18 * rate))
    trail = min(len(data), (int(active[-1]) + 1) * hop + int(0.20 * rate))
    selected = np.ascontiguousarray(data[lead:trail])
    return SpeechRegion(
        selected,
        active_seconds,
        len(selected) / rate,
        float(np.sqrt(np.mean(selected * selected, dtype=np.float64))),
        floor,
        gate,
    )


def clean_audio(audio: np.ndarray, rate: int = SAMPLE_RATE) -> np.ndarray:
    """Gentle highpass/lowpass cleaning for Whisper; does not remove voices."""
    data = _safe_audio(audio)
    if data.size < 320:
        return data.copy()
    data = data - float(np.mean(data, dtype=np.float64))
    spectrum = np.fft.rfft(data)
    frequencies = np.fft.rfftfreq(len(data), d=1.0 / rate)
    low = np.clip((frequencies - 75.0) / 55.0, 0.0, 1.0)
    high = np.clip((6800.0 - frequencies) / 1100.0, 0.0, 1.0)
    spectrum *= low * high
    filtered = np.fft.irfft(spectrum, n=len(data)).astype(np.float32)
    peak = float(np.max(np.abs(filtered)))
    if 0.008 < peak < 0.20:
        filtered *= min(2.0, 0.27 / peak)
    return np.clip(filtered, -1.0, 1.0)


def looks_repetitive(text: str) -> bool:
    """Catch some repeated/hallucinated Whisper output."""
    words = re.findall(r"\w+", text.casefold(), re.UNICODE)
    if len(words) < 8:
        return False
    for n in (3, 4, 5):
        if len(words) < n * 3:
            continue
        phrases = [tuple(words[i:i + n]) for i in range(len(words) - n + 1)]
        counts: dict[tuple[str, ...], int] = {}
        for phrase in phrases:
            counts[phrase] = counts.get(phrase, 0) + 1
            if counts[phrase] >= 3:
                return True
    return False


def has_wake_word(text: str) -> bool:
    """An optional text wake word after ASR, NOT speaker authentication."""
    return bool(re.search(
        r"(?:^|\W)(?:nexa|neksa|nixa|nexta|नेक्सा)(?=\W|$)",
        text, re.IGNORECASE,
    ))
