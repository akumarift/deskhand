"""Models, machines, files and settings."""
import base64
import os
import re

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtGui import QFontDatabase, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QScrollArea, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .link import LinkError, read_invite, write_invite
from .memory import KINDS
from .widgets import button, label

PATH, DIR, BUSY = Qt.UserRole, Qt.UserRole + 1, Qt.UserRole + 2      # what a row of the file tree knows


def spin(lo, hi, val, step, suffix=""):
    w = QSpinBox()
    w.setRange(lo, hi)
    w.setSingleStep(step)
    w.setValue(val)
    w.setSuffix(suffix)
    return w


def line(text="", hint=""):
    w = QLineEdit(text)
    w.setPlaceholderText(hint)
    return w


def about(m):
    bits = [f"{m['size'] / 1e9:.1f} GB"] if m["size"] else []
    bits.append({True: "can see the screen", False: "text only", None: "vision unknown"}[m["vision"]])
    if m["cloud"]:
        bits.append("runs on another company's servers")
    if m.get("hidden"):
        bits.append("hidden from the menus")
    return ", ".join(bits)


class TypeDialog(QDialog):
    """A command stopped to have something typed: a login code, a password. What is typed here goes to that command only."""

    def __init__(self, win, prompt, title=""):
        super().__init__(win)
        self.n, self.done_with = prompt["n"], False
        self.setWindowTitle("Sparky needs you to type something")
        self.setWindowModality(Qt.WindowModal)
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 16)
        lay.setSpacing(10)
        lines = str(prompt.get("question") or "").strip().splitlines() or ["The command is waiting for a line of text."]
        if lines[:-1]:
            lay.addWidget(label("\n".join(lines[:-1]), "muted"))
        self.question = label(lines[-1], "big")
        lay.addWidget(self.question)
        self.text = line("", "Type it here, then Enter")
        self.text.setMaxLength(4000)
        secret = bool(prompt.get("secret"))
        self.text.setEchoMode(QLineEdit.Password if secret else QLineEdit.Normal)
        self.text.returnPressed.connect(self.accept)
        lay.addWidget(self.text)
        show = QCheckBox("Show what I type")
        show.toggled.connect(lambda on: self.text.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        show.setVisible(secret)
        lay.addWidget(show)
        lay.addWidget(label("It goes straight to the command below, not into the chat. Type a password only if you know why "
                            "this command needs it.", "muted"))
        self.command = QPlainTextEdit(str(prompt.get("command", "")))
        self.command.setReadOnly(True)
        self.command.setMaximumHeight(110)
        self.command.setTabChangesFocus(True)
        lay.addWidget(self.command)
        foot = QHBoxLayout()
        foot.addWidget(label(f"Chat: {title}" if title else "", "muted", wrap=False))
        foot.addStretch()
        no, ok = button("Stop the command", "", self.reject), button("Send", "go", self.accept)
        for b in (no, ok):
            b.setAutoDefault(False)                  # Enter in the line sends once, not twice
            foot.addWidget(b)
        lay.addLayout(foot)
        self.text.setFocus()


class ModelsDialog(QDialog):
    """The models of one machine: their options, and three ways to add more."""

    def __init__(self, win, adding=False):
        super().__init__(win)
        self.win, self.where = win, win.where
        self.setWindowTitle(f"Models on {self.where}")
        self.resize(820, 560)
        self.list = QListWidget()
        self.list.setMinimumWidth(300)
        # Selection, not the current item: a list makes something current by merely getting the focus.
        self.list.itemSelectionChanged.connect(self._show)

        self.about = label("", "muted")
        self.nick, self.context = line(), spin(2048, 1_048_576, 16384, 2048, " tokens")
        self.vision, self.coords = QComboBox(), QComboBox()
        for t, v in (("Go by what the server says", None), ("Yes", True), ("No", False)):
            self.vision.addItem(t, v)
        for t, v in (("Choose by model name", "auto"), ("0–1000 grid", "grid"), ("Screenshot pixels", "pixels")):
            self.coords.addItem(t, v)
        self.think = QCheckBox("Think before answering (slower, often better)")
        form = QFormLayout()
        form.setVerticalSpacing(12)
        form.addRow(self.about)
        form.addRow("Name shown", self.nick)
        form.addRow("Memory (context)", self.context)
        form.addRow("", label("More lets it remember longer chats and needs more graphics memory. "
                              "Applies to Ollama models.", "muted"))
        form.addRow("Can see pictures", self.vision)
        form.addRow("Click positions", self.coords)
        form.addRow("", label("If clicks land in the wrong place, change this.", "muted"))
        form.addRow(self.think)
        self.hidden = QCheckBox("Hide from the menus (for servers that are not chat models)")
        form.addRow(self.hidden)
        self.guests = QCheckBox("Guests may chat with this model")
        form.addRow(self.guests)
        self.save = button("Save", "go", self._save)
        form.addRow("", self.save)
        self.form = QWidget()
        self.form.setLayout(form)

        by_name, by_file, by_server = QWidget(), QWidget(), QWidget()
        self.name = line("", "hf.co/bartowski/NousResearch_Arete-27B-GGUF:Q4_K_M")
        f = QFormLayout(by_name)
        f.addRow(label("Paste a name from ollama.com or Hugging Face. A whole “ollama run …” line or a link works too.",
                       "muted"))
        f.addRow("Model", self.name)
        f.addRow("", button("Download", "go", lambda: self._add("name", name=self.name.text())))
        self.path, self.eyes = QComboBox(editable=True), line("", "Only for models that see: the mmproj file")
        self.path.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.path.currentIndexChanged.connect(lambda _: self.eyes.setText(self.path.currentData() or ""))
        self.file_name = line("", "Optional")
        f = QFormLayout(by_file)
        f.addRow(label(f"Use a GGUF file that is already on {self.where}.", "muted"))
        f.addRow("GGUF file", self.path)
        f.addRow("Vision file", self.eyes)
        f.addRow("Name", self.file_name)
        f.addRow("", button("Import", "go", lambda: self._add("file", path=self.path.currentText(), eyes=self.eyes.text(),
                                                              name=self.file_name.text())))
        self.url, self.key = line("", "192.168.1.20:8080"), line("", "The API key, only if the server wants one")
        self.key.setEchoMode(QLineEdit.Password)
        f = QFormLayout(by_server)
        f.addRow(label(f"Ollama, LM Studio and llama.cpp on {self.where} are found by themselves when they use their "
                       "usual port and no key. Add every other server here: one on another port, one that wants "
                       "a key, vLLM, or another computer at home.", "muted"))
        f.addRow("Address", self.url)
        f.addRow("Key", self.key)
        f.addRow("", button("Add server", "go", lambda: self._add("server", url=self.url.text(), key=self.key.text())))
        self.servers = QVBoxLayout()
        f.addRow(self.servers)
        for w in (by_name, by_file, by_server):
            w.layout().setContentsMargins(16, 16, 16, 16)
            w.layout().setVerticalSpacing(12)
        self.tabs = QTabWidget()
        self.tabs.addTab(by_name, "Download")
        self.tabs.addTab(by_file, "From a file")
        self.tabs.addTab(by_server, "From a server")
        self.tabs.currentChanged.connect(self._tab)

        self.bar, self.news = QProgressBar(textVisible=False), label("", "muted")
        self.cancel = button("Cancel", "", lambda: win.ask("cancel_add"))
        prog = QHBoxLayout()
        prog.addWidget(self.news, 1)
        prog.addWidget(self.cancel)
        self.bar.hide()
        self.cancel.hide()

        left = QVBoxLayout()
        left.addWidget(self.list, 1)
        self.plus = button("Add a model", "", self._adding)
        left.addWidget(self.plus)
        right = QVBoxLayout()
        right.addWidget(self.form)
        right.addWidget(self.tabs)
        right.addStretch()
        right.addWidget(self.bar)
        right.addLayout(prog)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(18)
        lay.addLayout(left)
        lay.addLayout(right, 1)
        self.fill(win.models)
        self.fill_servers()
        if adding or not win.models:
            self._adding()

    def fill(self, models):
        keep = self._picked().data(Qt.UserRole)["id"] if self._picked() else self.win.chat.get("model")
        on_tabs = self.isVisible() and self.tabs.isVisible()
        self.list.clear()
        for m in models:
            it = QListWidgetItem(f"{m['label']}\n{about(m)}")
            it.setData(Qt.UserRole, m)
            self.list.addItem(it)
            if m["id"] == keep:
                self.list.setCurrentItem(it)
        if not self._picked() and models:
            self.list.setCurrentRow(0)
        if on_tabs:
            self._adding()

    def fill_servers(self):
        while self.servers.count():
            self.servers.takeAt(0).widget().deleteLater()
        for u in self.win.settings.get("servers", []):
            self.servers.addWidget(button(f"Remove {u}", "", lambda u=u: self.win.ask("forget_server", url=u)))

    def _picked(self):
        return next(iter(self.list.selectedItems()), None)

    def _show(self):
        it = self._picked()
        if not it:
            return
        m = it.data(Qt.UserRole)
        self.tabs.hide()
        self.form.show()
        self.about.setText(f"{m['name']}\nfrom {m['url']}")
        self.nick.setText(m["label"])
        self.context.setValue(m["context"])
        self.context.setEnabled(m["kind"] == "ollama")
        self.vision.setCurrentIndex(self.vision.findData(m["vision"]) if m["vision"] is not None else 0)
        self.coords.setCurrentIndex(max(0, self.coords.findData(m["coords"])))
        self.think.setChecked(m["think"])
        self.hidden.setChecked(bool(m.get("hidden")))
        self.guests.setChecked(bool(m.get("guests")))

    def _save(self):
        m = self._picked().data(Qt.UserRole)
        o = {"nick": self.nick.text().strip(), "context": self.context.value(), "coords": self.coords.currentData(),
             "think": self.think.isChecked(), "vision": self.vision.currentData(), "hidden": self.hidden.isChecked(), "guests": self.guests.isChecked()}
        self.win.ask("model_options", id=m["id"], options=o)
        self.news.setText("Saved.")

    def _adding(self):
        self.list.blockSignals(True)
        self.list.clearSelection()
        self.list.blockSignals(False)
        self.form.hide()
        self.tabs.show()
        self.name.setFocus()

    def _tab(self, i):
        if i == 1 and not self.path.count():
            self.path.setEditText("Looking for files…")
            self.win.ask("find_gguf", self._files)

    def _files(self, r):
        self.path.clear()
        for f in r.get("files", []):
            self.path.addItem(f["path"], f["eyes"])
        if not self.path.count():
            self.path.lineEdit().setPlaceholderText("/path/to/model.gguf")

    def _add(self, how, **a):
        self.news.setText("Starting…")
        self.win.ask("add", lambda r: r.get("error") and self.done_adding(r["error"], True), how=how, **a)
        self.bar.setRange(0, 0)
        self.bar.show()
        self.cancel.setVisible(how != "server")

    def progress(self, text, share):
        self.bar.show()
        self.cancel.show()
        self.bar.setRange(0, 0 if share is None else 1000)
        self.bar.setValue(int((share or 0) * 1000))
        self.news.setText(text)

    def done_adding(self, text, bad):
        self.bar.hide()
        self.cancel.hide()
        self.news.setText(text)


class MachineDialog(QDialog):
    def __init__(self, parent, m=None):
        super().__init__(parent)
        m = m or {}
        self.setWindowTitle("Machine")
        self.setMinimumWidth(460)
        self.name, self.host = line(m.get("name", ""), "Optional"), line(m.get("host", ""), "192.168.1.20 or a host name")
        self.user, self.port = line(m.get("user", ""), "Your user name on that machine"), spin(1, 65535, int(m.get("port", 22)), 1)
        self.key = line(m.get("key", ""), "Empty: use your usual SSH keys, or ask for a password")
        row = QHBoxLayout()
        row.addWidget(self.key, 1)
        row.addWidget(button("Browse", "", self._browse))
        form = QFormLayout()
        form.setVerticalSpacing(12)
        form.addRow(label("The Linux computer that runs your models. It must allow SSH logins.", "muted"))
        for t, w in (("Address", self.host), ("User", self.user), ("Name", self.name), ("Port", self.port), ("Key file", row)):
            form.addRow(t, w)
        self.kept, self.invite = m.get("invite"), line("", "Paste it here and press Save. Nothing else is needed.")
        form.addRow(label("Or, if somebody invited you to chat with their models:", "muted"))
        form.addRow("Invitation", self.invite)
        self.wrong = label("", "bad")
        box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 16)
        lay.setSpacing(14)
        lay.addLayout(form)
        lay.addWidget(self.wrong)
        lay.addWidget(box)

    def _browse(self):
        f, _ = QFileDialog.getOpenFileName(self, "Key file")
        if f:
            self.key.setText(f)

    def accept(self):
        if self.invite.text().strip():
            try:
                self.value = read_invite(self.invite.text())
            except LinkError as e:
                self.wrong.setText(str(e))
                return
            return super().accept()
        host = self.host.text().strip()
        if m := re.fullmatch(r"(?:ssh\s+)?([^@\s]+)@(\S+)", host):          # people paste user@host
            self.user.setText(m[1])
            self.host.setText(m[2])
            host = m[2]
        if not host or not self.user.text().strip():
            self.wrong.setText("Fill in the address and the user name.")
            return
        self.value = {"name": self.name.text().strip() or host, "host": host, "user": self.user.text().strip(),
                      "port": self.port.value(), "key": self.key.text().strip()}
        if self.kept:
            self.value["invite"] = self.kept
        super().accept()


