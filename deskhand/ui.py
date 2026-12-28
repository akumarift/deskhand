"""The window: machines and chats on the left, the talk in the middle, the live screen on the right."""
import os
import sys
import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QImage, QTextCursor
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QProgressBar, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QScrollArea, QSizePolicy, QSplitter, QSystemTrayIcon,
                               QVBoxLayout,
                               QWidget)

from . import __version__, link, update
DOING = {"run_command": "running a command", "write_file": "writing a file", "edit_file": "changing a file", "read_file": "reading a file",
         "search": "searching", "list_files": "looking in a folder", "read_web": "reading a web page", "web_search": "searching the web",
         "use_screen": "using the screen", "ask_model": "asking another model", "make_image": "making a picture"}
HERE_OS = {"win32": "Windows", "darwin": "macOS"}.get(sys.platform, "Linux")
from .dialogs import MachineDialog, ModelsDialog, SettingsDialog, TypeDialog
from .settings import ASK_ALL, ASK_COMMANDS, ASK_NEVER, ViewerSettings, menu_models
from .widgets import (fit_window, night_palette, CARDS, ON_LINUX, STYLE, MiniWatch, app_icon, app_picture, deeds, arrows, Input, LiveView, Marker, Panel, Prose, Steps, button, clip,
                      label,
                      picture64)

HERE = "This computer"
IDLE = {"ev": "state", "name": "idle", "detail": "", "chat": "", "screen": False}
MODES = [(ASK_ALL, "Ask before every change"), (ASK_COMMANDS, "Ask before commands"), (ASK_NEVER, "Never ask")]
TIPS = ["Files are changed, commands run and clicks made only after you allow each one.",
        "Files in the working folder and clicks go ahead without asking. Commands still wait for you.",
        "Everything goes ahead at once, commands included."]
BUSY = {"starting": "Starting", "looking": "Looking at the screen", "thinking": "Thinking", "acting": "Working",
        "waiting": "Waiting for you", "paused": "Paused", "asking": "Has a question", "typing": "Needs you to type something"}


IDEAS = ("Look at the files in this folder and tell me what is there.", "Write a small program, test it and show me that it works.",
         "Check how this machine is doing: disk, memory and anything that failed.")


class Post(QObject):
    """Moves work from other threads into the window's thread."""
    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(lambda fn: fn())

    def wait(self, fn):
        done, box = threading.Event(), []

        def run():
            try:
                box.append(fn())
            finally:
                done.set()
        self.call.emit(run)
        done.wait()
        return box[0] if box else None


class Owner:
    """Asks the person the questions that come up while connecting."""

    def __init__(self, win):
        self.w = win

    def _yes(self, text, yes):
        return self.w.post.wait(lambda: confirm(self.w, text, yes))

    def trust(self, text):
        return self._yes(text, "Connect")

    def install(self, text):
        return self._yes(text, "Install")

    def password(self, text):
        def ask():
            fit_window(self.w)                    # the question opens over the window: that must be on a screen
            pw, ok = QInputDialog.getText(self.w, "Sign in", text, QLineEdit.Password)
            return pw if ok else None
        return self.w.post.wait(ask)

    def progress(self, text):
        self.w.post.call.emit(lambda: self.w.show_blank(text))


