"""
NEXA FAST VOICE ENGINE

Optimizations:
- Faster Whisper model
- Faster speech detection
- Non-blocking short voice replies
- Faster Windows SAPI speech
- Lower CPU usage
- Performance timing logs

Keeps existing:
- React/Electron connection
- Ollama integration
- Desktop automation
- YouTube commands
- File operations
- Voice interruption
- STOP commands
"""

from __future__ import annotations

import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time

from collections import deque
from pathlib import Path

import comtypes
import comtypes.client

import numpy as np
import requests
import sounddevice as sd

from faster_whisper import WhisperModel
from actions import ActionRouter

# Force UTF-8 console output no matter how this engine was launched.
# Emoji in AI replies crashed print() with 'charmap' errors when the
# process was started without PYTHONUTF8 (e.g. by nexa_orb.py).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

# SAFE RESTORATION: preserve the original backup's microphone capture and
# single-pass Whisper logic. Identity is checked AFTER capture and BEFORE ASR.
# Keep owner identification mandatory even if Start-NEXA.bat overrides env vars.
OWNER_ONLY = True
# The owner's previously working NEXA did not require its name to appear in
# Whisper's transcript. Whisper often drops "NEXA", even for genuine requests.
# DO NOT rely on a transcribed wake-word for speaker identity.
# Controlled by Start-NEXA.bat (NEXA_REQUIRE_WAKE_WORD=1). Safe to toggle:
# the wake word is never used for speaker identity.
REQUIRE_WAKE_WORD = os.environ.get("NEXA_REQUIRE_WAKE_WORD", "0").strip() == "1"
LAST_INPUT_TYPED = [False]



# =====================================================
# CONFIGURATION
# =====================================================

ROOT = Path(__file__).resolve().parent.parent

BACKEND = ROOT / "backend"

API = "http://127.0.0.1:3002/api/chat/stream"

RATE = 16000

BLOCK = 1600


# SPEECH RECOGNITION
#
# base.en = faster, reasonable accuracy
# tiny.en = fastest, lower accuracy
# small.en = slower, generally better accuracy

WHISPER = (
    os.environ.get(
        "NEXA_WHISPER_MODEL",
        "small.en"
    ).strip()
    or "small.en"
)


# Shorter wait after speaking

SILENCE_SECONDS = 0.62


# Windows voice speed

SAPI_RATE = 3


# =====================================================
# QUEUES AND THREADS
# =====================================================

TEXT_QUESTIONS = queue.Queue()

SHORT_SPEECH = queue.Queue()

SHORT_SPEECH_BUSY = threading.Event()

SHORT_SPEECH_END = [0.0]

SHORT_SPEECH_LOCK = threading.Lock()

SHORT_SPEECH_THREAD = None


STOP_SESSION = "__NEXA_STOP_SESSION__"


SHORT_STOP_WORDS = {
    "stop",
    "stop here",
    "stop now",
    "stop talking",
    "stop speaking",
    "stop it",
    "please stop",
    "please stop here",
    "okay stop",
    "okay stop here",
    "ok stop",
    "ok stop here",
    "be quiet",
}


# =====================================================
# TEXT INPUT FROM REACT
# =====================================================

def read_typed_questions():

    for line in sys.stdin:

        message = line.strip()

        if message:

            TEXT_QUESTIONS.put(message)


def queued_text():

    try:

        message = TEXT_QUESTIONS.get_nowait()

    except queue.Empty:

        return ""

    print(
        "YOU:",
        message,
        flush=True
    )
    LAST_INPUT_TYPED[0] = True
    return message


threading.Thread(
    target=read_typed_questions,
    daemon=True
).start()


# =====================================================
# STATUS UPDATES
# =====================================================

_last_state = None

_state_lock = threading.Lock()


def status(value):

    global _last_state

    with _state_lock:

        if value != _last_state:

            _last_state = value

            print(
                "[STATE]",
                value,
                flush=True
            )


# =====================================================
# HELPERS
# =====================================================

def norm(text):

    return " ".join(
        re.sub(
            r"[^a-z0-9 ]",
            " ",
            text.lower()
        ).split()
    )


def repair_app_phrase(text):
    """Canonicalize ONLY complete, repeated low-risk app-open commands.

    Whisper sometimes turns one "open YouTube" into six copies of
    "Open a YouTube." in long recordings. Passing that entire transcript to
    the old ActionRouter causes it to try launching a nonexistent app name.
    Do not rewrite arbitrary chat, files, shell requests, or other commands.
    """
    phrase = text.strip()
    if re.fullmatch(
        r"(?:open\s+(?:a\s*|the\s+)?you\s*tube[\s.!?,;]*)+",
        phrase, re.I,
    ):
        return "Open YouTube"
    if re.fullmatch(
        r"(?:open\s+(?:a\s*|the\s+)?microsoft\s+words?[\s.!?,;]*)+",
        phrase, re.I,
    ):
        return "Open Microsoft Word"
    return phrase


