"""Conservative voice-command router for NEXA desktop automation.

Only known operations are executable; never executes an LLM-provided shell command.
Unrecognized text goes to the existing local AI as a normal question.
"""
from __future__ import annotations
import re
import time
from difflib import SequenceMatcher
from dataclasses import dataclass
from file_control import FileController
from windows_control import launch_app, launch_site, google_search, SITES
from radio_control import set_radio
from youtube_control import YouTubeController
from desktop_agent import screenshot, scroll, type_text, hotkey, close_window, click_named_button
from task_memory import TaskMemory


# --- Hindi/Hinglish and conservative speech-error recovery ---
# Only corrects known app/site names for an unmistakable OPEN request.
# Never guess filenames, data contents, shell commands or actions that destroy data.

ROMAN_HINDI = re.compile(
    r'\b(?:kholo|khol|kholna|kholdo|khol\s+do|kese|kaisa|tum|aap|karo|kardo|krdo|kar\s+do|bajao|chalao|suno|batao|'
    r'kaise|kya|kyun|mera|mere|mujhe|aaj|hai|hain|hoon|band\s+karo|band\s+kar\s+do|'
    r'banao|banana|dikhao|neeche|upar|dhoondo|dhundo|search\s+karo|haan|nahi)\b',
    re.I
)

APP_ALIASES = {
    'chrome': 'chrome', 'google chrome': 'chrome', 'क्रोम': 'chrome',
    'calculator': 'calculator', 'calc': 'calculator', 'कैलकुलेटर': 'calculator',
    'notepad': 'notepad', 'नोटपैड': 'notepad',
    'vs code': 'visual studio code', 'vscode': 'visual studio code',
    'visual studio code': 'visual studio code', 'वीएस कोड': 'visual studio code',
    'file explorer': 'file explorer', 'explorer': 'file explorer',
    'youtube': 'youtube', 'you tube': 'youtube', 'youtine': 'youtube',
    'youtune': 'youtube', 'u tube': 'youtube', 'you toob': 'youtube', 'यूट्यूब': 'youtube',
    'whatsapp': 'whatsapp', 'whats app': 'whatsapp', 'व्हाट्सएप': 'whatsapp',
    'gmail': 'gmail', 'google': 'google', 'जीमेल': 'gmail',
    'spotify': 'spotify', 'github': 'github',
    'downloads': 'downloads', 'documents': 'documents',
    'desktop': 'desktop', 'डेस्कटॉप': 'desktop', 'pictures': 'pictures',
}


def detect_language(text: str) -> str:
    return 'hi' if re.search(r'[\u0900-\u097f]', text) or ROMAN_HINDI.search(text) else 'en'


def known_app(raw: str) -> str | None:
    """Fuzzy-match only an allowlisted app name, with a high threshold."""
    raw = re.sub(r'\s+', ' ', raw.lower().strip(' ,!?.'))
    raw = re.sub(r'^(?:my|the|mera|mere)\s+', '', raw)
    if raw in APP_ALIASES:
        return APP_ALIASES[raw]
    if not raw or len(raw) < 4 or len(raw) > 30:
        return None
    ranked = sorted(
        ((SequenceMatcher(None, raw, name).ratio(), name) for name in APP_ALIASES),
        reverse=True
    )
    if ranked[0][0] >= 0.80 and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= 0.035):
        return APP_ALIASES[ranked[0][1]]
    return None


# Repair only confidently recognizable YouTube artists and requests.
# Do not fuzzy-correct file paths, messages, contacts or arbitrary titles.
NUSRAT_ALIASES = re.compile(
    r"\b(?:nusrat|nuzrat|nuzad|nusraad|nushrat|nusred)\s+"
    r"(?:fateh|fatah|fatehkh|fate)\s*"
    r"(?:(?:ali|alee)\s*)?"
    r"(?:khan|kaan|khaan|ligan|leegan|likhan|li\s*gan)?\b",
    re.I,
)


