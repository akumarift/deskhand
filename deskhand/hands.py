"""The window's own computer as a screen a model can work on: Windows, macOS or Linux.
The engine on the machine with the models asks for a screenshot or a click; this does it here.
Nothing here runs unless the owner switched it on for that machine in this window."""
import base64
import io
import os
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


BROWSERS = ("chrome", "msedge", "brave", "chromium", "vivaldi", "opera", "firefox")


def protected_here() -> list:
    """Places on this computer that no command from a model may name: keys, saved passwords, the owner's own
    browser profiles (a model browses in Deskhand's separate profile), and Deskhand's own settings."""
    import os
    from pathlib import Path
    from .settings import data_dir
    home = Path.home()
    out = [home / ".ssh", home / ".gnupg", home / ".aws", home / ".kube", home / ".docker", data_dir()]
    if sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
        roam = Path(os.environ.get("APPDATA", home / "AppData/Roaming"))
        out += [local / "Google/Chrome/User Data", local / "Microsoft/Edge/User Data",
                local / "BraveSoftware/Brave-Browser/User Data", roam / "Mozilla/Firefox/Profiles",
                roam / "Microsoft/Credentials", local / "Microsoft/Credentials", roam / "Microsoft/Protect",
                local / "Microsoft/Vault"]
    elif sys.platform == "darwin":
        out += [home / "Library/Keychains", home / "Library/Application Support/Google/Chrome",
                home / "Library/Application Support/Firefox/Profiles"]
    else:
        out += [home / ".config/google-chrome", home / ".config/chromium", home / ".mozilla", home / "snap/firefox",
                home / ".local/share/keyrings", home / ".password-store"]
    return out


def browser_folder():
    """Deskhand's own browser profile on this computer: never the owner's."""
    from .settings import data_dir
    import os
    if sys.platform == "win32":                         # Local, not Roaming: a browser profile is big and must not roam
        from pathlib import Path
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "Deskhand" / "browser"
    return data_dir().parent / "browser-for-deskhand"   # beside Deskhand's own folder, which is protected


def command_refusal(command, places=None, home=None, own=None) -> str:
    """Why a command from a model is not run here ("" = fine): it names a protected place or Deskhand's own
    folder, reads saved passwords, hides what it runs, starts a browser on the owner's own profile, or hands a web
    address or page to the system to open. Words are compared without regard to case or the kind of slash.

    This stops the plain cases. It is no fence against a model that builds a path or an address out of pieces,
    which is why every command is shown and, in the asking modes, needs the owner's Allow."""
    import re
    from pathlib import Path
    home = Path(home) if home else Path.home()

    def flat(s):
        return str(s).replace("\\", "/").lower()
    text = flat(command)
    folder = str(own or browser_folder())
    for p in (protected_here() if places is None else places):
        names = {flat(p)}
        if flat(p).startswith(flat(home).rstrip("/") + "/"):
            rest = flat(p)[len(flat(home).rstrip("/")) + 1:]           # also ~\.ssh, $HOME\.ssh, "cd; type .ssh\…"
            names.add(rest)
            for root in ("appdata/roaming/", "appdata/local/", ".config/", ".local/share/", "library/application support/"):
                if rest.startswith(root) and rest.count("/") >= root.count("/") + 1:
                    names.add(rest[len(root):])                        # "$env:APPDATA\Microsoft\Protect"
        if any(n and n in text for n in names):
            return (f"Not run: this command names {p}, which is protected on this computer. You may not read or "
                    "change it. Do not look for another way in. Say so if the task needs it.")
    # Deskhand's own folder and files, however the path to them is spelled ($env:APPDATA\deskhand\viewer.json):
    # who may work on this computer is written there. Its browser folder is the one exception.
    if re.search(r"(?<![\w.-])deskhand/(?!browser)", text.replace(flat(folder), "")) or \
            re.search(r"viewer\.json|engine\.json|memory\.json|slot-b\.key|signing\.key", text):
        return "Not run: Deskhand's own folder and settings are protected on this computer."
    if re.search(r"-e(nc|ncodedcommand|c)\b|invoke-expression|\biex\b|cmdkey|vaultcmd|key=clear|consolehost_history|"
                 r"credentialmanager|get-storedcredential|dpapi|protecteddata", text):
        return ("Not run: commands that hide what they run, or that read saved passwords, are not run on this computer. "
                "Write the command out plainly.")
    browser = re.search(r"(?<![\w])(google-)?(chrome|chromium|msedge|microsoft[- ]?edge|brave|vivaldi|opera|firefox|iexplore)", text)
    if browser:
        # the folder has to be the profile the browser is started with, not merely somewhere in the command
        ours = re.search(r"(--user-data-dir=|-profile\s+)[\"']?" + re.escape(flat(folder)), text)
        if not ours or "--profile-directory" in text:
            return ("Not run: a browser may only be started in Deskhand's own profile, never the owner's. Start it "
                    f'with the profile folder {folder} (Chrome, Edge, Brave: the argument --user-data-dir="{folder}"; '
                    "Firefox: -profile and that folder).")
    # An address, a page or a document handed to "start" opens the owner's default browser, with their logins.
    opens = re.search(r"start-process|\bstart\b|\bsaps\b|explorer|invoke-item|\bii\b|rundll32|process\]::start|shellexecute|"
                      r"wscript\.shell|shell\.application|xdg-open|\bopen\b|gio open", text)
    page = re.search(r"https?://|\bwww\.|\.html?\b|\.url\b|\.mht|\.pdf\b|\.svg\b|\.xhtml\b|shell:appsfolder|"
                     r"\b[\w-]+\.(com|org|net|io|co\.uk|uk|de|fr|app|dev|ai)\b(?!\.)", text)
    if "microsoft-edge:" in text or (opens and page and not browser):
        return ("Not run: this would open a web page in the owner's own browser. Open pages only in a browser started "
                f'with Deskhand\'s own profile folder (--user-data-dir="{folder}").')
    return ""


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