UNUSED = "  (unused)"


def notes_text(listed) -> str:
    """The notes as the owner edits them: a heading for each kind, one note per line."""
    out = []
    for kind, title in KINDS.items():
        mine = [n for n in listed if n.get("kind", "machine") == kind]
        if mine or kind == "you":
            out += [title] + [f"- {n['text']}{UNUSED if n.get('stale') else ''}" for n in mine] + [""]
    return "\n".join(out).strip()


def read_notes(text) -> list:
    titles, kind, out = {t.lower(): k for k, t in KINDS.items()}, "you", []
    for line in text.splitlines():
        line = line.strip()
        if line.lower().rstrip(":") in titles:
            kind = titles[line.lower().rstrip(":")]
        elif line:
            out.append({"kind": kind, "text": line.removesuffix(UNUSED.strip()).lstrip("-• ").strip()})
    return [n for n in out if n["text"]]


class SettingsDialog(QDialog):
    def __init__(self, win, notes=None):
        super().__init__(win)
        s = win.settings
        self.setWindowTitle(f"Settings for {win.where}")
        self.setMinimumWidth(460)
        self.commands = QCheckBox("Models may propose terminal commands")
        self.commands.setChecked(s["commands"])
        self.steps = spin(1, 1000, s["max_steps"], 10)
        self.side = spin(640, 3840, s["image_side"], 64, " px")
        form = QFormLayout()
        form.setVerticalSpacing(12)
        form.addRow(self.commands)
        form.addRow("Step limit per message", self.steps)
        form.addRow("Screenshot size", self.side)
        form.addRow("", label("1600 px did best in tests with a 2560 px screen. Larger is slower and was not better: at 1920 px "
                              "the test model missed its targets.", "muted"))
        self.rounds = spin(1, 12, s.get("talk_rounds", 3), 1)
        form.addRow("Round table: turns per model", self.rounds)
        self.claude = QCheckBox("Offer Claude Code on this machine as a model")
        self.claude.setChecked(bool(s.get("claude_cli")))
        if s.get("claude_found"):
            form.addRow(self.claude)
            form.addRow("", label("It uses the Claude Code login of this machine and runs at Anthropic, not here: what a "
                                  "chat sends it leaves your network and counts against that Claude plan. It gets "
                                  "no tools of its own; it works through Sparky's tools and rules like any other "
                                  "model. Guests never get it.", "muted"))
        self.web = QCheckBox("Models may read public web pages")
        self.web.setChecked(bool(s.get("web_reading", True)))
        self.search = line(s.get("search_server", ""), "Your own search service, for example http://127.0.0.1:8888. Empty: no search")
        if "web_reading" in s:
            form.addRow(label("The web", "title"))
            form.addRow(self.web)
            form.addRow("", label("The chat model can fetch a public page as plain text when it knows the address: a second "
                                  "instead of the minutes a browser on the screen takes. Addresses on this machine and your "
                                  "own networks are never fetched. It asks first, except with \"Never ask\".", "muted"))
            form.addRow("Search service", self.search)
            form.addRow("", label("Sparky has no search engine built in. With the address of a search service of your own "
                                  "(SearXNG or one that answers the same way) the model can search as well.", "muted"))
        self.images = line(s.get("image_server", ""), "For example http://127.0.0.1:1234. Empty: no pictures")
        self.guest_images = QCheckBox("Guests may have pictures made too")
        self.guest_images.setChecked(bool(s.get("guest_images")))
        if "image_server" in s:                      # the machine's Sparky knows about pictures
            form.addRow(label("Pictures", "title"))
            form.addRow("Picture server", self.images)
            form.addRow("", label("An image model on this machine that answers like stable-diffusion.cpp's sd-server "
                                  "(POST /v1/images/generations). With an address here, the chat model can make pictures "
                                  "from what you describe: it writes the prompt, and the picture appears in the chat. "
                                  "Pictures are full HD (1920 x 1080); one takes about five minutes and shares the machine's memory with the chat model.", "muted"))
            form.addRow(self.guest_images)
            form.addRow("", label("It is the only thing a guest can do besides chatting. Each guest gets 12 pictures an "
                                  "hour, one picture is made at a time, and their pictures are kept with their chats "
                                  "on this machine.", "muted"))
        self.protected = QPlainTextEdit("\n".join(s.get("protected", [])))
        self.protected.setPlaceholderText("One file or folder per line, for example ~/Documents/tax")
        self.protected.setMinimumHeight(130)
        form.addRow(label(f"Protected files and folders on {win.where}", "title"))
        form.addRow(self.protected)
        form.addRow(label(
            "Models cannot read or change these with their file tools. "
            + ("Commands run in a box where these places are empty. " if s.get("fenced") else
               "A command that names one of them is refused, which stops mistakes but not a determined model. ")
            + "A model that uses the mouse and keyboard is told to leave them alone, but only your watching "
            "and the Stop button enforce that. Sparky's own settings are always protected.", "muted"))
        self.win, self.listed = win, notes or []
        self.notes = QPlainTextEdit(notes_text(self.listed))
        self.notes.setPlaceholderText("Nothing yet. The models add notes as they work for you; you can also write your own.")
        self.notes.setMinimumHeight(190)
        self.tidy = button("Tidy up", "", self._tidy, "Let the chat model merge doubles and drop what is out of date. "
                                                      "You see its list before anything changes.")
        self.tidy_news = label("", "muted")
        form.addRow(label("What the models have learned", "title"))
        form.addRow(self.notes)
        trow = QHBoxLayout()
        trow.addWidget(self.tidy)
        trow.addWidget(self.tidy_news, 1)
        form.addRow(trow)
        form.addRow(label("One note per line, under the heading it belongs to. Models save your preferences and what "
                          "they found out, and each chat gets only the notes that fit it. Change, move or delete "
                          "anything here. \"(unused)\" marks notes no chat has needed for a month.", "muted"))
        form.addRow(label("People", "title"))
        form.addRow(label("Give friends or family an account of their own: they chat with models on this machine and, if you allow it, have pictures made. Nothing else.", "muted"))
        form.addRow("", button("People and what they may do…", "", lambda: GuestsDialog(win).exec()))
        box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        # The page scrolls: on a small screen its parts used to be pressed into one another.
        page, area = QWidget(), QScrollArea()
        page.setObjectName("feed")
        page.setLayout(form)
        form.setContentsMargins(0, 0, 12, 0)
        area.setWidget(page)
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 12, 16)
        lay.setSpacing(18)
        lay.addWidget(area, 1)
        lay.addWidget(box)
        tall = (win.screen().availableGeometry().height() if win.screen() else 900) - 120
        self.resize(820, max(480, min(page.sizeHint().height() + 110, tall)))

    def _tidy(self):
        self.tidy.setEnabled(False)
        self.tidy_news.setText("The model is reading your notes…")

        def got(r):
            self.tidy.setEnabled(True)
            if r.get("error"):
                return self.tidy_news.setText(r["error"])
            before, after = len(self.memory()), len(r["proposal"])
            self.notes.setPlainText(notes_text(r["proposal"]))
            self.tidy_news.setText(f"Its proposal: {after} notes instead of {before}. Check it, change what you like, "
                                   "then Save. Cancel keeps your notes as they were.")
        self.win.ask("tidy_memory", lambda r: got(r))

    def memory(self):
        return read_notes(self.notes.toPlainText())

    def value(self):
        return {"commands": self.commands.isChecked(), "max_steps": self.steps.value(), "image_side": self.side.value(),
                "talk_rounds": self.rounds.value(), "claude_cli": self.claude.isChecked(),
                "image_server": self.images.text().strip(), "guest_images": self.guest_images.isChecked(),
                "web_reading": self.web.isChecked(), "search_server": self.search.text().strip(),
                "protected": [p.strip() for p in self.protected.toPlainText().splitlines() if p.strip()]}


