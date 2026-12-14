"""NEXA Feature 02: Windows applications, YouTube tabs, Word documents."""

from __future__ import annotations

import ctypes
import os
import re
import time
from ctypes import wintypes
from pathlib import Path

import requests

from windows_control import launch_app, launch_site


# ==================================================
# WINDOWS APPLICATIONS
# ==================================================

APPS = {
    "chrome": ("Google Chrome", ("chrome.exe",)),
    "vs code": ("Visual Studio Code", ("code.exe",)),
    "calculator": (
        "Calculator",
        ("calculatorapp.exe", "calculator.exe"),
    ),
    "whatsapp": ("WhatsApp", ("whatsapp.exe",)),
    "word": ("Microsoft Word", ("winword.exe",)),
    "excel": ("Microsoft Excel", ("excel.exe",)),
    "powerpoint": ("Microsoft PowerPoint", ("powerpnt.exe",)),
    "notepad": ("Notepad", ("notepad.exe",)),
    "edge": ("Microsoft Edge", ("msedge.exe",)),
    "firefox": ("Mozilla Firefox", ("firefox.exe",)),
    "spotify": ("Spotify", ("spotify.exe",)),
}

ALIASES = {
    "google chrome": "chrome",
    "vscode": "vs code",
    "visual studio code": "vs code",
    "code": "vs code",
    "calc": "calculator",
    "whats app": "whatsapp",
    "microsoft word": "word",
    "ms word": "word",
    "microsoft excel": "excel",
    "microsoft powerpoint": "powerpoint",
    "microsoft edge": "edge",
    "mozilla firefox": "firefox",
}

BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe"}


def canonical(name):
    name = " ".join(str(name).lower().split())
    name = re.sub(r"^(?:the|my|a)\s+", "", name)
    name = re.sub(
        r"\s+(?:app|application|window)$",
        "",
        name
    )
    return ALIASES.get(name, name)


def _winapi():
    if os.name != "nt":
        raise RuntimeError("Windows is required.")

    u = ctypes.windll.user32
    k = ctypes.windll.kernel32

    HWND = wintypes.HWND
    DWORD = wintypes.DWORD

    u.GetWindowTextLengthW.argtypes = [HWND]
    u.GetWindowTextLengthW.restype = ctypes.c_int

    u.GetWindowTextW.argtypes = [
        HWND, wintypes.LPWSTR, ctypes.c_int
    ]

    u.IsWindowVisible.argtypes = [HWND]
    u.IsWindowVisible.restype = wintypes.BOOL

    u.IsWindow.argtypes = [HWND]
    u.IsWindow.restype = wintypes.BOOL

    u.GetForegroundWindow.restype = HWND

    u.GetWindowThreadProcessId.argtypes = [
        HWND, ctypes.POINTER(DWORD)
    ]

    u.ShowWindowAsync.argtypes = [HWND, ctypes.c_int]
    u.SetForegroundWindow.argtypes = [HWND]

    u.PostMessageW.argtypes = [
        HWND, wintypes.UINT,
        wintypes.WPARAM, wintypes.LPARAM
    ]
    u.PostMessageW.restype = wintypes.BOOL

    k.OpenProcess.argtypes = [
        DWORD, wintypes.BOOL, DWORD
    ]
    k.OpenProcess.restype = wintypes.HANDLE

    k.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(DWORD),
    ]

    k.CloseHandle.argtypes = [wintypes.HANDLE]

    return u, k


