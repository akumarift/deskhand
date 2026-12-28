"""The part that runs next to the models. Windows connect to it through a private socket file,
directly on this machine or through SSH. It never opens a network port."""
import base64
import fcntl
import io
import itertools
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from PIL import Image

from . import __version__
from . import box, guests, shell
from .agent import Agent, Hooks
from .chat import ChatAgent
from .desktop import DesktopError, join_session, on_wayland, open_desktop
from .files import Files
from .library import Library, find_gguf
from .memory import Memory
from .talk import Talk
from .model import Cancelled, Client, ModelError
from .settings import ASK_ALL, ASK_COMMANDS, ASK_NEVER, Settings, data_dir, write_private


def socket_path() -> Path:
    return data_dir() / "engine.sock"


def jpeg64(img, side, quality):
    img = img.copy()
    img.thumbnail((side, side), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode()


def own_jpeg(b64: str) -> str:
    """A picture the owner attached, decoded and written again as a plain JPEG of sensible size."""
    try:
        if len(b64) > 16_000_000:
            raise ValueError
        img = Image.open(io.BytesIO(base64.b64decode(b64, validate=True)))
        img.load()
        return jpeg64(img.convert("RGB"), 1568, 85)
    except Exception:
        raise ModelError("That picture could not be read. Use a PNG or JPEG of at most 10 MB.") from None


class Chats:
    def __init__(self, folder=None):
        self.dir = folder or data_dir() / "chats"
        self.dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.all = {}
        for f in self.dir.glob("*.json"):
            try:
                c = json.loads(f.read_text("utf-8"))
                for it in c["items"]:
                    if it.get("status") in ("waiting", "running"):
                        it["status"] = "skipped"
                self.all[c["id"]] = c
            except (OSError, ValueError, KeyError, TypeError):
                continue

    def new(self, folder, model, screen_model):
        c = {"id": uuid.uuid4().hex[:12], "title": "New chat", "folder": folder, "model": model,
             "screen_model": screen_model, "changed": time.time(), "items": []}
        self.all[c["id"]] = c
        return c

    def save(self, c):
        c["changed"] = time.time()
        # Screenshots stay in memory: nothing on the screen is written to disk.
        items = [{k: v for k, v in it.items() if k != "image"} for it in c["items"]]
        write_private(self.dir / f"{c['id']}.json", json.dumps({**c, "items": items}, ensure_ascii=False))

    def delete(self, id_):
        if self.all.pop(id_, None):
            (self.dir / f"{id_}.json").unlink(missing_ok=True)

    def list(self):
        return [{k: c[k] for k in ("id", "title", "folder", "model", "screen_model", "changed")}
                for c in sorted(self.all.values(), key=lambda c: -c["changed"]) if c["items"]]


def inside(conn) -> str:
    """Is the program at the other end one that a model's command started? "" when not, else what gave it away.
    Best effort: commands carry a mark in their surroundings and descend from the engine, and both can be shed by a
    program that sets out to. It stops the cheap way in, a helper script talking to the engine as if it were you."""
    try:
        import struct
        pid = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[0]
    except (OSError, AttributeError, ValueError):
        return ""
    if pid == os.getpid():
        return ""                                    # the engine's own process (tests do this)
    for _ in range(40):
        if pid <= 1:
            return ""
        if pid == os.getpid():
            return "started by the engine"
        try:
            if b"DESKHAND_COMMAND=1" in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0"):
                return "started by a command"
            stat = Path(f"/proc/{pid}/stat").read_text()
            pid = int(stat[stat.rindex(")") + 2:].split()[1])
        except (OSError, ValueError, IndexError):
            return ""
    return ""


def who(conn) -> str:
    """A few words on the program at the other end, for the log."""
    try:
        import struct
        pid = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[0]
        words = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace").strip()
        return f"process {pid} ({words[:120]})"
    except (OSError, AttributeError, ValueError):
        return "an unknown program"


def note(text):
    """One line in engine.log (the engine's own output goes there)."""
    try:
        print(time.strftime("%d %b %H:%M:%S"), text, file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass


class Viewer:
    """One connected window."""

    def __init__(self, conn):
        self.conn, self.out = conn, queue.Queue()
        self.local = self.watch = self.frame_out = False
        self.rect, self.acked = None, 0
        self.gone = False
        self.guest, self.known = None, False     # None: the owner. A name: that guest, for good.
        self.id, self.calls, self.hands = uuid.uuid4().hex[:8], {}, None    # for work on this window's own computer
        self.seq = itertools.count(1)            # one numbering for all requests to this window, whoever sends them
        threading.Thread(target=self._write, daemon=True).start()

    def send(self, msg):
        # A guest's window that does not read what it is sent is not sent more and more: past a few dozen
        # megabytes waiting, the line is closed. (Answers to "my file" are 13 MB each.)
        if self.guest is not None and msg is not None:
            try:                                     # written out once, here: its true size is then known
                msg = json.dumps(msg, ensure_ascii=False).encode() + b"\n"
                size = len(msg)
            except Exception:
                return
            self.waiting = getattr(self, "waiting", 0) + size
            if self.waiting > 60_000_000 or self.out.qsize() > 2000:
                self.gone = True
                try:
                    self.conn.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                return
            msg = (msg, size)
        self.out.put(msg)

    def _write(self):
        try:
            while (msg := self.out.get()) is not None:
                size = 0
                if isinstance(msg, tuple):
                    msg, size = msg
                self.conn.sendall(msg if isinstance(msg, bytes) else json.dumps(msg, ensure_ascii=False).encode() + b"\n")
                self.waiting = max(0, getattr(self, "waiting", 0) - size)
        except OSError:
            pass


class RemoteDesktop:
    """The screen of the computer a window runs on, for example the owner's Windows PC, worked through that window:
    the engine asks, the window takes the screenshot or makes the click there and answers."""
    can_read_mouse = True

    def __init__(self, viewer):
        self.v, self._n = viewer, viewer.seq
        info = self._call("info", limit=20)
        self.size, self.left, self.top = tuple(info["size"]), info["left"], info["top"]
        self.os = str(info.get("os") or "Windows")
        # commands on that computer: only if its owner allowed them in its window (see hands.run)
        self.shell = str(info.get("shell") or "") if info.get("commands") else ""
        self.browser = str(info.get("browser") or "")

    def _call(self, do, limit=30, stopped=None, **a):
        n, box = next(self._n), [threading.Event(), None]
        self.v.calls[n] = box
        self.v.send({"ev": "hands", "n": n, "do": do, "a": a})
        end = time.monotonic() + limit
        try:
            while not box[0].wait(0.2):
                if self.v.gone:
                    raise DesktopError("The window on that computer was closed, so its screen cannot be used any more.")
                if time.monotonic() > end:
                    raise DesktopError("That computer did not answer in time.")
                if stopped and stopped():           # Stop: end the command there, then take its answer
                    stopped = None
                    self.v.send({"ev": "hands", "n": next(self._n), "do": "halt", "a": {}})
        finally:
            self.v.calls.pop(n, None)
        r = box[1] or {}
        if not r.get("ok"):
            raise DesktopError(str(r.get("error") or "That computer could not do it."))
        return r.get("result")

    def capture(self):
        r = self._call("capture", quality=90)
        return Image.open(io.BytesIO(base64.b64decode(r["image"]))).convert("RGB")

    def position(self):
        p = self._call("position")
        return (p[0], p[1]) if p else None

    def move(self, x, y):
        self._call("move", x=x, y=y)

    def click(self, x, y, button="left", count=1):
        self._call("click", x=x, y=y, button=button, count=count)

    def drag(self, x, y, x2, y2):
        self._call("drag", x=x, y=y, x2=x2, y2=y2)

    def scroll(self, x, y, direction, amount):
        self._call("scroll", x=x, y=y, direction=direction, amount=amount)

    def press(self, combo):
        self._call("press", combo=combo)

    def type(self, text, interrupted=None):
        self._call("type", limit=180, text=text)

    def run(self, command, stopped=None):
        return str(self._call("run", limit=140, stopped=stopped, command=command))

    def controls(self):
        """The numbered controls of the window in front on that computer, if its window can read them."""
        return _RemoteControls(self)


class _RemoteControls:
    def __init__(self, desk):
        self.d, self.dead = desk, False

    def _ask(self, what, **a):
        if self.dead:
            return None
        try:
            return self.d._call("controls", limit=12, what=what, **a)
        except DesktopError:
            self.dead = True                         # an older window, or no list there: work from the picture
            return None

    def look(self):
        # with commands switched off, terminal windows are not offered at all on that computer either
        r = self._ask("look", how="no_terminals" if getattr(self, "no_terminals", False) else "")
        return r if isinstance(r, dict) and "items" in r else None

    def do(self, number, how, text=""):
        r = self._ask("do", number=number, how=how, text=text)
        return r if isinstance(r, dict) else {"ok": False, "error": "That computer did not answer."}

    def front(self, title):
        return self._ask("front", title=title) is True     # an error comes back as a dictionary, which is not a yes

    def read(self, find=""):
        r = self._ask("read", text=find)
        return r if isinstance(r, dict) and r.get("ok") else None

    def refocus(self):
        self._ask("refocus")

    def front_title(self):
        r = self._ask("title")
        return r if isinstance(r, str) else ""

    def keyboard(self):
        r = self._ask("keyboard")
        return r if isinstance(r, dict) else None


class Job(Hooks):
    """Connects one running agent to its chat and to every window."""

    def __init__(self, engine, chat):
        self.e, self.chat, self.agent, self.on_screen = engine, chat, None, False
        self.cards, self.last_stream = {}, 0.0
        self.who, self.began, self.before = "", 0.0, 0      # who holds the mouse; when and where this answer began
        self.host, self.desk = None, None                   # the window whose own computer is worked on, and that screen

    def add(self, item):
        self.chat["items"].append(item)
        i = len(self.chat["items"]) - 1
        self.change(i)
        return i

    def change(self, i):
        self.e.tell({"ev": "item", "chat": self.chat["id"], "i": i, "item": self.chat["items"][i]})
        self.e.chats.save(self.chat)

    def stream(self, text, thought):
        now, size = time.monotonic(), len(text) + len(thought)
        if not size or size < self.before:
            self.began = 0.0                         # a new answer starts
        elif not self.began:
            self.began, self.before = now, size
        if text or thought:
            if now - self.last_stream < 0.08:
                return
        self.last_stream = now
        took = now - self.began
        tps = round((size - self.before) / 4 / took) if self.began and took > 1 else 0     # a running estimate
        self.e.tell({"ev": "stream", "chat": self.chat["id"], "text": text, "thought": thought[-6000:], "tps": tps})

    def partial(self, thought):
        self.stream("", thought)

    def screen(self, on):
        if on and not self.e.take_screen(self):
            raise DesktopError("Another chat is using the screen right now. Wait for it to finish, or stop it.")
        if not on:
            self.e.free_screen(self)
        self.on_screen, self.cards = on, {}
        self.hosting(on)

    def hosting(self, on):
        """While a window's own computer is worked on, that window is the one sitting on the screen in use."""
        if self.host is not None:
            if on and not hasattr(self.host, "was_local"):
                self.host.was_local, self.host.local = self.host.local, True
            elif not on and hasattr(self.host, "was_local"):
                self.host.local = self.host.was_local
                del self.host.was_local

    def state(self, name, detail=""):
        final = name in ("done", "failed", "stopped")
        if final:
            if self.on_screen and name == "done":
                self.add({"t": "text", "text": detail, "model": self.agent.client.model.label})
            elif detail:
                self.add({"t": "note", "text": detail, "bad": name == "failed"})
            self.on_screen = False
            self.e.free_screen(self)
            self.hosting(False)
            self.stream("", "")
        elif name == "asking":
            self.add({"t": "text", "text": detail, "model": ""})
        self.e.set_state("idle" if final else name, detail, self)

    def typing(self, what):
        """A command waits for something the owner types: every window of theirs is told, and one of them answers."""
        self.prompt = what
        self.e.set_state("typing", "", self)

    def step(self, s):
        if s.action.name == "done":
            return
        pts = [[x / s.screen[0], y / s.screen[1]] for x, y in s.action.points()]
        item = {"t": "step", "n": s.number, "label": s.action.label(), "thought": s.action.thought,
                "status": s.status, "result": s.result, "points": pts, "image": jpeg64(s.image, 1280, 80)}
        if s.number in self.cards:
            i = self.cards[s.number]
            self.chat["items"][i] = item
            self.change(i)
        else:
            self.cards[s.number] = self.add(item)

    def point(self, points):
        d = self.desk or self.e.desktop
        self.e.tell_and_wait({"ev": "point", "points": [list(p) for p in points], "who": self.who,
                              "size": list(d.size) if d else [1, 1], "origin": [d.left, d.top] if d else [0, 0]})
        if not points and any(v.local for v in self.e.viewers):
            time.sleep(0.06)                     # let the screen repaint without the marker

    def panel_rect(self):
        return next((tuple(v.rect) for v in self.e.viewers if v.local and v.rect), None)

    def dodge(self):
        self.e.tell_and_wait({"ev": "dodge"})

    def seen(self, image):
        if on_wayland():
            self.e.frame(image)

    def notes(self):
        if self.host is not None:                # another computer's screen: what was learned about this machine
            return "\n".join(f"- {n['text']}" for n in self.e.memory.listed() if n["kind"] == "you")    # is not true there
        return "\n".join(f"- {t}" for t in self.e.memory.texts())

    def context(self, share, cut):
        self.chat["full"] = [round(share, 2), bool(cut)]
        self.e.tell({"ev": "context", "chat": self.chat["id"], "share": round(share, 2), "cut": bool(cut)})

    def blind(self, model):
        """Whatever the settings said, the server will not take pictures for this model: write that down."""
        model.vision = False
        if hasattr(self.e, "lib") and model.kind != "claude":
            self.e.tell({"ev": "models", "models": self.e.lib.set_options(model.id, {"vision": False})})

    def gate(self):
        """With no window connected nobody could stop it, so wait for one."""
        while not self.e.watchers() and not self.agent._interrupted():
            time.sleep(0.2)


GUEST_OPS = {"hello", "models", "new_chat", "open_chat", "delete_chat", "set_chat", "send", "stop", "pause", "answer",
             "my_files", "my_file", "put_file", "drop_file", "make_folder", "move_file", "find_files"}
QUIET_OPS = {"ack", "rect", "frame_ok", "watch"}        # things a window says that mean nothing for a guest


class GuestSide:
    """All that one guest can see and do: chats of their own with the models the owner allows.
    It stands where the engine stands for the owner's jobs, so a guest's chat tells only that guest."""

    def __init__(self, engine, name):
        self.e, self.name, self.memory, self.desktop = engine, name, None, None
        self.folder = data_dir() / "guests" / name
        self.chats, self.job, self.lock = Chats(self.folder / "chats"), None, threading.RLock()
        self.now = {"ev": "state", "name": "idle", "detail": "", "chat": "", "screen": False}

    def watchers(self):
        return [v for v in list(self.e.viewers) if v.guest == self.name]

    viewers = property(watchers)

    def tell(self, msg):
        for v in self.watchers():
            v.send(msg)

    def tell_and_wait(self, msg, limit=0):
        self.tell(msg)

    def take_screen(self, job):
        return False

    def free_screen(self, job):
        pass

    def set_state(self, name, detail, job):
        with self.lock:
            if name == "idle":
                self.job = None
                self.e.quiet_since = time.monotonic()
            self.now = {"ev": "state", "name": name, "detail": detail, "chat": job.chat["id"], "screen": False}
        self.tell(self.now)
        if name == "idle":
            self.tell({"ev": "chats", "chats": self.chats.list()})

    def _models(self, look=False):
        # looked up afresh at most twice a minute for all guests together: each look asks every model server
        if (look and time.monotonic() - getattr(self.e, "_guest_look", 0) > 30) or not self.e.lib.models:
            self.e._guest_look = time.monotonic()
            self.e.lib.refresh()
        return [m for m in self.e.lib.models.values() if m.guests and m.kind != "claude"]   # never the owner's Claude login

    def _chat(self, id):
        if id not in self.chats.all:
            raise KeyError("That chat no longer exists.")
        return self.chats.all[id]

    # ---- what a guest may ask for ---------------------------------------------------------
    # ---- their own files: looked at, fetched and added from their own computer ---------------
    def _own(self):
        me = self.e.person(self.name) or {}
        if not me.get("box"):
            raise ModelError("This account has no computer of its own on this machine.")
        return box.box(self.name, {k: me.get(k) for k in box.DEFAULTS}, tag=self.e.tag(me),
                       internet=lambda: bool((p := self.e.person(self.name)) and p.get("on") is not False
                                             and p.get("box") and p.get("internet")))

    def _asked(self, r):
        if r.get("error"):
            why = str(r["error"])
            if why.startswith("FileNotFoundError"):  # (deleted meanwhile, by the model or from another window)
                why = "That file or folder is no longer there. Refresh the list."
            raise ModelError(why)
        return r

    def op_my_files(self, v, path="", **_):
        return self._asked(self._own().tool("tree", {"path": str(path)}))

    def op_my_file(self, v, path, **_):
        return self._asked(self._own().tool("get", {"path": str(path), "most": 10_000_000}, timeout=60, most=14_500_000))

    def op_drop_file(self, v, path, **_):
        return self._asked(self._own().tool("remove", {"path": str(path)}, timeout=60))

    def op_find_files(self, v, words, path="", **_):
        return self._asked(self._own().tool("find", {"path": str(path or "."), "words": str(words)[:200]}))

    def op_make_folder(self, v, path, **_):
        return self._asked(self._own().tool("mkdir", {"path": str(path)}))

    def op_move_file(self, v, path, to, **_):
        return self._asked(self._own().tool("move", {"path": str(path), "to": str(to)}))

    def op_put_file(self, v, name, data, path="", **_):
        b = self._own()
        if len(str(data)) > 13_800_000:                      # 10 MB as base64
            raise ModelError("That file is too large to add this way (10 MB at most).")
        if why := b.full():
            raise ModelError(why)
        return self._asked(b.tool("put", {"name": str(name), "data": str(data), "path": str(path)}, timeout=60))

    def op_hello(self, v, **_):
        ms = self._models()
        if (g := self.e.person(self.name)) is not None and time.time() - g.get("seen", 0) > 60:
            g["seen"] = int(time.time())             # (written down at most once a minute)
            self.e.cfg.save()
        return {"version": __version__, "host": socket.gethostname(), "guest": self.name, "chats": self.chats.list(),
                "box": bool((self.e.person(self.name) or {}).get("box")),
                "state": self.now, "busy": self.job is not None,
                "settings": {"mode": ASK_ALL, "commands": False, "image_side": 1280, "max_steps": 1, "screen_model": "",
                             "model": ms[0].id if ms else "", "folder": "", "servers": [], "protected": [],
                             "fenced": False}}

    def op_models(self, v, **_):
        # Only what a menu needs: no addresses, no keys, nothing about the machine.
        return {"models": [{"id": m.id, "name": m.label, "label": m.label, "url": "", "kind": "", "size": 0,
                            "cloud": m.cloud, "vision": False, "tools": None, "thinks": None, "context": m.context,
                            "coords": "auto", "think": False, "hidden": False, "guests": True}
                           for m in self._models(look=True)]}

    def op_new_chat(self, v, **_):
        empty = [c for c in self.chats.all.values() if not c["items"]]
        if len(self.chats.all) - len(empty) >= 300:
            raise ModelError("You have 300 chats here. Delete some first.")
        for c in empty:
            self.chats.all.pop(c["id"])
        ms = self._models()
        return {"chat": self.chats.new("", ms[0].id if ms else "", "")}

    def op_open_chat(self, v, id, **_):
        return {"chat": self._chat(id)}

    def op_delete_chat(self, v, id, **_):
        if self.job and self.job.chat["id"] == id:
            raise ModelError("Stop this chat before deleting it.")
        self.chats.delete(id)
        self.tell({"ev": "chats", "chats": self.chats.list()})

    def op_set_chat(self, v, id, change, **_):
        c = self._chat(id)
        if "model" in change:
            if change["model"] not in [m.id for m in self._models()]:
                raise ModelError("That model is not shared with you.")
            c["model"] = change["model"]
            if c["items"]:
                self.chats.save(c)
        self.tell({"ev": "chat", "chat": {k: c[k] for k in c if k != "items"}})

    def op_send(self, v, id, text, kind="chat", picture=None, **_):
        c, text = self._chat(id), str(text).strip()
        if picture:
            raise ModelError("Pictures cannot be sent to the models from a guest account.")
        if kind != "chat":
            raise ModelError("Guests can chat, but not use the screen of this machine.")
        if not text:
            return
        if len(text) > 30000:
            raise ModelError("That message is too long.")
        with self.lock:
            if self.job:
                if self.job.chat is not c:
                    raise ModelError("Another chat of yours is still answering. Stop it or wait for it to finish.")
                if self.now["name"] == "paused":
                    return self.job.agent.answer("resume", text)
                if self.job.agent._said.qsize() >= 5:       # words added while it works: a few wait, not thousands
                    raise ModelError("Several of your messages are already waiting. Let it answer first.")
                self.tell({"ev": "queued", "chat": id, "text": text})
                return self.job.agent.say(text)
            if len(c["items"]) > 3000:
                raise ModelError("This chat has become very long. Start a new one.")
            try:                                     # what one person's chats may take on the owner's disk
                kept = sum(f.stat().st_size for f in (self.folder / "chats").glob("*.json"))
            except OSError:
                kept = 0
            if kept > 300_000_000:
                raise ModelError("Your chats here take more than 300 MB. Delete some old ones first.")
            model = next((m for m in self._models() if m.id == c["model"]), None)
            if model is None:
                raise ModelError("The owner of this machine has not shared a model with you yet." if not self._models()
                                 else "Pick a model first.")
            job = Job(self, c)
            me = self.e.person(self.name) or {}
            own = None
            if me.get("box"):                        # a computer of their own: the tools work in their container
                own = self._own()
            job.agent = ChatAgent(c["items"], self.folder, Client(model), Client(model), None, self.e.cfg, job,
                                  guest=self.name, guest_images=me.get("images"), guest_per_hour=int(me.get("per_hour", 12)),
                                  box=own)
            self.job = job
        if c["title"] == "New chat":
            c["title"] = " ".join(text.split())[:60]
        job.add({"t": "user", "text": text, "kind": "chat"})
        self.tell({"ev": "chats", "chats": self.chats.list()})
        self.set_state("starting", "", job)
        job.agent.start()

    def op_stop(self, v=None, **_):
        if self.job:
            self.job.agent.stop()

    def op_pause(self, v, **_):
        if self.job:
            self.job.agent.pause()

    def op_answer(self, v, kind, **_):
        if self.job and kind == "resume" and self.now["name"] == "paused":
            self.job.agent.answer(kind)


class Engine:
    def __init__(self):
        self.cfg, self.chats, self.memory = Settings.load(), Chats(), Memory()
        self.cfg.grow()
        # containers an earlier engine left running have nobody behind their gate and nobody counting their disk
        threading.Thread(target=lambda: shutil.which("podman") and box.stop_strays(), daemon=True).start()
        self.cfg.folder = self.cfg.folder or str(Path.home())
        if self.cfg.tuned < 1:                       # settings saved by an older version: move its old default along
            if self.cfg.image_side == 1280:
                self.cfg.image_side = 1600           # 11 of 12 test tasks finished at 1600, 11 of 16 at 1280
            if self.cfg.settle == 1.0:
                self.cfg.settle = 1.5                # now an upper limit, not a fixed wait
            self.cfg.tuned = 1
            self.cfg.save()
        self.lib, self.lock = Library(self.cfg), threading.RLock()
        self.viewers, self.desktop = [], None
        self.asked = {}                                              # chat id -> when its question appeared
        self.all_conns = set()                                       # every open connection, also those that never said hello
        self.jobs, self.states, self.screen_job = {}, {}, None      # by chat id; the one job that holds the screen
        self.adding, self.cancel_add, self.ticket, self.last_frame = False, threading.Event(), 0, None
        self.quiet_since, self.sides = time.monotonic(), {}

    # ---- talking to windows -----------------------------------------------------------
    def watchers(self):
        return [v for v in list(self.viewers) if v.guest is None]

    def tell(self, msg):
        for v in self.watchers():                 # news about the owner's work never goes to a guest
            v.send(msg)

    def person(self, name):
        """One guest's account: {"name", "added", "on", "images", "per_hour", "seen"}, or None."""
        return next((g for g in self.cfg.guests if g.get("name") == name), None)

    @staticmethod
    def tag(person) -> str:
        """A short mark of one invitation, part of the container's name: a new person under an old name gets a new one."""
        import hashlib
        return hashlib.sha1(str(person.get("added", "")).encode()).hexdigest()[:8]

    def side(self, name):
        """The guest's side of things, as long as the owner still has them on the list and their account is on."""
        g = self.person(name)
        if g is None or g.get("on") is False:
            return None
        if name not in self.sides:
            made = GuestSide(self, name)             # (reads their chats from disk)
            self.sides.setdefault(name, made)
        return self.sides[name]

    def tell_and_wait(self, msg, limit=1.5):
        """For things a window on this very screen must finish before we go on."""
        self.ticket += 1
        n = self.ticket
        self.tell({**msg, "ack": n})
        end = time.monotonic() + limit
        while any(v.local and v.acked < n for v in list(self.viewers)) and time.monotonic() < end:
            time.sleep(0.005)

    def set_state(self, name, detail, job):
        id_ = job.chat["id"]
        now = {"ev": "state", "name": name, "detail": detail, "chat": id_, "screen": job.on_screen,
               "host": job.host.id if job.host is not None and job.on_screen else "",
               **({"prompt": job.prompt} if name == "typing" else {})}
        with self.lock:
            if name == "idle":
                self.jobs.pop(id_, None)
                self.states.pop(id_, None)
                self.quiet_since = time.monotonic()
            else:
                if name == "waiting" and self.states.get(id_, {}).get("name") != "waiting":
                    self.asked[id_] = time.monotonic()
                self.states[id_] = now
        self.tell(now)
        if name == "idle":
            self.tell({"ev": "chats", "chats": self.chats.list()})

    def take_screen(self, job) -> bool:
        with self.lock:
            if self.screen_job in (None, job):
                self.screen_job = job
                return True
            return False

    def free_screen(self, job):
        with self.lock:
            if self.screen_job is job:
                self.screen_job = None

    def screen(self):
        with self.lock:                           # asked for by chats and by the live picture at the same time
            if self.desktop is None:
                self.desktop = open_desktop()
            return self.desktop

    def frame(self, img, viewers=None):
        ready = [v for v in viewers or list(self.viewers) if v.watch and not v.frame_out]
        if not ready:
            return
        msg = {"ev": "frame", "size": list(img.size), "jpeg": jpeg64(img, 1600, 72), "mouse": self._mouse(img.size),
               "who": self.screen_job.who if self.screen_job else ""}
        for v in ready:
            v.frame_out = True
            v.send(msg)

    def _mouse(self, size):
        """Where the pointer is, as a share of the screen: a screenshot does not show it."""
        try:
            x, y = self.desktop.position()
            return [x / size[0], y / size[1]]
        except Exception:
            return None

    def _film(self):
        """Live picture: only while somebody watches, and only when something changed."""
        while True:
            time.sleep(0.2)
            if on_wayland() or not any(v.watch for v in list(self.viewers)):
                self.last_frame = None
                continue
            try:
                img = self.screen().capture()
            except Exception as e:
                self.desktop = None if not self.jobs else self.desktop
                self.tell({"ev": "noscreen", "text": str(e)})
                time.sleep(4)
                continue
            tiny = (img.resize((320, 180)).tobytes(), self._mouse(img.size))     # the pointer moving counts as a change
            if tiny != self.last_frame and any(v.watch and not v.frame_out for v in self.viewers):
                self.last_frame = tiny
                self.frame(img)

    # ---- requests ---------------------------------------------------------------------
    def op_hello(self, v, local=False, **_):
        v.local = bool(local)
        return {"version": __version__, "host": socket.gethostname(), "settings": self._settings(), "me": v.id,
                "chats": self.chats.list(), "states": list(self.states.values()), "busy": bool(self.jobs),
                "state": next(iter(self.states.values()), {"ev": "state", "name": "idle", "detail": "", "chat": "",
                                                           "screen": False})}

    def _settings(self):
        c = self.cfg
        return {"mode": c.mode, "commands": c.commands, "image_side": c.image_side, "max_steps": c.max_steps,
                "model": c.model, "screen_model": c.screen_model, "folder": c.folder,
                "servers": [s["url"] for s in c.servers], "protected": c.protected, "fenced": shell.fenced(),
                "talk_rounds": c.talk_rounds, "claude_cli": c.claude_cli, "claude_found": bool(shutil.which("claude")),
                "image_server": c.image_server, "guest_images": c.guest_images,
                "web_reading": c.web_reading, "search_server": c.search_server}

    def op_settings(self, v, change, **_):
        ok = {k: change[k] for k in ("mode", "commands", "image_side", "max_steps", "talk_rounds", "claude_cli", "guest_images",
                                     "web_reading") if k in change}
        if "search_server" in change:
            url = str(change["search_server"]).strip().rstrip("/")
            if url and not re.fullmatch(r"https?://[A-Za-z0-9.\-\[\]:]+(:\d+)?(/[\w./\-]*)?", url):
                raise ModelError("The search service's address should look like http://127.0.0.1:8888")
            ok["search_server"] = url
        if "image_server" in change:                 # only an address on this machine or its own networks is asked
            url = str(change["image_server"]).strip().rstrip("/")
            if url and not re.fullmatch(r"https?://[A-Za-z0-9.\-\[\]:]+(:\d+)?(/[\w./\-]*)?", url):
                raise ModelError("The picture server's address should look like http://127.0.0.1:1234")
            ok["image_server"] = url
        if "protected" in change:
            if self.jobs:
                raise ModelError("Change the protected places when no chat is working.")
            ok["protected"] = [str(p).strip() for p in change["protected"] if str(p).strip()][:200]
        if ok.get("mode", ASK_ALL) not in (ASK_ALL, ASK_COMMANDS, ASK_NEVER):
            raise ValueError("Unknown mode")
        order = [ASK_ALL, ASK_COMMANDS, ASK_NEVER]
        looser = "mode" in ok and order.index(ok["mode"]) > order.index(self.cfg.mode)
        looser = looser or (ok.get("commands") and not self.cfg.commands) or (ok.get("web_reading") and not self.cfg.web_reading)
        if looser and self.jobs:
            # A model working on the screen could otherwise click its own leash off in a Sparky window.
            raise ModelError("While a model is working, Sparky can only be told to ask more, not less. "
                             "Stop the model or wait until it is done, then change this.")
        if "mode" in ok and ok["mode"] != self.cfg.mode:
            note(f"\"When to ask you\" changed from {self.cfg.mode} to {ok['mode']} by {who(v.conn)}")
        models_change = "claude_cli" in ok and bool(ok["claude_cli"]) != self.cfg.claude_cli
        self.cfg.update(ok)
        self.cfg.save()
        self.tell({"ev": "settings", "settings": self._settings(), "by": v.id})
        if models_change:
            self.tell({"ev": "models", "models": self.lib.refresh()})

    def op_memory(self, v, **_):
        return {"notes": self.memory.texts(), "listed": self.memory.listed()}

    def op_set_memory(self, v, notes, **_):
        self.memory.replace(notes if isinstance(notes, list) else [])
        return {"notes": self.memory.texts(), "listed": self.memory.listed()}

    def op_tidy_memory(self, v, **_):
        """A model proposes a cleaner list: duplicates merged, outdated notes gone. Nothing changes until the owner saves it."""
        from .memory import KINDS
        notes = self.memory.listed()
        if len(notes) < 2:
            return {"proposal": notes}
        model = self.lib.get(self.cfg.model)
        ask = ("These are notes an AI assistant keeps about its owner, the owner's computer and projects. Tidy the list: "
               "merge notes that say the same, drop ones that contradict a newer one or only mattered for one finished "
               "task, keep everything else word for word. Do not invent anything. Answer with a JSON list only, each "
               'entry {"kind": "you" | "machine" | "project", "text": "..."}.\n\n'
               + json.dumps([{"kind": n["kind"], "text": n["text"]} for n in notes], ensure_ascii=False, indent=1))
        r = Client(model).chat([{"role": "user", "content": ask}], lambda: False, lambda *a: None)
        found = re.search(r"\[.*\]", r.text, re.S)
        try:
            out = [{"kind": n["kind"] if n.get("kind") in KINDS else "machine", "text": " ".join(str(n["text"]).split())}
                   for n in json.loads(found[0]) if isinstance(n, dict) and str(n.get("text", "")).strip()]
        except (TypeError, ValueError, KeyError):
            raise ModelError(f"{model.label} did not answer with a list. Try again, or tidy the notes by hand.") from None
        if len(out) > len(notes):
            raise ModelError(f"{model.label} added notes instead of tidying. Nothing was changed.")
        return {"proposal": out}

    def _people(self):
        """The accounts as the People page shows them: each with what it may do and what it has done."""
        out = []
        for g in self.cfg.guests:
            folder, chats, pictures = data_dir() / "guests" / g["name"] / "chats", 0, 0
            try:
                for f in folder.glob("*.json"):
                    chats += 1
                    pictures += f.read_text("utf-8", "replace").count('"picture": "')
            except OSError:
                pass
            files = 0
            if g.get("box"):                         # looked at only: asking for a person's Box here would reset its limits
                b = box.peek(g["name"])
                folder = data_dir() / "guests" / g["name"] / "files"
                files = b.size() if b is not None else (box.usage(folder) or (0, 0))[0] if folder.is_dir() else 0
                files = min(files, 1 << 50)          # (a count that could not be made shows as full, not as a crash)
            out.append({"name": g["name"], "added": g.get("added", ""), "on": g.get("on") is not False,
                        "images": g.get("images", self.cfg.guest_images), "per_hour": int(g.get("per_hour", 12)),
                        "seen": g.get("seen", 0), "here": any(w.guest == g["name"] for w in list(self.viewers)),
                        "chats": chats, "pictures": pictures,
                        "box": bool(g.get("box")), "internet": bool(g.get("internet")), "files": files,
                        **{k: float(g.get(k) or v) for k, v in box.DEFAULTS.items()}})
        return out

    def op_guests(self, v, **_):
        # "boxes": why people cannot have a computer of their own on this machine ("" = they can), and how far setting up is
        return {"guests": self._people(), "boxes": box.available(), "boxes_state": box._building["state"] or
                ("ready" if not box.available() and box.image_ready() else "")}

    def op_set_guest(self, v, name, change, **_):
        """Switch one person's account on or off, or change what it may do."""
        g = self.person(name)
        if g is None:
            raise ModelError(f"There is nobody called {name}.")
        if "on" in change:
            g["on"] = bool(change["on"])
        if "images" in change:
            g["images"] = bool(change["images"])
        if "per_hour" in change:
            g["per_hour"] = max(0, min(200, int(change["per_hour"])))
        if change.get("box") and not g.get("box"):
            if why := box.available():
                raise ModelError(why)
            box.build()                              # in the background, once per version: a few minutes the first time
        for k, lo, hi in (("memory", 0.5, 16), ("cpus", 0.5, 8), ("disk", 1, 500)):
            if k in change:
                g[k] = max(lo, min(hi, float(change[k])))
        for k in ("box", "internet"):
            if k in change:
                g[k] = bool(change[k])
        self.cfg.save()
        b = box.peek(name)
        if g.get("on") is False or not g.get("box"):
            # Their computer is switched off (or the whole account): the chat that is running in it stops, and the
            # Box its chats hold starts nothing any more. Switched on again, they get a fresh one.
            if (side := self.sides.get(name)) is not None and (b is not None or g.get("on") is False):
                side.op_stop()
            box.retire(name)
        elif b is not None and not g.get("internet"):
            b.gate.cut()                             # what is open now is closed, not only what comes next
        if g.get("on") is False:                      # shown the door now, not at their next message
            self.sides.pop(name, None)
            for w in list(self.all_conns):
                if w.guest == name:
                    try:
                        w.conn.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
        return {"guests": self._people()}

    def op_invite_guest(self, v, name, **_):
        name = guests.clean_name(name)
        if any(g["name"] == name for g in self.cfg.guests):
            raise ModelError(f"There is already a guest called {name}. Remove them first to make a new invitation.")
        old = data_dir() / "guests" / name
        if old.exists():                             # chats of an earlier guest of that name are not this one's to read
            old.rename(old.with_name(f"{name}.removed-{int(time.time())}"))
        got = guests.invite(name, Path(__file__).resolve().parent.parent / "run")
        # "images" is left out until the owner sets it for this person: until then the general switch in Settings counts
        self.cfg.guests = self.cfg.guests + [{"name": name, "added": got["added"], "on": True, "per_hour": 12, "seen": 0}]
        self.cfg.save()
        return {"invite": got, "guests": self._people()}

    def op_remove_guest(self, v, name, **_):
        guests.remove(name)
        gone = self.person(name)
        # First they are off the list and out of the door, then the container goes: a request of theirs arriving in
        # between would otherwise start a fresh one.
        self.cfg.guests = [g for g in self.cfg.guests if g["name"] != name]
        self.cfg.save()
        if side := self.sides.pop(name, None):
            side.op_stop()
        for w in list(self.all_conns):
            if w.guest == name:                   # show them the door now, not at their next message
                try:
                    w.conn.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        if gone is not None and not box.forget(name, self.tag(gone)):          # now, and checked: the files stay in their folder
            note(f"The container of {name} could not be removed; it carries their invitation's mark and is never reused.")
        return {"guests": self._people()}

    def op_models(self, v, fresh=False, **_):
        return {"models": self.lib.refresh(bool(fresh))}

    def op_model_options(self, v, id, options, **_):
        self.tell({"ev": "models", "models": self.lib.set_options(id, options)})

    def op_find_gguf(self, v, **_):
        return {"files": find_gguf()}

    def op_add(self, v, how, **a):
        with self.lock:
            if self.adding:
                raise ModelError("Another model is still being added.")
            self.adding = True
            self.cancel_add.clear()

        def progress(text, share):
            self.tell({"ev": "adding", "text": text, "share": share})

        def work():
            bad = False
            try:
                if how == "name":
                    text = self.lib.download(a["name"], progress, self.cancel_add.is_set)
                elif how == "file":
                    text = self.lib.import_gguf(a["path"], a.get("eyes", ""), a.get("name", ""), progress,
                                                self.cancel_add.is_set)
                else:
                    text = self.lib.add_server(a["url"], a.get("key", ""))
            except Cancelled:
                text, bad = "Cancelled.", True
            except Exception as e:
                text, bad = str(e) or type(e).__name__, True
            finally:
                self.adding = False
            self.tell({"ev": "added", "text": text, "bad": bad})
            if not bad:
                self.tell({"ev": "models", "models": self.lib.refresh(fresh=True)})
        threading.Thread(target=work, daemon=True).start()

    def op_cancel_add(self, v, **_):
        self.cancel_add.set()

    def op_forget_server(self, v, url, **_):
        self.cfg.servers = [s for s in self.cfg.servers if s["url"] != url]
        self.cfg.save()
        self.tell({"ev": "settings", "settings": self._settings()})
        self.tell({"ev": "models", "models": self.lib.refresh(fresh=True)})

    def _chat(self, id):
        if id not in self.chats.all:
            raise KeyError("That chat no longer exists.")
        return self.chats.all[id]

    def op_new_chat(self, v, **_):
        return {"chat": self.chats.new(self.cfg.folder, self.cfg.model, self.cfg.screen_model)}

    def op_open_chat(self, v, id, **_):
        return {"chat": self._chat(id)}

    def op_delete_chat(self, v, id, **_):
        if id in self.jobs:
            raise ModelError("Stop this chat before deleting it.")
        self.chats.delete(id)
        self.tell({"ev": "chats", "chats": self.chats.list()})

    def op_folders(self, v, path="", **_):
        """The folders inside one folder of this machine, for choosing a working folder in the window.
        Names only, never files; protected places are neither listed nor opened."""
        f = Path(str(path) or self.cfg.folder or "~").expanduser()
        try:
            f = f.resolve()
        except OSError:
            f = Path.home()
        while not f.is_dir() and f != f.parent:
            f = f.parent                             # a folder that is gone: the nearest one above it
        locked = self.cfg.locked()
        if any(f == r or f.is_relative_to(r) for r in locked):
            raise ModelError(f"{f} is one of your protected places, so it is not shown.")
        names, hidden = [], 0
        try:
            for e in os.scandir(f):
                try:
                    if not e.is_dir():
                        continue
                    if any(Path(e.path).resolve() == r for r in locked):
                        continue
                except OSError:
                    continue
                if e.name.startswith("."):
                    hidden += 1
                names.append(e.name)
        except PermissionError:
            raise ModelError(f"This user may not look into {f}.") from None
        except OSError as err:
            raise ModelError(f"{f} cannot be read: {err.strerror or err}") from None
        names.sort(key=lambda n: (n.startswith("."), n.lower()))
        return {"path": str(f), "parent": str(f.parent) if f.parent != f else "", "folders": names[:2000],
                "hidden": hidden, "home": str(Path.home()), "more": max(0, len(names) - 2000)}

    # ---- the owner's "Files" window: the same requests as a guest's, on this machine itself (files.py)
    def _files(self):
        return Files(self.cfg.locked(), work=self.cfg.folder)

    def op_my_files(self, v, path="", **_):
        return self._files().tree(path)

    def op_find_files(self, v, words, path="", **_):
        return self._files().find(path, str(words)[:200])

    def op_my_file(self, v, path, **_):
        return self._files().get(path)

    def op_put_file(self, v, name, data, path="", **_):
        return self._files().put(name, data, path)

    def op_make_folder(self, v, path, **_):
        return self._files().make(path)

    def op_move_file(self, v, path, to, **_):
        return self._files().move(path, to)

    def op_drop_file(self, v, path, **_):
        return self._files().drop(path)

    def op_set_chat(self, v, id, change, **_):
        c = self._chat(id)
        if "partners" in change:                  # the other models at this chat's round table
            c["partners"] = [str(p) for p in change["partners"] if p and p != change.get("model", c["model"])][:4]
        if "folder" in change:
            f = Path(change["folder"]).expanduser()
            if not f.is_dir():
                raise ModelError(f"There is no folder {f} on this machine.")
            c["folder"] = self.cfg.folder = str(f.resolve())
        for k in ("model", "screen_model"):
            if k in change:
                c[k] = change[k]
                setattr(self.cfg, k, change[k])
        self.cfg.save()
        if c["items"]:
            self.chats.save(c)
        self.tell({"ev": "chat", "chat": {k: c[k] for k in c if k != "items"}})

    def op_viewers(self, v, **_):
        """The windows connected right now (for the test tools: which one is on the other computer)."""
        return {"viewers": [{"id": x.id, "local": bool(x.local), "me": x is v} for x in self.viewers
                            if not x.gone and x.guest is None]}

    def op_hands(self, v, host, do, a=None, limit=30, **_):
        """Pass one request to the computer another window runs on, and give back its answer. For the task set
        that measures work on that computer (tools/bench). That window still decides: it refuses unless its
        owner switched "On: this PC" on there, and commands unless they allowed those."""
        # Off unless switched on for a while by a file in Sparky's own (protected) folder, which the task set
        # writes when it starts: this way in asks nobody, shows no panel and knows no trading rule of its own.
        try:
            until = float((data_dir() / "relay.on").read_text().strip())
        except (OSError, ValueError):
            until = 0.0
        if time.time() > until:
            raise ModelError("The test relay is switched off.")
        if self.screen_job is not None:
            raise ModelError("A chat is using a screen right now. The relay waits for it to finish.")
        target = next((x for x in self.viewers if x.id == host and not x.gone and x.guest is None and x is not v), None)
        if target is None:
            raise ModelError("No such window is connected.")
        desk = RemoteDesktop.__new__(RemoteDesktop)
        desk.v, desk._n = target, target.seq
        return {"result": desk._call(str(do), limit=min(float(limit), 200), **(a if isinstance(a, dict) else {}))}

    def op_hands_done(self, v, n, ok=False, result=None, error="", **_):
        if box := v.calls.get(n):
            box[1] = {"ok": bool(ok), "result": result, "error": error}
            box[0].set()

    def op_send(self, v, id, text, kind="chat", picture=None, where="", os="", **_):
        c, text = self._chat(id), text.strip()
        if not text and picture:
            text = "Look at this picture."
        if not text:
            return
        with self.lock:
            if id in self.jobs:
                if picture:
                    raise ModelError("Wait until it has finished before sending a picture.")
                return self._steer(self.jobs[id], text)
            if picture:
                if kind != "chat" or c.get("partners"):
                    raise ModelError("A picture can go with a normal chat message only.")
                if self.lib.get(c["model"]).vision is False:
                    raise ModelError(f"{self.lib.get(c['model']).label} cannot see pictures. Choose a model that can.")
                picture = own_jpeg(picture)
            if len(self.jobs) >= 8:
                raise ModelError("Eight chats are working at once. Wait for one to finish, or stop one.")
            model = self.lib.get(c["model"])
            screen_model = self.lib.get(c["screen_model"]) if c["screen_model"] else model
            job = Job(self, c)
            if where == "window" and v is not None:      # work on the computer this window runs on, not on this machine
                job.host = v

            def screen():
                job.desk = RemoteDesktop(job.host) if job.host is not None else self.screen()
                return job.desk
            if kind == "screen":
                if screen_model.vision is False:
                    raise ModelError(f"{screen_model.label} cannot see pictures, so it cannot use the screen. "
                                     "Choose a screen model that can.")
                job.agent = Agent(text, Client(screen_model), screen(), self.cfg, job)
                if not self.take_screen(job):
                    raise ModelError("Another chat is using the screen right now. Wait for it to finish, or stop it.")
                job.on_screen, job.who = True, screen_model.label
                job.hosting(True)
            elif partners := [self.lib.get(p) for p in c.get("partners", []) if p != c["model"]]:
                job.agent = Talk(c["items"], [Client(m) for m in [model, *partners]], self.cfg, job)
            else:
                helpers = {m.label: m for m in self.lib.models.values() if not m.hidden and m.id != model.id}
                job.agent = ChatAgent(c["items"], c["folder"], Client(model), Client(screen_model), screen,
                                      self.cfg, job, memory=self.memory, helpers=helpers,
                                      screen_os=(os if os in ("Windows", "macOS", "Linux") else "Windows")
                                      if job.host is not None else "")
            self.jobs[id] = job
        if c["title"] == "New chat":
            c["title"] = " ".join(text.split())[:60]
        job.add({"t": "user", "text": text, "kind": kind, **({"picture": picture} if picture else {})})
        self.tell({"ev": "chats", "chats": self.chats.list()})
        self.set_state("starting", "", job)
        job.agent.start()

    def _steer(self, job, text):
        """A message while it works: an answer, a correction, or something to pick up next."""
        name, a = self.states.get(job.chat["id"], {}).get("name"), job.agent
        if name == "waiting":
            job.add({"t": "user", "text": text})
            a.answer("skip", text)
        elif name in ("paused", "asking"):
            if job.on_screen:
                job.add({"t": "user", "text": text})
            a.answer("resume", text)
        else:
            if job.on_screen:
                job.add({"t": "user", "text": text})
            else:                                    # it becomes a part of the chat when it is read; until then the windows show it waiting
                self.tell({"ev": "queued", "chat": job.chat["id"], "text": text})
            a.say(text)

    def _picked(self, id):
        """The jobs a button press is meant for: the chat it names, or every one when it names none."""
        return [j for i, j in list(self.jobs.items()) if id in (None, i)]

    def op_answer(self, v, kind, id=None, **_):
        for job in self._picked(id):
            name = self.states.get(job.chat["id"], {}).get("name")
            if kind == "allow" and time.monotonic() - self.asked.get(job.chat["id"], 0) < 0.4:
                v.send(self.states.get(job.chat["id"]) or {"ev": "error", "text": ""})
                continue                             # no person reads a question that fast: a program, or a slipped click
            if (kind in ("allow", "skip") and name == "waiting") or (kind == "resume" and name in ("paused", "asking")):
                job.agent.answer(kind)

    def op_typed(self, v, id, n, text=None, **_):
        """What the owner typed for a waiting command (None: they closed the box). Passed on, never stored or logged."""
        if text is not None and (not isinstance(text, str) or len(text) > 4000 or re.search(r"[\x00-\x08\x0a-\x1f\x7f]", text)):
            raise ModelError("That cannot be typed: one line of ordinary text only.")
        job, now = self.jobs.get(id), self.states.get(id, {})
        if job is None or now.get("name") != "typing" or now["prompt"]["n"] != n:
            raise ModelError("That command is no longer waiting for this.")
        job.agent.answer("typed", (n, text))

    def op_pause(self, v, id=None, **_):
        for job in self._picked(id):
            job.agent.pause()

    def op_stop(self, v=None, id=None, **_):
        for job in self._picked(id):
            job.agent.stop()
        if id is None:                            # "stop everything" (the hotkey, quitting) means the guests' chats too
            for side in list(self.sides.values()):
                side.op_stop()

    def op_watch(self, v, on, **_):
        v.watch, v.frame_out, self.last_frame = bool(on), False, None

    def op_frame_ok(self, v, **_):
        v.frame_out = False

    def op_rect(self, v, rect, **_):
        v.rect = rect

    def op_ack(self, v, n, **_):
        v.acked = max(v.acked, n)

    def op_quit(self, v, **_):
        self.op_stop()
        box.stop_all()
        threading.Timer(0.3, os._exit, (0,)).start()

    # ---- connections -------------------------------------------------------------------
    def serve_one(self, conn):
        v = Viewer(conn)
        self.all_conns.add(v)
        try:
            if why := inside(conn):
                note(f"Turned away {who(conn)}: {why}. Programs a model starts may not talk to the engine.")
                return
            with conn.makefile("rb") as lines:       # bytes: the limit below is then a limit on memory, not on characters
                while True:
                    # A line without end would fill the memory: a guest gets room for a picture, the owner for more.
                    # (a guest's largest line is a file of 10 MB for their own folder, as base64)
                    most = 14_500_000 if v.guest is not None or not v.known else 40_000_000
                    line = lines.readline(most + 1)
                    if not line or len(line) > most:
                        break
                    if v.guest is not None and v.guest != "\0nobody":
                        # A guest's big line is one long piece of text (a file for their folder). One that is big AND
                        # full of structure costs a quarter of a second of the whole engine to take apart, and several
                        # hundred megabytes: such a line ends the connection, and so does sending more than a
                        # person's windows can need.
                        now = time.monotonic()
                        if now - getattr(v, "minute", 0) > 60:
                            v.minute, v.sent = now, 0
                        v.sent = getattr(v, "sent", 0) + len(line)
                        v.lines = getattr(v, "lines", 0) + 1 if now - getattr(v, "second", 0) < 10 else 1
                        if v.lines == 1:
                            v.second = now
                        if v.lines > 300:            # thirty requests a second, kept up for ten seconds: not a person
                            v.send({"ev": "error", "text": "Too many requests. The connection has been closed."})
                            break
                        if v.sent > 130_000_000 or (len(line) > 100_000
                                                    and line.count(b",") + line.count(b"[") + line.count(b"{") > 200):
                            v.send({"ev": "error", "text": "That was more than this connection takes. It has been closed."})
                            break
                    if v.guest == "\0nobody":         # turned away: it is told why a few times, then the line is closed
                        v.strikes = getattr(v, "strikes", 0) + 1
                        if v.strikes > 4:
                            break
                    req = json.loads(line.decode("utf-8"))
                    if not isinstance(req, dict) or not isinstance(req.get("op"), str):
                        break                        # not ours: close the connection without fuss
                    op, rid = req.pop("op"), req.pop("re", None)
                    # Slow ones get their own thread so Stop is always heard.
                    if op in ("models", "find_gguf", "model_options", "forget_server", "send", "tidy_memory"):
                        # (no more than a few at a time for one connection: a flood of lines is not a flood of threads)
                        if getattr(v, "slow", 0) >= (2 if v.guest is not None else 8):
                            if rid is not None:
                                v.send({"re": rid, "error": "Too many requests at once. Wait for the last ones to finish."})
                            continue
                        v.slow = getattr(v, "slow", 0) + 1

                        def one(op=op, rid=rid, req=req):
                            try:
                                self._do(v, op, rid, req)
                            finally:
                                v.slow -= 1
                        try:
                            threading.Thread(target=one, daemon=True).start()
                        except RuntimeError:         # the machine will not start another thread right now
                            v.slow -= 1
                            if rid is not None:
                                v.send({"re": rid, "error": "This machine is too busy for that right now."})
                    else:
                        self._do(v, op, rid, req)
        except (OSError, ValueError, KeyError, RecursionError):
            pass                                     # (a line nested a hundred thousand deep ends its connection, quietly)
        finally:
            self.all_conns.discard(v)
            if v in self.viewers:
                self.viewers.remove(v)
            self.quiet_since = time.monotonic()
            v.gone = True                            # ends anything waiting for this window's hands
            v.send(None)
            conn.close()

    @staticmethod
    def _shut(v):
        try:
            v.conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def _do(self, v, op, rid, req):
        fn = getattr(self, "op_" + op, None) if re.fullmatch(r"[a-z_]+", op) else None
        if op == "guest":
            # Said once by the guest bridge, before anything from the guest gets through. It cannot be taken
            # back, and a connection that tries it late or with a wrong name is shut out, not let in as owner.
            name = str(req.get("name"))
            # one person, a handful of windows: not a hundred. Every open connection counts, said hello or not;
            # counted and entered in one go, and one too many is told so and closed, not kept waiting.
            there = self.side(name) is not None      # outside the lock: it may read a person's chats from disk
            with self.lock:
                crowded = sum(1 for w in list(self.all_conns) if w.guest == name) >= 4
                ok = not crowded and not v.known and v.guest is None and there
                off = not crowded and not v.known and v.guest is None and (self.person(name) or {}).get("on") is False
                # an account that is switched off keeps its name, so that it is told why nothing works; it still gets nothing
                v.guest, v.known = (name if ok or off else "\0nobody"), True
            if crowded:
                v.send({"ev": "error", "text": "This account has too many windows connected. Close one and try again."})
                threading.Timer(0.5, lambda: self._shut(v)).start()
            return
        v.known = True
        if v.guest is not None:
            side = self.side(v.guest)
            if op in QUIET_OPS and side:
                return
            fn = getattr(side, "op_" + op, None) if side and op in GUEST_OPS else None
            if fn is None:
                if rid is not None:
                    off = (self.person(v.guest) or {}).get("on") is False
                    v.send({"re": rid, "error": "Guests cannot do that." if side else
                            "The owner has switched your account off for now." if off else
                            "This invitation is no longer valid. Ask the owner for a new one."})
                return
        try:
            if fn is None:
                raise ValueError(f"Unknown request {op}. Update Sparky on both machines.")
            out = {"re": rid, **(fn(v, **req) or {})}
        except Exception as e:
            out = {"re": rid, "error": (e.args[0] if isinstance(e, KeyError) and e.args else str(e)) or type(e).__name__}
        if rid is not None:
            v.send(out)
        if op == "hello" and "error" not in out and v not in self.viewers:
            self.viewers.append(v)               # from here on it gets the news too (once, however often it says hello)

    def _hotkey(self):
        """Ctrl+Shift+F12 on this machine's own keyboard stops everything."""
        if on_wayland() or not os.environ.get("DISPLAY"):
            return
        try:
            from pynput.keyboard import GlobalHotKeys
            k = GlobalHotKeys({"<ctrl>+<shift>+<f12>": self.op_stop})
            k.daemon = True
            k.start()
        except Exception:
            pass

    def serve(self):
        path = socket_path()
        lock = open(os.open(data_dir() / "engine.lock", os.O_WRONLY | os.O_CREAT, 0o600), "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return                               # another engine is already running
        path.unlink(missing_ok=True)
        old = os.umask(0o177)
        srv = socket.socket(socket.AF_UNIX)
        srv.bind(str(path))
        os.umask(old)
        srv.listen(8)
        srv.settimeout(5)
        self._hotkey()
        threading.Thread(target=self._film, daemon=True).start()
        while True:
            try:
                conn, _ = srv.accept()
            except OSError as e:
                if not isinstance(e, TimeoutError):  # out of file handles for a moment: the engine stays up
                    time.sleep(0.5)
                    continue
                idle = time.monotonic() - self.quiet_since > 600
                if idle and not (self.viewers or self.jobs or self.adding):
                    box.stop_all()
                    return
                continue
            conn.setblocking(True)
            try:
                threading.Thread(target=self.serve_one, args=(conn,), daemon=True).start()
            except RuntimeError:                     # no thread to be had: this caller is turned away, the engine stays
                conn.close()


def dial(start=True) -> socket.socket:
    """Connect to the engine on this machine, starting it if needed."""
    def attempt():
        s = socket.socket(socket.AF_UNIX)
        try:
            s.connect(str(socket_path()))
            return s
        except OSError:
            s.close()
            return None
    if s := attempt():
        return s
    if start:
        log = open(os.open(data_dir() / "engine.log", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb")
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).parent.parent)}
        subprocess.Popen([sys.executable, "-m", "deskhand", "engine"], stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                         start_new_session=True, env=env, cwd=Path(__file__).parent.parent)   # never a stray "deskhand" folder
        for _ in range(100):
            time.sleep(0.1)
            if s := attempt():
                return s
    raise OSError("The Sparky engine did not start. See ~/.local/share/deskhand/engine.log")


def run_engine():
    join_session()
    try:                                             # told to end (a logout, a shutdown): people's containers are stopped first
        import signal
        signal.signal(signal.SIGTERM, lambda *a: (box.stop_all(), os._exit(0)))
    except (ValueError, OSError):
        pass
    if (watch := os.environ.get("DESKHAND_DIE_WITH", "")).isdigit():
        # Started by a test run: it ends when that run is gone, however the run ended. (Six engines of killed
        # test runs were found a day later, still holding their models' stand-ins.)
        def gone():
            while os.path.exists(f"/proc/{watch}"):
                time.sleep(2)
            os._exit(0)
        threading.Thread(target=gone, daemon=True).start()
    Engine().serve()


def bridge(guest=None):
    """Runs at the far end of an SSH connection: passes lines between it and the engine.
    For a guest, the first thing the engine hears is who this is; the guest cannot say otherwise."""
    s = dial()
    if guest is not None:
        s.sendall(json.dumps({"op": "guest", "name": guest}).encode() + b"\n")
    sys.stdout.write(json.dumps({"ev": "bridge", "version": __version__}) + "\n")
    sys.stdout.flush()

    def down():
        while data := s.recv(65536):
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()
        os._exit(0)
    threading.Thread(target=down, daemon=True).start()
    while data := sys.stdin.buffer.raw.read(65536):
        s.sendall(data)
    os._exit(0)