class GuestsDialog(QDialog):
    """People: who may use the models on this machine, what each of them may do, and what they have done."""

    def __init__(self, win):
        super().__init__(win)
        self.win, self.people = win, []
        self.setWindowTitle(f"People on {win.where}")
        self.resize(820, 700)
        self.list = QListWidget()
        self.list.setObjectName("folders")
        self.list.setMinimumHeight(150)
        self.list.itemSelectionChanged.connect(self._picked)
        self.on = QCheckBox("May connect")
        self.images = QCheckBox("May have pictures made")
        self.per_hour = spin(0, 200, 12, 1, " pictures an hour")
        self.apply = button("Save changes", "go", self._save)
        self.about = label("", "muted")
        self.box = QCheckBox("Has a computer of their own")
        self.box.setToolTip("A private container on this machine with a folder of their own. In it the model reads and "
                            "writes their files and runs commands for them. Nothing outside it exists for them.")
        self.internet = QCheckBox("Internet in it")
        self.internet.setToolTip("Web pages, pip, npm, apt and git over https, through Sparky, which refuses every "
                                 "address on your own network. What they do online comes from your connection.")
        self.memory, self.cpus, self.disk = spin(1, 16, 2, 1, " GB memory"), spin(1, 8, 2, 1, " processors"), spin(1, 500, 5, 1, " GB disk")
        self.boxes = label("", "muted")
        self.name = line("", "A name for the new person, for example anna")
        self.out = QPlainTextEdit(readOnly=True)
        self.out.setPlaceholderText("The invitation appears here.")
        self.out.setMinimumHeight(90)
        self.news = label("", "muted")
        row, row2, perms = QHBoxLayout(), QHBoxLayout(), QHBoxLayout()
        perms.addWidget(self.on)
        perms.addWidget(self.images)
        perms.addWidget(self.per_hour)
        perms.addStretch()
        own = QHBoxLayout()
        for w in (self.box, self.internet, self.memory, self.cpus, self.disk):
            own.addWidget(w)
        own.addStretch()
        own.addWidget(self.apply)
        row.addWidget(self.name, 1)
        row.addWidget(button("Invite", "go", self._invite))
        row2.addWidget(button("Remove this person", "", self._remove))
        row2.addStretch()
        row2.addWidget(button("Copy invitation", "", self._copy))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 16)
        lay.setSpacing(10)
        lay.addWidget(label(
            "Everyone here has an account of their own on this machine: their own chats, and what you allow them. "
            "They can chat with the models you ticked \"Guests may chat with this model\" for under Models, and have "
            "pictures made if you allow that. With a computer of their own (a private container on this machine) the "
            "model also works on their own files and runs commands for them, in there only. Nobody here can see your "
            "files, run commands on your machine, use your screen, change settings or see your chats. Their chats are kept on this machine, where you as its owner could read them.",
            "muted"))
        lay.addWidget(self.list, 1)
        lay.addWidget(self.about)
        lay.addLayout(perms)
        lay.addLayout(own)
        lay.addWidget(self.boxes)
        lay.addLayout(row2)
        lay.addWidget(label("Add a person", "title"))
        lay.addLayout(row)
        lay.addWidget(self.out)
        lay.addWidget(label("Send the invitation privately: whoever has it can use this account until you switch it "
                            "off or remove it. They paste it under \"Add a machine\" in their own Sparky. Their "
                            "computer must be able to reach this machine by SSH.", "muted"))
        lay.addWidget(self.news)
        win.ask("guests", lambda r: self._fill(r))

    @staticmethod
    def _when(t):
        import time
        if not t:
            return "never connected"
        mins = int((time.time() - t) / 60)
        return ("connected just now" if mins < 2 else f"last here {mins} minutes ago" if mins < 90
                else f"last here {mins // 60} hours ago" if mins < 48 * 60 else f"last here {mins // 1440} days ago")

    def _fill(self, r):
        if r.get("error"):
            return self.news.setText(r["error"])
        keep = self._name()
        self.can_box = "boxes" in r and not r["boxes"]
        state = r.get("boxes_state", "")
        self.boxes.setText(r.get("boxes") or ("Setting up the computers for people on this machine (once, a few minutes)…"
                                              if state == "building" else ""))
        self.people = [g if isinstance(g, dict) else {"name": str(g)} for g in r.get("guests", [])]
        self.list.clear()
        for g in self.people:
            here = "connected now" if g.get("here") else self._when(g.get("seen"))
            state = "" if g.get("on", True) else "  ·  SWITCHED OFF"
            own = f"   ·   own computer, {g.get('files', 0) / 1024 ** 3:.1f} of {g.get('disk', 5):g} GB used" if g.get("box") else ""
            it = QListWidgetItem(f"{g['name']}   ·   {here}   ·   {g.get('chats', 0)} chats, {g.get('pictures', 0)} pictures{own}{state}")
            it.setData(Qt.UserRole, g["name"])
            self.list.addItem(it)
            if g["name"] == keep:
                self.list.setCurrentItem(it)
        self._picked()

    def _name(self):
        it = self.list.currentItem() if self.list.selectedItems() else None
        return it.data(Qt.UserRole) if it else ""

    def _picked(self):
        g = next((g for g in self.people if g["name"] == self._name()), None)
        for w in (self.on, self.images, self.per_hour, self.apply):
            w.setEnabled(g is not None and "on" in g)        # an older Sparky on that machine knows names only
        for w in (self.box, self.internet, self.memory, self.cpus, self.disk):
            w.setEnabled(g is not None and "box" in g and getattr(self, "can_box", False))
        if g is None:
            return self.about.setText("Choose a person to see and change what they may do." if self.people else
                                      "Nobody has been invited yet.")
        self.on.setChecked(bool(g.get("on", True)))
        self.images.setChecked(bool(g.get("images")))
        self.per_hour.setValue(int(g.get("per_hour", 12)))
        self.box.setChecked(bool(g.get("box")))
        self.internet.setChecked(bool(g.get("internet")))
        self.memory.setValue(int(g.get("memory", 2)))
        self.cpus.setValue(int(g.get("cpus", 2)))
        self.disk.setValue(int(g.get("disk", 5)))
        self.about.setText(f"{g['name']}: invited {str(g.get('added', ''))[:10] or 'earlier'}.")

    def _save(self):
        if name := self._name():
            self.win.ask("set_guest", lambda r: (self._fill(r), self.news.setText(r.get("error") or f"Saved for {name}.")),
                         name=name, change={"on": self.on.isChecked(), "images": self.images.isChecked(),
                                            "per_hour": self.per_hour.value(),
                                            **({"box": self.box.isChecked(), "internet": self.internet.isChecked(),
                                                "memory": self.memory.value(), "cpus": self.cpus.value(),
                                                "disk": self.disk.value()} if self.box.isEnabled() else {})})

    def _address(self):
        m = self.win.machine.currentData()
        if isinstance(m, dict):
            return m["host"], int(m.get("port") or 22)
        host, ok = QInputDialog.getText(self, "Address", "The address this person uses to reach this machine\n"
                                        "(its name or IP address in your network or VPN):")
        return (host.strip(), 22) if ok and host.strip() else (None, 22)

    def _invite(self):
        host, port = self._address()
        if not host:
            return

        def got(r):
            if r.get("error"):
                return self.news.setText(r["error"])
            self.out.setPlainText(write_invite(r["invite"], host, port))
            self.news.setText(f"{r['invite']['name']} is invited. This invitation is shown only now.")
            self.name.clear()
            self._fill(r)
        self.win.ask("invite_guest", lambda r: got(r), name=self.name.text())

    def _remove(self):
        if name := self._name():
            self.out.clear()
            self.win.ask("remove_guest", lambda r: self._fill(r), name=name)
            self.news.setText(f"{name} can no longer connect.")

    def _copy(self):
        from PySide6.QtGui import QGuiApplication
        if self.out.toPlainText():
            QGuiApplication.clipboard().setText(self.out.toPlainText())
            self.news.setText("Copied.")