def repair_youtube_search(query: str) -> str:
    """Correct a few common voice-to-text errors ONLY in song searches."""
    text = query.strip(' ,.!?')
    text = NUSRAT_ALIASES.sub('Nusrat Fateh Ali Khan', text)
    text = re.sub(r'\b(?:qavali|qawali|qawalli|kawwali|kavaliya|kawaliya|qawaliya)\b',
                  'qawwali', text, flags=re.I)
    text = re.sub(r'\b(?:moth|mosht)\s+(?=viral|liked|viewed|popular)'
                  , 'most ', text, flags=re.I)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def normalize_speech_command(raw: str) -> str:
    """Translate common Hindi command shapes; leave unknown text for AI."""
    text = re.sub(r'\s+', ' ', raw).strip().rstrip('!?.')
    p = text.lower()
    if not text:
        return text

    # Natural spoken requests like "Please, can you open YouTube for me?"
    # were previously falling through to the AI chat instead of the action
    # router. Only resolve an explicit OPEN request for an allowlisted app/site.
    # Do not reinterpret questions, arbitrary file names, or risky actions.
    polite = p
    polite = re.sub(
        r'^(?:(?:hi|hey|hello)\s+)?(?:nexa|नेक्सा)[,\s]+',
        '', polite, flags=re.I,
    ).strip()
    polite = re.sub(r'^please[,\s]+', '', polite, flags=re.I).strip()
    natural_open = re.fullmatch(
        r'(?:(?:(?:can|could|would|will)\s+you\s+)(?:please\s+)?'
        r'|i\s+want\s+you\s+to\s+)?'
        r'(?:please\s+)?(?:open|launch|start)\s+'
        r'(?:(?:a|the|my)\s+)?'
        r'(?P<app>[\w -]{2,40}?)'
        r'(?:\s+for\s+me)?'
        r'(?:\s+on\s+my\s+computer)?'
        r'(?:\s+(?:please|right\s+now))?',
        polite, flags=re.I,
    )
    if natural_open:
        known = known_app(natural_open.group('app'))
        if known:
            return 'open ' + known

    p = re.sub(r'^(?:nexa|नेक्सा)[,\s]+', '', p).strip()
    p = re.sub(r'^(?:please|प्लीज|कृपया|zara|ज़रा)[,\s]+', '', p).strip()

    # ASR sometimes hears 'open' as 'upana' or 'opana'. In YouTube commands
    # only, repair the opening phrase; never apply this to filenames/apps.
    youtube_phrase = re.sub(r"[,;:]+", " ", p)
    youtube_phrase = re.sub(r"[,;:]+", " ", p)
    # Use an explicit match to avoid accidentally returning unrelated text.
    compound_music = re.fullmatch(
        r"(?:open|opne|upana|opana|upan|launch|start|go\s+to)\s+"
        r"(?:a\s+)?(?:you\s*tube|u\s*tube|youtine|youtune|"
        r"you\s*toob|यूट्यूब)\s+"
        r"(?:and|then|aur|और)\s+(?:please\s+)?"
        r"(?:play|put\s+on|bajao|chalao|बजाओ|चलाओ)"
        r"(?:\s+(.+))?",
        youtube_phrase, flags=re.I,
    )
    if compound_music:
        requested = (compound_music.group(1) or '').strip()
        if not requested or requested in {'this song', 'the song', 'song', 'music'}:
            return 'open youtube and play this song'
        return 'play ' + repair_youtube_search(requested)

    # A pure YouTube open request is safe even if 'open' was misheard.
    if re.fullmatch(
        r"(?:open|opne|upana|opana|upan)\s+(?:a\s+)?"
        r"(?:you\s*tube|u\s*tube|youtine|youtune|you\s*toob)",
        youtube_phrase, flags=re.I,
    ):
        return 'open youtube'

    # Fast normalization for compound YouTube requests, including spoken
    # variants from Whisper: "open YouTube and play Kesariya".
    # This is done BEFORE generic open/play rules to avoid opening a fake app
    # called "YouTube and play Kesariya".
    compound = re.fullmatch(
        r'(?:open|launch|start|go\s+to|show\s+me|ओपन\s+करो)\s+'
        r'(?:the\s+)?(?:you\s*tube|u\s*tube|youtine|youtune|you\s*toob|यूट्यूब)'
        r'\s+(?:and|then|aur|और|\&)\s*'
        r'(?:please\s+)?(?:play|put\s+on|bajao|chalao|बजाओ|चलाओ)'
        r'(?:\s+(.+))?', p, re.I
    )
    if compound:
        song = (compound.group(1) or '').strip()
        # When the user says 'this song', preserve the compound command so
        # the router can open YouTube and ask which song they mean.
        if not song or song.lower() in {'this song', 'the song', 'song', 'music', 'it'}:
            return 'open youtube and play this song'
        return 'play ' + song

    # Treat recognizer variants as the same safe website name.
    p = re.sub(r'\b(?:you\s+tube|u\s+tube)\b', 'youtube', p)

    # Hindi: "YouTube kholo aur Arijit Singh ka gaana bajao".
    compound_hi = re.fullmatch(
        r'(?:youtube|यूट्यूब)\s+(?:kholo|khol do|खोलो|खोल दो)'
        r'\s+(?:aur|और|and)\s+(.+?)'
        r'\s+(?:gaana|gana|song|गाना)?\s*'
        r'(?:bajao|chalao|play karo|बजाओ|चलाओ)', p, re.I
    )
    if compound_hi:
        song = re.sub(r'\s+(?:ka|ki|ke)\s*$', '', compound_hi.group(1).strip())
        return 'play ' + song

    if p in {'haan', 'हाँ', 'हां', 'ji haan', 'जी हाँ'}:
        return 'yes'
    if p in {'nahi', 'nahin', 'नहीं', 'ना', 'mat karo', 'मत करो'}:
        return 'no'

    # Open an app or site (safe operation).  Use app-only typo correction.
    match = re.fullmatch(
        r'(?:(?:mujhe|mere|मुझे|मेरा|मेरे)\s+)?(.+?)\s+'
        r'(?:kholo|kholdo|khol do|open karo|open kar do|kholna|khol|खोलो|खोल दो|खोलना|ओपन करो)(?:\s+(?:na|please|ज़रा))?',
        p, re.I
    )
    if not match:
        match = re.fullmatch(r'(?:खोलो|खोल दो|ओपन करो|open|ओपन)\s+(.+)', p, re.I)
    if match:
        name = match.group(1).strip()
        result = known_app(name)
        if result:
            return 'open ' + result
        # No guessing unusual app names or accidentally invoking a shell.
        return 'open ' + name if re.fullmatch(r'[\w\s-]{2,40}', name) else text

    # Common English speech-to-text typo: app names ONLY after explicit 'open'.
    match = re.fullmatch(r'(?:open|launch|start)\s+([\w\s-]{3,40})', p)
    if match:
        name = known_app(match.group(1))
        if name:
            return 'open ' + name

    # Hindi close always retains original target and the existing confirmation.
    match = re.fullmatch(r'(.+?)\s+(?:band karo|band kar do|बंद करो|बंद कर दो)', p)
    if match:
        name = known_app(match.group(1))
        if name:
            return 'close ' + name
        return text

    # Correct artist name for direct music searches only.
    match = re.fullmatch(r'(?:please\s+)?(?:play|put on)\s+(.+)', p, re.I)
    if match:
        repaired = repair_youtube_search(match.group(1))
        return 'play ' + repaired

    # Music commands. Keep the actual song name unchanged.
    match = re.fullmatch(r'(?:youtube\s+(?:par|pe|पर)\s+)?(.+?)\s+'
                         r'(?:gana|gaana|song|गाना|गाने)?\s*'
                         r'(?:bajao|chalao|play karo|play kar do|बजाओ|चलाओ)', p)
    if match:
        song = match.group(1).strip()
        # "Arijit Singh ka gana bajao" means play Arijit Singh, not
        # an artist literally named "Arijit Singh ka".
        song = re.sub(r'\s+(?:ka|ki|ke)\s*$', '', song)
        song = re.sub(r'\s+(?:gana|gaana|song|गाना|गाने)\s*$', '', song)
        if song and len(song) > 2:
            return 'play ' + song
    match = re.fullmatch(r'(?:youtube\s+(?:par|pe|पर)\s+)?(?:play|बजाओ|चलाओ)\s+(.+)', p)
    if match:
        return 'play ' + match.group(1)

    # "play this song" without a known song is a question, not a search for
    # a video literally called "this song". It will be handled in the router.
    if p in {'play', 'play song', 'play music', 'play this song', 'play the song',
             'play this video', 'play youtube song', 'gaana bajao', 'gana bajao',
             'ye gaana bajao', 'yeh gaana bajao'}:
        return 'play song'

    if p in {'gana roko', 'gaana roko', 'song roko', 'gana band karo', 'गाना रोको', 'गाना बंद करो'}:
        return 'pause song'
    if p in {'gana chalao', 'gaana chalao', 'गाना चलाओ', 'song resume karo'}:
        return 'resume song'
    if p in {'agla gana', 'agla gaana', 'अगला गाना', 'next gana'}:
        return 'next song'
    if p in {'awaz badhao', 'awaaz badhao', 'volume badhao', 'आवाज़ बढ़ाओ'}:
        return 'volume up'
    if p in {'awaz kam karo', 'volume kam karo', 'आवाज़ कम करो'}:
        return 'volume down'
    if p in {'screenshot lo', 'स्क्रीनशॉट लो', 'screenshot lena', 'screen shot lo'}:
        return 'take a screenshot'
    if p in {'neeche scroll karo', 'scroll neeche', 'नीचे स्क्रॉल करो'}:
        return 'scroll down'
    if p in {'upar scroll karo', 'scroll upar', 'ऊपर स्क्रॉल करो'}:
        return 'scroll up'

    # Folder creation: explicit name required; do not guess names.
    match = re.fullmatch(r'(?:mere\s+)?(?:desktop|डेस्कटॉप)\s+(?:par|pe|पर)\s+'
                         r'(.+?)\s+(?:naam\s+(?:ka|se)|नाम\s+का|named)\s+'
                         r'(?:folder|फ़ोल्डर|फोल्डर)\s+(?:banao|bana do|बनाओ|बना दो)', p)
    if match:
        return f'create folder named {match.group(1).strip()} on desktop'

    return text