def energy(audio):

    if not len(audio):
        return 0.0

    return float(
        np.sqrt(
            np.mean(audio * audio)
        )
    )


# =====================================================
# FAST VOICE OUTPUT WORKER
# =====================================================

def _short_speech_worker():

    comtypes.CoInitialize()

    try:

        voice = comtypes.client.CreateObject(
            "SAPI.SpVoice"
        )

        voice.Rate = SAPI_RATE

        while True:

            message = SHORT_SPEECH.get()

            status("SPEAKING")

            try:

                voice.Speak(message)

            except Exception as exc:

                print(
                    "[ERROR] Voice output:",
                    exc,
                    flush=True
                )

            finally:

                if SHORT_SPEECH.empty():

                    SHORT_SPEECH_END[0] = (
                        time.monotonic()
                    )

                    SHORT_SPEECH_BUSY.clear()

                    if _last_state == "SPEAKING":

                        status("LISTENING")

    except Exception as exc:

        SHORT_SPEECH_BUSY.clear()

        print(
            "[ERROR] Voice initialization:",
            exc,
            flush=True
        )

    finally:

        comtypes.CoUninitialize()


# =====================================================
# SPEAK WITHOUT BLOCKING ACTION EXECUTION
# =====================================================

def speak_short(text):

    global SHORT_SPEECH_THREAD

    if not text:
        return

    # Show reply in React immediately.

    print(
        "NEXA:",
        text,
        flush=True
    )

    SHORT_SPEECH_BUSY.set()

    with SHORT_SPEECH_LOCK:

        if (
            SHORT_SPEECH_THREAD is None
            or not SHORT_SPEECH_THREAD.is_alive()
        ):

            SHORT_SPEECH_THREAD = threading.Thread(
                target=_short_speech_worker,
                name="NEXA-Speech",
                daemon=True
            )

            SHORT_SPEECH_THREAD.start()

    SHORT_SPEECH.put(str(text))


# =====================================================
# CHECK LOCAL SERVICES
# =====================================================

def online(url, name=None):

    try:

        response = requests.get(
            url,
            timeout=1.5
        )

        return (
            response.ok
            and (
                name is None
                or response.json().get("name") == name
            )
        )

    except (
        requests.RequestException,
        ValueError
    ):

        return False


# =====================================================
# START BACKGROUND PROCESS
# =====================================================

def spawn(args, cwd, logfile):

    with (
        ROOT / logfile
    ).open(
        "a",
        encoding="utf-8"
    ) as fh:

        subprocess.Popen(
            args,
            cwd=str(cwd),
            stdout=fh,
            stderr=subprocess.STDOUT,
            creationflags=getattr(
                subprocess,
                "CREATE_NO_WINDOW",
                0
            )
        )


def wait_for(test, seconds):

    end = time.monotonic() + seconds

    while time.monotonic() < end:

        if test():
            return True

        time.sleep(0.4)

    return test()


# =====================================================
# START OLLAMA AND BACKEND IF NEEDED
# =====================================================

def ensure_services():

    status("STARTING AI")

    ollama_ok = lambda: online(
        "http://127.0.0.1:11434/api/tags"
    )

    backend_ok = lambda: online(
        "http://127.0.0.1:3002/",
        "NEXA AI"
    )

    # OLLAMA

    if not ollama_ok():

        exe = shutil.which("ollama")

        if not exe:

            fallback = (
                Path.home()
                / "AppData/Local/Programs/Ollama/ollama.exe"
            )

            if fallback.exists():

                exe = str(fallback)

        if not exe:

            print(
                "[ERROR] Ollama not found",
                flush=True
            )

            return False

        spawn(
            [exe, "serve"],
            ROOT,
            "nexa-ollama.log"
        )

        if not wait_for(
            ollama_ok,
            25
        ):

            print(
                "[ERROR] Ollama did not start",
                flush=True
            )

            return False

    # NODE BACKEND

    if not backend_ok():

        entry = (
            "src/server.ts"
            if (BACKEND / "src/server.ts").is_file()
            else "server.ts"
        )

        if not (
            BACKEND / entry
        ).is_file():

            print(
                "[ERROR] Backend server.ts not found",
                flush=True
            )

            return False

        tsx = (
            BACKEND
            / "node_modules"
            / ".bin"
            / "tsx.cmd"
        )

        if tsx.is_file():

            cmd = [
                str(tsx),
                entry
            ]

        else:

            cmd = [
                "npx",
                "--no-install",
                "tsx",
                entry
            ]

        spawn(
            [
                "cmd.exe",
                "/d",
                "/c",
                *cmd
            ],
            BACKEND,
            "nexa-backend.log"
        )

        if not wait_for(
            backend_ok,
            45
        ):

            print(
                "[ERROR] Backend failed.",
                flush=True
            )

            return False

    return True