class FolderDialog(QDialog):
    """Choose a working folder on the machine with the models by walking through its folders."""

    def __init__(self, win, start):
        super().__init__(win)
        self.win, self.path, self.chosen, self.dots = win, start, "", False
        self.setWindowTitle(f"Working folder on {win.where}")
        self.resize(620, 520)
        self.where = line(start, "A folder on that machine, for example ~/projects/shop")
        self.where.returnPressed.connect(lambda: self.go(self.where.text().strip()))
        self.list = QListWidget()
        self.list.setObjectName("folders")
        self.list.itemActivated.connect(lambda it: self.go(it.data(Qt.UserRole)))
        self.list.itemSelectionChanged.connect(self._picked)
        self.news = label("", "muted")
        self.hidden = QCheckBox("Show hidden folders")
        self.hidden.toggled.connect(lambda on: (setattr(self, "dots", on), self._show()))
        self.use = button("Work here", "go", self._done)
        self.use.setDefault(False)
        top, foot = QHBoxLayout(), QHBoxLayout()
        self.up = button("↑  Up", "", lambda: self.go(self.parent_path))
        top.addWidget(self.up)
        top.addWidget(button("Home", "", lambda: self.go(self.home)))
        top.addWidget(self.where, 1)
        top.addWidget(button("Go", "", lambda: self.go(self.where.text().strip())))
        foot.addWidget(self.hidden)
        foot.addStretch()
        foot.addWidget(button("Cancel", "", self.reject))
        foot.addWidget(self.use)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 16)
        lay.setSpacing(10)
        lay.addWidget(label("The folder this chat works in: the models read and change files there. "
                            "Double-click a folder to open it; \"Work here\" takes the one that is open, or the one "
                            "you have selected.", "muted"))
        lay.addLayout(top)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.news)
        lay.addLayout(foot)
        self.parent_path, self.home, self.names = "", "~", []
        self.go(start)

    def go(self, path):
        if not path:
            return
        self.news.setText("Reading…")
        self.win.ask("folders", lambda r: (self.win.warn.hide(), self._fill(r)), path=path)

    def _fill(self, r):
        if r.get("error"):
            return self.news.setText(r["error"])
        self.path, self.parent_path, self.home, self.names = r["path"], r["parent"], r.get("home", "~"), r["folders"]
        self.more = r.get("more", 0)
        self.where.setText(self.path)
        self.up.setEnabled(bool(self.parent_path))
        self._show()

    def _show(self):
        self.list.clear()
        sep = "\\" if "\\" in self.path and "/" not in self.path else "/"
        shown = [n for n in self.names if self.dots or not n.startswith(".")]
        for n in shown:
            it = QListWidgetItem("📁  " + n)
            it.setData(Qt.UserRole, self.path.rstrip(sep) + sep + n)
            self.list.addItem(it)
        left = len(self.names) - len(shown)
        self.news.setText(("No folders in here." if not shown else f"{len(shown)} folders.")
                          + (f" {left} hidden ones are not shown." if left else "")
                          + (f" {self.more} more are not listed: type the name above." if self.more else ""))
        self._picked()

    def _picked(self):
        it = self.list.currentItem() if self.list.selectedItems() else None
        target = it.data(Qt.UserRole) if it else self.path
        name = target.rstrip("/").rsplit("/", 1)[-1] or target
        self.use.setText(f"Work in “{name[:28]}”")

    def _done(self):
        it = self.list.currentItem() if self.list.selectedItems() else None
        self.chosen = it.data(Qt.UserRole) if it else self.path
        self.accept()