def localize_success(original: str, canonical: str, message: str, lang: str) -> str:
    """Translate only verified action-result categories, not fabricated successes."""
    if lang != 'hi' or not message:
        return message
    lower = message.lower()
    if 'which song' in lower:
        return 'Kaunsa gaana bajana hai? Gaane ka naam batao.'
    if any(err in lower for err in ('could not', "couldn't", 'failed', 'error',
                                     'denied', 'not found', 'cannot', 'unable',
                                     'already exists', 'opened search results')):
        return 'Ye kaam poora nahi ho paya. ' + message
    if canonical.startswith('close ') or 'confirm' in lower or 'unsaved' in lower:
        return 'Band karne se pehle confirm karo, haan ya nahi. ' + message
    if canonical.startswith('open ') and re.search(r'\b(opening|opened|launching|launched|started|starting)\b', lower):
        return 'Khol diya.'
    if canonical.startswith('pause song'):
        return 'Gaana pause kar diya.'
    if canonical.startswith('resume song'):
        return 'Gaana phir chala diya.'
    if canonical.startswith('play '):
        # Preserve the result. A search page is not a verified playback.
        return 'YouTube par: ' + message
    if canonical.startswith('scroll '):
        return 'Scroll kar diya.'
    if canonical == 'volume up':
        return 'Awaaz badha di.'
    if canonical == 'volume down':
        return 'Awaaz kam kar di.'
    if canonical == 'take a screenshot':
        return 'Screenshot le liya.'
    if canonical.startswith('create folder') or canonical.startswith('create file'):
        return 'Bana diya.'
    return message