# =====================================================
# MICROPHONE
# =====================================================

class Microphone:

    def __init__(self):

        self.items = deque(
            maxlen=220
        )

        self.count = 0

        self.lock = threading.Lock()

        self.stream = None

    # -------------------------------------------------
    # RECEIVE AUDIO
    # -------------------------------------------------

    def callback(
        self,
        audio,
        frames,
        clock,
        flags
    ):

        with self.lock:

            self.count += 1

            self.items.append(
                (
                    self.count,
                    audio[:, 0].copy()
                )
            )

    # -------------------------------------------------
    # START MICROPHONE
    # -------------------------------------------------

    def start(self):

        self.stream = sd.InputStream(
            samplerate=RATE,
            channels=1,
            dtype="float32",
            blocksize=BLOCK,
            callback=self.callback
        )

        self.stream.start()

    # -------------------------------------------------
    # CURRENT AUDIO POSITION
    # -------------------------------------------------

    def position(self):

        with self.lock:

            return self.count

    # -------------------------------------------------
    # GET NEW AUDIO
    # -------------------------------------------------

    def since(self, pos):

        with self.lock:

            return (
                self.count,
                [
                    chunk
                    for num, chunk in self.items
                    if num > pos
                ]
            )

    # -------------------------------------------------
    # GET RECENT AUDIO
    # -------------------------------------------------

    def recent(
        self,
        seconds,
        after=0
    ):

        count = int(
            seconds * RATE / BLOCK
        )

        with self.lock:

            data = [
                chunk
                for num, chunk in list(self.items)[-count:]
                if num > after
            ]

        if data:

            return np.concatenate(data)

        return np.array(
            [],
            dtype=np.float32
        )

    # -------------------------------------------------
    # CLOSE MICROPHONE
    # -------------------------------------------------

    def close(self):

        if self.stream:

            self.stream.stop()

            self.stream.close()

            self.stream = None


# =====================================================
# FAST WHISPER TRANSCRIPTION
# =====================================================

def transcribe(
    model,
    audio,
    interrupt=False
):

    # Ignore very short or extremely quiet audio.

    if (
        len(audio) < RATE * 0.4
        or energy(audio) < 0.004
    ):

        return ""

    try:

        segments, _ = model.transcribe(
            audio.astype(
                np.float32,
                copy=False
            ),
            language="en",
            beam_size=3,
            best_of=1,
            condition_on_previous_text=False,
            vad_filter=False,
            temperature=0,
            initial_prompt="The assistant is named NEXA."
        )

        result = []

        for segment in segments:

            if (
                segment.avg_logprob < -0.85
                or segment.no_speech_prob > 0.7
            ):

                continue

            if segment.text.strip():

                result.append(
                    segment.text.strip()
                )

        return " ".join(result).strip()

    except Exception as exc:

        print(
            "[ERROR] Speech recognition:",
            exc,
            flush=True
        )

        return ""


# =====================================================
# FAST LISTENING
# =====================================================

