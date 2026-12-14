"""NEXA owner enrollment/test. Run with the voice venv's python.exe.

Commands:
    python enroll_voice.py              # Re-record profile (4 x 5 seconds)
    python enroll_voice.py --test       # Longer test sentence (~5 seconds)
    python enroll_voice.py --test-short # Short-command verification (~3 seconds)
    python enroll_voice.py --list-mics  # Select input microphone

The enrolled profile stores embeddings only, not your raw speech audio.
A test never changes your existing owner.npz profile.
"""
from __future__ import annotations

import argparse
import os
import time

import numpy as np
import sounddevice as sd

from audio_processing import speech_region
from speaker_verification import SAMPLE_RATE, SpeakerVerifier, VoiceSetupError

PROMPTS = (
    "NEXA, open YouTube and play my favorite music.",
    "NEXA, open Visual Studio Code and show my project.",
    "NEXA, Chrome kholo aur mera kaam dikhao.",
    "NEXA, play the next song, then open Word.",
)


def input_device():
    raw = os.getenv("NEXA_MIC_DEVICE", "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return raw


def record(seconds: float) -> np.ndarray:
    print("  RECORDING NOW - speak clearly until the timer ends.", flush=True)
    audio = sd.rec(
        int(seconds * SAMPLE_RATE), samplerate=SAMPLE_RATE,
        channels=1, dtype="float32", device=input_device(),
    )
    sd.wait()
    return np.ascontiguousarray(audio[:, 0].copy())


def main() -> int:
    parser = argparse.ArgumentParser(description="NEXA local owner voice enrollment/test")
    parser.add_argument("--test", action="store_true", help="Test with a longer 5-second command")
    parser.add_argument("--test-short", action="store_true", help="Test a short command (3 seconds)")
    parser.add_argument("--list-mics", action="store_true", help="Display available microphones")
    args = parser.parse_args()
    if args.list_mics:
        print(sd.query_devices())
        print("Default input microphone:", sd.default.device[0])
        return 0

    try:
        print("\nNEXA microphone:", sd.query_devices(input_device(), "input")["name"])
        print("Close NEXA before recording. Pause TV/music for enrollment.")
        verifier = SpeakerVerifier(require_profile=(args.test or args.test_short))

        if args.test or args.test_short:
            if args.test_short:
                message = "NEXA, open Microsoft Word."
                seconds = 3.0
            else:
                message = "NEXA, open YouTube and play my favorite music right now."
                seconds = 5.0
            print("\nSay:", message)
            input("Press ENTER when ready, then begin talking when RECORDING NOW appears... ")
            sample = record(seconds)
            region = speech_region(sample)
            print(f"Recorded speech region: {region.total_seconds:.2f}s; "
                  f"active={region.active_seconds:.2f}s; volume={region.rms:.4f}")
            accepted, score = verifier.verify(sample)
            print(f"Voice match: {'YES' if accepted else 'NO'}; "
                  f"score={score:.3f}; threshold={verifier.threshold:.3f}")
            if not accepted:
                print("This test failed safely. Keep threshold unchanged. "
                      "Try speaking through the entire recording, or use a closer mic.")
            return 0 if accepted else 1

        print("\nFour voice samples (5 seconds each). Speak the whole time.")
        samples = []
        for index, prompt in enumerate(PROMPTS, 1):
            print(f"\nSample {index}/4 - say: {prompt}")
            input("Press ENTER to begin... ")
            print("Get ready...")
            time.sleep(0.4)
            sample = record(5.0)
            region = speech_region(sample)
            print(f"Recorded speech region: {region.total_seconds:.2f}s; "
                  f"active={region.active_seconds:.2f}s; volume={region.rms:.4f}")
            samples.append(sample)
        verifier.save_profile(samples)
        print("\nVoice enrollment completed!")
        print("Profile:", verifier.profile_path)
        print("Raw recordings were NOT saved.")
        print("Next: run python enroll_voice.py --test")
        return 0
    except (VoiceSetupError, sd.PortAudioError, OSError, ValueError) as exc:
        print("\nNEXA VOICE ERROR:", str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