@dataclass
class ActionResult:
    handled: bool
    message: str = ''

NUMBER_WORDS = {'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,
                'seven':7,'eight':8,'nine':9,'ten':10}
MAX_REPEATS = 5


def count_int(raw):
    raw = raw.strip().lower()
    try:
        return int(raw) if raw.isdigit() else NUMBER_WORDS.get(raw)
    except ValueError:
        return None


def split_location(value: str):
    value = value.strip()
    match = re.search(r'\s+(?:on|in|inside)\s+(.+)$', value, re.I)
    if match:
        return value[:match.start()].strip().strip('"\''), match.group(1).strip()
    return value.strip().strip('"\''), None


def _make_project_on_drive(self, name: str, drive: str) -> str:
    from pathlib import Path

    root = Path(f"{drive}:\\")
    if not root.exists():
        return f"Drive {drive} is not connected, so I could not make the project."
    try:
        return self.files.create_project_at(name, root, label=f"{drive} drive")
    except ValueError as exc:
        return str(exc)


class ActionRouter:
    _make_project_on_drive = _make_project_on_drive

    def __init__(self):
        self.files = FileController()
        self.youtube = YouTubeController()
        self.memory = TaskMemory()
        self.awaiting_song = False
        self.pending_project = None  # project name waiting for a drive choice

    def execute(self, phrase: str, language: str | None = None) -> ActionResult:
        original = phrase
        phrase = normalize_speech_command(phrase)
        lang = language if language in {'en', 'hi'} else detect_language(original)
        if self.awaiting_song:
            self.awaiting_song = False
            answer = original.strip(' .?!')
            # A short reply is interpreted as a song title. An explicit
            # unrelated command instead runs through the normal action router.
            if (2 <= len(answer) <= 90 and not re.match(
                    r'^(?:open|close|create|rename|delete|stop|pause|scroll|'
                    r'what|who|where|how|why|exit|quit|band\s+karo|खोलो)\b',
                    answer, re.I)):
                answer = re.sub(r'^(?:play\s+|the\s+song\s+)', '', answer, flags=re.I).strip()
                if answer.lower() not in {'this song','the song','song','music','it'}:
                    return self.execute('play ' + answer, language=lang)
        phrase = re.sub(r'\s+', ' ', phrase).strip().rstrip('!?')
        if not phrase:
            return ActionResult(False)
        try:
            result = self._execute(phrase)
            if result.handled:
                result.message = localize_success(original, phrase, result.message, lang)
            return result
        except (OSError, ValueError, PermissionError, RuntimeError) as exc:
            print('[ACTION ERROR]', type(exc).__name__, str(exc), flush=True)
            return ActionResult(True, str(exc))
        except Exception as exc:
            print('[ACTION ERROR]', repr(exc), flush=True)
            return ActionResult(True, f'Could not perform the action ({type(exc).__name__}). See NEXA log.')

    def _execute(self, phrase: str) -> ActionResult:
        p = phrase.strip().rstrip('. ').lower()
        # A pending close must be explicitly confirmed; unrelated instructions cancel it.
        handled, name, response = self.memory.confirm(phrase)
        if handled:
            return ActionResult(True, close_window(name) if name else response)

        # Repeating a previous allowlisted action, not arbitrary AI/shell output.
        match = re.fullmatch(r'(?:do (?:that|it)|repeat (?:that|the last action)|again)(?:\s+(?:(\d+|one|two|three|four|five)\s+(?:more\s+)?times?))?', p)
        if match:
            previous = self.memory.last_safe_command
            if not previous:
                return ActionResult(True, 'There is no safe previous action to repeat.')
            n = count_int(match.group(1)) if match.group(1) else 1
            return self._repeat(previous, n)

        # Multi-folder request: 'create 3 folders named Website on desktop'.
        match = re.fullmatch(r'(?:please\s+)?(?:create|make)\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+folders?(?:\s+(?:named|called)\s+(.+))?', phrase, re.I)
        if match:
            n = count_int(match.group(1))
            if not n or n > 10:
                return ActionResult(True, 'I can create up to ten folders in one request.')
            base, location = split_location(match.group(2) or 'New Folder')
            if not base:
                return ActionResult(True, 'Tell me the folder name.')
            notes = [self.files.create_folder(f'{base} {i}', location) for i in range(1, n+1)]
            return ActionResult(True, f'Created {len(notes)} folders: {base} 1 through {base} {n}.')

        # 'open Chrome three times'; strictly bounded to avoid uncontrolled launches.
        match = re.fullmatch(r'(.+?)\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+times?', phrase, re.I)
        if match and re.match(r'^(?:please\s+)?(?:open|launch|start)\b', match.group(1), re.I):
            n = count_int(match.group(2))
            return self._repeat(match.group(1), n)

        outcome = self._one(phrase)
        if outcome.handled:
            # Do not remember risky changes or click/type/close operations as repeatable.
            if re.match(r'^(?:please\s+)?(?:open|launch|start|go to|go on|search|google|play|scroll|take a screenshot)\b', p):
                self.memory.remember(phrase, repeatable=True)
            else:
                self.memory.last_safe_command = ''  # Avoid repeating an older unrelated task.
        return outcome

    def _repeat(self, cmd: str, n: int | None) -> ActionResult:
        if not n or n < 1 or n > MAX_REPEATS:
            return ActionResult(True, f'For safety, request between 1 and {MAX_REPEATS} repetitions.')
        # Restrict repeats to operations with no file changes or forced exits.
        if not re.match(r'^(?:please\s+)?(?:open|launch|start|go to|go on|scroll|search|google|play|take a screenshot)\b', cmd, re.I):
            return ActionResult(True, 'I can only repeat safe opening, browsing, scrolling or music commands.')
        replies = []
        for i in range(n):
            result = self._one(cmd)
            if not result.handled:
                return ActionResult(False)
            replies.append(result.message)
            # Stop if an action reported a failure; avoid many browser windows.
            if 'could not' in result.message.lower() or "couldn't" in result.message.lower():
                break
        if n == 1:
            return ActionResult(True, replies[0])
        return ActionResult(True, f'Ran the request {len(replies)} times. {replies[-1]}')

    def _one(self, phrase: str) -> ActionResult:
        p = phrase.strip().rstrip('.!?').lower()
        phrase = phrase.strip().rstrip('.!?')
        # Confirmation required for closing programs with possible unsaved work.
        match = re.fullmatch(r'(?:please\s+)?(?:close|quit|exit)\s+(.+)', phrase, re.I)
        if match and p not in {'close tab', 'close this tab'}:
            name = match.group(1).strip()
            if name.lower() in {'nexa', 'the assistant'}:
                return ActionResult(False)
            if len(name) > 55 or any(c in name for c in '\\/:;|&'):
                return ActionResult(True, 'Please give the name of the app to close.')
            # YouTube has no unsaved work, so close it straight away.
            if name.lower().strip() in {'youtube', 'you tube', 'youtube app'}:
                return ActionResult(True, close_window(name))
            self.memory.pending_close = name
            return ActionResult(True, f'Close {name}? Please say yes to confirm or no to cancel. Unsaved changes may need your attention.')

        # "take a screenshot", "take ss", "take full screen ss", "screenshot" and similar.
        shot = r'(?:screenshot|screen\s?shot|ss|s\s+s)'
        if (re.fullmatch(rf'(?:please\s+)?(?:take|capture|make)\s+(?:a\s+|the\s+|full\s+(?:screen\s+)?)*{shot}(?:\s+please)?', p)
                or re.fullmatch(r'(?:please\s+)?(?:full\s+)?screenshot', p)):
            return ActionResult(True, screenshot())

        # Wi-Fi / Bluetooth on or off: "turn on wifi", "switch off bluetooth".
        radio_words = r'(wi[\s-]?fi|why\s?fi|wy\s?fi|wireless|bl[a-z]*\s?to+th?)'
        # Speech recognition often drops "turn", hears "off" as "of", and mangles
        # "Bluetooth" (for example "blurtooth"), so the lead word is optional.
        radio_lead = r'(?:please\s+)?(?:(?:turn|switch|put|set)\s+)?'
        radio = (re.fullmatch(rf'{radio_lead}(on|off|of)\s+(?:the\s+)?{radio_words}', p)
                 or re.fullmatch(rf'{radio_lead}(?:the\s+)?{radio_words}\s+(on|off|of)', p))
        if radio:
            state = next(g for g in radio.groups() if g in ('on', 'off', 'of'))
            state = 'off' if state == 'of' else state
            word = next(g for g in radio.groups() if g and g not in ('on', 'off', 'of'))
            kind = 'bluetooth' if word.startswith('bl') else 'wifi'
            return _radio_command(self, kind, state == 'on')

        # A bare "on" or "off" applies to the radio the user talked about last.
        bare = re.fullmatch(r'(?:please\s+)?(on|off|of)', p)
        if bare:
            state = 'off' if bare.group(1) == 'of' else bare.group(1)
            last = getattr(self, 'last_radio', None)
            if last and time.monotonic() - last[1] <= RADIO_CONTEXT_SECONDS:
                return _radio_command(self, last[0], state == 'on')
            # No recent radio command: Bluetooth is the default.
            return _radio_command(self, 'bluetooth', state == 'on')

        match = re.fullmatch(r'(?:please\s+)?scroll\s+(up|down)(?:\s+(\d+|one|two|three|four|five)\s+times?)?', phrase, re.I)
        if match:
            n = count_int(match.group(2)) if match.group(2) else 1
            if not n or n > MAX_REPEATS:
                return ActionResult(True, 'You can scroll up to five times per command.')
            return ActionResult(True, scroll(match.group(1).lower(), steps=4*n))

        match = re.fullmatch(r'(?:please\s+)?type\s+(.+)', phrase, re.I)
        if match:
            return ActionResult(True, type_text(match.group(1)))

        match = re.fullmatch(r'(?:please\s+)?click\s+(?:the\s+)?(.+?)\s+button', phrase, re.I)
        if match:
            return ActionResult(True, click_named_button(match.group(1)))

        shortcuts = {
            'copy': 'copy', 'paste': 'paste', 'select all': 'select all',
            'open new tab': 'new tab', 'new tab': 'new tab',
            'close tab': 'close tab', 'close this tab': 'close tab',
            'next tab': 'next tab', 'previous tab': 'previous tab',
            'refresh': 'refresh', 'refresh page': 'refresh',
            'go back': 'back', 'back': 'back', 'go forward': 'forward',
            'volume up': 'volume up', 'increase volume': 'volume up',
            'volume down': 'volume down', 'decrease volume': 'volume down',
            'mute': 'mute', 'unmute': 'mute',
        }
        if p in shortcuts:
            return ActionResult(True, hotkey(shortcuts[p]))

        # YouTube context - pause/resume/skip first, to avoid interpreting as new songs.
        if p in {'pause song', 'pause music', 'pause youtube', 'pause video', 'pause the song',
                 'stop song', 'stop the song', 'stop music', 'stop youtube', 'stop video'}:
            return ActionResult(True, self.youtube.pause())
        if p in {'resume song', 'resume music', 'resume youtube', 'resume video',
                 'continue song', 'continue music', 'play again', 'resume playback'}:
            return ActionResult(True, self.youtube.resume())
        if p in {'next song', 'next video', 'skip song', 'skip video', 'play next song', 'play next video'}:
            return ActionResult(True, self.youtube.next_video())
        if p in {'play first song', 'play first result', 'play first video', 'play the first song', 'play the first video'}:
            return ActionResult(True, self.youtube.play('first result'))

        # Gmail: read-only list of recent emails ("show my emails", "check my gmail").
        mail_word = re.search(r'\b(gmail|e-?mails?|mails?|inbox|messages?)\b', p)
        if (mail_word
                and re.search(r'\b(show|check|read|list|get|tell|what|any|new|all)\b', p)
                and not re.search(r'\b(open|play|close|search|send|delete|reply)\b', p)):
            from gmail_reader import GmailError, recent_emails, summarize_for_chat
            recent = re.search(r'\b24\s*(?:hrs?|hours?)\b|\btoday\b|\blast\s+day\b|\bpast\s+day\b', p)
            try:
                emails = recent_emails(
                    10 if recent else 5,
                    unread_only='unread' in p,
                    query='newer_than:1d' if recent else '',
                )
                return ActionResult(True, summarize_for_chat(emails))
            except GmailError as exc:
                return ActionResult(True, str(exc))
            except Exception as exc:  # network or API problems should not crash NEXA
                return ActionResult(True, f'I could not check Gmail right now ({type(exc).__name__}).')

        # Project creation: folder with frontend/ and backend/ starter files.
        match = None
        if not re.search(r'\bempty\b', phrase, re.I):
            match = re.fullmatch(r'(?:please\s+)?(?:create|make|build)\s+(?:(?:a|an|new|my)\s+)?(?:(?:website|web\s*site|web\s*app|project|app)(?:\s+(?:folder|project))?|folder|directory)\s+(?:(?:named|called)\s+)?(.+)', phrase, re.I)
        if match:
            name, location = split_location(match.group(1))
            if location is None:
                self.pending_project = name
                return ActionResult(True, 'Which drive should I make it on? Say 1 for D drive, or 2 for E drive.')
            return ActionResult(True, self.files.create_project(name, location))

        # Folder creation.
        match = re.fullmatch(r'(?:please\s+)?(?:create|make)\s+(?:(?:a|new)\s+)?(?:folder|directory)\s+(?:(?:named|called)\s+)?(.+)', phrase, re.I)
        if match:
            name, location = split_location(match.group(1))
            return ActionResult(True, self.files.create_folder(name, location))

        # Creating a file requires explicit 'file' or an extension.
        match = re.fullmatch(r'(?:please\s+)?(?:create|make)\s+(?:(?:a|new)\s+)?(?:file\s+)?(?:named\s+|called\s+)?(.+)', phrase, re.I)
        if match and not re.match(r'(?:please\s+)?(?:create|make)\s+(?:(?:a|new)\s+)?(?:folder|directory)\b', phrase, re.I):
            name, location = split_location(match.group(1))
            if re.fullmatch(r'[^/\\]+\.[A-Za-z0-9]{1,8}', name):
                return ActionResult(True, self.files.create_file(name, location))

        match = re.fullmatch(r'(write|append)\s+(.+?)\s+(?:inside|into|to)\s+([\w .-]+\.[a-zA-Z0-9]{1,8})(?:\s+in\s+(.+))?', phrase, re.I)
        if match:
            verb, content, filename, location = match.groups()
            return ActionResult(True, self.files.write_text(content, filename.strip(), location, append=(verb.lower() == 'append')))

        match = re.fullmatch(r'rename\s+(?:folder\s+)?(.+?)\s+to\s+(.+?)(?:\s+on\s+(?:my\s+)?(desktop|documents|downloads|workspace))?', phrase, re.I)
        if match:
            old, new, location = match.groups()
            # Renaming can break working projects: request precise source/destination.
            return ActionResult(True, self.files.rename_folder(old, new, location))

        # A bare "play this song" has no song identity unless a prior
        # search or playback provided context. Never guess the title.
        if p in {'play', 'play song', 'play music', 'play this song',
                 'play the song', 'play this video', 'play youtube song'}:
            previous = (getattr(self.youtube, 'last_search', '') or
                        getattr(self.memory, 'last_song', '') or '')
            if previous and previous.lower() not in {'this song', 'song', 'the song'}:
                return ActionResult(True, self.youtube.play(previous))
            self.awaiting_song = True
            return ActionResult(True, 'Which song do you want me to play?')

        # Handle "open YouTube and play NAME" from natural speech even if
        # command normalization was bypassed.
        compound = re.fullmatch(
            r'(?:open|launch|start|go to)\s+(?:youtube|you tube)'
            r'\s+(?:and|then)\s+play(?:\s+(.+))?', p, re.I)
        if compound:
            title = (compound.group(1) or '').strip()
            if not title or title in {'this song','the song','song','music'}:
                previous = (getattr(self.youtube, 'last_search', '') or
                            getattr(self.memory, 'last_song', '') or '')
                if previous and previous.lower() not in {'this song', 'the song', 'song'}:
                    return ActionResult(True, self.youtube.play(previous))
                self.awaiting_song = True
                launch_site('youtube')
                return ActionResult(True, 'YouTube is open. Which song should I play?')
            self.memory.last_song = title
            return ActionResult(True, self.youtube.play(title))

        # Play songs by explicit names (and allow 'go on YouTube and play ...').
        match = re.search(r'\b(?:play|put on)\s+(.+)$', phrase, re.I)
        if match and (p.startswith(('play ', 'please play ', 'put on ')) or 'youtube' in p):
            song = re.sub(r'\s+(?:on|in)\s+youtube\s*$', '', match.group(1), flags=re.I)
            song = re.sub(r'^(?:the\s+)?song\s+', '', song, flags=re.I).strip()
            if not song or song.lower() in {'this song','the song','song','music','it','this video'}:
                previous = (getattr(self.youtube, 'last_search', '') or
                            getattr(self.memory, 'last_song', '') or '')
                if previous and previous.lower() not in {'this song', 'the song', 'song'}:
                    song = previous
                else:
                    self.awaiting_song = True
                    return ActionResult(True, 'Which song do you want me to play?')
            self.memory.last_song = song
            return ActionResult(True, self.youtube.play(song))

        match = re.fullmatch(r'(?:search\s+)?youtube\s+(?:for\s+)?(.+)', phrase, re.I)
        if not match:
            match = re.fullmatch(r'(?:search|find|look up)\s+(?:on\s+)?youtube\s+(?:for\s+)?(.+)', phrase, re.I)
        if match:
            return ActionResult(True, self.youtube.search(match.group(1)))
        match = re.fullmatch(r'(?:search|google|look up)\s+(?:(?:on\s+)?google\s+)?(?:for\s+)?(.+)', phrase, re.I)
        if match:
            return ActionResult(True, google_search(match.group(1)))

        match = re.fullmatch(r'(?:(?:please\s+)?(?:open|launch|start|go to|go on|take me to|show me)\s+)(.+)', phrase, re.I)
        if match:
            thing = re.sub(r'^(?:the\s+|my\s+)', '', match.group(1), flags=re.I).strip()
            key = thing.lower()
            if key in {'this app', 'that app', 'an app', 'an application', 'a folder', 'a website'}:
                return ActionResult(True, 'Which app, folder, or website do you want to open?')
            if key in {'desktop','documents','downloads','pictures','music','videos','workspace'} or key.endswith(' folder'):
                return ActionResult(True, self.files.open_folder(key))
            if key in SITES or key.replace(' ', '') in SITES:
                self.memory.last_site = key
                return ActionResult(True, launch_site(key))
            if key in {'whatsapp', 'spotify'}:
                return ActionResult(True, launch_app(thing))
            # Never interpret dictated characters as a shell command or arbitrary URL.
            if any(ch in thing for ch in ('/', '\\', ':', '&', '|', ';', '\n')):
                return ActionResult(True, 'Please give an app name or one of the supported websites.')
            return ActionResult(True, launch_app(thing))
        return ActionResult(False)



