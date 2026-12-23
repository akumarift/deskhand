"""Shared by the Linux and the Windows task set: counting what the model's server says, and counting wasted steps."""
import os

from deskhand.agent import differs
from deskhand.model import Client

ACTS = ("click", "drag", "scroll", "press", "type")


class Counting(Client):
    """Adds up what the server says about each answer."""
    def __init__(self, m): super().__init__(m); self.asks, self.tokens, self.ms = 0, 0, 0.0
    def ask(self, *a, **k):
        self.stats = {}
        r = super().ask(*a, **k)
        if os.environ.get("LOUD"): print("-----", "PICTURE" if a[2] else "no picture", "\n" + a[1][-int(os.environ["LOUD"]):], "\n>>>", r, flush=True)
        self.asks += 1; self.tokens += getattr(self, "stats", {}).get("predicted_n", 0); self.ms += getattr(self, "stats", {}).get("predicted_ms", 0.0)
        return r
    def tps(self): return round(self.tokens / (self.ms / 1000), 1) if self.ms else 0


class Watched:
    """A desktop that notes which actions left the screen as it was: "wasted" steps. It takes no pictures of its
    own; it compares the ones the agent takes anyway (one before an action, the next before the following one)."""
    def __init__(self, desk):
        self._d, self._last, self._open, self.acts, self.wasted = desk, None, None, 0, 0

    def __getattr__(self, name):
        return getattr(self._d, name)

    def capture(self, *a, **k):
        self._last = self._d.capture(*a, **k)
        return self._last

    def _close(self):
        if self._open is not None and self._last is not None and self._last is not self._open:
            self.wasted += not differs(self._open, self._last)
        self._open = None

    def _act(self, name, *a, **k):
        self._close()
        self._open, self.acts = self._last, self.acts + 1
        return getattr(self._d, name)(*a, **k)

    def click(self, *a, **k): return self._act("click", *a, **k)
    def drag(self, *a, **k): return self._act("drag", *a, **k)
    def scroll(self, *a, **k): return self._act("scroll", *a, **k)
    def press(self, *a, **k): return self._act("press", *a, **k)
    def type(self, *a, **k): return self._act("type", *a, **k)

    def controls(self):
        from deskhand.elements import open_controls
        c = open_controls(self._d)
        return _WatchedControls(c, self) if c is not None else None

    def finish(self):
        self._close()
        return self.wasted


class _WatchedControls:
    def __init__(self, c, watch): self._c, self._w = c, watch
    def __getattr__(self, name): return getattr(self._c, name)
    def __setattr__(self, name, value):
        if name in ("_c", "_w"): object.__setattr__(self, name, value)
        else: setattr(self._c, name, value)
    def do(self, number, how, text=""):
        if how in ("press", "set"):
            self._w._close(); self._w._open, self._w.acts = self._w._last, self._w.acts + 1
        return self._c.do(number, how, text)