def listen(mic, model, verifier=None):
    """Capture complete speech with Silero before owner verification."""
    import sherpa_onnx
    from audio_processing import speech_region

    if not hasattr(mic, "_silero_vad"):
        config = sherpa_onnx.VadModelConfig()

        config.silero_vad.model = str(
            ROOT / "voice" / "speaker_models" / "silero_vad.onnx"
        )

        config.silero_vad.threshold = 0.5
        config.silero_vad.min_speech_duration = 0.20
        config.silero_vad.min_silence_duration = 1.10
        config.silero_vad.max_speech_duration = 15.0
        config.sample_rate = RATE

        mic._silero_vad = sherpa_onnx.VoiceActivityDetector(
            config,
            buffer_size_in_seconds=20
        )

        mic._silero_window = config.silero_vad.window_size

        print("[VOICE] Improved Silero listener ready", flush=True)

    vad = mic._silero_vad
    window = mic._silero_window

    vad.reset()

    cursor = mic.position()
    pending = np.empty(0, dtype=np.float32)

    pre_roll = deque(maxlen=8)
    recorded = []

    recording = False
    end_at = None
    sample_count = 0

    while True:
        typed = queued_text()

        if typed:
            vad.reset()
            return typed

        if SHORT_SPEECH_BUSY.is_set() or (
            time.monotonic() - SHORT_SPEECH_END[0] < 0.35
        ):
            cursor = mic.position()
            pending = np.empty(0, dtype=np.float32)

            pre_roll.clear()
            recorded.clear()

            recording = False
            end_at = None
            sample_count = 0

            vad.reset()
            time.sleep(0.03)
            continue

        time.sleep(0.025)
        cursor, chunks = mic.since(cursor)

        for chunk in chunks:
            if recording:
                recorded.append(chunk)
                sample_count += len(chunk)
            else:
                pre_roll.append(chunk)

            pending = np.concatenate((pending, chunk))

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
                        sample_count = sum(len(x) for x in recorded)

                        status("HEARING")
                        print(
                            "[VOICE] Silero detected speech",
                            flush=True
                        )

                    # Speech is continuing, so don't finish early.
                    end_at = None

                # Silero has detected the end of a speech segment.
                while not vad.empty():
                    vad.pop()
                    end_at = time.monotonic()

            if recording and sample_count >= RATE * 15:
                break

        if recording and sample_count >= RATE * 15:
            print("[VOICE] Maximum recording reached", flush=True)
            break

        # Keep recording briefly after Silero detects a pause.
        # This allows short fragments to join into one command.
        if (
            recording
            and end_at is not None
            and time.monotonic() - end_at >= 0.65
        ):
            break

    vad.reset()

    if not recorded:
        status("LISTENING")
        return ""

    captured = np.ascontiguousarray(
        np.concatenate(recorded),
        dtype=np.float32
    )

    region = speech_region(captured, RATE)

    print(
        f"[VOICE] Complete recording: "
        f"{len(captured) / RATE:.2f}s; "
        f"active={region.active_seconds:.2f}s; "
        f"speech_region={region.total_seconds:.2f}s",
        flush=True
    )

    # These requirements are also enforced by speaker_verification.py.
    # Don't bypass them or lower the owner's security threshold.
    if (
        region.active_seconds < 0.75
        or region.total_seconds < 1.15
    ):
        print(
            "[VOICE] Too little speech for reliable owner verification",
            flush=True
        )

        status("LISTENING")
        return ""

    if OWNER_ONLY and verifier is None:
        print("[ERROR] Owner verifier missing", flush=True)
        status("LISTENING")
        return ""

    if verifier is not None:
        try:
            accepted, score = verifier.verify(captured)
        except Exception as exc:
            print("[ERROR] Owner verification:", exc, flush=True)
            accepted, score = False, 0.0

        if not accepted:
            print(
                f"[VOICE] Owner rejected (score={score:.3f})",
                flush=True
            )

            # Show the user why nothing happened, briefly.
            status("VOICE NOT RECOGNISED")
            time.sleep(1.5)
            status("LISTENING")
            return ""

        print(
            f"[VOICE] Owner accepted (score={score:.3f})",
            flush=True
        )

    status("RECOGNIZING")

    started = time.perf_counter()

    heard = transcribe(model, captured)
    LAST_INPUT_TYPED[0] = False

    print(f"[VOICE] Whisper heard: {heard!r}", flush=True)

    # Correct a narrowly recognized pronunciation of one safe
    # desktop command, after the owner's voice has been verified.
    words = norm(heard).split()

    youtube_words = {
        "hello", "hi", "hey",
        "nexa", "nixa", "nigza", "neksa", "nexta",
        "open", "a", "the", "upana", "opana",
        "youtube", "yutu", "youtub", "you", "tube"
    }

    if (
        words
        and len(words) <= 20
        and all(word in youtube_words for word in words)
        and any(
            word in words
            for word in ("open", "upana", "opana")
        )
        and any(
            word in words
            for word in ("youtube", "yutu", "youtub")
        )
    ):
        heard = "Open YouTube"
        print(
            "[VOICE] Recognized YouTube command",
            flush=True
        )

    if heard:
        print("YOU:", heard, flush=True)
        print(
            "[SPEED] Recognition: %.2fs"
            % (time.perf_counter() - started),
            flush=True
        )
    else:
        status("LISTENING")

    return heard
# =====================================================
# STOP COMMANDS
# =====================================================

def is_stop(text):

    return norm(text) in SHORT_STOP_WORDS


