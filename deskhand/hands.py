"""The window's own computer as a screen a model can work on: Windows, macOS or Linux.
The engine on the machine with the models asks for a screenshot or a click; this does it here.
Nothing here runs unless the owner switched it on for that machine in this window."""
import base64
import io
import sys
import time

from .desktop import NAMED, DesktopError, parse_keys

OS = {"win32": "Windows", "darwin": "macOS"}.get(sys.platform, "Linux")
_KEYS = {"ctrl": "ctrl", "alt": "alt", "shift": "shift", "cmd": "cmd", "enter": "enter", "esc": "esc", "tab": "tab",
         "space": "space", "backspace": "backspace", "delete": "delete", "insert": "insert", "home": "home",
         "end": "end", "page_up": "page_up", "page_down": "page_down", "up": "up", "down": "down", "left": "left",
         "right": "right", "print_screen": "print_screen", "caps_lock": "caps_lock", "menu": "menu"}


def missing() -> list:
    """The packages this needs that are not installed in this copy of Deskhand."""
    out = []
    for name in ("mss", "pynput") + (("uiautomation",) if sys.platform == "win32" else ()):
        try:
            __import__(name)
        except Exception:                        # ImportError, or pynput finding no display
            out.append(name)
    return out


def unicode_keys(text):
    """Text as the keys to send on Windows: ("vk", code) for Enter and Tab, ("u", unit) for every UTF-16 unit."""
    out = []
    for ch in str(text).replace("\r\n", "\n").replace("\r", "\n"):
        if ch in "\n\t":
            out.append(("vk", 0x0D if ch == "\n" else 0x09))
        else:
            raw = ch.encode("utf-16-le")
            out += [("u", int.from_bytes(raw[i:i + 2], "little")) for i in range(0, len(raw), 2)]
    return out


def type_windows(text, pause=0.008):
    """Type as characters, not as keys of a layout: SendInput with KEYEVENTF_UNICODE, one character at a time
    with a short breath. Sending key codes at full speed dropped and garbled characters on a UK keyboard.
    Returns how many keys were sent before Windows refused one (all of them, normally)."""
    import ctypes
    from ctypes import wintypes
    ptr = ctypes.c_size_t

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ptr)]

    class MOUSEINPUT(ctypes.Structure):                 # only so that the union has its real size
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ptr)]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]
    send = ctypes.windll.user32.SendInput
    send.argtypes, send.restype = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int), wintypes.UINT
    keys = unicode_keys(text)
    for n, (kind, code) in enumerate(keys):
        pair = (INPUT * 2)()
        for i, up in enumerate((0, 2)):                 # 2 = KEYEVENTF_KEYUP, 4 = KEYEVENTF_UNICODE
            pair[i].type = 1
            pair[i].u.ki = KEYBDINPUT(code, 0, up, 0, 0) if kind == "vk" else KEYBDINPUT(0, code, 4 | up, 0, 0)
        if send(2, pair, ctypes.sizeof(INPUT)) != 2:
            return n
        time.sleep(pause)
    return len(keys)