def windows():
    u, k = _winapi()
    result = []

    CALLBACK = ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        wintypes.HWND,
        wintypes.LPARAM
    )

    def callback(hwnd, extra):
        if not u.IsWindowVisible(hwnd):
            return True

        length = u.GetWindowTextLengthW(hwnd)

        if length < 1:
            return True

        buffer = ctypes.create_unicode_buffer(length + 1)
        u.GetWindowTextW(hwnd, buffer, length + 1)

        title = buffer.value.strip()

        if not title:
            return True

        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(
            hwnd,
            ctypes.byref(pid)
        )

        process = ""

        handle = k.OpenProcess(
            0x1000,
            False,
            pid.value
        )

        if handle:
            try:
                path = ctypes.create_unicode_buffer(1024)
                size = wintypes.DWORD(len(path))

                if k.QueryFullProcessImageNameW(
                    handle,
                    0,
                    path,
                    ctypes.byref(size)
                ):
                    process = os.path.basename(
                        path.value
                    ).lower()
            finally:
                k.CloseHandle(handle)

        result.append((hwnd, title, process))
        return True

    cb = CALLBACK(callback)

    u.EnumWindows.argtypes = [
        CALLBACK,
        wintypes.LPARAM
    ]

    u.EnumWindows(cb, 0)
    return result


def find_app(name):
    name = canonical(name)

    if name not in APPS:
        return None

    display, executables = APPS[name]

    matches = []

    for hwnd, title, process in windows():
        if process in executables:
            matches.append((hwnd, title, process))

        elif (
            process == "applicationframehost.exe"
            and name == "calculator"
            and "calculator" in title.lower()
        ):
            matches.append((hwnd, title, process))

    if not matches:
        return None

    foreground = _winapi()[0].GetForegroundWindow()

    for item in matches:
        if item[0] == foreground:
            return item

    return matches[0]


def focus(hwnd):
    u, _ = _winapi()

    u.ShowWindowAsync(hwnd, 9)
    u.SetForegroundWindow(hwnd)

    time.sleep(0.25)

    return u.GetForegroundWindow() == hwnd


def manage_app(action, name):
    app = canonical(name)

    if app not in APPS:
        return None

    display = APPS[app][0]
    found = find_app(app)

    if action == "open":
        if found:
            if focus(found[0]):
                return f"{display} is already open. Switched to it."

            return (
                f"{display} is open, but Windows "
                "could not bring it to the front."
            )

        response = launch_app(display)

        if not response.startswith("Opened "):
            return response

        deadline = time.monotonic() + 8

        while time.monotonic() < deadline:
            found = find_app(app)

            if found:
                focus(found[0])
                return f"Opened {display}. Window verified."

            time.sleep(0.3)

        return (
            f"Launch requested for {display}, "
            "but a visible window was not confirmed."
        )

    if not found:
        return f"{display} is not open."

    hwnd = found[0]
    u, _ = _winapi()

    if action == "switch":
        if focus(hwnd):
            return f"Switched to {display}."

        return f"Could not switch to {display}."

    if action == "minimize":
        u.ShowWindowAsync(hwnd, 6)
        time.sleep(0.2)

        if u.IsIconic(hwnd):
            return f"Minimized {display}."

        return f"Could not confirm {display} was minimized."

    if action == "maximize":
        u.ShowWindowAsync(hwnd, 3)
        time.sleep(0.2)

        if u.IsZoomed(hwnd):
            return f"Maximized {display}."

        return f"Could not confirm {display} was maximized."

    if action == "close":
        success = u.PostMessageW(hwnd, 0x0010, 0, 0)

        if not success:
            return f"Windows rejected closing {display}."

        time.sleep(0.5)

        if not u.IsWindow(hwnd):
            return f"Closed one {display} window."

        return (
            f"Close requested for {display}. "
            "Check for a save-changes dialog."
        )

    return None


# ==================================================
# YOUTUBE TAB MANAGEMENT
# ==================================================

def close_youtube():
    candidates = [
        item
        for item in windows()
        if (
            "youtube" in item[1].lower()
            and item[2] in BROWSERS
        )
    ]

    if not candidates:
        return (
            "I couldn't identify an active YouTube browser tab. "
            "Bring the YouTube tab to the front and ask again."
        )

    hwnd, title, process = candidates[0]

    if "youtube studio" in title.lower():
        return (
            "YouTube Studio may contain unsaved work. "
            "Please close that tab manually after saving."
        )

    if not focus(hwnd):
        return (
            "Windows could not focus the YouTube tab. "
            "No browser tab was closed."
        )

    # Verify the actual foreground tab before sending Ctrl+W.
    u, _ = _winapi()

    if u.GetForegroundWindow() != hwnd:
        return "YouTube is not the active window. Nothing was closed."

    try:
        from desktop_agent import hotkey

        hotkey("close tab")

        return (
            "Requested the active YouTube tab to close. "
            "Other browser tabs were left open."
        )

    except Exception as exc:
        return (
            "Could not close the YouTube tab: "
            f"{type(exc).__name__}."
        )