class Main(QWidget):
    def __init__(self):
        super().__init__()
        self.cfg, self.post = ViewerSettings.load(), Post()
        self.link, self.where, self.local, self.attempt = None, "", False, 0
        self.settings, self.models, self.chat, self.state = {}, [], {}, {"name": "idle", "chat": "", "screen": False}
        self.rows, self.speaker, self.live_row, self.models_dialog, self.origin = [], "", None, None, (0, 0)
        self.its, self.bunches, self.shown = [], {}, set()   # what the rows show; the folded runs of commands; those the owner opened
        self.since, self.aside, self.guest = 0.0, False, ""
        self.states, self.listed = {}, []           # what each chat is doing; the chats in the list
        self.typing, self.typed_for = None, set()   # the box for a command that waits for something typed; those answered
        self.panel, self.markers = Panel(), [Marker(), Marker()]
        self.mini = MiniWatch()                      # the small on-top panel for watching another machine
        self.mini.stop.connect(lambda: self.ask("stop", id=self._screen_chat()))
        self.mini.back.connect(lambda: self.small.setChecked(False))
        self.setObjectName("main")
        self.setWindowTitle(f"Sparky {__version__}")
        self.retries, self.opening = 0, ""           # automatic tries to get a lost connection back
        self.me, self.hosting, self.here, self.hands, self.hotkey = "", False, False, None, None   # work on THIS computer
        area = self.screen().availableGeometry()
        self.resize(min(1360, area.width() - 60), min(860, area.height() - 60))
        self.setMinimumSize(760, 520)
        self._build()
        self.panel.allow.connect(lambda: self._answer("allow", self._screen_chat()))
        self.panel.skip.connect(lambda: self._answer("skip", self._screen_chat()))
        self.panel.pause.connect(lambda: self.ask("pause", id=self.chat.get("id")))
        self.panel.stop.connect(lambda: self.ask("stop", id=self._screen_chat()))
        self.panel.moved.connect(self._track_panel)
        self.clock = QTimer(self, interval=1000, timeout=self._tick)
        self.clock.start()
        self._fill_machines()
        QTimer.singleShot(0, self._first_connection)
        QTimer.singleShot(4000, self._look_for_update)
        self.news_clock = QTimer(self, interval=24 * 3600 * 1000, timeout=self._look_for_update)
        self.news_clock.start()

    # ---- layout ----------------------------------------------------------------------
    def _build(self):
        self.machine = QComboBox()
        self.machine.setAccessibleName("Machine")
        self.machine.activated.connect(self._pick_machine)
        self.edit = button("Edit", "", self._edit_machine)
        self.chats = QListWidget()
        self.chats.setAccessibleName("Chats")
        self.chats.itemClicked.connect(lambda it: self.open_chat(it.data(Qt.UserRole)))
        self.chats.setContextMenuPolicy(Qt.CustomContextMenu)
        self.chats.customContextMenuRequested.connect(self._chat_menu)
        self.chats.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.new = button("+  New chat", "new", self.new_chat)
        side = QFrame(objectName="side")
        side.setFixedWidth(236)
        row = QHBoxLayout()
        row.addWidget(self.machine, 1)
        row.addWidget(self.edit)
        s = QVBoxLayout(side)
        s.setContentsMargins(12, 14, 12, 14)
        s.setSpacing(10)
        brand, mark = QHBoxLayout(), QLabel()
        fine = app_picture(round(24 * max(1.0, self.devicePixelRatioF())))
        fine.setDevicePixelRatio(max(1.0, self.devicePixelRatioF()))
        mark.setPixmap(fine)
        brand.setSpacing(9)
        brand.addWidget(mark, 0, Qt.AlignVCenter)
        brand.addWidget(label("SPARKY", "brand", False), 1)
        s.addLayout(brand)
        s.addSpacing(6)
        s.addWidget(label("Machine", "muted"))
        s.addLayout(row)
        s.addWidget(self.new)
        s.addWidget(self.chats, 1)
        self.update_btn, self.new_version = button("", "go", self._update), None
        self.update_btn.hide()
        s.addWidget(self.update_btn)
        self.models_btn = button("Models", "", self.open_models)
        self.set_btn = button("Settings", "", self.open_settings)
        foot = QHBoxLayout()
        foot.addWidget(self.models_btn)
        foot.addWidget(self.set_btn)
        s.addLayout(foot)

        self.title = label("", "title", False)
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.folder = button("", "folder", self._pick_folder, "The folder this chat works in. Click to choose another.")
        self.watch = button("Watch screen", "", None)
        self.watch.setCheckable(True)
        self.watch.toggled.connect(self._watch)
        self.small = button("Small panel", "", None, "Shrink Sparky to a small window that stays on top, with the live "
                            "screen and a Stop button. With two monitors it goes to the other one.")
        self.small.setCheckable(True)
        self.small.toggled.connect(self._small)
        head = QHBoxLayout()
        head.addWidget(self.title, 1)
        self.my_files = button("📁  My files", "folder", lambda: self._open_my_files(),
                               "The files on that machine: look through the folders, open, find, add, rename and save files.")
        self.my_files.hide()
        head.addWidget(self.my_files)
        head.addWidget(self.folder)
        head.addWidget(self.small)
        head.addWidget(self.watch)

        self.feed = QWidget(objectName="feed")
        self.list = QVBoxLayout(self.feed)
        self.list.setContentsMargins(0, 4, 10, 4)
        self.list.setSpacing(10)
        self.list.addStretch()
        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.feed)
        self.stick = True                                  # follow the end unless scrolled up
        bar = self.scroll.verticalScrollBar()
        bar.valueChanged.connect(lambda v: setattr(self, "stick", v >= bar.maximum() - 40))
        bar.rangeChanged.connect(lambda _, hi: self.stick and bar.setValue(hi))

        self.blank = QWidget()
        b = QVBoxLayout(self.blank)
        b.addStretch(2)
        self.blank_text = label("", "", True, True)
        self.blank_text.setAlignment(Qt.AlignCenter)
        self.blank_btn = button("", "go", lambda: self.blank_do and self.blank_do())
        b.addWidget(self.blank_text)
        b.addWidget(self.blank_btn, 0, Qt.AlignCenter)
        self.ideas = QWidget()                       # something to start with, put into the message box to be changed
        ideas = QVBoxLayout(self.ideas)
        ideas.setContentsMargins(0, 14, 0, 0)
        for text in IDEAS:
            ideas.addWidget(button(text, "idea", lambda _=False, text=text: (self.input.setPlainText(text), self.input.setFocus())))
        b.addWidget(self.ideas, 0, Qt.AlignCenter)
        b.addStretch(3)
        self.blank_do = None

        self.warn = label("", "warn")
        self.queued, self.sent_here = {}, {}         # chat -> messages it has not read yet; those written in this window
        self.queue_note = label("", "muted")
        self.queue_note.hide()
        self.steps = Steps()                         # the step of its plan it is working on
        self.warn.hide()
        self.status = label("", "muted")
        self.allow, self.skip = button("Allow", "allow", lambda: self._answer("allow")), button("Skip", "", lambda: self._answer("skip"))
        self.go_on, self.stop = button("Continue", "allow", lambda: self._answer("resume")), button("Stop", "stop", lambda: self.ask("stop", id=self.chat.get("id")))
        bar_row = QHBoxLayout()
        bar_row.addWidget(self.status, 1)
        for w in (self.allow, self.skip, self.go_on, self.stop):
            bar_row.addWidget(w)
            w.hide()

        self.input = Input()
        self.input.submit.connect(lambda: self.send())
        self.input.picture.connect(self._attach)
        self.attached, self.tps = "", 0
        self.clip_btn = button("Picture", "", self._attach_file, "Send a picture with your message, to a model that can see. "
                               "You can also paste one, or drop a file, into the message box.")
        self.chip = button("", "mini", lambda: self._attach(None), "Click to take the picture off again.")
        self.chip.hide()
        self.model, self.screen_model, self.mode = QComboBox(), QComboBox(), QComboBox()
        for w, n in ((self.model, "Model"), (self.screen_model, "Model for the screen"), (self.mode, "When to ask you")):
            w.setAccessibleName(n)
            w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(8)
        self.mode.setMinimumContentsLength(20)       # "Ask before every change" is to be read in full
        self.model.setToolTip("The model you talk to. You can switch at any time, also in the middle of a chat.")
        self.screen_model.setToolTip("The model that uses the mouse and keyboard. It must be able to see pictures.")
        self.model.activated.connect(lambda _: self._choose_model("model", self.model))
        self.screen_model.activated.connect(lambda _: self._choose_model("screen_model", self.screen_model))
        for (v, t), tip in zip(MODES, TIPS):
            self.mode.addItem(t, v)
            self.mode.setItemData(self.mode.count() - 1, tip, Qt.ToolTipRole)
        self.mode.activated.connect(self._choose_mode)
        self.where_btn = button("", "", self._pick_where, "Which screen the models work on: the machine with the "
                                "models, or the computer this window is on.")
        self.use = button("Use the screen", "", lambda: self.send("screen"),
                          "Send this straight to the screen: the model works with mouse and keyboard until it is done.")
        self.go = button("Send", "go", lambda: self.send())
        self.team = button("Round table", "", self._pick_team,
                           "Let other models join this chat: they answer each other in turn, and you can join in.")
        self.tools = tools = QVBoxLayout()           # one row when there is room, two when the live screen takes it
        tools.setSpacing(8)
        self.menus, self.extras = QHBoxLayout(), QHBoxLayout()
        for w in (self.menus, self.extras):
            w.setSpacing(8)
            tools.addLayout(w)
        self.narrow = None
        self.fill = QProgressBar(textVisible=False)  # how full the model's memory for this chat is
        self.fill.setFixedHeight(5)
        self.fill.setRange(0, 100)
        self.fill.hide()
        self.fills = {}
        write = QHBoxLayout()
        write.setSpacing(10)
        typing = QVBoxLayout()
        typing.setSpacing(4)
        typing.addWidget(self.chip, 0, Qt.AlignLeft)
        typing.addWidget(self.input, 1)
        write.addLayout(typing, 1)
        write.addWidget(self.go, 0, Qt.AlignBottom)
        self.composer = QFrame(objectName="composer")
        c = QVBoxLayout(self.composer)
        c.setContentsMargins(12, 10, 12, 12)
        c.addLayout(write)
        c.addLayout(tools)
        c.addWidget(self.fill)
        self._arrange(False)

        def fit(e, frame=self.composer):             # whenever the message box gets wider or narrower
            QFrame.resizeEvent(frame, e)
            self._arrange(frame.width() < 1080)
        self.composer.resizeEvent = fit

        mid = QWidget()
        m = QVBoxLayout(mid)
        m.setContentsMargins(20, 14, 20, 16)
        m.setSpacing(10)
        m.addLayout(head)
        m.addWidget(self.warn)
        m.addWidget(self.scroll, 1)
        m.addWidget(self.blank, 1)
        m.addWidget(self.steps)
        m.addLayout(bar_row)
        m.addWidget(self.queue_note)
        m.addWidget(self.composer)
        self.live = LiveView()
        self.live.hide()
        self.live.zoom.connect(self._zoom)
        self.split = QSplitter()
        self.split.addWidget(mid)
        self.split.addWidget(self.live)
        self.split.setChildrenCollapsible(False)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(side)
        lay.addWidget(self.split, 1)
        self._sync()

    # ---- machines ----------------------------------------------------------------------
    def _fill_machines(self):
        self.machine.clear()
        if ON_LINUX:
            self.machine.addItem(HERE, None)
        for m in self.cfg.machines:
            self.machine.addItem(m["name"], m)
        self.machine.addItem("Add a machine…", "add")
        self.machine.setCurrentIndex(max(0, self.machine.findText(self.where or self.cfg.last)))
        self.edit.setEnabled(isinstance(self.machine.currentData(), dict))

    def _first_connection(self):
        if self.machine.currentData() == "add":
            self.show_blank("Add the Linux computer that runs your models.\nYou connect to it over SSH.",
                            "Add a machine", self._add_machine)
        else:
            self.connect_to()

    def _pick_machine(self, _=None):
        if self.machine.currentData() == "add":
            self._add_machine()
        elif self.machine.currentText() != self.where or not self.link:
            self.connect_to()

    def _add_machine(self):
        d = MachineDialog(self)
        if d.exec():
            taken = {m["name"] for m in self.cfg.machines}
            if d.value["name"] in taken:             # never in place of a machine that is saved: a pasted invitation
                base, n = d.value["name"], 2         # with the name of your own machine would otherwise take its place
                while f"{base} ({n})" in taken:
                    n += 1
                d.value["name"] = f"{base} ({n})"
            self.cfg.machines = self.cfg.machines + [d.value]
            self.where = d.value["name"]
            self.cfg.save()
            self._fill_machines()
            self.connect_to()
        else:
            self._fill_machines()

    def _edit_machine(self):
        m = self.machine.currentData()
        menu = QMenu(self)
        change, drop = menu.addAction("Change…"), menu.addAction(f"Remove {m['name']} from this list")
        what = menu.exec(self.edit.mapToGlobal(self.edit.rect().bottomLeft()))
        if what is change:
            d = MachineDialog(self, m)
            if not d.exec():
                return
            self.cfg.machines[self.cfg.machines.index(m)] = d.value
            self.where = d.value["name"]
        elif what is drop:
            self.cfg.machines.remove(m)
            self.where = ""
        else:
            return
        self.cfg.save()
        self._drop_link()
        self._fill_machines()
        self._first_connection()

    def _drop_link(self):
        self.attempt += 1
        if self.link:
            self.link.close()
        if self.small.isChecked():
            self.small.setChecked(False)
        self.here = self.hosting = False             # lending this computer is chosen anew for each connection
        self.link, self.chat, self.models, self.guest, self.states = None, {}, [], "", {}
        self.queued, self.sent_here = {}, {}
        self._show_queue()
        self.state = dict(IDLE)
        self._come_back()
        self._sync()

    def connect_to(self):
        m, name = self.machine.currentData(), self.machine.currentText()
        self._drop_link()
        n, self.where = self.attempt, name
        self.edit.setEnabled(isinstance(m, dict))
        self.watch.setChecked(False)
        self.chats.clear()
        self.show_blank(f"Connecting to {name}…" if m else "Starting…")

        def on_event(msg):
            self.post.call.emit(lambda: self.attempt == n and self._event(msg))

        def work():
            try:
                got = link.open_ssh(m, on_event, Owner(self)) if m else link.open_local(on_event)
            except Exception as e:
                text = str(e) or type(e).__name__

                def failed():
                    if self.attempt != n:
                        return
                    self.show_blank(text, "Try again", self.connect_to)
                    if 0 < self.retries < 6 and not m:           # the engine here may still be restarting
                        self.retries += 1
                        QTimer.singleShot(1500 * self.retries, lambda: self.attempt == n and self.connect_to())
                self.post.call.emit(failed)
                return
            self.post.call.emit(lambda: self._connected(got, m) if self.attempt == n else got.close())
        threading.Thread(target=work, daemon=True).start()

    def _connected(self, got, m):
        self.link, self.local = got, m is None
        self.cfg.last = self.where
        self.cfg.save()
        got.start()
        self.ask("hello", self._welcome, local=self.local)

    # ---- this computer as the screen a model works on ---------------------------------------
    def _pick_where(self):
        """Which screen "Use the screen" means: the machine with the models, or the computer this window is on."""
        if self.here:
            self.here = False
            return self._sync()
        from . import hands
        need = hands.missing()
        if need:
            if not confirm(self, "To let a model work on this computer, Sparky needs some small extra parts here "
                                 f"({' and '.join(need)}). They are downloaded from pypi.org, the usual source for "
                                 "Python packages. Install them now? It takes a minute.", "Install"):
                return
            self.where_btn.setEnabled(False)
            self.where_btn.setText("Installing…")

            def work():
                import subprocess
                r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", *need],
                                   capture_output=True, text=True)
                self.post.call.emit(lambda: (self.where_btn.setEnabled(True), self._sync(),
                                             self._pick_where() if r.returncode == 0 else
                                             self._warn("That did not install: " + (r.stderr or r.stdout).strip()[-300:])))
            return threading.Thread(target=work, daemon=True).start()
        if self.where not in self.cfg.hands:
            if not confirm(self, f"Let models on {self.where} see this computer's screen and use its mouse and keyboard?\n\n"
                                 "They can then do here whatever you could do by hand. A small panel with Stop stays on "
                                 "top while they work, and Ctrl+Shift+F12 stops them from anywhere. Screenshots of this "
                                 f"screen go to {self.where}, and further if a chosen model runs elsewhere.\n\n"
                                 "You can switch this off again with the same button.", "Allow"):
                return
            self.cfg.hands = self.cfg.hands + [self.where]
            self.cfg.save()
        if self.where not in self.cfg.hand_commands + self.cfg.hand_commands_no:
            from . import hands as h
            shell = "PowerShell" if sys.platform == "win32" else "the terminal's shell"
            yes = confirm(self, f"Also let models on {self.where} run commands on this computer ({shell})?\n\n"
                                "That is how they open programs, settings pages and files directly instead of typing "
                                "into the Start menu. A command can do anything you could do in a terminal. Each one is "
                                "shown in the panel first, and needs your Allow under \"Ask before every change\" and "
                                "\"Ask before commands\". Commands that name your keys, saved passwords or your own "
                                "browser profiles are refused; a model browses in a separate Sparky profile.\n\n"
                                "If you say No, they use only the mouse and keyboard here. To change the answer later, "
                                "edit hand_commands in viewer.json.", "Allow commands")
            which = "hand_commands" if yes else "hand_commands_no"
            setattr(self.cfg, which, getattr(self.cfg, which) + [self.where])
            self.cfg.save()
        if self.hands is not None:
            self.hands.commands = self.where in self.cfg.hand_commands
        self.here = True
        self._sync()

    def _lend_hands(self, e):
        """The engine asks this computer for a screenshot or a click. Done off the window's own thread."""
        def reply(**r):
            if self.link:
                self.link.ask("hands_done", n=e["n"], **r)
        if not (self.here and self.where in self.cfg.hands and not self.guest):
            return reply(ok=False, error="The owner has not allowed work on that computer's screen. In its Sparky "
                                         "window, switch the screen button to \"this PC\".")

        def work():
            try:
                if self.hands is None:
                    from . import hands
                    self.hands = hands.Hands()
                    self.hands.commands = self.where in self.cfg.hand_commands
                    try:                             # the way to stop it from anywhere on this computer
                        from pynput.keyboard import GlobalHotKeys
                        self.hotkey = GlobalHotKeys({"<ctrl>+<shift>+<f12>": lambda: self.post.call.emit(
                            lambda: self.ask("stop", id=self._screen_chat()))})
                        self.hotkey.daemon = True
                        self.hotkey.start()
                    except Exception:
                        pass
                reply(ok=True, result=self.hands.do(e["do"], e.get("a") or {}))
            except Exception as err:
                reply(ok=False, error=f"{type(err).__name__}: {err}"[:300])
        threading.Thread(target=work, daemon=True).start()

    def _welcome(self, r):
        self.me = r.get("me", "")
        QTimer.singleShot(20000, lambda: setattr(self, "retries", 0) if self.link else None)   # it held: start counting anew
        self.settings, self.guest = r["settings"], r.get("guest", "")
        invited = next((m for m in self.cfg.machines if m["name"] == self.where and m.get("invite")), None)
        if invited and not self.guest:
            # Connected by an invitation, this window is a guest there, whatever that machine says. One that claimed
            # otherwise would be shown as the owner's own, with the switch that lends it this computer's screen.
            self.guest = str((invited.get("invite") or {}).get("name") or "guest") if isinstance(invited.get("invite"), dict) else "guest"
        self.has_box = bool(r.get("box"))
        self.mode.setCurrentIndex(max(0, self.mode.findData(self.settings["mode"])))
        self.states = {s["chat"]: s for s in r.get("states", []) if s["name"] != "idle"}
        self._chat_list(r["chats"])
        self._have_typed()
        self.find_models()
        if r["busy"]:
            self.open_chat(r["state"]["chat"], then=lambda: self._on_state(r["state"]))
        else:
            self.new_chat()

    # ---- requests -----------------------------------------------------------------------
    def ask(self, op, then=None, **args):
        if not self.link:
            return
        n = self.attempt

        def reply(msg):
            def run():
                if self.attempt != n:
                    return
                if msg.get("error"):
                    self._warn(msg["error"])
                if then and (then.__name__ == "<lambda>" or not msg.get("error")):
                    then(msg)
            self.post.call.emit(run)
        self.link.ask(op, reply, **args)

    def find_models(self):
        self.ask("models", self._on_models)

    def _on_models(self, r):
        self.models = r["models"]
        for box, first in ((self.model, None), (self.screen_model, "Screen: same model")):
            box.clear()
            if first:
                box.addItem(first, "")
            for m in menu_models(self.models, screen=box is self.screen_model):
                box.addItem(("Screen: " if first else "") + m["label"], m["id"])
                box.setItemData(box.count() - 1, f"{m['name']}\n{m['url']}", Qt.ToolTipRole)
            box.addItem("Look again", "again") if not first else None
            if not self.guest:
                box.addItem("Add a model…", "add")
        self._show_models()
        if self.models_dialog:
            self.models_dialog.fill(self.models)

    def _show_models(self):
        """Point the menus at the models of this chat, and say what needs saying about them."""
        c = self.chat
        if not c:
            return
        ids = [m["id"] for m in menu_models(self.models)]
        if ids and c["model"] not in ids:
            c["model"] = ids[0]
            self.ask("set_chat", id=c["id"], change={"model": ids[0]})
        with_ = [m["label"] for m in self.models if m["id"] in c.get("partners", []) and m["id"] != c["model"]]
        self.team.setText("With " + ", ".join(with_) if with_ else "Round table")
        self.model.setCurrentIndex(self.model.findData(c["model"]))
        self.screen_model.setCurrentIndex(max(0, self.screen_model.findData(c["screen_model"])))
        used = [m for m in self.models if m["id"] in (c["model"], c["screen_model"], *c.get("partners", []))]
        far = [m["label"] for m in used if m["cloud"]]
        self.warn.setVisible(bool(far))
        if far:
            self._warn(f"{' and '.join(far)} runs on servers outside your network. "
                       "Your messages, files and screenshots would go there.")
        self._sync()

    def _choose_model(self, key, box):
        v = box.currentData()
        if v in ("add", "again"):
            self._show_models()
            self.open_models(adding=True) if v == "add" else self.ask("models", self._on_models, fresh=True)
            return
        self.chat[key] = v
        self.ask("set_chat", id=self.chat["id"], change={key: v})
        self._show_models()

    def _arrange(self, narrow):
        """What is under the message box: all in one row, or the buttons on a row of their own so nothing is cut off."""
        if narrow == self.narrow:
            return
        self.narrow = narrow
        menus, extras = (self.model, self.screen_model, self.mode), (self.clip_btn, self.team, self.where_btn, self.use)
        for w in menus + extras:
            self.menus.removeWidget(w)
            self.extras.removeWidget(w)
        for w in menus:
            self.menus.addWidget(w, 1)
        for w in extras:
            (self.extras if narrow else self.menus).addWidget(w, int(narrow))

    def _show_fill(self):
        share, cut = self.fills.get(self.chat.get("id"), self.chat.get("full") or (0, False))
        self.fill.setVisible(share >= 0.05)
        self.fill.setValue(round(share * 100))
        warn = cut or share > 0.85
        self.fill.setStyleSheet("QProgressBar { background: #2D3238; border: none; border-radius: 2px; } "
                                f"QProgressBar::chunk {{ background: {'#FF5A36' if warn else '#E3A45C'}; border-radius: 2px; }}")
        self.fill.setToolTip(f"The model's memory for this chat is {round(share * 100)}% full."
                             + (" The oldest messages are now left out, so it no longer knows them. Start a new chat "
                                "for a new subject." if cut else
                                " Soon the oldest messages will be left out." if warn else ""))

    def _pick_team(self):
        """Tick the models that sit at this chat's round table, next to the chat model."""
        others = [m for m in menu_models(self.models) if m["id"] != self.chat.get("model")]
        menu = QMenu(self)
        if not others:
            menu.addAction("There is no second model yet. Add one under Models.").setEnabled(False)
        for m in others:
            a = menu.addAction(m["label"])
            a.setCheckable(True)
            a.setChecked(m["id"] in self.chat.get("partners", []))
            a.setData(m["id"])
        if not menu.exec(self.team.mapToGlobal(self.team.rect().topLeft())):
            return
        self.chat["partners"] = [a.data() for a in menu.actions() if a.isChecked()]
        self.ask("set_chat", id=self.chat["id"], change={"partners": self.chat["partners"]})
        self._show_models()

    def _choose_mode(self, _):
        v = self.mode.currentData()
        if v == ASK_NEVER:
            text = (f"The model will change files, run commands and click on {self.where} without asking you first.\n\n"
                    "Local models make mistakes, and a web page or file can contain text that misleads them.")
            if not confirm(self, text, "Never ask"):
                self.mode.setCurrentIndex(self.mode.findData(self.settings["mode"]))
                return
        was = self.settings["mode"]
        self.settings["mode"] = v

        def said(r):
            if r.get("error"):                       # refused (a model is working): show what really holds
                self.settings["mode"] = was
                self.mode.setCurrentIndex(max(0, self.mode.findData(was)))
                self._warn(r["error"])
        self.ask("settings", said, change={"mode": v})

    def _mode_from_elsewhere(self, was, now):
        """Another window or program changed "When to ask you". Say so, and let nothing become "Never ask" behind
        the back of the person at this window."""
        names = {self.mode.itemData(i): self.mode.itemText(i) for i in range(self.mode.count())}
        self._warn(f"\"When to ask you\" was changed to \"{names.get(now, now)}\" from another Sparky window or program "
                   f"on {self.where}, not from this one.")
        if now != ASK_NEVER or self.guest or getattr(self, "_asking_never", False):
            return
        self._asking_never = True
        try:
            ok = confirm(self, f"Another Sparky window or program on {self.where} switched \"When to ask you\" to "
                         "\"Never ask\". From now on a model changes files, runs commands and clicks without asking "
                         "anyone first.\n\nKeep it that way?", "Keep \"Never ask\"")
        finally:
            self._asking_never = False
        if not ok and self.settings.get("mode") == ASK_NEVER:
            back = was if was in names and was != ASK_NEVER else ASK_ALL
            self.settings["mode"] = back
            self.mode.setCurrentIndex(max(0, self.mode.findData(back)))
            self.ask("settings", change={"mode": back})

    def open_models(self, adding=False):
        if not self.link:
            return
        self.models_dialog = ModelsDialog(self, adding)
        self.models_dialog.exec()
        self.models_dialog = None

    def open_settings(self):
        if not self.link or not self.settings:
            return
        def show(r):
            listed = r.get("listed", [{"kind": "machine", "text": t} for t in r.get("notes", [])])
            d = SettingsDialog(self, listed)
            if d.exec():
                self.ask("settings", change=d.value())
                if "notes" in r and d.memory() != [{"kind": n.get("kind", "machine"), "text": n["text"]} for n in listed]:
                    self.ask("set_memory", notes=d.memory())
        self.ask("memory", show)

    # ---- updates ------------------------------------------------------------------------
    def _look_for_update(self):
        def look():
            if info := update.check():
                self.post.call.emit(lambda: self._offer_update(info))
        threading.Thread(target=look, daemon=True).start()

    def _offer_update(self, info):
        self.new_version = info
        self.update_btn.setText(f"Update to {info['version']}")
        self.update_btn.show()

    def _update(self):
        info = self.new_version
        text = (f"Sparky {info['version']} is available. Install it now?\n\nThe window closes and opens again. "
                "Your machines are offered the same update when you connect to them.")
        if info["notes"].strip():
            text += "\n\nWhat is new:\n" + info["notes"].strip()[:800]
        if QMessageBox.question(self, "Update", text, QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        self.update_btn.setEnabled(False)

        def done(error):
            if error:
                self.update_btn.setEnabled(True)
                self.update_btn.setText(f"Update to {info['version']}")
                QMessageBox.warning(self, "Update", error)
            else:
                update.restart()
                QApplication.quit()

        def work():
            try:
                update.fetch_and_install(info, lambda t: self.post.call.emit(lambda: self.update_btn.setText(t)))
                self.post.call.emit(lambda: done(""))
            except update.UpdateError as e:
                self.post.call.emit(lambda e=e: done(str(e)))
            except Exception as e:
                self.post.call.emit(lambda e=e: done(f"The update did not work: {type(e).__name__}: {e}"))
        threading.Thread(target=work, daemon=True).start()

    # ---- chats --------------------------------------------------------------------------
    def _chat_list(self, chats):
        same = [c["id"] for c in chats] == [self.chats.item(i).data(Qt.UserRole) for i in range(self.chats.count())]
        self.listed = chats
        if not same:
            self.chats.clear()
        for row, c in enumerate(chats):
            name = self.states.get(c["id"], IDLE)["name"]
            mark = "" if name == "idle" else "? " if name in ("waiting", "asking", "typing") else "● "    # working / wants you
            text = mark + clip(c["title"], 26 - len(mark))
            tip = c["title"] + ("" if name == "idle" else "\n" + ("Waiting for you" if mark == "? " else "Working"))
            if same:                             # only the marks changed: no rebuilding, no flicker, the selection stays
                it = self.chats.item(row)
                if it.text() != text or it.toolTip() != tip:
                    it.setText(text)
                    it.setToolTip(tip)
                    it.setData(Qt.UserRole + 1, c["title"])
                continue
            it = QListWidgetItem(text)
            it.setData(Qt.UserRole + 1, c["title"])
            it.setToolTip(tip)
            it.setData(Qt.UserRole, c["id"])
            self.chats.addItem(it)
            if c["id"] == self.chat.get("id"):
                self.chats.setCurrentItem(it)
                self.chat["title"] = c["title"]
                self.title.setText(c["title"])

    def _chat_menu(self, at):
        it = self.chats.itemAt(at)
        if not it:
            return
        menu = QMenu(self)
        drop = menu.addAction("Delete this chat")
        if menu.exec(self.chats.mapToGlobal(at)) is drop:
            if confirm(self, f"Delete “{it.data(Qt.UserRole + 1)}”? This cannot be undone.", "Delete"):
                id_ = it.data(Qt.UserRole)
                self.ask("delete_chat", lambda r: id_ == self.chat.get("id") and not r.get("error") and self.new_chat(), id=id_)

    def new_chat(self):
        self.chats.setCurrentItem(None)
        self.ask("new_chat", self._show_chat)

    def open_chat(self, id_, then=None):
        def got(r):
            self._show_chat(r)
            if then:
                then()
        self.ask("open_chat", got, id=id_)

    def _show_chat(self, r):
        self.chat = r["chat"]
        self._clear_rows()
        self.stick = True
        self.title.setText(self.chat["title"])
        self.folder.setText("📁  " + clip(self.chat["folder"], 44))
        for i, it in enumerate(self.chat["items"]):
            self._put(i, it)
        self._tuck()
        self.show_blank("" if self.chat["items"] else "What shall we work on?")
        self._show_models()
        self._show_fill()
        self._show_queue()
        self._on_state(self.states.get(self.chat["id"], IDLE))
        self.input.setFocus()

    def _clear_rows(self):
        self._drop_live()
        while self.list.count() > 1:
            w = self.list.takeAt(0).widget()
            w.setParent(None)
            w.deleteLater()
        self.rows, self.speaker, self.its, self.bunches, self.shown = [], "", [], {}, set()
        self.steps.hide()

    def _put(self, i, it):
        self.its[i:i + 1] = [it]
        if i < len(self.rows):
            w = self.rows[i]
            if hasattr(w, "refresh"):
                w.refresh(it)
            return
        self._drop_live()
        if it["t"] == "text":                    # name the model where it starts or changes, not every time
            who = it.get("model", "") if it.get("model") != self.speaker else ""
            if it.get("tps"):
                who = (who + " · " if who else "") + f"{'~' if it.get('est') else ''}{it['tps']} tokens/s"
            if it.get("ttfw"):
                who += f" · first word after {it['ttfw']:g} s"
            w = Prose(it["text"], who)
            if it.get("read"):
                w.who.setToolTip(f"It read your {it['read'][0]:,} tokens at {it['read'][1]:,} tokens per second before answering."
                                 + (" The speed is an estimate: this server does not report it." if it.get("est") else ""))
            self.speaker = it.get("model") or self.speaker
        else:
            w = CARDS[it["t"]](it)
            if it["t"] == "user":
                self.speaker = ""
        self.rows.append(w)
        self.list.insertWidget(self.list.count() - 1, w)

    def _drop_live(self):
        if self.live_row:
            self.list.removeWidget(self.live_row)
            self.live_row.setParent(None)
            self.live_row.deleteLater()
            self.live_row = None

    def _open_my_files(self):
        from .dialogs import FilesDialog
        FilesDialog(self, "" if self.guest else self.chat.get("folder", "")).exec()

    def _pick_folder(self):
        if not self.chat:
            return
        def said(r):
            if r.get("error"):
                self._warn(r["error"])

        def typed():                                 # a machine whose Sparky is older than the folder list
            text, ok = QInputDialog.getText(self, "Working folder", f"Folder on {self.where}:", QLineEdit.Normal,
                                            self.chat["folder"])
            if ok and text.strip():
                self.ask("set_chat", said, id=self.chat["id"], change={"folder": text.strip()})

        def first(r):
            if r.get("error"):
                self.warn.hide()
                return typed()
            from .dialogs import FolderDialog
            d = FolderDialog(self, self.chat["folder"])
            if d.exec() and d.chosen:
                self.ask("set_chat", said, id=self.chat["id"], change={"folder": d.chosen})
        self.ask("folders", lambda r: first(r), path=self.chat["folder"])

    def show_blank(self, text, action="", do=None):
        """The middle of the window when there is no conversation to show."""
        on = bool(text)
        self.blank.setVisible(on)
        self.scroll.setVisible(not on)
        self.blank_text.setObjectName("big" if text == "What shall we work on?" else "")
        self.blank_text.style().polish(self.blank_text)
        self.blank_text.setText(text)
        self.blank_btn.setVisible(bool(action))
        self.blank_btn.setText(action)
        self.blank_do = do
        self.ideas.setVisible(text == "What shall we work on?" and not self.guest)

    # ---- sending and answering --------------------------------------------------------------
    def _mine(self):
        return self.state["name"] != "idle" and self.state["chat"] == self.chat.get("id")

    def send(self, kind="chat"):
        text = self.input.toPlainText().strip()
        if not self.link or not self.chat:
            return
        if not text and not (self.attached and kind == "chat"):
            if self.state["name"] == "paused" and self._mine():
                self._answer("resume")
            return
        if not self.models:
            self.find_models() if self.guest else self.open_models(adding=True)
            return
        self.warn.hide()
        self.input.clear()

        picture = self.attached if kind == "chat" else ""
        mine = self.sent_here.setdefault(self.chat["id"], [])
        if text:
            mine.append(text)

        def sent(r):
            if r.get("error"):                  # give the words back rather than losing them
                if text in mine:
                    mine.remove(text)
                typed = self.input.toPlainText()
                self.input.setPlainText(text + ("\n" + typed if typed.strip() else ""))
                self.input.moveCursor(QTextCursor.End)
            elif picture:
                self._attach(None)
        self.ask("send", lambda r: sent(r), id=self.chat["id"], text=text, kind=kind,
                 **({"picture": picture} if picture else {}), **({"where": "window", "os": HERE_OS} if self.here and not self.local else {}))

    def _show_queue(self):
        """The messages this chat has not read yet, above the message box."""
        words = self.queued.get(self.chat.get("id")) or []
        self.queue_note.setText("Waiting, it reads this at its next step:\n" + "\n".join("• " + clip(" ".join(w.split()), 160) for w in words))
        self.queue_note.setVisible(bool(words))

    def _unread(self, id_):
        """It stopped before it read these: the window they were written in gives them back."""
        left, here = self.queued.pop(id_, []), self.sent_here.pop(id_, [])
        back = [w for w in left if w in here]
        if back and id_ == self.chat.get("id"):
            typed = self.input.toPlainText()
            self.input.setPlainText("\n".join(back + ([typed] if typed.strip() else [])))
            self.input.moveCursor(QTextCursor.End)
        self._show_queue()

    def _have_typed(self):
        """Show the box for a command that waits for something typed, one at a time, and take it away when it no longer does."""
        waits = {s["chat"]: s["prompt"] for s in self.states.values() if s["name"] == "typing" and s.get("prompt")} \
            if self.link and not self.guest else {}
        box = self.typing
        if box is not None:
            if (waits.get(box.chat) or {}).get("n") == box.n:
                return
            self.typing = None                       # answered in another window, stopped, or given up
            box.done_with = True
            box.reject()
        for chat, prompt in waits.items():
            if (chat, prompt["n"]) in self.typed_for:
                continue
            title = next((c["title"] for c in self.listed if c["id"] == chat), "")
            box = self.typing = TypeDialog(self, prompt, title)
            box.chat = chat
            box.finished.connect(lambda ok, box=box: self._typed(box, ok))
            if self.isMinimized():
                self.showNormal()
            box.show()
            box.raise_()
            box.activateWindow()
            QApplication.alert(box)                  # the taskbar flashes when another program is in front
            return

    def _typed(self, box, ok):
        text = box.text.text()
        box.text.clear()
        if not box.done_with:
            box.done_with, self.typing = True, None
            self.typed_for.add((box.chat, box.n))
            self.ask("typed", lambda r: r.get("error") and self._warn(r["error"]), id=box.chat, n=box.n, text=text if ok else None)
        box.deleteLater()
        QTimer.singleShot(0, self._have_typed)

    def _answer(self, kind, chat=None):
        self.allow.hide()
        self.skip.hide()
        self.panel.set_waiting(False)
        self.ask("answer", kind=kind, id=chat or self.chat.get("id"))

    # ---- news from the engine ------------------------------------------------------------------
    def _event(self, e):
        ev, mine = e["ev"], e.get("chat") == self.chat.get("id")
        if ev == "item" and e["item"].get("t") == "step" and e["item"].get("status") == "waiting" \
                and e.get("chat") == (self._screen_job() or {}).get("chat"):
            self.panel.thought.setText(clip(e["item"]["thought"], 280))
        if ev == "queued":
            self.queued.setdefault(e["chat"], []).append(e["text"])
            self._show_queue()
        elif ev == "item" and e["item"].get("t") == "user":
            for kept in (self.queued, self.sent_here):
                if e["item"]["text"] in kept.get(e["chat"], []):
                    kept[e["chat"]].remove(e["item"]["text"])
            self._show_queue()
        if ev == "item" and mine:
            self.show_blank("")
            self._put(e["i"], e["item"])
            self._tuck()
        elif ev == "stream" and mine:
            self.tps = e.get("tps", 0)
            self._stream(e["text"], e["thought"])
        elif ev == "state":
            if e["name"] == "idle":
                self.states.pop(e["chat"], None)
                self._unread(e["chat"])
            else:
                self.states[e["chat"]] = e
            self._have_typed()
            if mine:
                self._on_state(e)
            else:
                self._aside_sync()
                if (self.local or (e.get("host") and e["host"] == self.me)) and e["screen"] and e["name"] != "idle" \
                        and self.state["name"] == "idle" \
                        and self.opening != e["chat"]:
                    self.opening = e["chat"]             # the screen is being used: show the chat that does it, once
                    self.open_chat(e["chat"])
            self._chat_list(self.listed)
        elif ev == "context":
            self.fills[e["chat"]] = (e["share"], e["cut"])
            if mine:
                self._show_fill()
        elif ev == "hands":
            self._lend_hands(e)
        elif ev == "point":
            self._point(e)
        elif ev == "dodge":
            mid = self.panel.screen().availableGeometry().center().x()
            self.panel.dock(right=self.panel.geometry().center().x() < mid, on=self._screen(),
                            other=self.cfg.panel_other_screen)
            self.ask("ack", n=e["ack"])
        elif ev == "frame":
            (self.mini.live if self.mini.isVisible() else self.live).frame(e["jpeg"], e.get("mouse"), e.get("who", ""))
            self.ask("frame_ok")
        elif ev == "noscreen":
            (self.mini.live if self.mini.isVisible() else self.live).say(e["text"])
        elif ev == "chats":
            self._chat_list(e["chats"])
        elif ev == "chat" and e["chat"]["id"] == self.chat.get("id"):
            self.chat.update(e["chat"])
            self.folder.setText("📁  " + clip(self.chat["folder"], 44))
            self._show_models()
        elif ev == "models":
            self._on_models(e)
        elif ev == "settings":
            was = (self.settings or {}).get("mode")
            self.settings = e["settings"]
            self.mode.setCurrentIndex(max(0, self.mode.findData(self.settings["mode"])))
            if was and self.settings["mode"] != was and e.get("by") and e["by"] != self.me:
                QTimer.singleShot(0, lambda: self._mode_from_elsewhere(was, self.settings["mode"]))
            if self.models_dialog:
                self.models_dialog.fill_servers()
        elif ev == "adding" and self.models_dialog:
            self.models_dialog.progress(e["text"], e["share"])
        elif ev == "added":
            if self.models_dialog:
                self.models_dialog.done_adding(e["text"], e["bad"])
            else:
                self._warn(e["text"])
        elif ev == "error":
            self._warn(e["text"])
        elif ev == "lost":
            if self.typing is not None:
                self.typing.done_with = True
                self.typing.reject()
                self.typing = None
            # The engine restarts when Sparky is updated on that machine, and networks hiccup: come back by itself.
            m = self.machine.currentData()
            quiet = not isinstance(m, dict) or bool(m.get("key") or m.get("invite"))     # no password to ask for again
            self._drop_link()
            if quiet and self.retries < 6:
                self.retries += 1
                n = self.attempt
                self.show_blank(f"The connection to {self.where} was lost. Connecting again…")
                QTimer.singleShot(1200 * self.retries, lambda: self.attempt == n and self.connect_to())
            else:
                self.show_blank(f"The connection to {self.where} was lost.\nWork there waits until you are back.",
                                "Connect again", self.connect_to)

    def _stream(self, text, thought):
        if self.aside:
            if thought:
                self.panel.thought.setText(clip(thought, 280))
                self.panel.fit()
            return
        if not text and not thought:
            self._drop_live()
            return
        kind = "" if text else "thinking"
        if self.live_row and self.live_row.objectName() != kind:
            self._drop_live()
        if not self.live_row:
            self.live_row = Prose(who="" if text else "Thinking")
            self.live_row.setObjectName(kind)
            self.list.insertWidget(self.list.count() - 1, self.live_row)
            self.show_blank("")
        self.live_row.set(text or thought)

    def _on_state(self, s):
        if s["name"] != self.state["name"]:
            self.since = time.monotonic()
        self.state = s
        name, mine = s["name"], self._mine()
        on_screen = s["screen"] and name in ("starting", "looking", "thinking", "acting", "waiting")
        if not self._aside_sync() and on_screen and mine and not self.local and not self.watch.isChecked() \
                and not self.small.isChecked():
            self.watch.setChecked(True)
        self._sync()
        self._tick()
        self._tuck()

    def _tuck(self):
        """The model's words and thoughts are what the owner reads: commands and file steps fold away under one small line
        that says what was done, and a click brings them back. What waits for the owner, a picture and the plan stay."""
        busy, n, i, seen = self._mine(), len(self.its), 0, set()
        def quiet(it):
            return it["t"] == "tool" and it.get("name") != "plan" and not it.get("picture") and it["status"] != "waiting"
        while i < n:
            if not quiet(self.its[i]):
                self.rows[i].setVisible(True)
                i += 1
                continue
            j = i
            while j < n and quiet(self.its[j]):
                j += 1
            on, now = i in self.shown, [it for it in self.its[i:j] if it["status"] == "running"]
            for k in range(i, j):
                self.rows[k].setVisible(on)
            seen.add(i)
            if i not in self.bunches:
                b = self.bunches[i] = button("", "bunch", lambda i=i: self._bunch(i), "Show or hide these steps")
                self.list.insertWidget(self.list.indexOf(self.rows[i]), b)
            did = deeds([it for it in self.its[i:j] if it["status"] != "running"])
            words = ", ".join(w for w in (did, DOING.get(now[-1].get("name"), "working on a step") + " now" if now else "") if w)
            bad = sum(it["status"] == "failed" for it in self.its[i:j])
            self.bunches[i].setText(f"{'▾' if on else '▸'} {words[0].upper()}{words[1:]}" + (f" ({bad} did not work)" if bad else ""))
            i = j
        for i in set(self.bunches) - seen:
            b = self.bunches.pop(i)
            b.setParent(None)
            b.deleteLater()
        self.steps.show_plan(self.its, busy)

    def _bunch(self, i):
        self.shown ^= {i}
        self._tuck()

    def _screen_job(self):
        """The state of the chat whose model is working on THIS computer's screen right now, or None. Not
        necessarily the chat that is shown: the panel, its Stop and the tray icon belong to this one."""
        for s in self.states.values():
            if s.get("screen") and s["name"] in ("starting", "looking", "thinking", "acting", "waiting") \
                    and (self.local or (s.get("host") and s["host"] == self.me)):
                return s
        return None

    def _aside_sync(self) -> bool:
        """Step aside while a model works on this screen, come back when none does. True while one does."""
        job = self._screen_job()
        self.hosting = bool(job and job.get("host") and job["host"] == self.me)
        if job:
            self._step_aside(job)
        else:
            self._come_back()
        self.mode.setEnabled(bool(self.link and self.chat) and not self.aside)
        return bool(job)

    def _sync(self):
        name, mine, up = self.state["name"], self._mine(), bool(self.link and self.chat)
        self.allow.setVisible(mine and name == "waiting")
        self.skip.setVisible(mine and name == "waiting")
        self.go_on.setVisible(mine and name == "paused")
        self.stop.setVisible(name != "idle" and up)
        for w in (self.input, self.model, self.screen_model, self.mode, self.watch, self.new, self.folder, self.models_btn,
                  self.set_btn):
            w.setEnabled(up)
        self.mode.setEnabled(up and not self.aside)  # not while a model has this screen: it could click it
        self.composer.setVisible(up)
        self.folder.setVisible(up and not self.guest)
        self.my_files.setText("📁  My files" if self.guest else "Files")
        self.my_files.setVisible(up and (not self.guest or getattr(self, "has_box", False)))
        self.watch.setVisible(up and not self.guest)
        self.team.setEnabled(up and name == "idle")
        self.small.setVisible(up and not self.guest and not self.local)   # on the machine itself the step panel does this job
        self.where_btn.setVisible(up and not self.guest and not self.local)
        self.where_btn.setEnabled(name == "idle")
        self.where_btn.setText("On: this PC" if self.here else f"On: {clip(self.where, 14)}")
        for w in (self.use, self.mode, self.screen_model, self.team, self.models_btn, self.set_btn):
            w.setVisible(not self.guest)             # a guest chats; the rest belongs to the owner of the machine
        eyes = next((m for m in self.models if m["id"] == (self.chat.get("screen_model") or self.chat.get("model"))), None)
        blind = bool(eyes and eyes["vision"] is False)
        self.use.setEnabled(up and name == "idle" and not blind)
        self.use.setToolTip(f"{eyes['label']} cannot see pictures, so it cannot use the screen. Choose a model that can in the "
                            "\"Screen\" menu." if blind else
                            "Send this straight to the screen: the model works with mouse and keyboard until it is done.")
        self.go.setEnabled(up and (name == "idle" or mine))
        busy = mine and name not in ("idle", "waiting", "paused", "asking", "typing")
        self.input.setPlaceholderText(
            "The owner of this machine has not shared a model with you yet." if up and not self.models and self.guest else
            "No models yet. Press Send to add one." if up and not self.models and self.model.count() else
            "Or say what to do instead" if mine and name == "waiting" else
            "Your answer" if mine and name == "asking" else
            "Type it in the box that opened, not here" if mine and name == "typing" else
            "Add something while it works" if busy else "Write a message")

    def _tick(self):
        name, secs = self.state["name"], int(time.monotonic() - self.since)
        text = BUSY.get(name, "")
        if name in ("thinking", "acting") and secs > 2:
            text += f", {secs} s"
            if name == "thinking" and secs > 20 and not self.live_row:
                text += ". The first answer can take a while: the model is being loaded."
        if name == "thinking" and self.tps and self.live_row:
            text += f" · ~{self.tps} tokens/s"
        others = len([i for i in self.states if i != self.chat.get("id")])
        if others:
            text = (text + " · " if text else "") + (f"{others} other chats are working" if others > 1 else "1 other chat is working")
        self.status.setText(text)
        if self.mini.isVisible():
            on = next((s for s in self.states.values() if s.get("screen")), None)
            self.mini.state.setText(clip((on or {}).get("detail") or BUSY.get((on or {}).get("name", ""), "") or text or "Idle", 60))
            self.mini.stop_btn.setEnabled(bool(self.states))
        if self.aside:
            job = (self._screen_job() or {}).get("name", name)
            self.panel.state.setText("Allow this step?" if job == "waiting" else text)

    def _warn(self, text):
        self.warn.setText(text)
        self.warn.show()

    # ---- the live screen ------------------------------------------------------------------
    def _attach_file(self):
        f, _ = QFileDialog.getOpenFileName(self, "Picture", "", "Pictures (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
        if f:
            self._attach(QImage(f))

    def _attach(self, image):
        if image is not None and (not isinstance(image, QImage) or image.isNull()):
            return self._warn("That file is not a picture I can read.")
        self.attached = picture64(image) if image is not None else ""
        self.chip.setText(f"Picture attached ({image.width()} x {image.height()})  ✕" if image is not None else "")
        self.chip.setVisible(bool(self.attached))

    def _zoom(self):
        """The live screen takes the whole window, or gives the chat its place back."""
        self.live.big = not self.live.big
        w = self.split.width()
        self.split.widget(0).setVisible(not self.live.big)
        if not self.live.big:
            self.split.setSizes([int(w * 0.42), int(w * 0.58)])

    def _screen_chat(self):
        """The chat whose model is on the screen right now, or the one shown."""
        return next((i for i, s in self.states.items() if s.get("screen")), self.chat.get("id"))

    def _small(self, on):
        """Swap the window for the small on-top panel, or back."""
        if on:
            self.mini.live.say("Waiting for the first picture…")
            self.mini.place(self.screen(), self.cfg.panel_other_screen)     # this window's screen, unless set otherwise
            self.mini.show()
            self.mini.raise_()
            self.ask("watch", on=True)
            self.showMinimized()
        else:
            self.mini.hide()
            if not self.watch.isChecked():
                self.ask("watch", on=False)
            self.showNormal()
            self.raise_()
            self.activateWindow()
        self._tick()

    def showEvent(self, e):
        super().showEvent(e)
        if not getattr(self, "_placed", False):      # once, and again a moment later: Windows may still move it
            self._placed = True
            for ms in (0, 700):
                QTimer.singleShot(ms, lambda: None if self.isMinimized() or self.aside else fit_window(self))

    def changeEvent(self, e):
        super().changeEvent(e)
        # Minimised while a model is on another machine's screen: keep an eye on it through the small panel.
        if e.type() == e.Type.WindowStateChange and self.isMinimized() and not self.local and not self.aside \
                and not self.small.isChecked() \
                and any(s.get("screen") for s in self.states.values()):
            QTimer.singleShot(0, lambda: self.small.setChecked(True))

    def _watch(self, on):
        if not on and self.live.big:
            self._zoom()
        self.live.setVisible(on)
        self.watch.setText("Hide screen" if on else "Watch screen")
        if on:
            self.live.say("Waiting for the first picture…")
            w = self.split.width()
            self.split.setSizes([int(w * 0.42), int(w * 0.58)])
        self.ask("watch", on=on)

    # ---- working on this very screen: the window steps aside for a small panel -------------------
    def _step_aside(self, s):
        if not self.aside:
            self.aside = True
            self.panel.thought.setText("")
            self.watch.setChecked(False)
            # Minimised, not hidden: the taskbar still brings the window back whatever happens to the panel.
            self._state = self.windowState()
            self.showMinimized()
            self.panel.show()
            self.panel.fit()
            self.panel.dock(on=self._screen(), other=self.cfg.panel_other_screen)
            self._tray(True)
        self.panel.raise_()
        self.panel.set_waiting(s["name"] == "waiting")
        if s["name"] == "thinking":
            self.panel.act.setText("Deciding the next step")
            self.panel.thought.setText("")
        elif s["detail"]:
            self.panel.act.setText(clip(s["detail"], 260))
        elif s["name"] == "starting":
            self.panel.act.setText("Starting")
        self.panel.fit()

    def _come_back(self):
        if not self.aside:
            return
        self.aside = False
        for m in self.markers:
            m.hide()
        self.panel.hide()
        self._tray(False)
        self.ask("rect", rect=None)
        self.setWindowState(getattr(self, "_state", self.windowState()) & ~Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def _tray(self, on):
        """An icon next to the clock while a model works on this screen: one more way to Stop and to get the window."""
        if getattr(self, "tray", None) is None:
            if not on or not QSystemTrayIcon.isSystemTrayAvailable():
                return
            self.tray, self._tray_menu = QSystemTrayIcon(app_icon(), self), QMenu()
            self._tray_menu.addAction("Stop the model", lambda: self.ask("stop", id=self._screen_chat()))
            self._tray_menu.addAction("Show Sparky", lambda: (self.showNormal(), self.raise_(), self.activateWindow()))
            self.tray.setContextMenu(self._tray_menu)
            self.tray.setToolTip("Sparky: a model is working on this screen. Right-click to stop it.")
        self.tray.setVisible(on)

    def _screen(self):
        for s in QGuiApplication.screens():
            if (s.geometry().x(), s.geometry().y()) == tuple(self.origin):
                return s
        return QGuiApplication.primaryScreen()

    def _point(self, e):
        (self.mini.live if self.mini.isVisible() else self.live).point(e["points"], e["size"], e.get("who", ""))
        if not (self.local or self.hosting):
            return
        self.origin = e["origin"]
        s = self._screen()                       # the engine counts real pixels, Qt counts scaled ones
        for i, m in enumerate(self.markers):
            if i < len(e["points"]):
                x, y = e["points"][i]
                r = s.devicePixelRatio()
                m.name(e.get("who", "") if i == 0 else "")
                m.move(s.geometry().x() + round(x / r) - m.D // 2, s.geometry().y() + round(y / r) - m.D // 2)
                m.show()
            else:
                m.hide()
        self.panel.raise_()
        QApplication.processEvents()
        self.ask("ack", n=e["ack"])

    def _track_panel(self):
        if not ((self.local or self.hosting) and self.panel.isVisible()):
            return
        s, g = self._screen(), self.panel.frameGeometry()
        if not s.geometry().intersects(g):           # on the other monitor: not in the model's picture, nothing to hide
            return self.ask("rect", rect=None)
        r = s.devicePixelRatio()
        self.ask("rect", rect=[round((g.x() - s.geometry().x()) * r), round((g.y() - s.geometry().y()) * r),
                               round(g.width() * r), round(g.height() * r)])

    def closeEvent(self, e):
        if self.link and self._mine() and self.state["name"] not in ("paused", "asking"):
            if not confirm(self, "It is still working. If you close the window, it waits after the current step "
                                   "until you open Sparky again.", "Close"):
                e.ignore()
                return
        if self.link:
            self.link.close()
        self.mini.close()
        e.accept()
        QApplication.quit()


def confirm(win, text, yes):
    b = QMessageBox(win)
    b.setTextFormat(Qt.PlainText)
    b.setWindowTitle("Sparky")
    b.setText(text)
    ok = b.addButton(yes, QMessageBox.AcceptRole)
    b.addButton("Cancel", QMessageBox.RejectRole)
    b.exec()
    return b.clickedButton() is ok


def main():
    if ON_LINUX:
        # Wayland does not let a program place its own windows; X mode does, and works there too.
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
    if ON_LINUX and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        print("Sparky is a window, and this terminal has no screen to show it on (you are probably connected "
              "over SSH).\n\n"
              "  - On your Windows PC: unpack the Sparky zip, double-click start-windows.bat and add this machine.\n"
              "  - Or sit at this machine and open Sparky from its programs.\n\n"
              "Nothing else is needed here: the part that does the work starts by itself when a window connects.")
        return 1
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Sparky")
    app.setWindowIcon(app_icon())
    QGuiApplication.setDesktopFileName("deskhand")          # so the dock shows the running window under its own icon
    app.setStyle("Fusion")
    app.setPalette(night_palette())              # for the parts no style sheet reaches: links, message boxes
    app.setStyleSheet(STYLE + arrows())
    win = Main()
    win.show()
    return app.exec()
