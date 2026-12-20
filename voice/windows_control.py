"""
NEXA WINDOWS CONTROL
==========================================

Features:
- Open Microsoft Word
- Open Microsoft Excel
- Open Microsoft PowerPoint
- Open Visual Studio Code
- Open Chrome / Edge / Firefox
- Open Windows applications
- Open installed third-party applications
- Discover Windows Start Menu applications
- Open trusted websites
- Google search

Security:
- No arbitrary shell commands
- No execution of dictated paths
- No automatic installation
- Restricted system administration tools

Performance:
- Direct application launching
- Cached Start Menu discovery
- No Ollama required for known applications
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import webbrowser

from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus


# =====================================================
# TRUSTED WEBSITES
# =====================================================

SITES = {

    "youtube": "https://www.youtube.com/",

    "google": "https://www.google.com/",

    "github": "https://github.com/",

    "gmail": "https://mail.google.com/",

    "whatsapp": "https://web.whatsapp.com/",

    "instagram": "https://www.instagram.com/",

    "chatgpt": "https://chatgpt.com/",

    "spotify": "https://open.spotify.com/",

    "stackoverflow": "https://stackoverflow.com/",

    "stack overflow": "https://stackoverflow.com/",

    "facebook": "https://www.facebook.com/",

    "reddit": "https://www.reddit.com/",

    "linkedin": "https://www.linkedin.com/",
}


# =====================================================
# APPLICATION NAME ALIASES
# =====================================================

APP_ALIASES = {

    # Microsoft Office

    "word": "Microsoft Word",
    "ms word": "Microsoft Word",
    "microsoft word": "Microsoft Word",

    "excel": "Microsoft Excel",
    "ms excel": "Microsoft Excel",
    "microsoft excel": "Microsoft Excel",

    "powerpoint": "Microsoft PowerPoint",
    "power point": "Microsoft PowerPoint",
    "ppt": "Microsoft PowerPoint",
    "microsoft powerpoint": "Microsoft PowerPoint",

    "outlook": "Microsoft Outlook",
    "microsoft outlook": "Microsoft Outlook",

    "onenote": "Microsoft OneNote",
    "one note": "Microsoft OneNote",
    "microsoft onenote": "Microsoft OneNote",

    "access": "Microsoft Access",
    "microsoft access": "Microsoft Access",

    # Coding applications

    "vs code": "Visual Studio Code",
    "vscode": "Visual Studio Code",
    "visual studio code": "Visual Studio Code",

    # Browsers

    "chrome": "Google Chrome",
    "google chrome": "Google Chrome",

    "edge": "Microsoft Edge",
    "microsoft edge": "Microsoft Edge",

    "firefox": "Mozilla Firefox",
    "mozilla firefox": "Mozilla Firefox",

    # Windows

    "notepad": "Notepad",
    "notepad++": "Notepad++",

    "calculator": "Calculator",
    "calc": "Calculator",

    "paint": "Paint",

    "explorer": "File Explorer",
    "file explorer": "File Explorer",
    "files": "File Explorer",

    # Other applications

    "vlc": "VLC media player",
    "vlc player": "VLC media player",

    "spotify": "Spotify",

    "whatsapp": "WhatsApp",

    "discord": "Discord",

    "zoom": "Zoom",

    "teams": "Microsoft Teams",
    "microsoft teams": "Microsoft Teams",

    "obs": "OBS Studio",
    "obs studio": "OBS Studio",

    "figma": "Figma",

    "photos": "Photos",

    "camera": "Camera",
}


# =====================================================
# BLOCKED SYSTEM TOOLS
# =====================================================

BLOCKED = {

    "command prompt",
    "cmd",
    "cmd.exe",

    "powershell",
    "powershell.exe",
    "windows powershell",

    "terminal",
    "windows terminal",

    "wt",
    "wt.exe",

    "registry editor",
    "regedit",
    "regedit.exe",

    "task manager",
}


# =====================================================
# KNOWN EXECUTABLES
# =====================================================

EXES = {

    "Microsoft Word": (
        "WINWORD.EXE",
    ),

    "Microsoft Excel": (
        "EXCEL.EXE",
    ),

    "Microsoft PowerPoint": (
        "POWERPNT.EXE",
    ),

    "Microsoft Outlook": (
        "OUTLOOK.EXE",
    ),

    "Microsoft OneNote": (
        "ONENOTE.EXE",
    ),

    "Microsoft Access": (
        "MSACCESS.EXE",
    ),

    "Visual Studio Code": (
        "Code.exe",
    ),

    "Google Chrome": (
        "chrome.exe",
    ),

    "Microsoft Edge": (
        "msedge.exe",
    ),

    "Mozilla Firefox": (
        "firefox.exe",
    ),

    "Notepad": (
        "notepad.exe",
    ),

    "Notepad++": (
        "notepad++.exe",
    ),

    "Calculator": (
        "calc.exe",
    ),

    "Paint": (
        "mspaint.exe",
    ),

    "File Explorer": (
        "explorer.exe",
    ),

    "VLC media player": (
        "vlc.exe",
    ),
}


# =====================================================
# COMMON INSTALLATION DIRECTORIES
# =====================================================

INSTALL_DIRS = (

    "Microsoft Office/root/Office16",

    "Microsoft Office/Office16",

    "Microsoft Office/Office15",

    "Microsoft VS Code",

    "Microsoft/Edge/Application",

    "Google/Chrome/Application",

    "Mozilla Firefox",

    "VideoLAN/VLC",

    "Notepad++",
)


# =====================================================
# CLEAN APPLICATION NAME
# =====================================================

def _clean_name(value: str) -> str:

    value = re.sub(
        r"\s+",
        " ",
        str(value).strip()
    ).lower()

    value = re.sub(
        r"^(?:my|the|an?)\s+",
        "",
        value
    )

    value = re.sub(
        r"\s+(?:app|application|please)$",
        "",
        value
    )

    return value.strip()


def _key(value: str) -> str:

    return re.sub(
        r"\s+",
        " ",
        value.casefold()
    ).strip()


# =====================================================
# OPEN TRUSTED WEBSITE
# =====================================================

APP_SHORTCUT_KEYWORDS = {
    "whatsapp": ["whatsapp"],
    "youtube": ["youtube"],
    "gmail": ["gmail"],
    "instagram": ["instagram"],
    "github": ["github"],
    "chatgpt": ["chatgpt"],
}


def _find_app_shortcut(key: str):
    """Find the installed app shortcut (e.g. WhatsApp Web.lnk) in the Start Menu.

    Chrome/Edge app shortcuts open with your normal profile, so you stay logged in.
    """
    if os.name != "nt":
        return None
    keywords = APP_SHORTCUT_KEYWORDS.get(key, [])
    if not keywords:
        return None
    roots = [
        os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs"),
        os.path.join(os.environ.get("ProgramData", ""), "Microsoft", "Windows", "Start Menu", "Programs"),
    ]
    best = None
    for root in roots:
        if not os.path.isdir(root):
            continue
        for folder, _dirs, files in os.walk(root):
            for file_name in files:
                stem = os.path.splitext(file_name)[0].lower()
                if not file_name.lower().endswith(".lnk") or "uninstall" in stem:
                    continue
                if any(word in stem for word in keywords):
                    path = os.path.join(folder, file_name)
                    # Prefer browser app shortcuts (Chrome Apps / Edge Apps).
                    if "chrome apps" in folder.lower() or "edge apps" in folder.lower():
                        return path
                    best = best or path
    return best


def launch_site(name: str) -> str:

    raw = _clean_name(name)

    target = (
        SITES.get(raw)
        or SITES.get(raw.replace(" ", ""))
    )

    if not target:

        return (
            f"I don't have a trusted website "
            f"shortcut for {name} yet."
        )

    # Prefer the installed app (keeps your logins) when one exists.
    shortcut = _find_app_shortcut(raw.replace(" ", ""))
    if shortcut:
        try:
            os.startfile(shortcut)
            return f"Opened the {raw} app."
        except OSError:
            pass

    try:

        if webbrowser.open(
            target,
            new=2
        ):

            return (
                f"Opened {raw} in your browser."
            )

        return (
            f"I couldn't open {raw} "
            f"in the browser."
        )

    except (OSError, webbrowser.Error) as exc:

        return (
            f"Couldn't open {raw}: {exc}."
        )


# =====================================================
# GOOGLE SEARCH
# =====================================================

def google_search(query: str) -> str:

    query = str(query).strip()

    if not query:

        return (
            "What should I search for?"
        )

    try:

        url = (
            "https://www.google.com/search?q="
            + quote_plus(query)
        )

        if webbrowser.open(
            url,
            new=2
        ):

            return (
                f"Opened Google results for {query}."
            )

        return (
            "Couldn't open Google search "
            "in the browser."
        )

    except (OSError, webbrowser.Error) as exc:

        return (
            f"Couldn't open Google search: {exc}."
        )


# =====================================================
# FIND WINDOWS INSTALLATION LOCATIONS
# =====================================================

def _windows_roots() -> list[Path]:

    roots = []

    for variable in (

        "ProgramFiles",

        "ProgramFiles(x86)",

        "LOCALAPPDATA",

    ):

        value = os.getenv(variable)

        if value:

            roots.append(
                Path(value)
            )

    return roots


# =====================================================
# FIND REGISTERED WINDOWS APPLICATION
# =====================================================

def _app_path_registry(
    exe_name: str
) -> Path | None:

    """
    Find applications registered under
    Windows App Paths.

    This helps discover applications
    even when they are not on PATH.
    """

    try:

        import winreg

    except ImportError:

        return None

    subkey = (

        r"SOFTWARE\Microsoft\Windows"
        r"\CurrentVersion\App Paths"

        + "\\"

        + exe_name

    )

    for root in (

        winreg.HKEY_CURRENT_USER,

        winreg.HKEY_LOCAL_MACHINE,

    ):

        for view in (

            0,

            winreg.KEY_WOW64_64KEY,

            winreg.KEY_WOW64_32KEY,

        ):

            try:

                with winreg.OpenKey(
                    root,
                    subkey,
                    0,
                    winreg.KEY_READ | view
                ) as key:

                    value, _ = (
                        winreg.QueryValueEx(
                            key,
                            ""
                        )
                    )

                path = Path(
                    os.path.expandvars(
                        str(value).strip('"')
                    )
                )

                if (
                    path.is_file()
                    and path.suffix.lower() == ".exe"
                ):

                    return path

            except (OSError, ValueError):

                continue

    return None


# =====================================================
# COMMON APPLICATION PATHS
# =====================================================

def _common_executable_paths(
    name: str
) -> list[Path]:

    paths = []

    local = os.getenv(
        "LOCALAPPDATA"
    )

    # VS Code per-user installation.

    if (
        name == "Visual Studio Code"
        and local
    ):

        paths.append(

            Path(local)

            / "Programs"

            / "Microsoft VS Code"

            / "Code.exe"

        )

    names = EXES.get(
        name,
        ()
    )

    for root in _windows_roots():

        for subdir in INSTALL_DIRS:

            for exe in names:

                paths.append(

                    root

                    / subdir

                    / exe

                )

    return paths


# =====================================================
# LOCATE KNOWN APPLICATION
# =====================================================

def _find_executable(
    app: str
) -> Path | None:

    for exe in EXES.get(
        app,
        ()
    ):

        # Windows registration.

        from_registry = (
            _app_path_registry(exe)
        )

        if from_registry:

            return from_registry

        # System PATH.

        found = shutil.which(exe)

        if found:

            candidate = Path(found)

            if (
                candidate.is_file()
                and candidate.suffix.lower() == ".exe"
            ):

                return candidate

    # Check common installation folders.

    for candidate in (
        _common_executable_paths(app)
    ):

        if candidate.is_file():

            return candidate

    return None


# =====================================================
# SCAN WINDOWS START MENU
# =====================================================

@lru_cache(maxsize=1)
def _start_menu_shortcuts() -> tuple[Path, ...]:

    """
    Scan installed application shortcuts.

    Cache results so repeated commands
    do not rescan the Start Menu.
    """

    roots = []

    locations = (

        (
            "APPDATA",

            "Microsoft/Windows/Start Menu/Programs"
        ),

        (
            "ProgramData",

            "Microsoft/Windows/Start Menu/Programs"
        ),

    )

    for env, suffix in locations:

        value = os.getenv(env)

        if value:

            roots.append(

                Path(value) / suffix

            )

    found = []

    for folder in roots:

        if not folder.is_dir():

            continue

        try:

            found.extend(

                path

                for path in folder.rglob("*.lnk")

                if path.is_file()

            )

        except OSError:

            pass

    return tuple(found)


# =====================================================
# APPLICATION SEARCH TERMS
# =====================================================

def _shortcut_search_terms(
    app: str
) -> set[str]:

    names = {
        app
    }

    names.update(

        alias

        for alias, canonical in APP_ALIASES.items()

        if canonical == app

    )

    if app.startswith(
        "Microsoft "
    ):

        names.add(

            app.removeprefix(
                "Microsoft "
            )

        )

    return {
        _key(name)
        for name in names
    }


# =====================================================
# FIND START MENU APPLICATION
# =====================================================

def _find_start_menu_shortcuts(
    app: str
) -> list[Path]:

    terms = _shortcut_search_terms(
        app
    )

    entries = _start_menu_shortcuts()

    # Exact matches first.

    exact = [

        link

        for link in entries

        if _key(link.stem) in terms

    ]

    if exact:

        return exact

    # Support entries like:
    # Word 2016
    # Excel 2021
    # Microsoft Word 365

    extended = []

    for link in entries:

        name = _key(
            link.stem
        )

        if any(

            name.startswith(term + " ")

            and re.fullmatch(

                r"(?:20\d\d|\(.*\)|\d{4}|365)",

                name[len(term) + 1:]

            )

            for term in terms

        ):

            extended.append(
                link
            )

    return extended


# =====================================================
# MAIN APPLICATION LAUNCHER
# =====================================================

def launch_app(name: str) -> str:

    """
    Open an installed Windows application.

    Execution order:

    1. Recognize application alias.
    2. Find registered executable.
    3. Search system PATH.
    4. Check common installation paths.
    5. Find Windows Start Menu shortcut.
    6. Open trusted website if supported.

    Never execute arbitrary voice commands.
    """

    term = _clean_name(
        name
    )

    if not term:

        return (
            "Which application should I open?"
        )

    # Reject arbitrary paths and commands.

    if (
        len(term) > 70

        or any(

            char in term

            for char in '\\/:;|\r\n'

        )
    ):

        return (

            "Please say an installed application "
            "name, not a command or path."

        )

    # Block administrative tools from
    # uncertain voice input.

    if term in BLOCKED:

        return (

            "I won't open system administration "
            "tools from an uncertain voice command."

        )

    # NEXA runs on Windows.

    if os.name != "nt":

        return (

            "Opening Windows apps works only "
            "on your Windows laptop."

        )

    # Translate aliases.

    app = APP_ALIASES.get(

        term,

        name.strip()

    )

    app = re.sub(

        r"\s+",

        " ",

        app

    ).strip()

    try:

        # ---------------------------------
        # FIND EXECUTABLE
        # ---------------------------------

        executable = _find_executable(
            app
        )

        if executable:

            subprocess.Popen(

                [str(executable)],

                close_fds=True

            )

            return (
                f"Opened {app}."
            )

        # ---------------------------------
        # FIND START MENU SHORTCUT
        # ---------------------------------

        links = (
            _find_start_menu_shortcuts(
                app
            )
        )

        if len(links) == 1:

            os.startfile(
                str(links[0])
            )

            return (
                f"Opened {app}."
            )

        # ---------------------------------
        # AMBIGUOUS APPLICATION
        # ---------------------------------

        if len(links) > 1:

            return (

                f"I found multiple installed "
                f"shortcuts for {app}. "

                "Please tell me the exact "
                "version to open."

            )

        # ---------------------------------
        # TRUSTED WEBSITE FALLBACK
        # ---------------------------------

        if (

            term in SITES

            or term.replace(" ", "") in SITES

        ):

            return launch_site(
                term
            )

        # ---------------------------------
        # NOT FOUND
        # ---------------------------------

        return (

            f"I couldn't find {app} installed. "

            "Please check its name in "
            "the Windows Start Menu."

        )

    except (OSError, ValueError) as exc:

        return (

            f"Couldn't open {app}: {exc}."

        )