# ==================================================
# OFFLINE AI WRITING
# ==================================================

def ollama_model():
    response = requests.get(
        "http://127.0.0.1:11434/api/tags",
        timeout=5
    )
    response.raise_for_status()

    models = response.json().get("models", [])

    names = [
        x.get("name", "")
        for x in models
        if x.get("name")
    ]

    names = [
        name for name in names
        if not any(
            blocked in name.lower()
            for blocked in (
                "embed", "nomic", "bge",
                "rerank", "mxbai"
            )
        )
    ]

    selected = os.getenv(
        "NEXA_OLLAMA_MODEL", ""
    ).strip()

    if selected:
        if selected not in names:
            raise RuntimeError(
                "Configured Ollama model is not installed."
            )
        return selected

    if not names:
        raise RuntimeError(
            "No local Ollama writing model is installed."
        )

    return names[0]


def generate_lines(topic, count):
    if count not in (20, 100):
        raise ValueError("Only 20 or 100 lines are supported.")

    model = ollama_model()
    all_lines = []

    for offset in range(0, count, 20):
        wanted = min(20, count - offset)

        prompt = (
            f"Write exactly {wanted} DISTINCT, informative, "
            f"short lines about: {topic}.\n"
            "One complete sentence per line.\n"
            "Use simple, clear English.\n"
            "Number each line from 1.\n"
            "Do not include headings, introductions, "
            "or conclusions outside the numbered lines.\n"
            f"This is part {offset // 20 + 1} "
            f"of a {count}-line document.\n"
            "Do not repeat earlier points."
        )

        response = requests.post(
            "http://127.0.0.1:11434/api/generate",
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.45,
                    "num_predict": 1600
                }
            },
            timeout=(5, 180)
        )

        response.raise_for_status()

        raw = response.json().get("response", "")

        lines = []

        for line in raw.splitlines():
            line = re.sub(
                r"^\s*(?:\d+[.):-]|[-*])\s*",
                "",
                line
            ).strip()

            if line:
                lines.append(line)

        if len(lines) < wanted:
            raise RuntimeError(
                f"Ollama generated only {len(lines)} "
                f"of {wanted} required lines in one section. "
                "No Word document was changed."
            )

        all_lines.extend(lines[:wanted])

    return all_lines


def write_word_document(topic, count):
    topic = " ".join(str(topic).split())

    if not 2 <= len(topic) <= 120:
        return "Please provide a valid document title."

    if count not in (20, 100):
        return "Please request 20 or 100 lines."

    try:
        import comtypes
        import comtypes.client
    except ImportError:
        return "Microsoft Word automation dependencies are missing."

    try:
        lines = generate_lines(topic, count)
    except Exception as exc:
        return (
            "Offline writing failed: "
            f"{type(exc).__name__}: {exc}"
        )

    folder = Path.home() / "Documents" / "NEXA Documents"
    folder.mkdir(parents=True, exist_ok=True)

    filename = re.sub(
        r'[<>:"/\\|?*]',
        "",
        topic
    ).strip(" .")[:70]

    if not filename:
        filename = "NEXA Document"

    path = folder / f"{filename}.docx"

    index = 2

    while path.exists():
        path = folder / f"{filename} ({index}).docx"
        index += 1

    content = (
        topic + "\r\n\r\n" +
        "\r\n".join(
            f"{i}. {line}"
            for i, line in enumerate(lines, 1)
        )
    )

    comtypes.CoInitialize()

    try:
        try:
            word = comtypes.client.GetActiveObject(
                "Word.Application"
            )
        except Exception:
            word = comtypes.client.CreateObject(
                "Word.Application"
            )

        word.Visible = True

        # New document: never overwrite an existing unsaved document.
        document = word.Documents.Add()

        document.Content.Text = content

        # 16 = modern DOCX document format.
        document.SaveAs2(str(path), 16)

        word.Activate()

        return (
            f"Created a Word document titled {topic} "
            f"with {len(lines)} lines. "
            f"Saved to {path}."
        )

    except Exception as exc:
        return (
            "Could not write the Word document: "
            f"{type(exc).__name__}: {exc}"
        )

    finally:
        comtypes.CoUninitialize()