class Hands:
    def __init__(self):
        self.x = None
        if sys.platform.startswith("linux"):
            # On Linux the engine's own way is the one that works everywhere (typing through XTEST or uinput:
            # terminals and the GNOME overview ignore the simulated key events most libraries send).
            from .desktop import open_desktop
            self.x = open_desktop()
            self.left, self.top, self.size = self.x.left, self.x.top, tuple(self.x.size)
            return
        import mss
        from pynput import keyboard, mouse
        self._mss, self._kb, self._ms = mss, keyboard, mouse
        self.mouse, self.keys = mouse.Controller(), keyboard.Controller()
        with mss.mss() as s:
            mons = s.monitors[1:]
            m = next((m for m in mons if m["left"] == 0 and m["top"] == 0), mons[0])     # the main monitor
        self.left, self.top, self.size = m["left"], m["top"], (m["width"], m["height"])

    def info(self):
        return {"size": list(self.size), "left": self.left, "top": self.top, "os": OS}

    def capture(self, side=0, quality=88):
        from PIL import Image
        if self.x:
            img = self.x.capture()
        else:
            with self._mss.mss() as s:
                shot = s.grab({"left": self.left, "top": self.top, "width": self.size[0], "height": self.size[1]})
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        buf = io.BytesIO()
        img.save(buf, "PNG" if not quality else "JPEG", **({"quality": quality} if quality else {}))
        return {"image": base64.b64encode(buf.getvalue()).decode(), "size": list(img.size)}

    def position(self):
        if self.x:
            p = self.x.position()
            return [int(p[0]), int(p[1])] if p else None
        x, y = self.mouse.position
        return [int(x) - self.left, int(y) - self.top]

    def move(self, x, y):
        self.mouse.position = (self.left + int(x), self.top + int(y))

    def click(self, x, y, button="left", count=1):
        self.move(x, y)
        time.sleep(0.05)
        self.mouse.click(getattr(self._ms.Button, "right" if button == "right" else "left"), max(1, min(3, int(count))))

    def drag(self, x, y, x2, y2):
        self.move(x, y)
        time.sleep(0.05)
        self.mouse.press(self._ms.Button.left)
        try:
            for i in range(1, 21):
                self.move(round(x + (x2 - x) * i / 20), round(y + (y2 - y) * i / 20))
                time.sleep(0.015)
        finally:
            self.mouse.release(self._ms.Button.left)

    def scroll(self, x, y, direction, amount):
        self.move(x, y)
        dx, dy = {"up": (0, 1), "down": (0, -1), "left": (-1, 0), "right": (1, 0)}[direction]
        for _ in range(max(1, min(20, int(amount)))):
            self.mouse.scroll(dx, dy)
            time.sleep(0.01)

    def press(self, combo):
        keys = [getattr(self._kb.Key, _KEYS[k]) if k in NAMED and k in _KEYS else
                getattr(self._kb.Key, k) if k in NAMED and hasattr(self._kb.Key, k) else k for k in parse_keys(combo)]
        for k in keys:
            if isinstance(k, str) and len(k) != 1:
                raise DesktopError(f"Unknown key: {k}")
        try:
            for k in keys:
                self.keys.press(k)
                time.sleep(0.02)
        finally:
            for k in reversed(keys):
                try:
                    self.keys.release(k)
                except Exception:
                    pass

    def type(self, text):
        text = str(text)
        if sys.platform == "win32":
            try:
                sent = type_windows(text)
            except Exception:
                sent = 0
            if sent >= len(unicode_keys(text)):
                return
            if sent:
                raise DesktopError("Windows stopped taking the typing part of the way through. Look at what arrived.")
        for line_no, line in enumerate(text.split("\n")):
            if line_no:
                self.keys.press(self._kb.Key.enter)
                self.keys.release(self._kb.Key.enter)
            self.keys.type(line)
            time.sleep(0.01)

    def _controls(self):
        """The reader of the controls in the window in front: UI Automation on Windows, AT-SPI on Linux."""
        if getattr(self, "_c", None) is None:
            if sys.platform == "win32":
                from .uia import Uia
                self._c = Uia((self.left, self.top), tuple(self.size))
            elif self.x:
                from .elements import open_controls
                self._c = open_controls(self.x) or False
            else:
                self._c = False
        return self._c

    def controls(self, what, number=0, how="", text="", title=""):
        """look | do | front | refocus | title | keyboard. None where this computer gives no list."""
        c = self._controls()
        if not c:
            return None
        if what == "look":
            return c.look()
        if what == "do":
            return c.do(number, how, text) if how in ("alive", "press", "set", "focus") else None
        if what == "front":
            return bool(c.front(title))
        if what == "refocus":
            return c.refocus()
        if what == "title":
            return c.front_title()
        if what == "keyboard":
            return c.keyboard()
        return None

    def do(self, name, args):
        """One request from the engine. Only these names exist; anything else is refused."""
        if name not in ("info", "capture", "position", "move", "click", "drag", "scroll", "press", "type", "controls"):
            raise DesktopError(f"Unknown request {name}.")
        if name == "controls":
            return self.controls(**args)
        if self.x and name in ("move", "click", "drag", "scroll", "press", "type"):
            return getattr(self.x, name)(**args)
        return getattr(self, name)(**args)