def is_close(text):

    return norm(text) in {
        "nexa stop",
        "hey nexa stop",
        "hi nexa stop",
        "okay nexa stop",
        "please nexa stop",
        "stop nexa",
        "nexa stop now",
        "nexa stop here",
        "nexa stop talking",
        "nexa close",
        "close nexa",
        "nexa quit",
        "quit nexa",
        "goodbye nexa",
        "bye nexa",
        "exit nexa",
        "nexa go to sleep",
        "go to sleep nexa",
        "nexa sleep",
        "nigza stop",
        "nixa stop",
        "neksa stop",
        "nexta stop",
    }


def strip_name(text):

    return re.sub(
        (
            r"^\s*(?:(?:hi|hey|hello)\s+)?"
            r"(?:nexa|nigza|nixa|neksa|nexta)"
            r"\b[,!. :]*"
        ),
        "",
        text,
        flags=re.I
    ).strip()


# =====================================================
# LOCAL AI ANSWER
# =====================================================

class Answer:

    def __init__(self, question):

        self.question = question

        self.cancelled = threading.Event()

        self.thread = threading.Thread(
            target=self.run,
            daemon=True
        )

        self.response = None

        self.lock = threading.Lock()

        self.spoken = deque(
            maxlen=6
        )

    def start(self):

        self.thread.start()

    # -------------------------------------------------
    # CANCEL ANSWER
    # -------------------------------------------------

    def cancel(self):

        self.cancelled.set()

        with self.lock:

            response = self.response

        if response is not None:

            threading.Thread(
                target=self.close_response,
                args=(response,),
                daemon=True
            ).start()

    @staticmethod
    def close_response(response):

        try:

            response.close()

        except Exception:

            pass

    # -------------------------------------------------
    # REJECT SPEAKER ECHO
    # -------------------------------------------------

    def echo(self, phrase):

        with self.lock:

            recent = norm(
                " ".join(self.spoken)
            )

        p = norm(phrase)

        return (
            len(p) > 9
            and p in recent
        )

    # -------------------------------------------------
    # SPEAK AI RESPONSE
    # -------------------------------------------------

    def say(self, voice, sentence):

        sentence = re.sub(
            r"<think>.*?</think>",
            "",
            sentence,
            flags=re.I | re.S
        )

        sentence = re.sub(
            r"[*#`_]",
            "",
            sentence
        ).strip()

        if (
            not sentence
            or self.cancelled.is_set()
        ):

            return not self.cancelled.is_set()

        print(
            "NEXA:",
            sentence,
            flush=True
        )

        status("SPEAKING")

        with self.lock:

            self.spoken.append(sentence)

        voice.Speak(
            sentence,
            1
        )

        while not voice.WaitUntilDone(50):

            if self.cancelled.is_set():

                voice.Speak(
                    "",
                    3
                )

                return False

        return not self.cancelled.is_set()

    # -------------------------------------------------
    # GENERATE AI RESPONSE
    # -------------------------------------------------

    def run(self):

        comtypes.CoInitialize()

        voice = None

        try:

            # Prevent overlapping voice responses.

            while (
                SHORT_SPEECH_BUSY.is_set()
                and not self.cancelled.is_set()
            ):

                time.sleep(0.03)

            if self.cancelled.is_set():
                return

            voice = (
                comtypes.client.CreateObject(
                    "SAPI.SpVoice"
                )
            )

            voice.Rate = SAPI_RATE

            buffer = ""

            with requests.post(
                API,
                json={
                    "message": self.question
                },
                stream=True,
                timeout=(5, 45)
            ) as response:

                with self.lock:

                    self.response = response

                response.raise_for_status()

                for line in response.iter_lines(
                    chunk_size=1,
                    decode_unicode=True
                ):

                    if self.cancelled.is_set():
                        break

                    if not line:
                        continue

                    try:

                        data = json.loads(
                            line.removeprefix(
                                "data: "
                            )
                        )

                    except json.JSONDecodeError:

                        continue

                    # ---------------------------------
                    # STREAM AI WORDS
                    # ---------------------------------

                    if data.get("type") == "chunk":

                        buffer += data.get(
                            "text",
                            ""
                        )

                        while not self.cancelled.is_set():

                            match = re.search(
                                r"[.!?](?=\s|$)",
                                buffer
                            )

                            if not match:
                                break

                            sentence = buffer[
                                :match.end()
                            ]

                            buffer = buffer[
                                match.end():
                            ].lstrip()

                            if not self.say(
                                voice,
                                sentence
                            ):

                                break

                        # Speak sooner instead of
                        # waiting for 30 words.

                        if len(buffer.split()) >= 18:

                            idx = buffer.rfind(" ")

                            if idx > 0:

                                if not self.say(
                                    voice,
                                    buffer[:idx]
                                ):

                                    break

                                buffer = buffer[
                                    idx + 1:
                                ]

                    # ---------------------------------
                    # STREAM FINISHED
                    # ---------------------------------

                    elif data.get("type") in (
                        "done",
                        "error"
                    ):

                        if data.get("type") == "error":

                            print(
                                "[ERROR]",
                                data.get("message"),
                                flush=True
                            )

                        break

                if (
                    buffer.strip()
                    and not self.cancelled.is_set()
                ):

                    self.say(
                        voice,
                        buffer
                    )

        except Exception as exc:

            if not self.cancelled.is_set():

                print(
                    "[ERROR] AI:",
                    exc,
                    flush=True
                )

                if voice:

                    self.say(
                        voice,
                        "Sorry, I could not complete my answer."
                    )

        finally:

            if (
                voice
                and self.cancelled.is_set()
            ):

                try:

                    voice.Speak(
                        "",
                        3
                    )

                except Exception:

                    pass

            with self.lock:

                self.response = None

            comtypes.CoUninitialize()