# ==================================================
# CONNECT TO EXISTING NEXA ACTION ROUTER
# ==================================================

def feature02(router, phrase):
    text = " ".join(str(phrase).split()).strip()
    p = text.lower().rstrip(".!?")

    if not p:
        return None

    p = re.sub(
        r"^(?:(?:hi|hey|hello)\s+)?"
        r"(?:nexa|nixa|neksa)[,\s]+",
        "",
        p
    ).strip()

    # Existing confirmations, including Windows application closing.
    pending = router.memory.pending_close

    if pending:
        if p in {
            "yes", "confirm", "yes close",
            "yes close it", "go ahead", "do it"
        }:
            router.memory.pending_close = ""

            if canonical(pending) in APPS:
                return manage_app("close", pending)

            if canonical(pending) == "youtube":
                return close_youtube()

            return "Unsupported close target."

        if p in {
            "no", "cancel", "no cancel",
            "never mind", "don't", "do not"
        }:
            router.memory.pending_close = ""
            return "Okay, keeping it open."

        router.memory.pending_close = ""

    # Remember the title for the next Word instruction.
    match = re.fullmatch(
        r"(?:set\s+)?(?:the\s+)?title\s+"
        r"(?:to|is|as)\s+(.+)",
        p
    )

    if match:
        title = match.group(1).strip()
        router._nexa_word_title = title

        return (
            f"Document title set to {title}. "
            "Now tell me to write 20 or 100 lines."
        )

    # Generate Word content.
    match = re.fullmatch(
        r"(?:please\s+)?(?:write|draft|create)\s+"
        r"(20|100|twenty|one\s+hundred)\s+lines?"
        r"(?:\s+(?:about|on|of|for)\s+(.+?))?"
        r"(?:\s+in\s+(?:microsoft\s+)?word)?",
        p
    )

    if match:
        count_text = match.group(1)

        count = (
            100
            if count_text in ("100", "one hundred")
            else 20
        )

        topic = (match.group(2) or "").strip()

        if topic in {
            "", "this", "this topic",
            "the topic", "it", "word"
        }:
            topic = getattr(
                router,
                "_nexa_word_title",
                ""
            )

        if not topic:
            return (
                "Tell me the topic first, for example: "
                "write 20 lines about Artificial Intelligence in Word."
            )

        topic = re.sub(
            r"\s+in\s+(?:microsoft\s+)?word$",
            "",
            topic
        ).strip()

        router._nexa_word_title = topic

        return write_word_document(topic, count)

    # YouTube is a browser tab, not an installed application.
    if re.fullmatch(
        r"(?:please\s+)?(?:close|exit|quit)\s+"
        r"(?:the\s+)?(?:youtube|you\s+tube)"
        r"(?:\s+tab)?",
        p
    ):
        return close_youtube()

    if re.fullmatch(
        r"(?:please\s+)?(?:open|launch|start)\s+"
        r"(?:the\s+)?(?:youtube|you\s+tube)",
        p
    ):
        result = launch_site("youtube")

        return (
            "YouTube opening requested."
            if result.startswith("Opened ")
            else result
        )

    # Minimize, maximize, and switch applications.
    match = re.fullmatch(
        r"(?:please\s+)?"
        r"(minimize|minimise|maximize|maximise|"
        r"switch\s+to|switch|focus)\s+(.+)",
        p
    )

    if match:
        verb = match.group(1)
        target = match.group(2)

        if "minimi" in verb:
            action = "minimize"
        elif "maximi" in verb:
            action = "maximize"
        else:
            action = "switch"

        return manage_app(action, target)

    # App closing: confirm first, protect unsaved work.
    match = re.fullmatch(
        r"(?:please\s+)?(?:close|quit|exit)\s+(.+)",
        p
    )

    if match:
        target = match.group(1).strip()

        if canonical(target) in APPS:
            router.memory.pending_close = target

            return (
                f"Close {target}? Say yes to confirm "
                "or no to cancel. Unsaved work may need saving."
            )

    # App opening.
    match = re.fullmatch(
        r"(?:please\s+)?(?:open|launch|start)\s+(.+)",
        p
    )

    if match:
        target = match.group(1).strip()

        if canonical(target) in APPS:
            return manage_app("open", target)

    return None


