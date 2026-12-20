"""NEXA Siri-inspired floating assistant for Windows.

Keyboard: Win + Alt + S (backup Ctrl + Alt + S).
Click STOP or say "NEXA stop" to end the voice session and hide the orb.
The background hotkey listener remains active so the shortcut works again.
No third-party UI dependencies: built with tkinter.
"""

import ctypes
from ctypes import wintypes
import math
import os
from pathlib import Path
import queue
import subprocess
import struct
import zlib
import sys
import threading
import time
import tkinter as tk

ROOT = Path(__file__).resolve().parent
PYTHON = ROOT / "voice" / ".venv" / "Scripts" / "python.exe"
VOICE = ROOT / "voice" / "nexa_voice.py"
LOG = ROOT / "logs" / "nexa-voice.log"
LOG.parent.mkdir(parents=True, exist_ok=True)

WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_WIN, MOD_NOREPEAT = 1, 2, 8, 0x4000

# The exact chroma-key color is made transparent on Windows, leaving
# a softly rounded floating card without a rectangular white backdrop.
KEY = "#010203"
BG = "#0b0d1e"
CARD = "#11152a"
CARD_ALT = "#191d35"
TEXT = "#f9f7ff"
MUTED = "#9ca3c9"
LILAC = "#af8bff"
PINK = "#ff72cb"
CYAN = "#5dd9ff"


def mix(a, b, amount):
    amount = min(1.0, max(0.0, amount))
    av = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    bv = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(av, bv))


def rounded(c, x1, y1, x2, y2, r, color, outline="", width=1):
    # Uses a polygon with curve interpolation; standard tkinter only.
    p = [x1+r, y1, x2-r, y1, x2, y1, x2, y1+r,
         x2, y2-r, x2, y2, x2-r, y2, x1+r, y2,
         x1, y2, x1, y2-r, x1, y1+r, x1, y1]
    return c.create_polygon(p, smooth=True, splinesteps=20,
                            fill=color, outline=outline, width=width)