# =====================================================
# INTERRUPT AI SPEECH
# =====================================================

def watch_interrupt(
    mic,
    model,
    job,
    verifier=None,
):

    beginning = mic.position()

    last = time.monotonic()

    old = ""

    while (
        job.thread.is_alive()
        and not job.cancelled.is_set()
    ):

        # Typed commands interrupt immediately.

        typed = queued_text()

        if typed:

            job.cancel()

            if (
                is_stop(typed)
                or is_close(typed)
            ):

                print(
                    "[SESSION_STOP] typed stop",
                    flush=True
                )

                return STOP_SESSION

            return typed

        time.sleep(0.06)

        # Reduce competing CPU work while
        # Ollama is generating and speaking.

        if (
            time.monotonic()
            - last
            < 1.5
        ):

            continue

        last = time.monotonic()

        audio = mic.recent(
            2.1,
            after=beginning
        )

        if (
            len(audio) < RATE * 0.65
            or energy(audio) < 0.004
        ):

            continue

        # Reject voice interruptions unless the enrolled owner spoke.
        if OWNER_ONLY and verifier is None:
            continue
        if verifier is not None:
            try:
                ok, _score = verifier.verify(audio)
            except Exception:
                ok = False
            if not ok:
                continue

        heard = transcribe(
            model,
            audio,
            interrupt=True
        )

        if (
            not heard
            or norm(heard) == norm(old)
            or job.echo(heard)
        ):

            continue

        old = heard

        print(
            "[MIC]",
            heard,
            flush=True
        )

        if (
            is_close(heard)
            or is_stop(heard)
        ):

            job.cancel()

            print(
                "[SESSION_STOP] explicit spoken stop",
                flush=True
            )

            return STOP_SESSION

        if re.match(
            r"^\s*(?:(?:hi\s+|hey\s+)?nexa\b|(?:please\s+)?(?:open|launch|start|play|pause|search|scroll)\b)",
            heard,
            re.I
        ):

            question = strip_name(
                heard
            )

            if len(question.split()) >= 2:

                job.cancel()

                # Return the wake-worded original for the main loop guard.
                LAST_INPUT_TYPED[0] = False
                return heard

    return ""


# =====================================================
# MAIN NEXA ENGINE
# =====================================================

# NEXA_CONTINUOUS_INTEGRATION_V1
# Unified background listening for idle and AI-response states.

from nexa_listener import ContinuousVoiceListener

_NEXA_LISTENER = None
_NEXA_LISTENER_LOCK = threading.Lock()

_NEXA_AI_SPEAKING = threading.Event()
_NEXA_AI_SPEECH_END = [0.0]


# Block microphone recognition during NEXA's speech.
_NEXA_ORIGINAL_SAY = Answer.say


def _nexa_guarded_say(self, voice, sentence):
    _NEXA_AI_SPEAKING.set()

    try:
        return _NEXA_ORIGINAL_SAY(self, voice, sentence)

    finally:
        _NEXA_AI_SPEECH_END[0] = time.monotonic()
        _NEXA_AI_SPEAKING.clear()


Answer.say = _nexa_guarded_say


def _nexa_voice_blocked():
    now = time.monotonic()

    return (
        SHORT_SPEECH_BUSY.is_set()
        or _NEXA_AI_SPEAKING.is_set()
        or now - SHORT_SPEECH_END[0] < 0.5
        or now - _NEXA_AI_SPEECH_END[0] < 0.5
    )