# ==========================================================
# NEXA_WORD_LIVE_UPDATE_V2
# Word documents are created and updated through Word COM.
# Content generation runs in a background thread.
# ==========================================================

import threading as _nexa_threading

_NEXA_WORD_LOCK = _nexa_threading.Lock()
_NEXA_OLD_FEATURE02 = feature02


def _nexa_word_new_document(router, title):
    """Create a separate Word document; do not overwrite existing work."""

    if not _NEXA_WORD_LOCK.acquire(blocking=False):
        return "Word is currently writing. Please wait."

    try:
        import comtypes
        import comtypes.client

        title = title.strip()

        if not title or len(title) > 120:
            return "Please provide a shorter document title."

        folder = Path.home() / "Documents" / "NEXA Documents"
        folder.mkdir(parents=True, exist_ok=True)

        safe = re.sub(r'[<>:"/\\|?*]', "", title).strip(" .")[:70]

        if not safe:
            return "That title cannot be used as a filename."

        path = folder / (safe + ".docx")
        number = 2

        while path.exists():
            path = folder / f"{safe} ({number}).docx"
            number += 1

        comtypes.CoInitialize()

        try:
            try:
                word = comtypes.client.GetActiveObject(
                    "Word.Application"
                )
            except Exception:
                word = comtypes.client.CreateObject(
                    "Word.Application"
                )

            word.Visible = True

            # Always start a new document.
            document = word.Documents.Add()

            # Heading followed by a blank paragraph.
            document.Content.Text = title + "\r\r"

            document.SaveAs2(str(path), 16)
            document.Activate()
            word.Activate()

            router._nexa_word_title = title
            router._nexa_word_path = str(path)

            return (
                f"Created a Word document titled {title}. "
                "The heading is written, with a blank line below it. "
                "Now tell me how many lines to write."
            )

        finally:
            comtypes.CoUninitialize()

    except Exception as exc:
        return (
            "Could not create the Word document: "
            f"{type(exc).__name__}: {exc}"
        )

    finally:
        _NEXA_WORD_LOCK.release()


def _nexa_word_append(path, lines, start_number):
    """Append generated lines to the exact NEXA-created document."""

    import comtypes
    import comtypes.client

    comtypes.CoInitialize()

    try:
        word = comtypes.client.GetActiveObject(
            "Word.Application"
        )

        target = os.path.normcase(
            os.path.abspath(str(path))
        )

        document = None

        for index in range(1, word.Documents.Count + 1):
            candidate = word.Documents.Item(index)

            current = os.path.normcase(
                os.path.abspath(str(candidate.FullName))
            )

            if current == target:
                document = candidate
                break

        if document is None:
            document = word.Documents.Open(str(path))

        content = "\r".join(
            f"{start_number + index}. {line}"
            for index, line in enumerate(lines)
        ) + "\r"

        end = document.Content.End - 1

        document.Range(end, end).InsertAfter(content)

        document.Save()
        document.Activate()
        word.Activate()

    finally:
        comtypes.CoUninitialize()


