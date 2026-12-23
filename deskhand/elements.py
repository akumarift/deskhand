"""The controls of the window in front, as a numbered list a model can pick from ("click 14").

On Linux they come from the accessibility service through a small helper under the system's Python (_atspi.py);
the window manager says which window is in front and where it is. Wayland and desktops without the service
simply have no list, and the screen agent falls back to the picture."""
import json
import os
import re
import select
import shutil
import subprocess
import threading
import time
from pathlib import Path

SYSTEM_PYTHON = "/usr/bin/python3"
TERMINAL = re.compile(r"terminal|konsole|xterm|kitty|alacritty|wezterm|tilix|terminator|foot\b|urxvt|ptyxis|ghostty", re.I)


def render(items, limit=160) -> str:
    """The list as the model reads it: one short line per control."""
    lines = []
    for it in items[:limit]:
        line = f'{it["id"]} {it["kind"]}'
        if it.get("name"):
            line += f' "{it["name"]}"'
        elif it.get("hint"):
            line += f' ({it["hint"]})'
        if it.get("value"):
            line += f' = "{it["value"][:200]}"'
        flags = [f for f in it.get("flags", ()) if f != "focused" or it["kind"] == "field"]
        if flags:
            line += f' [{", ".join(flags)}]'
        lines.append(line)
    if len(items) > limit:
        lines.append(f"(and {len(items) - limit} more that are not listed)")
    return "\n".join(lines)


def centre(item):
    b = item.get("box")
    return (round(b[0] + b[2] / 2), round(b[1] + b[3] / 2)) if b else None


class XWindows:
    """What the window manager knows: the open windows, which is in front, and where they are (X11)."""

    def __init__(self):
        from Xlib import X, display, protocol
        self.X, self.protocol, self.d = X, protocol, display.Display()
        self.root = self.d.screen().root
        self._lock = threading.Lock()

    def _prop(self, w, name):
        p = w.get_full_property(self.d.intern_atom(name), self.X.AnyPropertyType)
        return p.value if p else None

    def all(self):
        out = []
        with self._lock:
            try:
                ids = list(self._prop(self.root, "_NET_CLIENT_LIST_STACKING") or self._prop(self.root, "_NET_CLIENT_LIST") or [])
                front = (self._prop(self.root, "_NET_ACTIVE_WINDOW") or [0])[0]
                now = (self._prop(self.root, "_NET_CURRENT_DESKTOP") or [0])[0]
            except Exception:
                return out
            for i in ids:
                try:
                    w = self.d.create_resource_object("window", i)
                    name = self._prop(w, "_NET_WM_NAME")
                    title = name.decode("utf-8", "replace") if isinstance(name, bytes) else (w.get_wm_name() or "")
                    g = w.get_geometry()
                    at = w.translate_coords(self.root, 0, 0)
                    x, y, wd, ht = -at.x, -at.y, g.width, g.height
                    ext = self._prop(w, "_GTK_FRAME_EXTENTS")          # shadows drawn by the program itself
                    if ext is not None and len(ext) == 4:
                        x, y, wd, ht = x + ext[0], y + ext[2], wd - ext[0] - ext[1], ht - ext[2] - ext[3]
                    pid = self._prop(w, "_NET_WM_PID")
                    cls = " ".join(w.get_wm_class() or ())
                    state = list(self._prop(w, "_NET_WM_STATE") or [])
                    here = self._prop(w, "_NET_WM_DESKTOP")
                    out.append({"id": i, "title": title, "x": x, "y": y, "w": wd, "h": ht, "cls": cls,
                                "shown": self.d.intern_atom("_NET_WM_STATE_HIDDEN") not in state
                                and (here is None or not len(here) or here[0] in (now, 0xFFFFFFFF)),
                                "pid": int(pid[0]) if pid is not None and len(pid) else 0, "active": i == front})
                except Exception:
                    continue
        return out

    def at(self, x, y):
        """The topmost window that is on show at this point of the screen, or None."""
        for w in reversed(self.all()):               # the list is in stacking order, lowest first
            if w.get("shown") and w["x"] <= x < w["x"] + w["w"] and w["y"] <= y < w["y"] + w["h"]:
                return w
        return None

    def raise_(self, win_id):
        with self._lock:
            w = self.d.create_resource_object("window", win_id)
            ev = self.protocol.event.ClientMessage(window=w, client_type=self.d.intern_atom("_NET_ACTIVE_WINDOW"),
                                                   data=(32, [2, self.X.CurrentTime, 0, 0, 0]))
            self.root.send_event(ev, event_mask=self.X.SubstructureRedirectMask | self.X.SubstructureNotifyMask)
            self.d.flush()


