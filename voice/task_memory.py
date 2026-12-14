"""Short-lived, in-memory conversational context. No private data saved to disk."""
from dataclasses import dataclass

@dataclass
class TaskMemory:
    last_safe_command: str = ""
    last_song: str = ""
    last_site: str = ""
    pending_close: str = ""

    def remember(self, original: str, *, repeatable: bool = False):
        if repeatable:
            self.last_safe_command = original

    def confirm(self, text: str):
        """Return (handled, app_to_close, response) for a pending close."""
        if not self.pending_close:
            return False, "", ""
        t = ' '.join(text.lower().strip(' .!?').split())
        if t in {'yes', 'confirm', 'yes close it', 'yes close', 'confirm close', 'go ahead', 'do it'}:
            app = self.pending_close
            self.pending_close = ''
            return True, app, ''
        if t in {'no', 'cancel', 'never mind', 'dont', "don't", 'do not', 'no cancel'}:
            self.pending_close = ''
            return True, '', 'Okay, I will keep it open.'
        # An unrelated command cancels pending close; never surprise-close later.
        self.pending_close = ''
        return False, '', ''