def _nexa_word_worker(topic, count, path):
    """Fast offline Word writing in small, saved batches."""

    import traceback

    completed = 0
    model = "qwen3:1.7b"

    error_log = (
        Path(__file__).resolve().parent.parent
        / "nexa-word-error.log"
    )

    try:
        print(
            f"[WORD] Starting {count} lines using {model}",
            flush=True
        )

        while completed < count:

            batch = min(5, count - completed)
            collected = []

            for attempt in range(3):

                missing = batch - len(collected)

                if missing <= 0:
                    break

                prompt = (
                    "/no_think\n"
                    f"Write exactly {missing} short, distinct, "
                    f"informative sentences about {topic}.\n"
                    "Use simple English.\n"
                    "Each sentence must be on its own line.\n"
                    "Number the sentences starting from 1.\n"
                    "No heading, introduction, explanation, "
                    "or conclusion.\n"
                    "Output only the numbered sentences."
                )

                payload = {
                    "model": model,
                    "prompt": prompt,
                    "stream": False,
                    "think": False,
                    "options": {
                        "temperature": 0.3,
                        "num_predict": 500
                    }
                }

                response = requests.post(
                    "http://127.0.0.1:11434/api/generate",
                    json=payload,
                    timeout=(5, 150)
                )

                # Compatibility with older Ollama versions.
                if response.status_code == 400:
                    payload.pop("think", None)

                    response = requests.post(
                        "http://127.0.0.1:11434/api/generate",
                        json=payload,
                        timeout=(5, 150)
                    )

                response.raise_for_status()

                raw = response.json().get("response", "")

                raw = re.sub(
                    r"<think>.*?</think>",
                    "",
                    raw,
                    flags=re.I | re.S
                )

                lines = []

                for line in raw.splitlines():

                    match = re.match(
                        r"^\s*(?:\d+[.):\-]|[-*])\s*(.+?)\s*$",
                        line
                    )

                    if not match:
                        continue

                    sentence = match.group(1).strip()

                    if len(sentence.split()) >= 4:
                        if sentence not in collected:
                            lines.append(sentence)

                for sentence in lines:
                    if (
                        sentence not in collected
                        and len(collected) < batch
                    ):
                        collected.append(sentence)

                if len(collected) < batch:
                    print(
                        f"[WORD] Generated {len(collected)}/"
                        f"{batch}; retrying missing lines",
                        flush=True
                    )

            if len(collected) < batch:
                raise RuntimeError(
                    f"Model produced only {len(collected)} "
                    f"valid sentences out of {batch}."
                )

            _nexa_word_append(
                path,
                collected,
                completed + 1
            )

            completed += len(collected)

            print(
                f"[WORD] Saved {completed}/{count} lines",
                flush=True
            )

        print(
            "NEXA:",
            f"Finished writing all {count} lines "
            f"about {topic}. Document saved.",
            flush=True
        )

    except Exception:

        details = traceback.format_exc()

        error_log.write_text(
            details,
            encoding="utf-8"
        )

        print(
            "[WORD ERROR]",
            details,
            flush=True
        )

        print(
            "NEXA:",
            f"Word writing stopped after {completed} lines. "
            f"Error saved to {error_log}",
            flush=True
        )

    finally:
        _NEXA_WORD_LOCK.release()

def _nexa_word_start_writing(router, topic, count):

    if not 1 <= count <= 100:
        return "Please request between 1 and 100 lines."

    path = getattr(router, "_nexa_word_path", "")

    if not path:
        if not topic:
            return "Set the document title first."

        result = _nexa_word_new_document(router, topic)

        if not getattr(router, "_nexa_word_path", ""):
            return result

        path = router._nexa_word_path

    if not Path(path).is_file():
        return "The NEXA Word document was not found."

    if not _NEXA_WORD_LOCK.acquire(blocking=False):
        return "Word is already writing. Please wait."

    title = getattr(router, "_nexa_word_title", topic)

    try:
        worker = _nexa_threading.Thread(
            target=_nexa_word_worker,
            args=(title, count, path),
            name="NEXA-Word-Writer",
            daemon=True
        )

        worker.start()

    except Exception:
        _NEXA_WORD_LOCK.release()
        raise

    return (
        f"Started writing {count} lines about {title} "
        "in Microsoft Word. The document will be "
        "updated and saved as the text is generated."
    )