def _nexa_get_listener(mic, model, verifier):
    global _NEXA_LISTENER

    if OWNER_ONLY and verifier is None:
        raise RuntimeError("Owner verification is mandatory.")

    with _NEXA_LISTENER_LOCK:
        if (
            _NEXA_LISTENER is not None
            and _NEXA_LISTENER.mic is mic
            and not _NEXA_LISTENER.stop_event.is_set()
        ):
            return _NEXA_LISTENER

        if _NEXA_LISTENER is not None:
            _NEXA_LISTENER.stop()

        listener = ContinuousVoiceListener(
            mic=mic,
            model=model,
            verifier=verifier,
            transcribe=transcribe,
            status=status,
            voice_blocked=_nexa_voice_blocked,
            model_path=(
                ROOT / "voice" /
                "speaker_models" / "silero_vad.onnx"
            ),
            sample_rate=RATE,
        )

        listener.start()
        _NEXA_LISTENER = listener

        print(
            "[VOICE] JARVIS CONTINUOUS LISTENING ACTIVE",
            flush=True
        )

        return listener


# Override the old idle listening function.
def listen(mic, model, verifier=None):
    listener = _nexa_get_listener(mic, model, verifier)

    while True:
        typed = queued_text()

        if typed:
            return typed

        if listener.stop_event.is_set():
            raise RuntimeError("Continuous microphone stopped.")

        heard = listener.get_command(timeout=0.1)

        if heard:
            LAST_INPUT_TYPED[0] = False
            print("YOU:", heard, flush=True)
            return heard


# Use the SAME listener while the AI is answering.
def watch_interrupt(mic, model, job, verifier=None):
    listener = _nexa_get_listener(mic, model, verifier)

    while job.thread.is_alive() and not job.cancelled.is_set():
        typed = queued_text()

        if typed:
            job.cancel()

            if is_stop(typed) or is_close(typed):
                return STOP_SESSION

            return typed

        if listener.stop_event.is_set():
            raise RuntimeError("Continuous microphone stopped.")

        heard = listener.get_command(timeout=0.1)

        if not heard or job.echo(heard):
            continue

        print("YOU:", heard, flush=True)

        job.cancel()
        LAST_INPUT_TYPED[0] = False

        if is_stop(heard) or is_close(heard):
            return STOP_SESSION

        return heard

    return ""


# Stop the background listener before closing its microphone.
_NEXA_ORIGINAL_MIC_CLOSE = Microphone.close


def _nexa_close_microphone(self):
    global _NEXA_LISTENER

    with _NEXA_LISTENER_LOCK:
        if (
            _NEXA_LISTENER is not None
            and _NEXA_LISTENER.mic is self
        ):
            _NEXA_LISTENER.stop()
            _NEXA_LISTENER = None

    return _NEXA_ORIGINAL_MIC_CLOSE(self)


Microphone.close = _nexa_close_microphone


