"""Local NEXA speaker identity check, using the existing sherpa-onnx CAM++ model.

Previously enrolled speaker_data/owner.npz profiles continue to work.
Rejects low-quality/short audio and checks consistency on long recordings.

Not secure authentication. A TV or another person can still be mistakenly
accepted (or the owner rejected), particularly with overlapping voices.
Never use voice identification to authorize payments, deletion, or sending data.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import numpy as np

from audio_processing import speech_region

BASE_DIR = Path(__file__).resolve().parent
MODEL_NAME = "3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx"
DEFAULT_MODEL = BASE_DIR / "speaker_models" / MODEL_NAME
DEFAULT_PROFILE = BASE_DIR / "speaker_data" / "owner.npz"
SAMPLE_RATE = 16000
MIN_SECONDS = 1.05  # sherpa-onnx embedding minimum; short utterances remain unreliable
MIN_ACTIVE_SECONDS = 0.75


class VoiceSetupError(RuntimeError):
    """Owner voice mode cannot run reliably without a model and valid profile."""


def _unit(vector: np.ndarray) -> np.ndarray:
    vec = np.asarray(vector, dtype=np.float32).reshape(-1)
    if vec.size == 0 or not np.all(np.isfinite(vec)):
        raise VoiceSetupError("Speaker embedding was empty or invalid.")
    magnitude = float(np.linalg.norm(vec))
    if magnitude < 1e-8:
        raise VoiceSetupError("Speaker embedding was silent or empty.")
    return vec / magnitude


def _prepare_audio(audio: np.ndarray) -> np.ndarray:
    data = np.asarray(audio, dtype=np.float32).reshape(-1)
    if len(data) < int(MIN_SECONDS * SAMPLE_RATE):
        raise VoiceSetupError("Audio too short for reliable speaker checking.")
    if not np.all(np.isfinite(data)):
        raise VoiceSetupError("Microphone recording contains invalid values.")
    data = np.ascontiguousarray(np.clip(data, -1.0, 1.0))
    if float(np.sqrt(np.mean(data * data, dtype=np.float64))) < 0.003:
        raise VoiceSetupError("Microphone recording is too quiet.")
    return data


class SpeakerVerifier:
    """Load the speaker model once; compare incoming embedding to enrollment."""

    def __init__(
        self,
        model_path: str | Path | None = None,
        profile_path: str | Path | None = None,
        *,
        require_profile: bool = True,
        threshold: float | None = None,
    ):
        self.model_path = Path(model_path or os.getenv("NEXA_SPEAKER_MODEL", str(DEFAULT_MODEL)))
        self.profile_path = Path(profile_path or os.getenv("NEXA_SPEAKER_PROFILE", str(DEFAULT_PROFILE)))
        self.threshold = float(threshold if threshold is not None else os.getenv("NEXA_OWNER_THRESHOLD", "0.65"))
        if not (0.50 <= self.threshold <= 0.85):
            raise VoiceSetupError("NEXA_OWNER_THRESHOLD must be between 0.50 and 0.85.")
        if not self.model_path.is_file():
            raise VoiceSetupError(f"Speaker model missing: {self.model_path}")
        try:
            import sherpa_onnx
        except ImportError as exc:
            raise VoiceSetupError("Install sherpa-onnx in NEXA's voice environment.") from exc

        config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(self.model_path), num_threads=1, debug=False, provider="cpu"
        )
        if not config.validate():
            raise VoiceSetupError("Speaker model config is invalid or incompatible.")
        self.extractor = sherpa_onnx.SpeakerEmbeddingExtractor(config)
        self.templates: np.ndarray | None = None
        if require_profile:
            self.reload_profile()

    def extract(self, audio: np.ndarray) -> np.ndarray:
        data = _prepare_audio(audio)
        stream = self.extractor.create_stream()
        stream.accept_waveform(sample_rate=SAMPLE_RATE, waveform=data)
        stream.input_finished()
        if not self.extractor.is_ready(stream):
            raise VoiceSetupError("Speaker model needs more audible speech.")
        return _unit(np.asarray(self.extractor.compute(stream), dtype=np.float32))

    def save_profile(self, audio_samples: list[np.ndarray]) -> None:
        if len(audio_samples) < 3:
            raise VoiceSetupError("At least three recordings are required.")
        embeddings = []
        for index, audio in enumerate(audio_samples, 1):
            region = speech_region(audio, SAMPLE_RATE)
            if region.active_seconds < 1.40 or region.total_seconds < 2.0:
                raise VoiceSetupError(
                    f"Sample {index} needs more clear speech. Speak nearly the whole 5 seconds."
                )
            embeddings.append(self.extract(region.audio))
        templates = np.stack(embeddings).astype(np.float32)
        cross = templates @ templates.T
        pair_scores = cross[np.triu_indices(len(templates), k=1)]
        if float(np.median(pair_scores)) < 0.60:
            raise VoiceSetupError(
                "Enrollment samples differ too much. Pause TV and speak close to the mic."
            )
        self.profile_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.profile_path.with_suffix(".tmp.npz")
        np.savez_compressed(temporary, embeddings=templates, sample_rate=SAMPLE_RATE)
        os.replace(temporary, self.profile_path)
        self.templates = templates

    def reload_profile(self) -> None:
        if not self.profile_path.is_file():
            raise VoiceSetupError(
                f"No owner profile at {self.profile_path}. Run enroll_voice.py first."
            )
        try:
            with np.load(self.profile_path, allow_pickle=False) as profile:
                values = np.asarray(profile["embeddings"], dtype=np.float32)
        except (KeyError, OSError, ValueError) as exc:
            raise VoiceSetupError("Owner profile is corrupted. Enroll again.") from exc
        if values.ndim != 2 or values.shape[0] < 3 or values.shape[1] != self.extractor.dim:
            raise VoiceSetupError("Owner profile doesn't match speaker model dimensions.")
        self.templates = np.stack([_unit(v) for v in values])

    def _similarity(self, audio: np.ndarray) -> float:
        if self.templates is None:
            raise VoiceSetupError("No owner voice profile loaded.")
        return float(np.median(self.templates @ self.extract(audio)))

    def verify(self, audio: np.ndarray) -> tuple[bool, float]:
        """Compare one voice segment. Fail closed on short/noisy/mixed recordings.

        For longer recordings we also check two subregions; disagreement can
        indicate a change of speaker. These are heuristics, not diarization.
        """
        if self.templates is None:
            raise VoiceSetupError("No owner voice profile loaded.")
        started = time.perf_counter()
        try:
            region = speech_region(audio, SAMPLE_RATE)
            if region.active_seconds < MIN_ACTIVE_SECONDS or region.total_seconds < 1.15:
                return False, 0.0
            if region.rms < 0.004:
                return False, 0.0

            score = self._similarity(region.audio)
            if score < self.threshold:
                return False, score

            # 5+ second mixed recordings can average two people into a false
            # owner match. Refuse if early/late portions disagree strongly.
            if region.total_seconds >= 4.5:
                length = len(region.audio)
                part = int(2.4 * SAMPLE_RATE)
                first = region.audio[:part]
                last = region.audio[-part:]
                if len(first) >= int(1.6 * SAMPLE_RATE) and len(last) >= int(1.6 * SAMPLE_RATE):
                    first_s = self._similarity(first)
                    last_s = self._similarity(last)
                    # These extra comparisons are conservative; speaker
                    # changes may still be missed in more complex mixtures.
                    if min(first_s, last_s) < self.threshold - 0.10:
                        return False, score
                    if abs(first_s - last_s) > 0.25:
                        return False, score

            return True, score
        except (VoiceSetupError, RuntimeError, ValueError, OSError, FloatingPointError):
            return False, 0.0
        finally:
            print(f"[SPEED] Owner check: {time.perf_counter() - started:.2f}s", flush=True)