# NEXA_FEATURE02_AUTOMATION_V1
# Preserve all existing ActionRouter features.

from nexa_app_features import feature02 as _nexa_feature02

_nexa_original_execute = ActionRouter.execute


def _answer_pending_project(self, phrase):
    """Answer to 'Which drive should I make the project on?'.

    Returns an ActionResult when the answer was used, or None when the
    pending project was cancelled and the phrase should run normally.
    """
    name, self.pending_project = self.pending_project, None
    drive = {'1': 'D', 'one': 'D', 'd': 'D', 'drive d': 'D', 'd drive': 'D',
             '2': 'E', 'two': 'E', 'e': 'E', 'drive e': 'E', 'e drive': 'E'}.get(
        phrase.strip().rstrip('. ').lower())
    if drive:
        return ActionResult(True, self._make_project_on_drive(name, drive))
    return None


RADIO_YES = {'yes', 'yeah', 'yep', 'yup', 'ok', 'okay', 'sure', 'confirm',
             'do it', 'go ahead', 'haan', 'ha', 'kar do'}
RADIO_NO = {'no', 'nope', 'cancel', 'nahi', 'dont', "don't", 'do not', 'keep it on'}
RADIO_CONFIRM_SECONDS = 30
RADIO_CONTEXT_SECONDS = 600