def main():
    # Restore the original welcome greeting. As in the working backup,
    # speech runs in the background while Whisper starts loading.
    speak_short("Hi Ahmed, how are you?")
    status("LOADING VOICE")
    print("[VOICE] Original listener + owner-only recognition (single targeted repair)", flush=True)
    print(f"[VOICE CONFIG] owner_only={OWNER_ONLY}; wake_word_required={REQUIRE_WAKE_WORD}", flush=True)

    # Fail CLOSED: never silently switch off owner-only mode.
    verifier = None
    if OWNER_ONLY:
        try:
            from speaker_verification import SpeakerVerifier
            status("LOADING OWNER VOICE")
            verifier = SpeakerVerifier(require_profile=True)
            print(f"[MIC] Owner verification enabled; threshold={verifier.threshold:.2f}", flush=True)
        except Exception as exc:
            print(f"[ERROR] Owner voice setup: {exc}", flush=True)
            status("OWNER SETUP NEEDED")
            return
    if not OWNER_ONLY:
        print("[WARNING] Owner-only verification disabled; use only for controlled testing.", flush=True)

    print(
        "Loading speech recognition model:",
        WHISPER,
        flush=True
    )

    # -------------------------------------------------
    # LOAD FASTER WHISPER
    # -------------------------------------------------

    try:

        model = WhisperModel(
            WHISPER,
            device="cpu",
            compute_type="int8",
            cpu_threads=min(
                4,
                max(
                    2,
                    (os.cpu_count() or 4) // 2
                )
            ),
            num_workers=1
        )

    except Exception as exc:

        print(
            "[ERROR] Cannot load Whisper:",
            exc,
            flush=True
        )

        status("VOICE ERROR")

        return

    print(
        "Voice recognition ready.",
        flush=True
    )

    # -------------------------------------------------
    # AUTOMATION
    # -------------------------------------------------

    actions = ActionRouter()

    # -------------------------------------------------
    # MICROPHONE
    # -------------------------------------------------

    mic = Microphone()

    try:

        mic.start()

    except Exception as exc:

        print(
            "[ERROR] Microphone:",
            exc,
            flush=True
        )

        status("MIC ERROR")

        return

    next_question = ""

    job = None

    print(
        "NEXA ready. Say STOP or NEXA STOP.",
        flush=True
    )

    # -------------------------------------------------
    # MAIN LOOP
    # -------------------------------------------------

    try:

        while True:

            if not SHORT_SPEECH_BUSY.is_set():

                status("LISTENING")

            try:

                question = (
                    next_question
                    or listen(mic, model, verifier)
                )

            except Exception as exc:

                print(
                    "[ERROR] Listening interrupted:",
                    exc,
                    flush=True
                )

                status("MIC ERROR")

                time.sleep(0.3)

                try:

                    mic.close()

                    mic = Microphone()

                    mic.start()

                    print(
                        "Microphone restarted.",
                        flush=True
                    )

                except Exception as retry_exc:

                    print(
                        "[ERROR] Microphone restart:",
                        retry_exc,
                        flush=True
                    )

                    time.sleep(2)

                next_question = ""

                continue

            next_question = ""

            if not question:
                continue

            # -----------------------------------------
            # STOP COMMANDS
            # -----------------------------------------

            if (
                is_close(question)
                or is_stop(question)
            ):

                status("STOPPING")

                print(
                    "[SESSION_STOP] user requested shutdown",
                    flush=True
                )

                break

            # Check wake word for SPOKEN audio, not typed commands.
            # Unlike today's V7, this uses the backup's plain capture.
            if REQUIRE_WAKE_WORD and not LAST_INPUT_TYPED[0]:
                if not re.match(r"^\s*(?:(?:hi|hey|hello)\s+)?"
                                r"(?:nexa|nigza|neksa|nixa|nexta)\b", question, re.I):
                    print(f"[VOICE] Wake word missed; ignored: {question!r}", flush=True)
                    status("LISTENING")
                    continue
            LAST_INPUT_TYPED[0] = False
            question = strip_name(question)
            original_phrase = question
            question = repair_app_phrase(question)
            if question != original_phrase:
                print(f"[VOICE] Repaired repeated app phrase: {question!r}", flush=True)

            if not question:

                speak_short(
                    "Yes Ahmed, I am listening."
                )

                continue

            # -----------------------------------------
            # FAST DESKTOP ACTIONS
            # -----------------------------------------

            started = time.perf_counter()

            action = actions.execute(
                question
            )

            if action.handled:

                print(
                    "[SPEED] Action executed in %.2fs"
                    % (
                        time.perf_counter()
                        - started
                    ),
                    flush=True
                )

                if action.message:

                    speak_short(
                        action.message
                    )

                continue

            # -----------------------------------------
            # START AI ONLY WHEN NEEDED
            # -----------------------------------------

            if not online(
                "http://127.0.0.1:3002/",
                "NEXA AI"
            ):

                if not ensure_services():

                    status(
                        "AI OFFLINE - RETRY"
                    )

                    print(
                        "[ERROR] AI connection unavailable; "
                        "NEXA is still listening.",
                        flush=True
                    )

                    continue

            # -----------------------------------------
            # AI RESPONSE
            # -----------------------------------------

            job = Answer(
                question
            )

            status("THINKING")

            job.start()

            next_question = watch_interrupt(
                mic,
                model,
                job,
                verifier,
            )

            if next_question == STOP_SESSION:

                status("STOPPING")

                break

            if job.thread.is_alive():

                job.cancel()

                job.thread.join(
                    timeout=0.5
                )

            time.sleep(0.04)

    except KeyboardInterrupt:

        print(
            "[SESSION_STOP] Keyboard interrupt",
            flush=True
        )

    finally:

        if (
            job
            and job.thread.is_alive()
        ):

            job.cancel()

        try:

            mic.close()

        except Exception:

            pass

        status("CLOSED")


# =====================================================
# START
# =====================================================


def _acquire_voice_engine_lock():
    if os.name != "nt":
        return None
    import msvcrt
    path = ROOT / "voice" / ".nexa_voice_engine.lock"
    handle = open(path, "a+b")
    try:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        return handle
    except OSError:
        handle.close()
        print("[ERROR] Another NEXA Python voice process is running.", flush=True)
        return False


def _release_voice_engine_lock(handle):
    if not handle or handle is False:
        return
    try:
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError:
        pass
    handle.close()


if __name__ == "__main__":
    _lock = _acquire_voice_engine_lock()
    if _lock is False:
        raise SystemExit(2)
    try:
        main()
    finally:
        _release_voice_engine_lock(_lock)