class Controls:
    """Linux, X11. `look()` gives the list; `do()` works one control through the accessibility service."""

    def __init__(self, offset=(0, 0), size=None):
        self.offset, self.size = offset, size
        self._p, self._lock, self._wins = None, threading.Lock(), None
        self.windows = []
        self.no_terminals = False        # with commands switched off, terminal windows are not offered either

    @staticmethod
    def available() -> bool:
        return bool(os.environ.get("DISPLAY")) and not os.environ.get("WAYLAND_DISPLAY") and os.path.exists(SYSTEM_PYTHON)

    def _helper(self):
        if self._p is None or self._p.poll() is not None:
            self._p = subprocess.Popen([SYSTEM_PYTHON, "-I", str(Path(__file__).with_name("_atspi.py"))],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       text=True, bufsize=1)
        return self._p

    def _ask(self, req, limit=6.0):
        with self._lock:
            try:
                p = self._helper()
                p.stdin.write(json.dumps(req) + "\n")
                p.stdin.flush()
                if not select.select([p.stdout], [], [], limit)[0]:
                    raise TimeoutError
                line = p.stdout.readline()
                if not line:
                    raise EOFError
                self._late = False
                return json.loads(line)
            except Exception as e:
                self._late = isinstance(e, TimeoutError)     # asked, but no answer in time (not: could not be asked)
                self.close()
                return None

    def close(self):
        p, self._p = self._p, None
        if p:
            try:
                p.stdin.close()                  # it ends by itself and puts the accessibility switch back
                p.wait(2)
            except Exception:
                try:
                    p.kill()
                except OSError:
                    pass

    def _windows(self):
        """The open windows, lowest first. Deskhand's own windows are left out; if one of them is in front
        (the owner just pressed Allow), the program window under it counts as the one in front."""
        self._wins = self._wins or XWindows()
        wins = [w for w in self._wins.all() if w["title"]]
        wins = [w for w in wins if "deskhand" not in w["cls"].lower() and not w["title"].startswith("Desktop Icons")
                and not (self.no_terminals and TERMINAL.search(w["cls"]))]
        # the window that really has the keyboard is one that is not offered (Deskhand's own, a terminal):
        self.own_front = not any(w["active"] for w in wins)
        if wins and self.own_front:
            wins[-1]["active"] = True
        self.windows = wins
        return wins

    def look(self):
        """{"title", "items", "others"}, or None where the desktop gives no list."""
        try:
            wins = self._windows()
        except Exception:
            return None
        r = self._ask({"do": "list", "windows": wins})
        if not r or "items" not in r:
            return None
        ox, oy = self.offset
        items = []
        for it in r["items"]:
            b = it.get("box")
            if b:
                b = [b[0] - ox, b[1] - oy, b[2], b[3]]
                cx, cy = b[0] + b[2] / 2, b[1] + b[3] / 2
                if self.size and not (0 <= cx < self.size[0] and 0 <= cy < self.size[1]):
                    b = None
            items.append({**it, "box": b})
        front = next((w for w in wins if w["active"]), None)
        return {"title": r.get("title") or (front or {}).get("title", ""), "items": items,
                "others": [w["title"] for w in wins if not w["active"]], "win": (front or {}).get("id", 0)}

    def refocus(self):
        """Before typing: if one of Deskhand's own windows has the keyboard, give it back to the program."""
        try:
            wins = self._windows()
        except Exception:
            return
        front = next((w for w in wins if w["active"]), None)
        if self.own_front and front:
            self._wins.raise_(front["id"])
            time.sleep(0.3)

    def keyboard(self):
        """The window that really has the keyboard right now: {"title", "terminal", "own"}, or None if unknown."""
        try:
            self._wins = self._wins or XWindows()
            w = next((w for w in self._wins.all() if w["active"]), None)
        except Exception:
            return None
        if w is None:
            return {"title": "", "terminal": False, "own": True}          # nothing has it: nowhere to type
        return {"title": w["title"], "terminal": bool(TERMINAL.search(w["cls"])), "own": "deskhand" in w["cls"].lower(),
                "win": w["id"]}

    def front_title(self):
        """The title of the program window in front right now, or None if that cannot be told."""
        try:
            return next((w["title"] for w in self._windows() if w["active"]), "")
        except Exception:
            return None

    def read(self, find=""):
        """The text of the page or document in front, as listed last: {"text", "chars", "found"}, or None."""
        r = self._ask({"do": "read", "find": find}, limit=8.0)
        return r if r and r.get("ok") else None

    def do(self, number, how, text=""):
        r = self._ask({"do": "act", "id": number, "how": how, "text": text})
        if r is None and how == "press" and getattr(self, "_late", False):
            # A press that opens a dialog can keep the program from answering until the dialog is closed. The press
            # happened; calling it a failure made the model press again, into the dialog.
            return {"ok": True, "late": True}
        return r or {"ok": False, "error": "The accessibility service did not answer."}

    def front(self, title) -> bool:
        """Bring the window with this title to the front."""
        want = " ".join(str(title).lower().split())
        wins = self.windows
        hit = ([w for w in wins if w["title"].lower() == want] or [w for w in wins if want and want in w["title"].lower()])
        if not hit or not self._wins:
            return False
        self._wins.raise_(hit[0]["id"])
        time.sleep(0.4)
        return True


def open_controls(desktop):
    """The list reader for this desktop, or None."""
    if getattr(desktop, "controls", None):                 # another computer, through its window
        return desktop.controls()
    if type(desktop).__name__ != "Desktop" or not Controls.available() or not shutil.which("python3"):
        return None
    return Controls((desktop.left, desktop.top), tuple(desktop.size))
