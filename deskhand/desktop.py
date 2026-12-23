"""Sees the screen and moves the mouse and keyboard.

X11 uses mss + pynput. Wayland does not let ordinary programs do
either, so there it uses the desktop's screenshot service and a virtual input
device (/dev/uinput), which the user has to allow once.
"""
import io
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

from PIL import Image


class DesktopError(RuntimeError):
    pass


def on_wayland() -> bool:
    return bool(os.environ.get("WAYLAND_DISPLAY"))


SESSION = ("DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR",
           "XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP", "XDG_DATA_DIRS")


def join_session() -> None:
    """Started over SSH we do not know which screen the owner uses; learn it from their running programs."""
    if os.environ.get("WAYLAND_DISPLAY") or (os.environ.get("DISPLAY") and not os.environ.get("SSH_CONNECTION")):
        return
    best = {}
    for p in Path("/proc").glob("[0-9]*/environ"):
        try:
            if p.stat().st_uid != os.getuid():
                continue
            env = dict(kv.split("=", 1) for kv in p.read_bytes().decode("utf-8", "replace").split("\0") if "=" in kv)
        except (OSError, ValueError):
            continue
        if "SSH_CONNECTION" in env or not (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
            continue
        got = {k: env[k] for k in SESSION if env.get(k)}
        if len(got) > len(best):
            best = got
    os.environ.update(best)
    if best:
        os.environ.pop("SSH_CONNECTION", None)


ALIASES = {
    "control": "ctrl", "return": "enter", "escape": "esc", "super": "cmd", "win": "cmd", "windows": "cmd",
    "meta": "cmd", "command": "cmd", "option": "alt", "del": "delete", "ins": "insert", "pgup": "page_up",
    "pageup": "page_up", "pgdn": "page_down", "pagedown": "page_down", "spacebar": "space", "arrowup": "up",
    "arrowdown": "down", "arrowleft": "left", "arrowright": "right", "printscreen": "print_screen",
    "capslock": "caps_lock", "plus": "+", "minus": "-",
}
NAMED = {"ctrl", "alt", "shift", "cmd", "enter", "esc", "tab", "space", "backspace", "delete", "insert", "home",
         "end", "page_up", "page_down", "up", "down", "left", "right", "print_screen", "caps_lock", "menu",
         *(f"f{i}" for i in range(1, 13))}


def parse_keys(combo: str) -> list:
    s = combo.strip().lower()
    parts = [s] if len(s) == 1 else [p.strip() for p in s.replace("++", "+plus").split("+")]
    keys = [ALIASES.get(p, p) for p in parts if p]
    bad = [k for k in keys if k not in NAMED and len(k) != 1]
    if bad or not keys:
        raise DesktopError(f"Unknown key: {', '.join(bad) or combo!r}")
    return keys


class Desktop:
    """X11."""
    can_read_mouse = True

    def __init__(self):
        import mss
        from pynput import mouse
        from Xlib import XK, X, display
        from Xlib.ext import xtest
        self._mss, self._ms, self.mouse = mss, mouse, mouse.Controller()
        self._x, self._xk, self._xtest, self._disp = X, XK, xtest, display.Display()
        with mss.mss() as s:
            mons = s.monitors[1:]
            m = next((m for m in mons if m["left"] == 0 and m["top"] == 0), mons[0])
        self.left, self.top, self.size = m["left"], m["top"], (m["width"], m["height"])

    def capture(self) -> Image.Image:
        with self._mss.mss() as s:
            shot = s.grab({"left": self.left, "top": self.top, "width": self.size[0], "height": self.size[1]})
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

    def position(self):
        x, y = self.mouse.position
        return x - self.left, y - self.top

    def move(self, x, y):
        self.mouse.position = (self.left + x, self.top + y)

    def click(self, x, y, button="left", count=1):
        self.move(x, y)
        time.sleep(0.05)
        self.mouse.click(getattr(self._ms.Button, button), count)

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
        for _ in range(amount):
            self.mouse.scroll(dx, dy)
            time.sleep(0.01)

    # Keys go through XTEST, which programs cannot tell from a real keyboard. Simulated
    # window events (what most libraries send) are ignored by terminals, among others.
    _SYMS = {"ctrl": "Control_L", "alt": "Alt_L", "shift": "Shift_L", "cmd": "Super_L", "enter": "Return",
             "esc": "Escape", "tab": "Tab", "space": "space", "backspace": "BackSpace", "delete": "Delete",
             "insert": "Insert", "home": "Home", "end": "End", "page_up": "Page_Up", "page_down": "Page_Down",
             "up": "Up", "down": "Down", "left": "Left", "right": "Right", "print_screen": "Print",
             "caps_lock": "Caps_Lock", "menu": "Menu"}

    def _send(self, code, down):
        self._xtest.fake_input(self._disp, self._x.KeyPress if down else self._x.KeyRelease, code)
        self._disp.sync()

    def _named(self, k) -> int:
        return self._disp.keysym_to_keycode(self._xk.string_to_keysym(self._SYMS.get(k, k.upper())))

    @staticmethod
    def _sym(ch) -> int:
        return ord(ch) if 0x20 <= ord(ch) < 0x100 else 0x01000000 | ord(ch)

    def _find(self, ch, group=0):
        """(keycode, needs shift) in the layout that is switched on (the first or the second), or None."""
        spots = sorted((i, c) for c, i in self._disp.keysym_to_keycodes(self._sym(ch)) if i // 2 == group)
        return (spots[0][1], spots[0][0] % 2 == 1) if spots else None

    def _group(self):
        """Which of the keyboard's layouts is switched on: 0 or 1, or None if that cannot be told (then
        characters are put on spare keys, which works everywhere but makes programs re-read the keyboard)."""
        try:
            import ctypes
            import ctypes.util

            class State(ctypes.Structure):
                _fields_ = [("group", ctypes.c_ubyte), ("locked_group", ctypes.c_ubyte), ("base_group", ctypes.c_ushort),
                            ("latched_group", ctypes.c_ushort), ("mods", ctypes.c_ubyte), ("base_mods", ctypes.c_ubyte),
                            ("latched_mods", ctypes.c_ubyte), ("locked_mods", ctypes.c_ubyte), ("compat_state", ctypes.c_ubyte),
                            ("grab_mods", ctypes.c_ubyte), ("compat_grab_mods", ctypes.c_ubyte), ("lookup_mods", ctypes.c_ubyte),
                            ("compat_lookup_mods", ctypes.c_ubyte), ("ptr_buttons", ctypes.c_ushort)]
            x = ctypes.CDLL(ctypes.util.find_library("X11"))
            x.XOpenDisplay.restype, x.XOpenDisplay.argtypes = ctypes.c_void_p, [ctypes.c_char_p]
            x.XkbGetState.argtypes, x.XCloseDisplay.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(State)], [ctypes.c_void_p]
            dp = x.XOpenDisplay(None)
            if not dp:
                return None
            try:
                st = State()
                if x.XkbGetState(dp, 0x100, ctypes.byref(st)) != 0:
                    return None
                return st.group if st.group in (0, 1) else None
            finally:
                x.XCloseDisplay(dp)
        except Exception:
            return None

    def press(self, combo):
        codes, group = [], self._group() or 0
        for k in parse_keys(combo):
            if k in NAMED:
                spot = (self._named(k), False)
            else:
                spot = self._find(k, group) or self._find(k)
            if not spot or not spot[0]:
                raise DesktopError(f"This keyboard layout has no key for {k}")
            codes += [self._named("shift"), spot[0]] if spot[1] else [spot[0]]
        down = []
        try:
            for c in codes:
                self._send(c, True)
                down.append(c)
                time.sleep(0.02)
        finally:
            for c in reversed(down):
                self._send(c, False)

    def _one_layout(self) -> bool:
        p = self._disp.screen().root.get_full_property(self._disp.intern_atom("_XKB_RULES_NAMES"), self._x.AnyPropertyType)
        parts = (p.value if p else b"").split(b"\0")
        locked = self._disp.screen().root.query_pointer().mask & self._x.LockMask       # Caps Lock
        return not locked and (len(parts) < 3 or b"," not in parts[2])

    def type(self, text, interrupted=lambda: False):
        d, text = self._disp, text.replace("\r\n", "\n")
        fixed = {"\n": (self._named("enter"), False), "\t": (self._named("tab"), False)}
        # With two layouts set up (gb,us) every character used to go onto a spare key. Each such change makes every
        # program re-read the keyboard, and GTK 4 programs then took three to five seconds to show what was typed.
        group = self._group()
        locked = self._disp.screen().root.query_pointer().mask & self._x.LockMask       # Caps Lock
        plain, shift = (group is not None and not locked) or self._one_layout(), self._named("shift")
        group = group or 0
        lo, hi = d.display.info.min_keycode, d.display.info.max_keycode
        spare = [lo + i for i, syms in enumerate(d.get_keyboard_mapping(lo, hi - lo + 1)) if not any(syms)][-24:]
        borrowed = {}

        def lend(rest):
            """Put the next unknown characters on unused keys, so every alphabet and layout works."""
            chars = []
            for ch in rest:
                if ch in fixed or (plain and self._find(ch, group)) or ch in chars or not ch.isprintable():
                    continue
                if len(chars) == len(spare):
                    break
                chars.append(ch)
            borrowed.clear()
            for code, ch in zip(spare, chars):
                d.change_keyboard_mapping(code, [[self._sym(ch)] * 4])
                borrowed[ch] = (code, False)
            d.sync()
            time.sleep(0.15)                     # programs need a moment to learn the new keys

        try:
            for i, ch in enumerate(text):
                if interrupted():
                    return
                spot = fixed.get(ch) or borrowed.get(ch) or (plain and self._find(ch, group))
                if not spot and ch.isprintable() and spare:
                    if borrowed:
                        time.sleep(0.15)
                    lend(text[i:])
                    spot = borrowed.get(ch)
                if not spot:
                    continue
                if spot[1]:
                    self._send(shift, True)
                self._send(spot[0], True)
                self._send(spot[0], False)
                if spot[1]:
                    self._send(shift, False)
                time.sleep(0.012)
        finally:
            if borrowed:
                time.sleep(0.2)
                for code in spare:
                    d.change_keyboard_mapping(code, [[0] * 4])
                d.sync()


class WaylandDesktop:
    """Experimental: screenshots by the desktop's own service, input by /dev/uinput."""
    can_read_mouse = False
    left = top = 0

    def __init__(self):
        try:
            from evdev import AbsInfo, UInput, ecodes as e
        except ImportError as err:
            raise DesktopError("The evdev package is missing. Run install.sh again.") from err
        self.e = e
        self.size = self.capture().size
        absinfo = AbsInfo(value=0, min=0, max=65535, fuzz=0, flat=0, resolution=0)
        try:
            self.pointer = UInput({e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE],
                                   e.EV_ABS: [(e.ABS_X, absinfo), (e.ABS_Y, absinfo)],
                                   e.EV_REL: [e.REL_WHEEL, e.REL_HWHEEL]}, name="deskhand-pointer")
            self.kbd = UInput({e.EV_KEY: list(range(1, 128))}, name="deskhand-keyboard")
        except Exception as err:
            raise DesktopError("Your desktop uses Wayland, which needs a one-time permission. "
                               "On the machine itself, run: deskhand allow-wayland") from err
        time.sleep(0.6)   # the desktop needs a moment to notice new devices

    def capture(self) -> Image.Image:
        with tempfile.TemporaryDirectory() as d:
            f = str(Path(d) / "shot.png")
            for cmd in (["grim", f], ["spectacle", "-b", "-n", "-f", "-o", f], ["gnome-screenshot", "-f", f]):
                if shutil.which(cmd[0]):
                    try:
                        subprocess.run(cmd, capture_output=True, timeout=10)
                        return Image.open(io.BytesIO(Path(f).read_bytes())).convert("RGB")
                    except (OSError, subprocess.SubprocessError):
                        continue
        return self._portal()

    @staticmethod
    def _portal() -> Image.Image:
        try:
            from jeepney import DBusAddress, HeaderFields, MatchRule, message_bus, new_method_call
            from jeepney.io.blocking import Proxy, open_dbus_connection
            with open_dbus_connection(bus="SESSION") as bus:
                rule = MatchRule(type="signal", interface="org.freedesktop.portal.Request", member="Response")
                Proxy(message_bus, bus).AddMatch(rule)
                addr = DBusAddress("/org/freedesktop/portal/desktop", "org.freedesktop.portal.Desktop",
                                   "org.freedesktop.portal.Screenshot")
                with bus.filter(rule) as q:
                    handle = bus.send_and_get_reply(new_method_call(
                        addr, "Screenshot", "sa{sv}", ("", {"interactive": ("b", False)}))).body[0]
                    while True:
                        msg = bus.recv_until_filtered(q, timeout=60)
                        if msg.header.fields.get(HeaderFields.path) == handle:
                            break
                code, results = msg.body
                if code != 0:
                    raise DesktopError("The desktop refused the screenshot. Allow it when asked, then try again.")
                path = Path(unquote(urlparse(results["uri"][1]).path))
            img = Image.open(io.BytesIO(path.read_bytes())).convert("RGB")
            path.unlink(missing_ok=True)   # the service leaves a copy in Pictures
            return img
        except DesktopError:
            raise
        except Exception as err:
            raise DesktopError(f"Could not take a screenshot on this Wayland desktop. ({err})") from err

    def position(self):
        return None

    def move(self, x, y):
        e, p = self.e, self.pointer
        p.write(e.EV_ABS, e.ABS_X, round(x * 65535 / max(1, self.size[0] - 1)))
        p.write(e.EV_ABS, e.ABS_Y, round(y * 65535 / max(1, self.size[1] - 1)))
        p.syn()

    def _button(self, button, down):
        self.pointer.write(self.e.EV_KEY, self.e.ecodes[f"BTN_{button.upper()}"], int(down))
        self.pointer.syn()

    def click(self, x, y, button="left", count=1):
        self.move(x, y)
        time.sleep(0.05)
        for _ in range(count):
            self._button(button, True)
            time.sleep(0.02)
            self._button(button, False)
            time.sleep(0.04)

    def drag(self, x, y, x2, y2):
        self.move(x, y)
        self._button("left", True)
        try:
            for i in range(1, 21):
                self.move(round(x + (x2 - x) * i / 20), round(y + (y2 - y) * i / 20))
                time.sleep(0.015)
        finally:
            self._button("left", False)

    def scroll(self, x, y, direction, amount):
        self.move(x, y)
        axis = self.e.REL_WHEEL if direction in ("up", "down") else self.e.REL_HWHEEL
        for _ in range(amount):
            self.pointer.write(self.e.EV_REL, axis, 1 if direction in ("up", "right") else -1)
            self.pointer.syn()
            time.sleep(0.02)

    _CODES = {"ctrl": "LEFTCTRL", "alt": "LEFTALT", "shift": "LEFTSHIFT", "cmd": "LEFTMETA", "page_up": "PAGEUP",
              "page_down": "PAGEDOWN", "print_screen": "SYSRQ", "caps_lock": "CAPSLOCK", "menu": "COMPOSE",
              "+": "KPPLUS", "-": "MINUS", "=": "EQUAL", ",": "COMMA", ".": "DOT", "/": "SLASH", ";": "SEMICOLON",
              "'": "APOSTROPHE", "[": "LEFTBRACE", "]": "RIGHTBRACE", "\\": "BACKSLASH", "`": "GRAVE"}

    def press(self, combo):
        codes = []
        for k in parse_keys(combo):
            code = self.e.ecodes.get("KEY_" + self._CODES.get(k, k.upper()))
            if code is None:
                raise DesktopError(f"Unknown key: {k}")
            codes.append(code)
        down = []
        try:
            for c in codes:
                self.kbd.write(self.e.EV_KEY, c, 1)
                self.kbd.syn()
                down.append(c)
                time.sleep(0.02)
        finally:
            for c in reversed(down):
                self.kbd.write(self.e.EV_KEY, c, 0)
                self.kbd.syn()

    def type(self, text, interrupted=lambda: False):
        # A virtual keyboard sends key positions, not letters, so paste instead:
        # that way any keyboard layout and any alphabet comes out right.
        if not shutil.which("wl-copy"):
            raise DesktopError("Typing on Wayland needs wl-clipboard. Install that package and try again.")
        for extra in ([], ["--primary"]):
            subprocess.run(["wl-copy", *extra], input=text.encode(), timeout=5,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.1)
        if not interrupted():
            self.press("shift+insert")


def open_desktop():
    join_session()
    if on_wayland():
        return WaylandDesktop()
    if not os.environ.get("DISPLAY"):
        raise DesktopError("Nobody is logged in to the desktop on this machine, so there is no screen to use. "
                           "Log in there once, then try again. Chat, files and commands work without it.")
    try:
        return Desktop()
    except Exception as err:
        raise DesktopError(f"Could not reach the screen of this machine. ({type(err).__name__}: {err})") from err