def feature02(router, phrase):
    """Intercept Word instructions before the existing feature router."""

    text = " ".join(str(phrase).split()).strip()
    text = text.rstrip(".!?")

    # Set title and visibly create a document.
    title_match = re.fullmatch(
        r"(?:please\s+)?(?:set\s+(?:the\s+)?title\s+"
        r"(?:to|as)|title\s+(?:is|to))\s+(.+)",
        text,
        re.I
    )

    if title_match:
        return _nexa_word_new_document(
            router,
            title_match.group(1)
        )

    # Write N lines, including "write 20 lines on this topic".
    write_match = re.fullmatch(
        r"(?:please\s+)?(?:write|draft|create)\s+"
        r"(\d{1,3}|twenty|one\s+hundred)\s+lines?"
        r"(?:\s+(?:about|on|of|for)\s+(.+?))?"
        r"(?:\s+in\s+(?:microsoft\s+)?word)?",
        text,
        re.I
    )

    if write_match:
        amount = write_match.group(1).lower()

        if amount == "twenty":
            count = 20
        elif amount == "one hundred":
            count = 100
        else:
            count = int(amount)

        topic = (write_match.group(2) or "").strip()

        if topic.lower() in {
            "", "this", "this topic",
            "the topic", "it"
        }:
            topic = getattr(
                router,
                "_nexa_word_title",
                ""
            )

        return _nexa_word_start_writing(
            router,
            topic,
            count
        )

    return _NEXA_OLD_FEATURE02(router, phrase)


# ==========================================================
# NEXA_COMPOUND_WORD_V3
# Execute a complete Word workflow from one spoken sentence.
# ==========================================================

_nexa_previous_feature02 = feature02


def feature02(router, phrase):
    text = " ".join(str(phrase).split()).strip()

    # Remove an optional spoken assistant name.
    text = re.sub(
        r"^(?:(?:hi|hey|hello)\s+)?"
        r"(?:nexa|nixa|neksa)[,\s]+",
        "",
        text,
        flags=re.I,
    )

    # Only recognize this specific, safe Word workflow.
    match = re.fullmatch(
        r"(?:please\s+)?open\s+"
        r"(?:microsoft\s+)?word\s+"
        r"(?:and\s+)?set\s+(?:the\s+)?title\s+to\s+"
        r"(?P<title>.+?)\s+"
        r"(?:and\s+)?then\s+"
        r"(?:please\s+)?write\s+"
        r"(?P<count>20|100|twenty|one\s+hundred)\s+"
        r"lines?\s+"
        r"(?:on|about)\s+"
        r"(?:this\s+topic|the\s+topic|it)"
        r"(?:\s+in\s+(?:microsoft\s+)?word)?"
        r"[.!?]?",
        text,
        flags=re.I,
    )

    if not match:
        return _nexa_previous_feature02(router, phrase)

    title = match.group("title").strip()
    count = match.group("count").lower()

    count = (
        100 if count in ("100", "one hundred")
        else 20
    )

    if not 2 <= len(title) <= 120:
        return "Please give me a valid document title."

    print(
        "[WORD WORKFLOW] Opening Word",
        flush=True
    )

    opened = _nexa_previous_feature02(
        router,
        "Open Microsoft Word"
    )

    if not opened or not (
        "opened" in opened.lower()
        or "already open" in opened.lower()
    ):
        return "Could not open Word: " + str(opened)

    print(
        "[WORD WORKFLOW] Creating document:",
        title,
        flush=True
    )

    created = _nexa_previous_feature02(
        router,
        f"Set title to {title}"
    )

    if not created or not created.startswith(
        "Created a Word document titled "
    ):
        return str(created)

    print(
        "[WORD WORKFLOW] Starting",
        count,
        "lines",
        flush=True
    )

    writing = _nexa_previous_feature02(
        router,
        f"Write {count} lines on this topic"
    )

    return (
        f"Opened Microsoft Word. "
        f"Created the document titled {title}. "
        f"{writing}"
    )