class FilesDialog(QDialog):
    """The files on the machine with the models, as a tree. For the owner: that machine's own folders, protected places
    left out. For a guest: the folder of their own computer there. Both ask the engine the same questions."""

    def __init__(self, win, start=""):
        super().__init__(win)
        self.win, self.guest, self.root, self.above, self.home, self.sought = win, bool(win.guest), start, "", "", ""
        self.setWindowTitle(f"{'My files' if self.guest else 'Files'} on {win.where}")
        self.resize(860, 620)
        self.where = line(start, "A folder on that machine, for example ~/projects/shop")
        self.where.setReadOnly(self.guest)
        self.where.returnPressed.connect(lambda: self.go(self.where.text().strip()))
        self.seek = line("", "Find by name, then Enter")
        self.seek.setMaximumWidth(210)
        self.seek.returnPressed.connect(self._find)
        self.seek.textChanged.connect(lambda t: None if t or not self.sought else self.go(self.root))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Name", "Size", "Changed"])
        self.tree.setAccessibleName("Files")
        self.tree.setSelectionMode(QTreeWidget.SingleSelection)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.setColumnWidth(1, 90)
        self.tree.setColumnWidth(2, 165)
        self.tree.itemExpanded.connect(self._opened)
        self.tree.itemActivated.connect(lambda it, _: None if it.data(0, DIR) else self._look(it))
        self.tree.itemSelectionChanged.connect(self._picked)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.news = label("", "muted")
        self.up = button("↑  Up", "", lambda: self.go(self.above))
        top, foot, more = QHBoxLayout(), QHBoxLayout(), QHBoxLayout()
        top.addWidget(self.up)
        if not self.guest:
            top.addWidget(button("Home", "", lambda: self.go(self.home or "~")))
        top.addWidget(self.where, 1)
        top.addWidget(self.seek)
        top.addWidget(button("Refresh", "", lambda: self.go(self.root)))
        self.rename, self.drop = button("Rename or move…", "", self._move), button("Delete…", "", self._drop)
        self.save, self.look = button("Save to this computer…", "", self._get), button("Look at it", "", lambda: self._look(self._it()))
        self.say = button("Name it in the chat", "", self._say, "Writes where it is into your message, so you can ask about it.")
        self.work = button("Work here", "go", self._work, "The chat's models read and change files in this folder.")
        more.addWidget(button("New folder…", "", self._make))
        more.addWidget(button("Add a file from this computer…", "", self._put))
        more.addWidget(self.rename)
        more.addWidget(self.drop)
        more.addStretch()
        foot.addWidget(self.look)
        foot.addWidget(self.save)
        foot.addWidget(self.say)
        foot.addStretch()
        foot.addWidget(self.work)
        foot.addWidget(button("Close", "", self.accept))
        self.work.setVisible(not self.guest)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 16)
        lay.setSpacing(10)
        lay.addWidget(label("This is your own folder on that machine. The model works on these files when you ask it to."
                            if self.guest else "The files on that machine. Protected places (Settings) are not shown.", "muted"))
        lay.addLayout(top)
        lay.addWidget(self.tree, 1)
        lay.addWidget(self.news)
        lay.addLayout(more)
        lay.addLayout(foot)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)                  # Enter in a line of text does what that line says, and nothing else
        self._picked()
        self.go(start)

    # ---- asking the machine
    def _ask(self, op, then, **a):
        def got(r):
            self.win.warn.hide()
            if r.get("error"):
                old = "Unknown request" in r["error"] or r["error"].startswith("Guests cannot")
                return self.news.setText("Sparky on that machine is older and cannot do this yet. Update it there." if old else r["error"])
            then(r)
        self.win.ask(op, lambda r: got(r), **a)

    # ---- the tree
    @staticmethod
    def _size(n):
        return f"{n} bytes" if n < 1024 else f"{n / 1024:.0f} KB" if n < 1024 ** 2 else f"{n / 1024 ** 2:.1f} MB"

    def _row(self, parent, name, path, is_dir, size=None, mtime=0):
        when = QDateTime.fromSecsSinceEpoch(mtime).toString("d MMM yyyy, HH:mm") if mtime else ""
        it = QTreeWidgetItem(parent, [("📁  " if is_dir else "") + name, "" if is_dir or size is None else self._size(size), when])
        it.setData(0, PATH, path)
        it.setData(0, DIR, is_dir)
        it.setToolTip(0, path)
        it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
        if is_dir:
            it.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
        return it

    def _fill(self, parent, r):
        base = r["path"].rstrip("/")
        for row in r.get("rows", []):
            self._row(parent, row["name"], base + "/" + row["name"], row["dir"], row["size"], row["mtime"])
        return len(r.get("rows", []))

    def _open_now(self):
        found, todo = [], [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while todo:
            it = todo.pop()
            if it.isExpanded():
                found.append(it.data(0, PATH))
                todo += [it.child(i) for i in range(it.childCount())]
        return found

    def go(self, path, then=""):
        """Shows this folder. What was open in it stays open, and `then` is chosen when it is there."""
        self.news.setText("Reading…")
        keep, chosen = set(self._open_now()), then or (self._it().data(0, PATH) if self._it() else "")

        def got(r):
            self.sought = ""
            if self.seek.text():
                self.seek.clear()
            self.root, self.above, self.home = r["path"], r.get("parent", ""), r.get("home", self.home)
            self.where.setText(self.root)
            self.up.setEnabled(bool(self.above))
            self.keep, self.want = keep, chosen
            self.tree.clear()
            n = self._fill(self.tree, r)
            self.news.setText((f"{n} entries." if n else "Nothing here yet.") + (f" {r['more']} more are not listed." if r.get("more") else ""))
            self._again(self.tree.invisibleRootItem())
            self._picked()
        self._ask("my_files", got, path=path or "")

    def _again(self, parent):
        for i in range(parent.childCount()):
            it = parent.child(i)
            if it.data(0, PATH) == self.want:
                self.tree.setCurrentItem(it)
                self.want = ""
            if it.data(0, DIR) and it.data(0, PATH) in self.keep:
                it.setExpanded(True)

    def _opened(self, it):
        if it.childCount() or it.data(0, BUSY):
            return
        it.setData(0, BUSY, True)
        path = it.data(0, PATH)

        def got(r):
            here = self._at(path)                    # (the tree may have been filled afresh meanwhile)
            if here is None or here.childCount():
                return
            here.setData(0, BUSY, False)
            if not self._fill(here, r):
                self.news.setText("That folder is empty.")
                here.setChildIndicatorPolicy(QTreeWidgetItem.DontShowIndicator)
            self._again(here)
        self._ask("my_files", got, path=path)

    def _at(self, path):
        todo = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while todo:
            it = todo.pop()
            if it.data(0, PATH) == path:
                return it
            todo += [it.child(i) for i in range(it.childCount())]
        return None

    def _find(self):
        words = self.seek.text().strip()
        if not words:
            return
        self.news.setText("Looking…")

        def got(r):
            self.sought = words
            self.tree.clear()
            for f in r["rows"]:
                self._row(self.tree, f["path"], self.root.rstrip("/") + "/" + f["path"], f["dir"])
            n = len(r["rows"])
            self.news.setText(("Nothing with that name." if not n else "The first 200 found." if n > 199 else f"{n} found.") + " Empty the search to go back.")
            self._picked()
        self._ask("find_files", got, path=self.root, words=words)

    def _it(self):
        return (self.tree.selectedItems() or [None])[0]

    def _folder(self):
        """Where new things go: the chosen folder, the one a chosen file is in, or the folder shown."""
        it = self._it()
        return self.root if it is None else it.data(0, PATH) if it.data(0, DIR) else it.data(0, PATH).rsplit("/", 1)[0] or "/"

    def _picked(self):
        it = self._it()
        for b in (self.rename, self.drop, self.say):
            b.setEnabled(bool(it))
        for b in (self.look, self.save):
            b.setEnabled(bool(it) and not it.data(0, DIR))
        self.work.setText("Work in “" + ((self._folder().rstrip("/").rsplit("/", 1)[-1] or "/")[:24]) + "”")

    def _menu(self, at):
        it = self.tree.itemAt(at)
        if it is None:
            return
        self.tree.setCurrentItem(it)
        m, is_dir = QMenu(self), it.data(0, DIR)
        for text, do in ([("Work here", self._work)] if is_dir and not self.guest else []) + ([] if is_dir else [("Look at it", lambda: self._look(it)), ("Save to this computer…", self._get)]) + [
                ("New folder…", self._make), ("Add a file from this computer…", self._put), ("Name it in the chat", self._say),
                ("Rename or move…", self._move), ("Delete…", self._drop)]:
            m.addAction(text).triggered.connect(lambda *_, do=do: do())
        m.exec(self.tree.viewport().mapToGlobal(at))

    # ---- what can be done with one of them
    def _bytes(self, it, then):
        self.news.setText("Fetching…")
        self._ask("my_file", lambda r: (self.news.setText(""), then(base64.b64decode(r["data"]), r.get("name", ""))), path=it.data(0, PATH))

    def _look(self, it):
        if it is None or it.data(0, DIR):
            return

        def show(data, name):
            d, lay = QDialog(self), QVBoxLayout()
            d.setWindowTitle(name)
            d.resize(780, 600)
            pic = QPixmap()
            if name.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")) and pic.loadFromData(data):
                w = QLabel()
                w.setAlignment(Qt.AlignCenter)
                w.setPixmap(pic.scaled(1100, 700, Qt.KeepAspectRatio, Qt.SmoothTransformation) if pic.width() > 1100 or pic.height() > 700 else pic)
            elif b"\0" in data[:8000]:
                return self.news.setText("That is not a text or a picture. You can save it to this computer.")
            else:
                w = QPlainTextEdit(data[:1_000_000].decode("utf-8", "replace"))
                w.setReadOnly(True)
                w.setLineWrapMode(QPlainTextEdit.NoWrap)
                w.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
            lay.addWidget(w, 1)
            if len(data) > 1_000_000 and isinstance(w, QPlainTextEdit):
                lay.addWidget(label("Only the first part is shown.", "muted"))
            row = QHBoxLayout()
            row.addStretch()
            row.addWidget(button("Close", "", d.accept))
            lay.addLayout(row)
            d.setLayout(lay)
            d.exec()
        self._bytes(it, show)

    def _get(self):
        it = self._it()
        if it is None or it.data(0, DIR):
            return self.news.setText("Choose a file first.")
        to, _ = QFileDialog.getSaveFileName(self, "Save to this computer", it.data(0, PATH).rsplit("/", 1)[-1])
        if not to:
            return

        def put(data, _):
            try:
                with open(to, "wb") as f:
                    f.write(data)
                self.news.setText(f"Saved as {to}.")
            except OSError as e:
                self.news.setText(f"Not saved: {e.strerror or e}")
        self._bytes(it, put)

    def _put(self):
        name, _ = QFileDialog.getOpenFileName(self, "Add a file from this computer")
        if not name:
            return
        try:
            if os.path.getsize(name) > 10_000_000:
                return self.news.setText("That file is larger than 10 MB.")
            with open(name, "rb") as f:
                data = base64.b64encode(f.read()).decode()
        except OSError as e:
            return self.news.setText(f"That file could not be read: {e.strerror or e}")
        self.news.setText("Sending…")
        folder = self._folder()
        self._ask("put_file", lambda r: self._show(folder, r.get("name", "")), name=os.path.basename(name), data=data, path=folder)

    def _show(self, folder, name):
        """Afterwards: the folder open, the new thing chosen."""
        if (it := self._at(folder)) is not None:
            it.setExpanded(True)
        self.go(self.root, folder.rstrip("/") + "/" + name)

    def _make(self):
        folder = self._folder()
        name, ok = QInputDialog.getText(self, "New folder", f"Its name, in {folder}:")
        name = name.strip().strip("/")
        if ok and name:
            self._ask("make_folder", lambda r: self._show(folder, name), path=folder.rstrip("/") + "/" + name)

    def _move(self):
        it = self._it()
        if it is None:
            return
        old = it.data(0, PATH)
        new, ok = QInputDialog.getText(self, "Rename or move", "Change the name, or the folders before it:", QLineEdit.Normal, old)
        new = new.strip()
        if new and not new.startswith(("/", "~")):   # just a name: it stays in the same folder
            new = old.rsplit("/", 1)[0] + "/" + new
        if ok and new and new != old:
            self._ask("move_file", lambda r: self.go(self.root, new), path=old, to=new)

    def _drop(self):
        it = self._it()
        if it is None:
            return
        name, is_dir = it.data(0, PATH).rsplit("/", 1)[-1], it.data(0, DIR)
        what = f"the folder “{name}” and everything in it" if is_dir else f"“{name}”"
        text = f"Delete {what} from your folder on {self.win.where}? This cannot be undone." if self.guest else \
            f"Put {what} in the trash on {self.win.where}?"
        if QMessageBox.question(self, "Delete", text) == QMessageBox.Yes:
            self._ask("drop_file", lambda r: self.go(self.root), path=it.data(0, PATH))

    def _say(self):
        if (it := self._it()) is not None:
            self.win.input.insertPlainText(f"`{it.data(0, PATH)}` ")
            self.news.setText("Written into your message.")

    def _work(self):
        folder = self._folder()

        def said(r):
            self.news.setText(f"This chat now works in {folder}.")
        self._ask("set_chat", said, id=self.win.chat["id"], change={"folder": folder})