def _foreground():
    """{"title", "terminal", "own"} of the window that has the keyboard on Windows, without the uiautomation package."""
    import ctypes
    import re
    u = ctypes.windll.user32
    h = u.GetForegroundWindow()
    if not h:
        return {"title": "", "terminal": False, "own": True}
    title, cls, pid = ctypes.create_unicode_buffer(512), ctypes.create_unicode_buffer(256), ctypes.c_ulong(0)
    u.GetWindowTextW(h, title, 512)
    u.GetClassNameW(h, cls, 256)
    u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    term = re.search(r"CASCADIA_HOSTING_WINDOW_CLASS|ConsoleWindowClass|mintty|PuTTY|VirtualConsoleClass", cls.value, re.I) \
        or re.search(r"powershell|command prompt|cmd\.exe|windows terminal|\bwsl\b|git bash|\bpwsh\b", title.value, re.I)
    return {"title": title.value, "terminal": bool(term), "own": pid.value == os.getpid()}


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

    commands = False        # set by the window once the owner has allowed commands on this computer

    def info(self):
        return {"size": list(self.size), "left": self.left, "top": self.top, "os": OS, "commands": bool(self.commands),
                "shell": "PowerShell" if sys.platform == "win32" else "bash", "browser": str(browser_folder())}

    def run(self, command, limit=120):
        """One command from a model, on this computer: PowerShell on Windows, bash elsewhere. Only after the
        owner allowed commands here. A job asks the owner for each command where the mode says so before it
        gets here; the test relay (engine op "hands") does not, which is why that relay is off unless switched on."""
        import subprocess
        if not self.commands:
            raise DesktopError("The owner has not allowed commands on that computer.")
        command = str(command)
        if why := command_refusal(command):
            return why
        from . import guard
        if why := guard.command_refusal(command):    # an order or a payment by command line: never, in any mode
            return why
        if sys.platform != "win32":
            from . import shell
            self._halted = False
            return shell.run(command, lambda: getattr(self, "_halted", False), limit=limit, locked=[p for p in protected_here() if p.exists()])
        # PowerShell 5 writes in the console's code page unless told otherwise: é and £ arrived broken
        utf8 = "[Console]::OutputEncoding=[Text.Encoding]::UTF8;$OutputEncoding=[Text.Encoding]::UTF8;"
        p = self._proc = subprocess.Popen(["powershell", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", utf8 + command],
                                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self._halted = False
        try:
            out, _ = p.communicate(timeout=limit)
            note = "Stopped by the user." if self._halted else f"Exit code {p.returncode}."
        except subprocess.TimeoutExpired:
            self.halt()
            out, _ = p.communicate()
            note = f"Stopped after {limit:g} seconds."
        finally:
            self._proc = None
        text = (out or b"").decode("utf-8", "replace").strip()[-12000:]
        return f"{note}\n{text or '(no output)'}"

    def halt(self):
        """Stop was pressed: end the command that is running here, with everything it started."""
        import subprocess
        self._halted = True                             # the bash way (shell.run) watches this
        p = getattr(self, "_proc", None)
        if p is None or p.poll() is not None:
            return False
        try:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            else:
                p.kill()
        except Exception:
            p.kill()
        return True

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
        # never off the screen that is worked on: the owner's other monitor is theirs
        x, y = max(0, min(self.size[0] - 1, int(x))), max(0, min(self.size[1] - 1, int(y)))
        self.mouse.position = (self.left + x, self.top + y)

    def _own_window_at(self, x, y) -> bool:
        """Is the point on a window of Deskhand itself (its main window, a dialog, the panel)? Windows only."""
        if sys.platform != "win32":
            return False
        try:
            import ctypes
            from ctypes import wintypes
            u, pid = ctypes.windll.user32, ctypes.c_ulong(0)
            u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
            h = u.WindowFromPoint(wintypes.POINT(self.left + int(x), self.top + int(y)))
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            return bool(h) and pid.value == os.getpid()
        except Exception:
            return False

    def click(self, x, y, button="left", count=1):
        if self._own_window_at(x, y):
            raise DesktopError("That is one of Deskhand's own windows. A model does not click there: its settings and "
                               "its Allow button are the owner's.")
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
            # No list of controls here (the package for it is missing): at least say which window has the
            # keyboard, so that keys are never typed blind into a terminal.
            return _foreground() if what == "keyboard" and sys.platform == "win32" else None
        if what == "look":
            c.no_terminals = how == "no_terminals"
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
        if what == "read":
            return c.read(text) if hasattr(c, "read") else None
        return None

    def do(self, name, args):
        """One request from the engine. Only these names exist; anything else is refused."""
        if name not in ("info", "capture", "position", "move", "click", "drag", "scroll", "press", "type", "controls", "run", "halt"):
            raise DesktopError(f"Unknown request {name}.")
        if name == "run":
            return self.run(str(args.get("command", "")))
        if name == "halt":
            return self.halt()
        if name == "controls":
            return self.controls(**args)
        if self.x and name in ("move", "click", "drag", "scroll", "press", "type"):
            return getattr(self.x, name)(**args)
        return getattr(self, name)(**args)