# =========================================================
# NEXA_CLOSE_ROUTER_V4
# Spoken YouTube / Word close commands
# =========================================================

_NEXA_FEATURE02_BEFORE_V4 = feature02


def feature02(router, phrase):

    text = " ".join(str(phrase).split()).strip()
    text = text.rstrip(".!?")

    text = re.sub(
        r"^(?:(?:hi|hey|hello)\s+)?"
        r"(?:nexa|nixa|neksa)[,\s]+",
        "",
        text,
        flags=re.I
    )

    text = re.sub(
        r"^please[,\s]+",
        "",
        text,
        flags=re.I
    )

    # Whisper may hear "closed Word" instead of "close Word".
    text = re.sub(
        r"^(?:closed|shut)\s+",
        "close ",
        text,
        flags=re.I
    )

    # OPEN YOUTUBE
    if re.fullmatch(
        r"(?:open|launch|start)\s+"
        r"(?:the\s+)?(?:youtube|you\s*tube)",
        text,
        flags=re.I
    ):
        return router.youtube.open()

    # CLOSE YOUTUBE
    if re.fullmatch(
        r"(?:close|quit|exit)\s+"
        r"(?:the\s+)?(?:youtube|you\s*tube)"
        r"(?:\s+(?:tab|window))?",
        text,
        flags=re.I
    ):
        return router.youtube.close()

    # Preserve all existing Word and application commands,
    # including confirmation before closing Word.
    return _NEXA_FEATURE02_BEFORE_V4(
        router,
        text
    )


# =========================================================
# NEXA_NATURAL_WORD_V5
# Understand natural spoken Word writing requests.
# =========================================================

_NEXA_BEFORE_NATURAL_WORD_V5 = feature02


def feature02(router, phrase):

    text = " ".join(str(phrase).split()).strip()
    text = text.rstrip(".!?")

    text = re.sub(
        r"^(?:(?:hi|hey|hello)\s+)?"
        r"(?:nexa|nixa|neksa)[,\s]+",
        "",
        text,
        flags=re.I
    )

    match = re.fullmatch(
        r"(?:please\s+)?"
        r"(?:open|opne|launch|start)\s+"
        r"(?:(?:a|the|my)\s+)?"
        r"(?:(?:microsoft|ms)\s+)?word\s+"
        r"(?:(?:and|then)\s+)?"
        r"(?:please\s+)?"
        r"(?:write|draft|create)\s+"
        r"(?:(?:a|the)\s+)?"
        r"(?P<count>20|100|twenty|one\s+hundred)\s+"
        r"lines?\s+"
        r"(?:on|one|about|of|for)\s+"
        r"(?P<topic>.+?)"
        r"(?:\s+in\s+(?:microsoft\s+)?word)?",
        text,
        flags=re.I
    )

    if not match:
        return _NEXA_BEFORE_NATURAL_WORD_V5(
            router,
            phrase
        )

    amount = match.group("count").lower()

    count = (
        100 if amount in ("100", "one hundred")
        else 20
    )

    topic = match.group("topic").strip()

    if not 2 <= len(topic) <= 120:
        return "Please tell me a valid topic."

    title = (
        topic
        if any(ch.isupper() for ch in topic)
        else topic.title()
    )

    # Actually create a visible Microsoft Word document.
    created = _nexa_word_new_document(
        router,
        title
    )

    if not created.startswith(
        "Created a Word document titled "
    ):
        return created

    # Generate text and insert it into that same document.
    writing = _nexa_word_start_writing(
        router,
        title,
        count
    )

    return created + " " + writing