def _radio_command(self, kind, on):
    """Turn Wi-Fi or Bluetooth on or off; Wi-Fi off asks for a yes first."""
    self.last_radio = (kind, time.monotonic())
    if kind == 'wifi' and not on:
        self.pending_radio_off = time.monotonic()
        return ActionResult(True, 'Turn off Wi-Fi? This will cut the internet. Say yes to confirm or no to cancel.')
    return ActionResult(True, set_radio(kind, on))


def _answer_pending_radio(self, phrase):
    """Answer to 'Turn off Wi-Fi?'. Returns an ActionResult, or None to run the phrase normally."""
    started, self.pending_radio_off = self.pending_radio_off, None
    if time.monotonic() - started > RADIO_CONFIRM_SECONDS:
        return None
    answer = re.sub(r"[^a-z' ]", '', phrase.lower()).strip()
    if answer in RADIO_YES:
        self.last_radio = ('wifi', time.monotonic())
        return ActionResult(True, set_radio('wifi', False))
    if answer in RADIO_NO:
        return ActionResult(True, 'Okay, Wi-Fi stays on.')
    return None


def _nexa_extended_execute(self, phrase, *args, **kwargs):
    if getattr(self, 'pending_radio_off', None):
        answered = _answer_pending_radio(self, phrase)
        if answered is not None:
            return answered
    if getattr(self, 'pending_project', None):
        answered = _answer_pending_project(self, phrase)
        if answered is not None:
            return answered
    try:
        result = _nexa_feature02(self, phrase)

        if result is not None:
            return ActionResult(True, result)

    except Exception as exc:
        return ActionResult(
            True,
            "Advanced application action failed: "
            + type(exc).__name__
            + ": "
            + str(exc)
        )

    return _nexa_original_execute(
        self,
        phrase,
        *args,
        **kwargs
    )


ActionRouter.execute = _nexa_extended_execute