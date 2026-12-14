"""Diagnose one NEXA voice sample without controlling any apps.

Run with NEXA fully closed:
  D:\\NEXA\\voice\\.venv\\Scripts\\python.exe D:\\NEXA\\voice\\test_microphone_once.py
This only prints results; it never executes a recognized command or saves audio.
"""
from __future__ import annotations

import os
import time

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel
from audio_processing import clean_audio, speech_region
from speaker_verification import SpeakerVerifier

RATE = 16000
SECONDS = 6


def main() -> int:
    print("[TEST] Stop the Electron NEXA app before testing.")
    print("[TEST] No desktop action will run. Raw audio is not saved.")
    device_name = os.getenv("NEXA_MIC_DEVICE", "").strip()
    try:
        device = int(device_name) if device_name else None
    except ValueError:
        device = device_name
    print("[TEST] Input:", sd.query_devices(device, "input")["name"])
    input("Press Enter, then say: NEXA open YouTube. Keep talking normally for ~3 seconds... ")
    print("[TEST] RECORDING NOW")
    audio = sd.rec(int(SECONDS * RATE), samplerate=RATE,
                   channels=1, dtype="float32", device=device)
    sd.wait()
    signal = np.ascontiguousarray(audio[:, 0])
    speech = speech_region(signal, RATE)
    print(f"[TEST] RMS={speech.rms:.4f}; active={speech.active_seconds:.2f}s; "
          f"speech_region={speech.total_seconds:.2f}s")

    verifier = SpeakerVerifier(require_profile=True)
    matched, score = verifier.verify(signal)
    print(f"[TEST] Owner accepted={matched}; score={score:.3f}; "
          f"threshold={verifier.threshold:.3f}")

    model_name = os.getenv("NEXA_WHISPER_MODEL", "base")
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    start = time.perf_counter()
    segments, info = model.transcribe(
        clean_audio(speech.audio, RATE),
        beam_size=1,
        best_of=1,
        temperature=0,
        condition_on_previous_text=False,
        vad_filter=False,
        language=None,
    )
    heard = " ".join(seg.text.strip() for seg in segments).strip()
    print(f"[TEST] Whisper={heard!r}; detected_language={info.language}; "
          f"time={time.perf_counter() - start:.2f}s")
    print("[TEST] No apps opened. This test diagnoses audio only.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print("[TEST ERROR]", exc)
        raise SystemExit(1)
