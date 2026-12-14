"""Diagnose NEXA owner verification without changing the enrolled profile.

Place next to enroll_voice.py and speaker_verification.py.
Run with NEXA venv's python.exe while NEXA itself is closed.
"""
from __future__ import annotations

import os
import numpy as np
import sounddevice as sd

from speaker_verification import SAMPLE_RATE, SpeakerVerifier


def selected_device():
    raw = os.getenv("NEXA_MIC_DEVICE", "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return raw


def record(seconds: float = 5.0) -> np.ndarray:
    audio = sd.rec(
        int(seconds * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="float32",
        device=selected_device(),
    )
    print("  RECORDING NOW — keep talking for five seconds.", flush=True)
    sd.wait()
    return audio[:, 0].copy()


def trim_quiet_edges(audio: np.ndarray) -> np.ndarray:
    """Trim leading/trailing quiet blocks, never splice out middle pauses."""
    hop = int(SAMPLE_RATE * 0.10)
    length = (len(audio) // hop) * hop
    if length < hop * 12:
        return audio
    rms = np.sqrt(np.mean(audio[:length].reshape(-1, hop) ** 2, axis=1))
    # Conservative: audio remains valid even when quiet background is present.
    gate = max(0.009, float(np.percentile(rms, 20)) * 2.0)
    active = np.flatnonzero(rms > gate)
    if len(active) == 0:
        return audio
    beginning = max(0, (int(active[0]) - 2) * hop)
    end = min(len(audio), (int(active[-1]) + 3) * hop)
    if end - beginning < int(SAMPLE_RATE * 1.3):
        return audio
    return audio[beginning:end]


def main():
    verifier = SpeakerVerifier(require_profile=True)
    microphone = sd.query_devices(selected_device(), "input")
    print("MIC:", microphone["name"])
    print("PROFILE:", verifier.profile_path)
    print("THRESHOLD:", verifier.threshold)
    templates = verifier.templates
    assert templates is not None
    print("Enrollment internal similarity:")
    print(np.round(templates @ templates.T, 2))
    print("\nClose NEXA, pause videos/music, use the SAME microphone and mic distance as enrollment.")
    print("Do not say only 'NEXA open YouTube': keep talking for nearly all 5 seconds.")
    embeddings = []

    for attempt in (1, 2):
        input(f"\nTest {attempt}/2: press ENTER, then continuously say a full sentence for ~5 seconds...")
        recorded = record()
        volume = float(np.sqrt(np.mean(recorded * recorded)))
        print(f"  Recorded RMS volume: {volume:.4f}")
        trimmed = trim_quiet_edges(recorded)
        print(f"  Speech region used for trimmed check: {len(trimmed)/SAMPLE_RATE:.1f}s")
        for label, audio in (("Full recording", recorded), ("Quiet edges trimmed", trimmed)):
            try:
                emb = verifier.extract(audio)
                sims = templates @ emb
                print(f"  {label}: each enrolled sample: {np.round(sims, 3).tolist()}; "
                      f"median={np.median(sims):.3f}; "
                      f"accepted={np.median(sims)>=verifier.threshold}")
                if label == "Quiet edges trimmed":
                    embeddings.append(emb)
            except Exception as exc:
                print(f"  {label}: ERROR {type(exc).__name__}: {exc}")

    if len(embeddings) == 2:
        print(f"\nSimilarity between today's two recordings: {float(embeddings[0] @ embeddings[1]):.3f}")
    print("\nProfile was NOT changed. Please share this output, not your voice recordings.")


if __name__ == "__main__":
    main()
