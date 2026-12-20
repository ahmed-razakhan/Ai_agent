"""
NEXA YouTube Controller

Features:
- Open YouTube
- Search YouTube
- Automatically find and play a requested song
- Prefer official music videos
- Pause playback
- Resume playback
- Skip to the next video

Requires Playwright for automatic playback.
"""

from __future__ import annotations

import queue
import re
import threading
import webbrowser

from urllib.parse import quote_plus, urljoin


YOUTUBE = "https://www.youtube.com"

SEARCH_URL = (
    "https://www.youtube.com/results?search_query="
)


class YouTubeController:

    def __init__(self):

        self.last_search = ""

        self._tasks = queue.Queue()

        self._worker_thread = None

        self._lock = threading.Lock()

    # ============================================
    # OPEN YOUTUBE
    # ============================================

    def open(self):

        webbrowser.open(
            YOUTUBE,
            new=2
        )

        return "Opened YouTube."

    # ============================================
    # SEARCH YOUTUBE
    # ============================================

    def search(self, query):

        query = str(query).strip(" ?.!\t\n")

        if not query:
            return "What should I search for on YouTube?"

        self.last_search = query

        url = SEARCH_URL + quote_plus(query)

        webbrowser.open(
            url,
            new=2
        )

        return (
            f"Opened YouTube search results for {query}."
        )

    # ============================================
    # PLAY SONG AUTOMATICALLY
    # ============================================

    def play(self, song):

        song = str(song).strip(" .?!\t\n")

        # Allow commands like:
        # "Play first result"

        if song.lower() in {
            "first result",
            "first video",
            "first song",
            "this song",
            "the song"
        }:

            song = self.last_search

        # Remove unnecessary words.

        song = re.sub(
            r"\s+(?:song|music video)$",
            "",
            song,
            flags=re.I
        ).strip()

        if not song:

            return (
                "Tell me which song you want to play."
            )

        self.last_search = song

        # This opens the actual video,
        # not just search results.

        return self._invoke(
            "play",
            song,
            timeout=85
        )

    # ============================================
    # PAUSE
    # ============================================

    def pause(self):

        return self._invoke(
            "pause",
            timeout=12
        )

    # ============================================
    # RESUME
    # ============================================

    def resume(self):

        return self._invoke(
            "resume",
            timeout=12
        )

    # ============================================
    # NEXT VIDEO
    # ============================================

    def next_video(self):

        return self._invoke(
            "next",
            timeout=12
        )

    # ============================================
    # PLAYWRIGHT WORKER
    # ============================================

    def _invoke(
        self,
        action,
        data="",
        timeout=85
    ):

        try:

            from playwright.sync_api import (
                sync_playwright
            )

        except ImportError:

            return (
                "Automatic YouTube playback needs "
                "Playwright. Please install Playwright "
                "in the NEXA Python environment."
            )

        reply = queue.Queue(maxsize=1)

        with self._lock:

            if (
                self._worker_thread is None
                or not self._worker_thread.is_alive()
            ):

                self._worker_thread = threading.Thread(
                    target=self._worker,
                    daemon=True,
                    name="NexaYouTube"
                )

                self._worker_thread.start()

            self._tasks.put(
                (
                    action,
                    data,
                    reply
                )
            )

        try:

            return reply.get(
                timeout=timeout
            )

        except queue.Empty:

            return (
                "YouTube automation timed out. "
                "Please check the Chrome window "
                "for a sign-in request, CAPTCHA, "
                "or slow Internet connection."
            )

    # ============================================
    # RANK YOUTUBE VIDEOS
    # ============================================

    @staticmethod
    def _rank_video(title, song):

        """
        Prefer videos matching the requested song.

        Give priority to official music videos.

        Reduce ranking for:
        - Covers
        - Reactions
        - Karaoke
        - Remixes
        - Shorts
        """

        title_lower = title.lower()

        song_lower = song.lower()

        words = re.findall(
            r"[a-z0-9]+",
            song_lower
        )

        title_words = set(
            re.findall(
                r"[a-z0-9]+",
                title_lower
            )
        )

        if not words:
            return 0

        matches = sum(
            word in title_words
            for word in words
        )

        score = (
            matches / len(words)
        ) * 100

        # Exact song-name match.

        if song_lower in title_lower:
            score += 55

        # Official video gets priority.

        if "official" in title_lower:
            score += 18

        if "vevo" in title_lower:
            score += 8

        # Avoid unwanted versions unless requested.

        unwanted_versions = [
            ("cover", 45),
            ("reaction", 65),
            ("karaoke", 45),
            ("slowed", 40),
            ("sped up", 40),
            ("remix", 30),
            ("nightcore", 45),
            ("8d audio", 40),
            ("shorts", 45),
            ("live", 20)
        ]

        for unwanted, penalty in unwanted_versions:

            if (
                unwanted in title_lower
                and unwanted not in song_lower
            ):

                score -= penalty

        return score

    # ============================================
    # FIND BEST MATCHING VIDEO
    # ============================================

    def _choose_video(self, page, song):

        search_url = (
            SEARCH_URL + quote_plus(song)
        )

        # Open search page internally.

        page.goto(
            search_url,
            wait_until="domcontentloaded",
            timeout=25000
        )

        # Wait for YouTube search results.

        videos = page.locator(
            "ytd-video-renderer a#video-title"
        )

        videos.first.wait_for(
            state="attached",
            timeout=22000
        )

        candidates = []

        # Check the first 12 videos.

        count = min(
            videos.count(),
            12
        )

        for index in range(count):

            item = videos.nth(index)

            href = (
                item.get_attribute(
                    "href",
                    timeout=2500
                )
                or ""
            )

            if "/watch?" not in href:
                continue

            title = (
                item.get_attribute(
                    "title",
                    timeout=2500
                )
                or item.inner_text(
                    timeout=2500
                )
                or ""
            ).strip()

            if not title:
                continue

            score = self._rank_video(
                title,
                song
            )

            video_url = urljoin(
                YOUTUBE,
                href
            )

            candidates.append(
                (
                    score,
                    -index,
                    title,
                    video_url
                )
            )

        if not candidates:

            raise RuntimeError(
                "No playable video found "
                "in YouTube search results."
            )

        # Select the highest-scoring result.

        best = max(candidates)

        title = best[2]

        video_url = best[3]

        return title, video_url

    # ============================================
    # START VIDEO PLAYBACK
    # ============================================

    @staticmethod
    def _ensure_playing(page):

        video = page.locator(
            "video"
        ).first

        video.wait_for(
            state="attached",
            timeout=16000
        )

        # Request playback directly.

        try:

            video.evaluate(
                "el => el.play().catch(() => {})",
                timeout=8000
            )

        except Exception:
            pass

        page.wait_for_timeout(1100)

        # Check whether playback started.

        try:

            paused = video.evaluate(
                "el => el.paused",
                timeout=3000
            )

            if not paused:
                return True

        except Exception:
            return False

        # If still paused, click YouTube's
        # actual Play button automatically.

        try:

            play_button = page.locator(
                "button.ytp-play-button"
            ).first

            if (
                play_button.count()
                and play_button.is_visible()
            ):

                play_button.click(
                    timeout=4000
                )

        except Exception:
            pass

        page.wait_for_timeout(900)

        try:

            return bool(
                video.evaluate(
                    "el => !el.paused",
                    timeout=3000
                )
            )

        except Exception:

            return False

    # ============================================
    # BROWSER AUTOMATION
    # ============================================

    def _worker(self):

        try:

            from playwright.sync_api import (
                sync_playwright
            )

            with sync_playwright() as p:

                # =================================
                # OPEN CHROME
                # =================================

                try:

                    browser = p.chromium.launch(
                        channel="chrome",
                        headless=False,
                        args=[
                            "--autoplay-policy=no-user-gesture-required"
                        ]
                    )

                except Exception:

                    # Use Playwright Chromium
                    # if installed Chrome is unavailable.

                    browser = p.chromium.launch(
                        headless=False,
                        args=[
                            "--autoplay-policy=no-user-gesture-required"
                        ]
                    )

                try:

                    context = browser.new_context(
                        viewport={
                            "width": 1280,
                            "height": 800
                        },
                        locale="en-US"
                    )

                    page = context.new_page()

                    # Keep the controlled browser alive.

                    while True:

                        action, data, reply = (
                            self._tasks.get()
                        )

                        try:

                            if action != "close" and page.is_closed():

                                page = context.new_page()

                            # =====================
                            # PLAY SONG
                            # =====================

                            if action == "open":

                                page.goto(
                                    YOUTUBE,
                                    wait_until="domcontentloaded",
                                    timeout=25000
                                )

                                page.bring_to_front()

                                message = (
                                    "Opened YouTube in the "
                                    "NEXA-controlled browser."
                                )

                            elif action == "close":

                                context.close()

                                message = (
                                    "Closed the NEXA-controlled "
                                    "YouTube window."
                                )

                            elif action == "play":

                                title, watch_url = (
                                    self._choose_video(
                                        page,
                                        data
                                    )
                                )

                                # DIRECTLY OPEN WATCH PAGE
                                # instead of showing search results.

                                page.goto(
                                    watch_url,
                                    wait_until="domcontentloaded",
                                    timeout=25000
                                )

                                page.bring_to_front()

                                playing = (
                                    self._ensure_playing(page)
                                )

                                if playing:

                                    message = (
                                        f"Playing {title}."
                                    )

                                else:

                                    message = (
                                        f"Opened {title}, but "
                                        "YouTube blocked autoplay. "
                                        "Click Play once in Chrome."
                                    )

                            # =====================
                            # PAUSE
                            # =====================

                            elif action == "pause":

                                if "/watch?" not in page.url:

                                    message = (
                                        "Play a song through NEXA first."
                                    )

                                else:

                                    video = page.locator(
                                        "video"
                                    ).first

                                    video.evaluate(
                                        "el => el.pause()",
                                        timeout=4000
                                    )

                                    message = (
                                        "Paused YouTube."
                                    )

                            # =====================
                            # RESUME
                            # =====================

                            elif action == "resume":

                                if "/watch?" not in page.url:

                                    message = (
                                        "Play a song through NEXA first."
                                    )

                                else:

                                    playing = (
                                        self._ensure_playing(
                                            page
                                        )
                                    )

                                    if playing:

                                        message = (
                                            "Resumed YouTube playback."
                                        )

                                    else:

                                        message = (
                                            "YouTube did not resume. "
                                            "Click Play in Chrome."
                                        )

                            # =====================
                            # NEXT VIDEO
                            # =====================

                            elif action == "next":

                                if "/watch?" not in page.url:

                                    message = (
                                        "Play a song through NEXA first."
                                    )

                                else:

                                    page.bring_to_front()

                                    page.keyboard.press(
                                        "Shift+n"
                                    )

                                    message = (
                                        "Skipped to the next "
                                        "YouTube video."
                                    )

                            else:

                                message = (
                                    "Unsupported YouTube command."
                                )

                        # =========================
                        # HANDLE ERRORS
                        # =========================

                        except Exception as exc:

                            message = (
                                f"YouTube could not "
                                f"{action} automatically: "
                                f"{type(exc).__name__}. "
                                "Check Chrome for CAPTCHA, "
                                "sign-in, or network problems."
                            )

                        # Return result to NEXA.

                        try:

                            reply.put_nowait(
                                message
                            )

                        except queue.Full:
                            pass

                        if action == "close":
                            break

                finally:

                    browser.close()

        except Exception as exc:

            # Do not silently open search results
            # when automatic playback fails.

            while True:

                try:

                    action, _, reply = (
                        self._tasks.get_nowait()
                    )

                except queue.Empty:
                    break

                try:

                    reply.put_nowait(
                        "YouTube browser could not start: "
                        f"{type(exc).__name__}: "
                        f"{str(exc)[:160]}"
                    )

                except queue.Full:
                    pass