def create_orb_png(path, side=268):
    """Generate a smooth, transparent Siri-like gradient (pure Python PNG)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        return

    def png_chunk(name, payload):
        blob = name + payload
        return (struct.pack('>I', len(payload)) + blob +
                struct.pack('>I', zlib.crc32(blob) & 0xffffffff))

    scanlines = bytearray()
    mid = (side - 1) / 2
    for iy in range(side):
        scanlines.append(0)  # PNG filter type 0
        for ix in range(side):
            x, y = (ix-mid), (iy-mid)
            r = math.hypot(x, y)
            angle = math.atan2(y, x)
            if r > 125:
                scanlines.extend((0, 0, 0, 0))
                continue

            # Pink/violet at left, electric blue toward the right.
            blue_weight = min(1.0, max(0.0, (x / 125 + 1) * .55))
            pink_weight = min(1.0, max(0.0, (y / 125 + 1) * .55))
            cr = round(174 * (1-blue_weight) + 44 * blue_weight)
            cg = round(65 * (1-blue_weight) + 162 * blue_weight)
            cb = round(210 * (1-blue_weight) + 245 * blue_weight)
            cr = min(255, round(cr + 60*pink_weight))
            cb = min(255, round(cb + 1*pink_weight))

            if r <= 79:
                edge = min(1., max(0., (r-50) / 29))
                ring = math.exp(-((r-75.3)/3.8)**2)
                sheen = math.exp(-(((x+33)/34)**2 + ((y+35)/19)**2))
                lighting = 0.08 + 0.23*edge + 0.65*ring + 0.25*sheen
                rr = round(21 + cr*lighting)
                gg = round(17 + cg*lighting)
                bb = round(43 + cb*lighting)
                alpha = 255
            else:
                halo = math.exp(-((r-86)/13.2)**2)
                outer = math.exp(-((r-105)/12.)**2)
                rr = round(cr * (.72 + .1*math.cos(angle)))
                gg = round(cg * (.67 + .1*math.sin(angle)))
                bb = round(cb * .94)
                alpha = round(min(178, 135*halo + 22*outer))
            scanlines.extend((min(255, rr), min(255, gg), min(255, bb), alpha))

    head = struct.pack('>IIBBBBB', side, side, 8, 6, 0, 0, 0)
    png = (b'\x89PNG\r\n\x1a\n' + png_chunk(b'IHDR', head) +
           png_chunk(b'IDAT', zlib.compress(bytes(scanlines), 7)) +
           png_chunk(b'IEND', b''))
    path.write_bytes(png)


class NexaOrb:
    W, H = 366, 444

    def __init__(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("NEXA · Premium Voice Assistant")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.config(bg=KEY)
        try:
            self.root.wm_attributes("-transparentcolor", KEY)
        except tk.TclError:
            pass
        x = max(10, self.root.winfo_screenwidth() - self.W - 34)
        y = max(10, self.root.winfo_screenheight() - self.H - 90)
        self.root.geometry(f"{self.W}x{self.H}+{x}+{y}")
        self.canvas = tk.Canvas(self.root, width=self.W, height=self.H,
                                bg=KEY, highlightthickness=0, cursor="hand2")
        self.canvas.pack()
        self.orb_image = None
        try:
            orb_path = ROOT / "logs" / "nexa-orb-gradient-v2.png"
            create_orb_png(orb_path)
            self.orb_image = tk.PhotoImage(file=str(orb_path))
        except (OSError, tk.TclError) as exc:
            self.log_error_later = str(exc)

        self.events = queue.Queue()
        self.proc = None
        self.status = "READY"
        self.session_stop = False
        self.manual_stop = False
        self.recovery_count = 0
        self.voice_launch_at = 0.0
        self.sound_level = 0.0
        self.level_target = 0.0
        self.last_meter = 0.0
        self.phase = 0.0
        self.hover = ""
        self.drag_at = None
        self.was_dragged = False

        self.messages = []
        self.chat = None
        self.chat_status = None
        self.chat_canvas = None
        self.chat_inner = None
        self.chat_input = None
        self.last_bot_label = None

        self.canvas.bind("<ButtonPress-1>", self.mouse_down)
        self.canvas.bind("<B1-Motion>", self.mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self.mouse_up)
        self.canvas.bind("<Motion>", self.mouse_hover)
        self.canvas.bind("<Button-3>", self.popup_menu)

        self.context = tk.Menu(self.root, tearoff=False,
                               bg=CARD, fg=TEXT,
                               activebackground="#433369", activeforeground=TEXT)
        self.context.add_command(label="Open conversation", command=self.show_chat)
        self.context.add_command(label="Start NEXA", command=self.activate)
        self.context.add_command(label="STOP NEXA (voice off)", command=self.stop)
        self.context.add_command(label="Hide (keep microphone on)", command=self.hide)
        self.context.add_separator()
        self.context.add_command(label="Exit shortcut listener", command=self.exit)

        threading.Thread(target=self.register_hotkeys, daemon=True).start()
        self.root.after(70, self.handle_events)
        self.root.after(45, self.animate)

    # ---- Global Windows shortcuts stay alive after the voice session exits ----
    def register_hotkeys(self):
        try:
            user32 = ctypes.windll.user32
            user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int,
                                               wintypes.UINT, wintypes.UINT]
            user32.RegisterHotKey.restype = wintypes.BOOL
            user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG),
                                            wintypes.HWND, wintypes.UINT, wintypes.UINT]
            user32.GetMessageW.restype = ctypes.c_int
            found = []
            for ident, mods in ((401, MOD_WIN | MOD_ALT),
                                (402, MOD_CONTROL | MOD_ALT)):
                if user32.RegisterHotKey(None, ident, mods | MOD_NOREPEAT, ord("S")):
                    found.append(ident)
            if not found:
                self.events.put(("error", "Shortcut already in use by another program."))
                return
            message = wintypes.MSG()
            try:
                while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                    if message.message == WM_HOTKEY and message.wParam in found:
                        self.events.put(("activate", None))
            finally:
                for ident in found:
                    user32.UnregisterHotKey(None, ident)
        except Exception as exc:
            self.events.put(("error", f"Shortcut registration: {exc}"))

    def activate(self, recover=False):
        self.root.deiconify()
        self.root.lift()
        if self.proc and self.proc.poll() is None:
            return
        self.session_stop = False
        self.manual_stop = False
        if not PYTHON.exists() or not VOICE.exists():
            self.set_state("FILES MISSING")
            self.log_error(f"Missing {PYTHON} or {VOICE}")
            return
        self.set_state("LOADING VOICE")
        if not recover:
            self.messages.clear()
            self.last_bot_label = None
            if self.chat and self.chat.winfo_exists() and self.chat_inner:
                for child in self.chat_inner.winfo_children():
                    child.destroy()
        try:
            proc = subprocess.Popen(
                [str(PYTHON), "-u", str(VOICE)], cwd=str(ROOT),
                env={**os.environ, "PYTHONUNBUFFERED": "1",
                     "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                errors="replace", bufsize=1,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.proc = proc
            self.voice_launch_at = time.monotonic()
        except Exception as exc:
            self.log_error(f"Launch error: {exc}")
            self.set_state("START FAILED")
            return
        threading.Thread(target=self.read_output, args=(proc,), daemon=True).start()

    def read_output(self, proc):
        try:
            with LOG.open("a", encoding="utf-8") as log:
                log.write(f"\n===== NEXA {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")
                log.flush()
                for raw in proc.stdout:
                    log.write(raw)
                    log.flush()
                    line = raw.strip()
                    if line.startswith("[STATE]"):
                        self.events.put(("state", line[7:].strip()))
                    elif line.startswith("[LEVEL]"):
                        self.events.put(("level", line[7:].strip()))
                    elif line.startswith("YOU:"):
                        self.events.put(("user", line[4:].strip()))
                    elif line.startswith("NEXA:"):
                        self.events.put(("nexa", line[5:].strip()))
                    elif line.startswith("[SESSION_STOP]"):
                        self.events.put(("session_stop", proc))
                    elif line.startswith("[ERROR]"):
                        self.events.put(("state", "CHECK LOG"))
        except Exception as exc:
            self.events.put(("error", str(exc)))
        finally:
            try:
                log_line = f"[LAUNCHER] voice process exited: {proc.wait(timeout=4)}\n"
                with LOG.open('a', encoding='utf-8') as log:
                    log.write(log_line)
            except (OSError, subprocess.TimeoutExpired):
                pass
            self.events.put(("finished", proc))

    def log_error(self, text):
        try:
            with LOG.open("a", encoding="utf-8") as log:
                log.write("[UI ERROR] " + text + "\n")
        except OSError:
            pass

    def hide(self):
        # HIDE keeps the running voice engine listening. STOP turns it off.
        self.root.withdraw()
        if self.chat and self.chat.winfo_exists():
            self.chat.withdraw()

    def stop(self):
        """Explicit STOP: hide session, leave Win+Alt+S hotkey listener running."""
        self.manual_stop = True
        proc = self.proc
        self.proc = None
        if proc and proc.poll() is None:
            try:
                proc.terminate()  # Immediate interruption, including speech output.
            except OSError as exc:
                self.log_error(f"Stop error: {exc}")
        self.level_target = 0.0
        self.set_state("READY")
        self.hide()

    def exit(self):
        self.stop()
        if self.chat and self.chat.winfo_exists():
            self.chat.destroy()
        self.root.destroy()

    def set_state(self, value):
        self.status = (value or "READY").upper().strip()
        if self.chat_status and self.chat and self.chat.winfo_exists():
            self.chat_status.config(text=self.label_status())

    def label_status(self):
        if "ERROR" in self.status or "MISSING" in self.status or "CHECK" in self.status:
            return "Needs attention — check logs"
        return {"READY": "Ready when you are",
                "RECOVERING": "Reconnecting voice assistant…",
                "VOICE OFFLINE": "Voice stopped — use shortcut to retry",
                "AI OFFLINE - RETRY": "AI connection lost — ask again",
                "STARTING AI": "Starting your local AI…",
                "LOADING VOICE": "Preparing the microphone…",
                "LISTENING": "Listening to your voice",
                "THINKING": "Thinking about your request",
                "SPEAKING": "Speaking with you",
                "STOPPING": "Stopping NEXA…"}.get(self.status, self.status.title())

    # ---- On-canvas buttons and window drag ----
    @staticmethod
    def action_at(x, y):
        if 338 <= y <= 393:
            if 26 <= x <= 125:
                return "CHAT"
            if 135 <= x <= 239:
                return "STOP"
            if 249 <= x <= 341:
                return "HIDE"
        if 22 <= y <= 73 and 311 <= x <= 348:
            return "HIDE"
        if 91 < y < 294:
            return "CHAT"
        return ""

    def mouse_down(self, ev):
        self.drag_at = (ev.x_root, ev.y_root, self.root.winfo_x(), self.root.winfo_y())
        self.was_dragged = False

    def mouse_drag(self, ev):
        if self.drag_at:
            sx, sy, left, top = self.drag_at
            dx, dy = ev.x_root-sx, ev.y_root-sy
            if abs(dx) + abs(dy) > 6:
                self.was_dragged = True
            if self.was_dragged:
                self.root.geometry(f"+{left+dx}+{top+dy}")

    def mouse_up(self, ev):
        if self.was_dragged:
            self.drag_at = None
            return
        action = self.action_at(ev.x, ev.y)
        if action == "STOP":
            self.stop()
        elif action == "HIDE":
            self.hide()
        elif action == "CHAT":
            self.show_chat()
        self.drag_at = None

    def mouse_hover(self, ev):
        self.hover = self.action_at(ev.x, ev.y)

    def popup_menu(self, ev):
        try:
            self.context.tk_popup(ev.x_root, ev.y_root)
        finally:
            self.context.grab_release()

    # ---- Standalone modern glass-dark chat panel ----
    def show_chat(self):
        if self.chat and self.chat.winfo_exists():
            self.chat.deiconify()
            self.chat.lift()
            return
        p = tk.Toplevel(self.root)
        self.chat = p
        p.title("NEXA | Your Personal AI")
        p.configure(bg=BG)
        p.geometry("480x625")
        p.minsize(410, 480)
        p.attributes("-topmost", True)
        left = max(5, self.root.winfo_x()-495)
        top = max(5, self.root.winfo_y()-105)
        p.geometry(f"480x625+{left}+{top}")
        p.protocol("WM_DELETE_WINDOW", p.withdraw)

        header = tk.Frame(p, bg=BG, padx=22, pady=19)
        header.pack(fill="x")
        icon = tk.Canvas(header, bg=BG, width=36, height=40,
                         highlightthickness=0)
        icon.pack(side="left", padx=(0, 10))
        icon.create_oval(3, 6, 33, 36, fill="#43306e", outline=PINK, width=2)
        icon.create_text(18, 21, text="✦", fill="#e8b3ff",
                         font=("Segoe UI", 19, "bold"))
        title_col = tk.Frame(header, bg=BG)
        title_col.pack(side="left", fill="x", expand=True)
        tk.Label(title_col, text="NEXA", fg=TEXT, bg=BG,
                 font=("Segoe UI Semibold", 19)).pack(anchor="w")
        self.chat_status = tk.Label(title_col, text=self.label_status(),
                                    bg=BG, fg=MUTED, font=("Segoe UI", 9))
        self.chat_status.pack(anchor="w")
        tk.Button(header, text="×", command=p.withdraw, bg=CARD_ALT,
                  fg=TEXT, activebackground="#2c3250", activeforeground=TEXT,
                  relief="flat", bd=0, width=3, cursor="hand2",
                  font=("Segoe UI", 16)).pack(side="right")

        topbar = tk.Frame(p, bg="#201b39", padx=17, pady=12)
        topbar.pack(fill="x", padx=18, pady=(0, 13))
        tk.Label(topbar, text="✦  YOUR PERSONAL VOICE ASSISTANT",
                 bg="#201b39", fg="#ceadff",
                 font=("Segoe UI Semibold", 9)).pack(anchor="w")
        tk.Label(topbar, text="Talk naturally. I'm here to help.",
                 bg="#201b39", fg=TEXT,
                 font=("Segoe UI", 11)).pack(anchor="w", pady=(5, 0))

        border = tk.Frame(p, bg="#303154", padx=1, pady=1)
        border.pack(fill="both", expand=True, padx=18)
        feed = tk.Canvas(border, bg="#101325", bd=0, highlightthickness=0)
        scroll = tk.Scrollbar(border, orient="vertical", command=feed.yview)
        feed.configure(yscrollcommand=scroll.set)
        feed.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        interior = tk.Frame(feed, bg="#101325")
        window = feed.create_window((0, 0), window=interior, anchor="nw")
        interior.bind("<Configure>",
                      lambda _e: feed.configure(scrollregion=feed.bbox("all")))
        feed.bind("<Configure>", lambda e: feed.itemconfigure(window, width=e.width))
        self.chat_canvas, self.chat_inner = feed, interior
        self.last_bot_label = None
        for role, msg in self.messages:
            self.draw_message(role, msg)

        bar = tk.Frame(p, bg=BG, padx=18, pady=13)
        bar.pack(fill="x")
        self.chat_input = tk.Entry(bar, bg="#202541", fg=TEXT,
                                   insertbackground=TEXT, selectbackground="#7041b9",
                                   highlightthickness=1, highlightbackground="#3e395f",
                                   highlightcolor="#a675f4", bd=0,
                                   font=("Segoe UI", 11))
        self.chat_input.pack(side="left", fill="x", expand=True, ipady=13,
                             padx=(0, 8))
        self.chat_input.bind("<Return>", self.send_typed)
        tk.Button(bar, text="➤", command=self.send_typed,
                  bg="#805cef", fg="white", activebackground="#9a75ff",
                  relief="flat", bd=0, cursor="hand2", width=3,
                  font=("Segoe UI", 16)).pack(side="right", ipady=5)

        footer = tk.Frame(p, bg=BG, padx=18, pady=0)
        footer.pack(fill="x", pady=(0, 15))
        tk.Button(footer, text="■  STOP NEXA", command=self.stop,
                  bg="#5c2345", fg="#ffb5de", activebackground="#81315a",
                  relief="flat", bd=0, cursor="hand2",
                  font=("Segoe UI Semibold", 10), padx=17,
                  pady=10).pack(side="left")
        tk.Label(footer, text="Win + Alt + S to reopen",
                 bg=BG, fg="#858bb2", font=("Segoe UI", 9)).pack(side="right")

    def draw_message(self, role, message):
        if not self.chat or not self.chat.winfo_exists() or not self.chat_inner:
            return
        user = role == "user"
        wrapper = tk.Frame(self.chat_inner, bg="#101325")
        wrapper.pack(fill="x", padx=11, pady=8)
        tk.Label(wrapper, text="YOU" if user else "✦ NEXA",
                 bg="#101325", fg="#b7b6d8" if user else "#caa7ff",
                 font=("Segoe UI Semibold", 8)).pack(
                     anchor="e" if user else "w", padx=7, pady=(0, 4))
        label = tk.Label(wrapper, text=message,
                         wraplength=330, justify="left",
                         bg="#493a71" if user else "#22263f",
                         fg=TEXT, padx=14, pady=11, font=("Segoe UI", 10))
        label.pack(anchor="e" if user else "w")
        if not user:
            self.last_bot_label = label
        self.chat.after(60, self.scroll_bottom)

    def scroll_bottom(self):
        if self.chat_canvas and self.chat and self.chat.winfo_exists():
            self.chat_canvas.yview_moveto(1)

    def append_message(self, role, message):
        message = (message or "").strip()
        if not message:
            return
        if role == "nexa" and self.messages and self.messages[-1][0] == "nexa":
            previous = self.messages[-1][1]
            new = (previous + " " + message)[-2500:]
            self.messages[-1] = (role, new)
            if self.last_bot_label and self.chat and self.chat.winfo_exists():
                self.last_bot_label.config(text=new)
                self.chat.after(35, self.scroll_bottom)
            return
        self.messages.append((role, message))
        self.messages = self.messages[-100:]
        self.draw_message(role, message)

    def send_typed(self, _event=None):
        if not self.chat_input:
            return
        question = self.chat_input.get().strip()
        if not question:
            return
        self.chat_input.delete(0, "end")
        # Typed STOP always shuts the active session down.
        if question.lower() in {"stop", "nexa stop", "stop nexa", "quit", "close nexa"}:
            self.stop()
            return
        if not self.proc or self.proc.poll() is not None:
            self.activate()
        proc = self.proc
        if not proc or proc.poll() is not None:
            return
        def write():
            try:
                if proc.stdin:
                    proc.stdin.write(question.replace("\n", " ") + "\n")
                    proc.stdin.flush()
            except (OSError, ValueError) as exc:
                self.events.put(("error", f"Can't send text: {exc}"))
        threading.Thread(target=write, daemon=True).start()

    def handle_events(self):
        try:
            while True:
                event, value = self.events.get_nowait()
                if event == "activate":
                    self.activate()
                elif event == "state":
                    self.set_state(value)
                    # Stable listening for 60s clears old recovery failures.
                    if value == "LISTENING" and time.monotonic() - self.voice_launch_at > 60:
                        self.recovery_count = 0
                elif event == "level":
                    try:
                        self.level_target = max(0, min(1, float(value)))
                        self.last_meter = time.monotonic()
                    except ValueError:
                        pass
                elif event == "user":
                    self.append_message("user", value)
                elif event == "nexa":
                    self.append_message("nexa", value)
                elif event == "error":
                    self.log_error(value)
                    self.set_state("CHECK LOG")
                    self.root.deiconify()
                elif event == "session_stop" and value is self.proc:
                    # Hide ONLY when the user explicitly says "NEXA stop".
                    self.session_stop = True
                    self.set_state("STOPPING")
                elif event == "finished" and value is self.proc:
                    self.proc = None
                    if self.session_stop or self.manual_stop:
                        self.set_state("READY")
                        self.recovery_count = 0
                        self.hide()
                    else:
                        # Crashed/failed/accidentally quit: never silently vanish.
                        self.root.deiconify()
                        if self.recovery_count < 2:
                            self.recovery_count += 1
                            self.set_state("RECOVERING")
                            self.root.after(1400, lambda: self.activate(recover=True))
                        else:
                            self.set_state("VOICE OFFLINE")
                            self.append_message("nexa", "Voice stopped unexpectedly. Right-click the orb and choose Start NEXA to retry. See logs/nexa-voice.log if it happens again.")
        except queue.Empty:
            pass
        self.root.after(70, self.handle_events)

    # ---- High-frame-rate Siri-inspired animated sphere ----
    def animate(self):
        if not self.root.winfo_viewable():
            self.root.after(250, self.animate)
            return
        self.phase += 0.042 if self.status == "LISTENING" else 0.032
        now = time.monotonic()
        if now - self.last_meter > 1.0:
            self.level_target *= 0.82
        self.sound_level = self.sound_level * 0.83 + self.level_target * 0.17
        lv = self.sound_level
        t = self.phase
        c = self.canvas
        c.delete("all")

        # Premium dark card instead of transparent glyphs over the desktop.
        rounded(c, 8, 8, self.W-8, self.H-8, 30,
                BG, outline="#292d4a", width=2)
        rounded(c, 13, 13, self.W-13, 80, 25, CARD)
        # Compact icon and header.
        c.create_oval(28, 32, 55, 59, fill="#4b317e", outline="#c888ff", width=1)
        c.create_text(41.5, 45, text="✦", fill="#f9c4ff",
                      font=("Segoe UI", 15, "bold"))
        c.create_text(67, 35, anchor="nw", text="NEXA", fill=TEXT,
                      font=("Segoe UI Semibold", 18))
        c.create_text(69, 59, anchor="nw", text="PERSONAL VOICE AI", fill=MUTED,
                      font=("Segoe UI Semibold", 8))
        rounded(c, 246, 36, 307, 61, 12, "#1d3042")
        c.create_oval(256, 46, 263, 53, fill="#5ee2ba", outline="")
        c.create_text(287, 49, text="LIVE", fill="#a7ffe2",
                      font=("Segoe UI Semibold", 9))
        c.create_text(329, 47, text="−", fill="#9298b6",
                      font=("Segoe UI", 21))

        cx, cy = 183, 196
        speaking = self.status == "SPEAKING"
        thinking = self.status == "THINKING"
        listening = self.status == "LISTENING"
        activity = (0.55 if speaking else 0.3 if thinking else lv if listening else 0.13)
        pulse = 2.2*math.sin(t*2.2) + activity*5

        # High-resolution, anti-aliased color sphere with natural light falloff.
        if self.orb_image is not None:
            c.create_image(cx, cy, image=self.orb_image, anchor="center")
        else:
            # Gradient PNG unsupported: still render a colored orb.
            for n in range(22):
                r = 104 - 2*n
                c.create_oval(cx-r, cy-r, cx+r, cy+r, outline=mix(
                    "#19142b", "#6d4c9f", n/22), width=2)
            c.create_oval(cx-77, cy-77, cx+77, cy+77,
                          fill="#2e1b50", outline=PINK, width=2)

        # Light trails orbiting behind the flowing ribbon.
        orbit_col = [CYAN, LILAC, PINK, "#9a8fff"]
        for idx in range(4):
            rr = 84 + idx * 5
            for j in range(3):
                angle = (t*(24 if idx % 2 == 0 else -27) + j*120+idx*40) % 360
                c.create_arc(cx-rr, cy-rr, cx+rr, cy+rr, start=angle,
                             extent=32 + 8*math.sin(t+idx), style="arc",
                             outline=orbit_col[idx], width=2 if idx else 3)

        # Four animated Siri-inspired luminous sound ribbons.
        for ribbon, color in enumerate((CYAN, "#a883ff", PINK, "#e0a1ff")):
            coords = []
            for x in range(-64, 65, 3):
                limit = math.sqrt(max(0, 66**2-x*x))
                wave = math.sin(x*.055 + t*(1.3 + ribbon*.14) + ribbon*1.4)
                y = wave * (10 + activity*24) + (ribbon-1.5)*5
                y = min(limit, max(-limit, y))
                coords += [cx+x, cy+y]
            c.create_line(*coords, fill=color, width=3 if ribbon <= 1 else 2,
                          smooth=True, splinesteps=8, capstyle="round")

        c.create_arc(cx-66, cy-66, cx+66, cy+66, start=38+t*6, extent=78,
                     outline="#c7c4ff", style="arc", width=1)
        # Keep the center free for moving waves; no text over the waveform.
        c.create_text(cx, cy+47, text="NEXA", fill="#fdfaff",
                      font=("Segoe UI Semibold", 16))

        # Status beneath orb.
        status_label = self.label_status()
        rounded(c, 83, 299, 282, 330, 15, "#1b2039",
                outline="#333256")
        color = CYAN if listening else PINK if speaking else LILAC
        c.create_oval(99, 312, 108, 321, fill=color, outline="")
        c.create_text(117, 316.5, anchor="w", text=status_label[:27],
                      fill="#dee1ff", font=("Segoe UI", 9))

        # Easy-to-see STOP button with permanent global shortcut access.
        buttons = ((26, 124, "CHAT", "#242443", "#e6dbff"),
                   (135, 239, "■  STOP", "#762a55", "#ffe0f0"),
                   (249, 341, "HIDE", "#242443", "#d9d6e9"))
        for x1, x2, label, fill, ink in buttons:
            active = (self.hover == ("STOP" if "STOP" in label else label))
            bg = mix(fill, "#ab4c9f" if "STOP" in label else "#4e497e", .32) if active else fill
            rounded(c, x1, 345, x2, 390, 14, bg,
                    outline="#ab5d99" if "STOP" in label else "#3c3b61")
            c.create_text((x1+x2)/2, 368, text=label, fill=ink,
                          font=("Segoe UI Semibold", 10))
        c.create_text(cx, 416, text="Win + Alt + S   •   Right-click for options",
                      fill="#828bad", font=("Segoe UI", 9))
        self.root.after(55, self.animate)

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    if os.name != "nt":
        raise SystemExit("NEXA hotkeys work on Windows only.")
    # Keep same mutex as previous version; old NEXA must be closed before update.
    mutex = ctypes.windll.kernel32.CreateMutexW(None, True, "Local\\NEXAOrbOnlyOneV2")
    if ctypes.windll.kernel32.GetLastError() == 183:
        sys.exit(0)
    NexaOrb().run()
