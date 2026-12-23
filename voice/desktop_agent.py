"""Windows GUI shortcuts. Optional pyautogui and pywinauto; no raw shell execution."""
from __future__ import annotations
import ctypes
import os
import re
import time
from ctypes import wintypes
from pathlib import Path

BLOCK_BUTTONS = re.compile(
    r'\b(pay|purchase|checkout|submit order|buy|delete|remove|format|send|transfer|uninstall|reset|confirm payment)\b',
    re.I,
)


def _gui():
    try:
        import pyautogui
    except ImportError:
        raise RuntimeError('Install the desktop controls once using Install-Desktop-Control.bat.')
    pyautogui.FAILSAFE = True  # Move cursor to top-left to halt unwanted automation.
    pyautogui.PAUSE = 0.10
    return pyautogui


def _foreground_window():
    if os.name != 'nt':
        raise RuntimeError('Desktop control needs Windows.')
    u = ctypes.windll.user32
    u.GetForegroundWindow.restype = wintypes.HWND
    return u.GetForegroundWindow()


def _window_title(hwnd):
    u = ctypes.windll.user32
    u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    length = u.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    u.GetWindowTextW(hwnd, buffer, len(buffer))
    return buffer.value


def screenshot() -> str:
    from file_control import FileController
    folder = FileController().roots['pictures'] / 'NEXA Screenshots'
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"NEXA-{time.strftime('%Y%m%d-%H%M%S')}.png"
    # Full screen: capture every monitor, not only the main one.
    try:
        image = _gui().screenshot(allScreens=True)
    except TypeError:
        image = _gui().screenshot()
    image.save(str(target))
    return f'Full screen screenshot saved to {target}.'


def scroll(direction: str, steps: int = 4) -> str:
    _gui().scroll(steps if direction == 'up' else -steps)
    return f'Scrolled {direction}.'


def type_text(text: str) -> str:
    if not text or len(text) > 400:
        return 'Please give me a short line to type.'
    if any(c in text for c in '\r\n'):
        return 'For safety, I only type one line at a time.'
    gui = _gui()
    gui.write(text, interval=.006)
    return 'Typed your text in the active field.'


def hotkey(name: str) -> str:
    mapping = {
        'copy': ('ctrl', 'c'),
        'paste': ('ctrl', 'v'),
        'select all': ('ctrl', 'a'),
        'new tab': ('ctrl', 't'),
        'close tab': ('ctrl', 'w'),
        'next tab': ('ctrl', 'tab'),
        'previous tab': ('ctrl', 'shift', 'tab'),
        'refresh': ('ctrl', 'r'),
        'back': ('alt', 'left'),
        'forward': ('alt', 'right'),
        'volume up': ('volumeup',),
        'volume down': ('volumedown',),
        'mute': ('volumemute',),
        'play pause': ('playpause',),
    }
    keys = mapping.get(name)
    if keys is None:
        raise ValueError('That shortcut is not on the approved list.')
    gui = _gui()
    if len(keys) == 1:
        gui.press(keys[0])
    else:
        gui.hotkey(*keys)
    return f'Executed {name}.'


YOUTUBE_NAMES = {'youtube', 'you tube', 'youtube app'}
YOUTUBE_TITLE = re.compile(r'^(?:.+ - )?YouTube$')


def _close_youtube_app_windows() -> str:
    """Close the YouTube app window (title ends with 'YouTube'), wherever it is.

    Regular Chrome/Edge tabs have titles ending in '- Google Chrome' or
    '- Microsoft Edge', so they never match and are left alone.
    """
    u = ctypes.windll.user32
    WM_CLOSE = 0x0010
    u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.PostMessageW.restype = wintypes.BOOL
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _enum(hwnd, _):
        if u.IsWindowVisible(hwnd):
            title = _window_title(hwnd)
            if title and YOUTUBE_TITLE.match(title):
                found.append((hwnd, title))
        return True

    u.EnumWindows(_enum, 0)
    if not found:
        return 'I could not find the YouTube app window. It may already be closed.'
    for hwnd, _title in found:
        u.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    return 'Closed the YouTube app.'


def close_window(app: str) -> str:
    """After explicit spoken confirmation, post WM_CLOSE (allows save prompt)."""
    if not app:
        raise ValueError('Which app should I close?')
    if app.lower().strip() in YOUTUBE_NAMES:
        return _close_youtube_app_windows()
    u = ctypes.windll.user32
    current = _foreground_window()
    title = _window_title(current)
    aliases = {
        'chrome': ['chrome'], 'google chrome': ['chrome'],
        'edge': ['edge'], 'microsoft edge': ['edge'],
        'vs code': ['visual studio code'], 'vscode': ['visual studio code'],
        'notepad': ['notepad'], 'calculator': ['calculator'],
        'active window': [''], 'this window': [''], 'current window': [''],
    }
    wanted = app.lower().strip()
    matches = aliases.get(wanted, [wanted])
    if not title:
        return 'There is no active application window to close.'
    if not any(s in title.lower() for s in matches):
        return f'The active window is {title}. Select the {app} window and ask again.'
    WM_CLOSE = 0x0010
    u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.PostMessageW.restype = wintypes.BOOL
    if not u.PostMessageW(current, WM_CLOSE, 0, 0):
        return 'Windows did not accept the close request.'
    return f'Asked {title} to close. If you have unsaved changes, Windows may show a save prompt.'


def click_named_button(label: str) -> str:
    """Only one exact visible accessibility button on the foreground window."""
    if not label or len(label) > 65 or BLOCK_BUTTONS.search(label):
        return 'I cannot click that sensitive or unclear button by voice.'
    try:
        from pywinauto import Application
    except ImportError:
        return 'To click visible buttons, run Install-Desktop-Control.bat once.'
    hwnd = _foreground_window()
    if not hwnd:
        return 'Open the target window first.'
    try:
        window = Application(backend='uia').connect(handle=hwnd).window(handle=hwnd)
        matches = [el for el in window.descendants(control_type='Button')
                   if el.window_text().strip().casefold() == label.strip().casefold()
                   and el.is_visible() and el.is_enabled()]
        if len(matches) != 1:
            return f'I found {len(matches)} matching visible buttons named {label}. I need exactly one.'
        matches[0].click_input()
        return f'Clicked {label} in the active window.'
    except Exception as exc:
        return f'Could not safely click {label}: {type(exc).__name__}.'