# =========================================================
# NEXA_YOUTUBE_CLOSE_V4
# Dedicated Playwright browser management
# =========================================================

def _open_youtube_app():
    """Open the installed YouTube app (Chrome/Edge app shortcut) if present."""
    import os

    if os.name != "nt":
        return False

    appdata = os.environ.get("APPDATA", "")
    candidates = [
        os.path.join(appdata, "Microsoft", "Windows", "Start Menu",
                     "Programs", folder, "YouTube.lnk")
        for folder in ("Chrome Apps", "Edge Apps", "")
    ]

    for path in candidates:
        if path and os.path.exists(path):
            try:
                os.startfile(path)
                return True
            except OSError:
                continue
    return False


def _nexa_youtube_open_v4(self):
    if _open_youtube_app():
        return "Opened the YouTube app."
    return self._invoke("open", timeout=35)


def _nexa_youtube_close_v4(self):

    worker = self._worker_thread

    if worker is None or not worker.is_alive():
        return (
            "No NEXA-controlled YouTube window is open. "
            "Older tabs in your regular browser were not changed."
        )

    result = self._invoke("close", timeout=20)

    # Wait for the browser worker to finish closing.
    worker.join(timeout=5)

    return result


YouTubeController.open = _nexa_youtube_open_v4
YouTubeController.close = _nexa_youtube_close_v4