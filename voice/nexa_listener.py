import queue
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np
import sherpa_onnx

from audio_processing import speech_region


class ContinuousVoiceListener:
    """
    Background speech capture for NEXA.

    Microphone -> Silero VAD -> Owner verification
               -> Whisper -> Recognized command queue

    Does not execute commands or bypass owner verification.
    """

    def __init__(
        self,
        mic,
        model,
        verifier,
        transcribe,
        status,
        voice_blocked,
        model_path,
        sample_rate=16000,
    ):
        if verifier is None:
            raise RuntimeError(
                "Owner verification is required."
            )

        self.mic = mic
        self.model = model
        self.verifier = verifier
        self.transcribe = transcribe
        self.status = status
        self.voice_blocked = voice_blocked

        self.model_path = Path(model_path)
        self.sample_rate = sample_rate

        if not self.model_path.is_file():
            raise FileNotFoundError(self.model_path)

        self.audio_queue = queue.Queue(maxsize=4)
        self.command_queue = queue.Queue(maxsize=8)

        self.stop_event = threading.Event()
        self.threads = []

    def start(self):
        self.stop_event.clear()

        self.threads = [
            threading.Thread(
                target=self._capture_loop,
                name="NEXA-Continuous-Microphone",
                daemon=True,
            ),
            threading.Thread(
                target=self._recognition_loop,
                name="NEXA-Voice-Recognition",
                daemon=True,
            ),
        ]

        for thread in self.threads:
            thread.start()

        print(
            "[VOICE] Continuous listener started",
            flush=True
        )

    def stop(self):
        self.stop_event.set()

        for thread in self.threads:
            thread.join(timeout=2)

    def get_command(self, timeout=0.1):
        try:
            return self.command_queue.get(timeout=timeout)
        except queue.Empty:
            return ""

    def _capture_loop(self):
        try:
            config = sherpa_onnx.VadModelConfig()

            config.silero_vad.model = str(self.model_path)
            config.silero_vad.threshold = 0.5
            config.silero_vad.min_speech_duration = 0.20
            config.silero_vad.min_silence_duration = 0.55
            config.silero_vad.max_speech_duration = 14.0
            config.sample_rate = self.sample_rate

            vad = sherpa_onnx.VoiceActivityDetector(
                config,
                buffer_size_in_seconds=20,
            )

            window = config.silero_vad.window_size

            cursor = self.mic.position()

            pending = np.empty(0, dtype=np.float32)
            pre_roll = deque(maxlen=12)

            recorded = []
            recording = False
            end_at = None
            samples_recorded = 0

            print(
                "[VOICE] Continuous Silero microphone ready",
                flush=True
            )

            while not self.stop_event.is_set():

                # Ignore NEXA's own voice output.
                if self.voice_blocked():
                    cursor = self.mic.position()

                    vad.reset()
                    pending = np.empty(0, dtype=np.float32)

                    pre_roll.clear()
                    recorded.clear()

                    recording = False
                    end_at = None
                    samples_recorded = 0

                    time.sleep(0.04)
                    continue

                time.sleep(0.025)

                cursor, chunks = self.mic.since(cursor)

                for chunk in chunks:
                    chunk = np.ascontiguousarray(
                        chunk,
                        dtype=np.float32
                    )

                    if recording:
                        recorded.append(chunk)
                        samples_recorded += len(chunk)
                    else:
                        pre_roll.append(chunk)

                    pending = np.concatenate(
                        (pending, chunk)
                    )

                    while len(pending) >= window:

                        frame = np.ascontiguousarray(
                            pending[:window],
                            dtype=np.float32
                        )

                        pending = pending[window:]

                        vad.accept_waveform(frame)

                        if vad.is_speech_detected():

                            if not recording:
                                recording = True
                                recorded = list(pre_roll)

                                samples_recorded = sum(
                                    len(x) for x in recorded
                                )

                                self.status("HEARING")

                                print(
                                    "[VOICE] Speech started",
                                    flush=True
                                )

                            end_at = None

                        while not vad.empty():
                            vad.pop()
                            end_at = time.monotonic()

                if not recording:
                    continue

                complete = (
                    end_at is not None
                    and time.monotonic() - end_at >= 0.35
                )

                too_long = (
                    samples_recorded >=
                    self.sample_rate * 14
                )

                if not complete and not too_long:
                    continue

                if recorded:
                    audio = np.ascontiguousarray(
                        np.concatenate(recorded),
                        dtype=np.float32
                    )

                    try:
                        self.audio_queue.put_nowait(audio)

                        print(
                            "[VOICE] Sentence captured: %.2fs"
                            % (
                                len(audio) /
                                self.sample_rate
                            ),
                            flush=True
                        )

                    except queue.Full:
                        print(
                            "[VOICE] Recognition queue full",
                            flush=True
                        )

                vad.reset()
                pending = np.empty(0, dtype=np.float32)

                pre_roll.clear()
                recorded.clear()

                recording = False
                end_at = None
                samples_recorded = 0

        except Exception as exc:
            print(
                "[ERROR] Continuous microphone:",
                repr(exc),
                flush=True
            )

            self.stop_event.set()

    def _recognition_loop(self):

        while not self.stop_event.is_set():

            try:
                audio = self.audio_queue.get(
                    timeout=0.1
                )
            except queue.Empty:
                continue

            try:
                region = speech_region(
                    audio,
                    self.sample_rate
                )

                # Preserve existing speaker verification
                # minimum speech requirements.
                if (
                    region.active_seconds < 0.75
                    or region.total_seconds < 1.15
                ):
                    print(
                        "[VOICE] Insufficient speech for owner check",
                        flush=True
                    )
                    continue

                accepted, score = self.verifier.verify(
                    audio
                )

                if not accepted:
                    print(
                        "[VOICE] Owner rejected: %.3f"
                        % score,
                        flush=True
                    )
                    continue

                print(
                    "[VOICE] Owner accepted: %.3f"
                    % score,
                    flush=True
                )

                self.status("RECOGNIZING")

                heard = self.transcribe(
                    self.model,
                    audio
                )

                print(
                    "[VOICE] Whisper heard:",
                    repr(heard),
                    flush=True
                )

                if not heard:
                    continue

                try:
                    self.command_queue.put_nowait(heard)
                except queue.Full:
                    print(
                        "[VOICE] Command queue full",
                        flush=True
                    )

            except Exception as exc:
                print(
                    "[ERROR] Continuous recognition:",
                    repr(exc),
                    flush=True
                )
