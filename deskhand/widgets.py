"""Building blocks: the look, the transcript cards, the floating panel, the marker and the live picture."""
import base64
import re
import sys

from PySide6.QtCore import QBuffer, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QGuiApplication, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                           QPolygonF, QRegion, QTextDocument)
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from .settings import data_dir

# The look: a workbench at night. Graphite surfaces, warm off-white ink, and one copper accent for whatever is
# yours to press or is speaking for you. The orange MARK is kept for the two things that must not be missed:
# a question waiting for you, and Stop.
INK, PAPER, CARD, LINE, MUTED, MARK = "#ECE8E1", "#131518", "#1B1E22", "#2D3238", "#8E969E", "#FF5A36"
SIDE, RAISED, COPPER, COPPER_UP, ON_COPPER, DEEP = "#0C0D0F", "#24282D", "#E3A45C", "#F1BA78", "#1B1206", "#0F1113"
MONO = 'Consolas, "DejaVu Sans Mono", "Liberation Mono", monospace'

STYLE = f"""
QWidget {{ color: {INK}; font-size: 14px; }}
#main, #feed, QDialog {{ background: {PAPER}; }}
QScrollArea {{ border: none; background: {PAPER}; }}
QLabel, QCheckBox {{ background: transparent; }}
QToolTip {{ background: {RAISED}; color: {INK}; border: 1px solid {LINE}; padding: 6px 8px; }}
QMenu {{ background: {CARD}; border: 1px solid {LINE}; padding: 6px; }}
QMenu::item {{ padding: 7px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {COPPER}; color: {ON_COPPER}; }}
#title {{ font-size: 17px; font-weight: 700; }}
#big {{ font-size: 24px; font-weight: 700; }}
#muted {{ color: {MUTED}; font-size: 13px; }}
#who {{ color: {COPPER}; font-family: {MONO}; font-size: 12px; }}
#brand {{ color: {INK}; font-size: 13px; font-weight: 800; letter-spacing: 4px; }}
#bad {{ color: #FF8A6B; }}
#warn {{ background: #3A1C14; color: #FFD9CC; border: 1px solid #6B2C1B; border-radius: 10px; padding: 8px 12px; }}
#card {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 12px; }}
#composer {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 16px; }}
#asking {{ background: {CARD}; border: 2px solid {MARK}; border-radius: 12px; }}
#user {{ background: {RAISED}; border: none; border-left: 3px solid {COPPER}; border-radius: 4px;
         border-top-right-radius: 12px; border-bottom-right-radius: 12px; }}
#user QLabel {{ color: {INK}; font-size: 15px; }}
#act {{ font-weight: 600; }}
#thinking QLabel {{ color: #B9BEC4; }}
#say {{ font-size: 15px; }}
#code {{ background: {DEEP}; border: 1px solid {LINE}; border-radius: 10px; }}
#code QLabel, #output {{ font-family: {MONO}; font-size: 12px; }}
#output {{ background: {DEEP}; border-radius: 8px; padding: 8px; }}
#mini {{ background: transparent; border: none; color: {MUTED}; padding: 2px 6px; font-size: 12px; }}
#mini:hover {{ color: {COPPER}; }}
#stepnow {{ background: transparent; border: none; color: {INK}; padding: 0; font-weight: 600; text-align: left; }}
#stepnow:hover {{ color: {COPPER}; }}
#bunch {{ background: transparent; border: 1px dashed {LINE}; border-radius: 8px; color: {MUTED}; padding: 6px 12px; text-align: left; }}
#bunch:hover {{ color: {INK}; }}
QProgressBar {{ background: {LINE}; border: none; border-radius: 2px; }}
QProgressBar::chunk {{ background: {COPPER}; border-radius: 2px; }}
#folder {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 9px; color: {INK}; padding: 7px 12px; font-size: 13px; }}
#idea {{ background: {CARD}; text-align: left; padding: 9px 14px; min-width: 420px; }}
#folder:hover {{ border-color: {COPPER}; color: {COPPER}; }}
#folders::item {{ padding: 7px 10px; border-radius: 6px; }}
#folders::item:selected {{ background: {RAISED}; color: {COPPER}; }}
#folders::item:hover:!selected {{ background: {RAISED}; }}
QPlainTextEdit {{ border: none; background: transparent; font-size: 15px; selection-background-color: {COPPER};
                  selection-color: {ON_COPPER}; }}
QComboBox, QLineEdit, QSpinBox {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 9px;
           padding: 6px 10px; min-height: 20px; selection-background-color: {COPPER}; selection-color: {ON_COPPER}; }}
QComboBox:hover, QLineEdit:hover, QSpinBox:hover {{ border-color: #454C54; }}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus {{ border: 1px solid {COPPER}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QCheckBox {{ spacing: 10px; padding: 4px 0; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 2px solid {MUTED}; border-radius: 5px; background: {RAISED}; }}
QCheckBox::indicator:checked {{ background: {COPPER}; border-color: {COPPER}; }}
QCheckBox:focus::indicator {{ border-color: {INK}; }}
QDialogButtonBox {{ dialogbuttonbox-buttons-have-icons: 0; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {CARD}; border: 1px solid {LINE}; outline: none;
           selection-background-color: {COPPER}; selection-color: {ON_COPPER}; }}
QPushButton {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 9px; padding: 7px 14px; }}
QPushButton:hover {{ border-color: {COPPER}; color: {COPPER_UP}; }}
QPushButton:focus {{ border: 2px solid {COPPER}; padding: 6px 13px; }}
QPushButton:checked {{ background: {COPPER}; color: {ON_COPPER}; border-color: {COPPER}; }}
QPushButton:disabled {{ color: #5B636B; border-color: #24282D; }}
#go, #allow {{ background: {COPPER}; color: {ON_COPPER}; border: none; font-weight: 700; padding: 8px 20px; }}
#go:hover, #allow:hover {{ background: {COPPER_UP}; color: {ON_COPPER}; }}
#go:disabled {{ background: #4A4136; color: #8E8375; }}
#go:focus, #allow:focus {{ border: 2px solid {INK}; padding: 6px 18px; }}
#side {{ background: {SIDE}; border-right: 1px solid {LINE}; }}
#side QLabel, #side QPushButton {{ color: {INK}; }}
#side #muted {{ color: {MUTED}; }}
#side QPushButton {{ background: {CARD}; border: 1px solid {LINE}; }}
#side QPushButton:hover {{ border-color: {COPPER}; color: {COPPER_UP}; }}
#side QPushButton:focus {{ border: 2px solid {COPPER}; padding: 6px 13px; }}
#side #new {{ background: transparent; border: 1px dashed #4A5058; color: {COPPER}; font-weight: 600; }}
#side #new:hover {{ border: 1px solid {COPPER}; background: #1F1A12; }}
#side QComboBox {{ background: {CARD}; color: {INK}; border: 1px solid {LINE}; }}
#side QComboBox QAbstractItemView {{ background: {CARD}; color: {INK}; selection-background-color: {COPPER};
           selection-color: {ON_COPPER}; }}
QListWidget {{ background: transparent; border: none; outline: none; }}
#side QListWidget::item {{ color: #B9BEC4; padding: 8px 10px; border-radius: 0; border-left: 3px solid transparent; }}
#side QListWidget::item:selected {{ background: {CARD}; color: {INK}; border-left: 3px solid {COPPER}; }}
#side QListWidget::item:hover:!selected {{ background: #15171A; color: {INK}; }}
QDialog QListWidget {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 10px; padding: 4px; }}
QDialog QListWidget::item {{ padding: 8px; border-radius: 6px; }}
QDialog QListWidget::item:selected {{ background: {COPPER}; color: {ON_COPPER}; }}
QTreeWidget {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 10px; padding: 4px; outline: none; }}
QTreeWidget::item {{ padding: 5px 4px; }}
QTreeWidget::item:hover:!selected {{ background: {RAISED}; }}
QTreeWidget::item:selected {{ background: {COPPER}; color: {ON_COPPER}; }}
QHeaderView {{ background: {CARD}; }}
QHeaderView::section {{ background: {CARD}; color: {MUTED}; border: none; border-bottom: 1px solid {LINE}; padding: 6px 4px; }}
QDialog QPlainTextEdit {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 10px; padding: 6px; }}
QTabWidget::pane {{ border: 1px solid {LINE}; border-radius: 10px; background: {CARD}; }}
QTabBar::tab {{ padding: 8px 14px; color: {MUTED}; background: transparent; }}
QTabBar::tab:selected {{ color: {INK}; font-weight: 600; border-bottom: 3px solid {COPPER}; }}
QProgressBar {{ border: none; background: {LINE}; border-radius: 4px; max-height: 8px; }}
QProgressBar::chunk {{ background: {COPPER}; border-radius: 4px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: #3A4047; border-radius: 5px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #555C64; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QSplitter::handle {{ background: {LINE}; }}
#panel {{ background: {DEEP}; border: 1px solid {COPPER}; border-radius: 14px; }}
#panel QLabel {{ color: {INK}; }}
#panel #pstate {{ color: {COPPER}; font-family: {MONO}; font-size: 12px; }}
#panel #pact {{ font-size: 15px; font-weight: 600; }}
#panel #pthought {{ color: #B9BEC4; font-size: 13px; }}
#panel QPushButton {{ background: {RAISED}; color: {INK}; border: 1px solid {LINE}; padding: 9px 12px; }}
#panel QPushButton:hover {{ border-color: {COPPER}; }}
#panel #allow {{ background: {COPPER}; color: {ON_COPPER}; font-weight: 700; border: none; }}
#panel #allow:hover {{ background: {COPPER_UP}; }}
#stop, #panel #stop {{ background: {MARK}; color: #2A0B03; font-weight: 700; border: none; padding: 8px 16px; }}
#stop:hover, #panel #stop:hover {{ background: #FF7657; color: #2A0B03; }}
"""


def night_palette():
    """The same colours for whatever the style sheet does not name."""
    from PySide6.QtGui import QPalette
    p, R = QPalette(), QPalette.ColorRole
    for role, colour in ((R.Window, PAPER), (R.WindowText, INK), (R.Base, CARD), (R.AlternateBase, RAISED), (R.Text, INK),
                         (R.Button, RAISED), (R.ButtonText, INK), (R.BrightText, "#FFFFFF"), (R.ToolTipBase, RAISED),
                         (R.ToolTipText, INK), (R.Highlight, COPPER), (R.HighlightedText, ON_COPPER), (R.Link, COPPER),
                         (R.LinkVisited, COPPER_UP), (R.PlaceholderText, "#6C747C")):
        p.setColor(role, QColor(colour))
    return p


def arrows() -> str:
    """Style sheets can only show an arrow from a picture file, so draw the pictures once."""
    out = ""
    for name, colour, where in (("dark", MUTED, "QComboBox"), ("light", MUTED, "#side QComboBox")):
        pix = QPixmap(24, 24)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(colour), 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(5, 9), QPointF(12, 16), QPointF(19, 9)])
        p.end()
        f = data_dir() / f"arrow-{name}.png"
        pix.save(str(f))
        out += f'{where}::down-arrow {{ image: url("{f.as_posix()}"); width: 12px; height: 12px; }}\n'
    pix = QPixmap(32, 32)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(ON_COPPER), 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPolyline([QPointF(7, 17), QPointF(13, 23), QPointF(25, 9)])
    p.end()
    f = data_dir() / "tick.png"
    pix.save(str(f))
    return out + f'QCheckBox::indicator:checked {{ image: url("{f.as_posix()}"); }}\n'


def label(text="", name="", wrap=True, select=False):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)          # model, file and screen text is never treated as markup
    w.setWordWrap(wrap)
    w.setObjectName(name)
    if select:
        w.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return w


def button(text, name="", do=None, tip=""):
    b = QPushButton(text)
    b.setObjectName(name)
    if do:
        b.clicked.connect(lambda *_: do())
    if tip:
        b.setToolTip(tip)
    return b


def clip(text, n):
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n - 1] + "…"


def open_link(url):
    if url.lower().startswith(("https://", "http://")):
        QDesktopServices.openUrl(QUrl(url))


class CodeBlock(QFrame):
    def __init__(self, code, lang=""):
        super().__init__()
        self.setObjectName("code")
        self.code = code
        head = QHBoxLayout()
        head.addWidget(label(lang or "text", "muted", False), 1)
        self.copy = button("Copy", "mini", self._copy)
        head.addWidget(self.copy)
        self.body = label(code, "", True, True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 4, 8, 10)
        lay.setSpacing(2)
        lay.addLayout(head)
        lay.addWidget(self.body)

    def _copy(self):
        QGuiApplication.clipboard().setText(self.code)
        self.copy.setText("Copied")
        QTimer.singleShot(1500, self.copy, lambda: self.copy.setText("Copy"))


class Prose(QWidget):
    """The model's words: Markdown, with code in boxes of its own."""
    FENCE = re.compile(r"^```([\w+#.-]*)[^\n]*\n(.*?)(?:\n```[ \t]*$|\Z)", re.S | re.M)

    def __init__(self, text="", who=""):
        super().__init__()
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(4, 4, 4, 4)
        self.lay.setSpacing(8)
        self.parts, self.who = [], label(who, "who")
        self.lay.addWidget(self.who)
        self.who.setVisible(bool(who))
        self.set(text)

    def set(self, text):
        parts, at = [], 0
        for m in self.FENCE.finditer(text):
            parts += [("md", text[at:m.start()]), ("code", m[2], m[1])]
            at = m.end()
        parts.append(("md", text[at:]))
        parts = [p for p in parts if p[1].strip()]
        same = 0
        while same < min(len(parts), len(self.parts)) and parts[same] == self.parts[same]:
            same += 1
        # While streaming only the end changes, so only the end is rebuilt.
        while self.lay.count() > same + 1:
            w = self.lay.takeAt(self.lay.count() - 1).widget()
            w.setParent(None)
            w.deleteLater()
        for p in parts[same:]:
            self.lay.addWidget(CodeBlock(p[1], p[2]) if p[0] == "code" else self._md(p[1]))
        self.parts = parts

    @staticmethod
    def _md(text):
        doc = QTextDocument()
        doc.setMarkdown(text, QTextDocument.MarkdownFeature.MarkdownDialectGitHub
                        | QTextDocument.MarkdownFeature.MarkdownNoHTML)
        html = re.sub(r"<img[^>]*>", "", doc.toHtml())      # never load pictures a model points at
        html = re.sub(r"font-size:\s*[\d.]+pt;?", "", html)
        html = html.replace("<table ", '<table cellpadding="6" ').replace("margin-top:0px; margin-bottom:0px", "margin-top:4px; margin-bottom:4px")
        w = QLabel(html)
        w.setObjectName("say")
        w.setTextFormat(Qt.RichText)
        w.setWordWrap(True)
        w.setTextInteractionFlags(Qt.TextBrowserInteraction)
        w.linkActivated.connect(open_link)
        return w


class User(QFrame):
    def __init__(self, it):
        super().__init__()
        self.setObjectName("user")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        if it.get("picture"):
            pix, shot = QPixmap(), QLabel()
            pix.loadFromData(base64.b64decode(it["picture"]))
            shot.setPixmap(pix.scaled(360, 260, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            lay.addWidget(shot)
        lay.addWidget(label(it["text"], "", True, True))


class Note(QWidget):
    def __init__(self, it):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 0)
        lay.addWidget(label(it["text"], "bad" if it.get("bad") else "muted", True, True))


WORDS = {"waiting": "Waiting for you", "running": "Working", "ok": "Done", "skipped": "Not done", "failed": "Failed"}


def plan_steps(it):
    """The steps on a plan card: [(words, done)]."""
    return [(row[2:], row[0] == "☑") for row in it["label"].split("\n") if row[:2] in ("☑ ", "☐ ")]


class Steps(QFrame):
    """Above the message box: which step of its plan the model is at. A click shows the whole list."""
    def __init__(self):
        super().__init__()
        self.open, self.rows = False, []
        self.now, self.list = button("", "stepnow", self._flip, "Show or hide the whole list"), label("", "muted")
        self.bar = QProgressBar(textVisible=False)
        self.bar.setFixedHeight(4)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 2)
        lay.setSpacing(6)
        for w in (self.now, self.bar, self.list):
            lay.addWidget(w)
        self.hide()

    def show_plan(self, items, busy):
        at = max((i for i, it in enumerate(items) if it["t"] == "tool" and it.get("name") == "plan" and it["status"] == "ok"), default=-1)
        user = max((i for i, it in enumerate(items) if it["t"] == "user"), default=-1)
        self.rows = plan_steps(items[at]) if at >= 0 else []
        n, done = len(self.rows), sum(d for _, d in self.rows)
        on = n > 0 and (at > user or (busy and done < n))
        self.setVisible(on)
        if on:
            self.head = (f"All {n} steps done" + (", finishing up" if busy else "") if done == n else
                         f"{'Working on' if busy else 'Stopped at'} {done + 1} of {n}: {self.rows[done][0]}")
            self.bar.setRange(0, n)
            self.bar.setValue(done)
            self.list.setText("\n".join(("☑ " if d else "▸ " if i == done else "☐ ") + clip(w, 160) for i, (w, d) in enumerate(self.rows)))
            self._show()

    def _flip(self):
        self.open = not self.open
        self._show()

    def _show(self):
        self.now.setText(clip(self.head, 110) + ("  ▴" if self.open else "  ▾"))
        self.list.setVisible(self.open)


class ToolCard(QFrame):
    def __init__(self, it):
        super().__init__()
        self.open = None
        self.act, self.word = label("", "act", True, True), label("", "muted", False)
        self.toggle = button("Show", "mini", self._flip)
        self.diff = label("", "output", True, True)
        self.diff.setTextFormat(Qt.RichText)
        self.out = label("", "output", True, True)
        head = QHBoxLayout()
        head.addWidget(self.act, 1)
        head.addWidget(self.word, 0, Qt.AlignTop)
        head.addWidget(self.toggle, 0, Qt.AlignTop)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 9, 10, 9)
        lay.addLayout(head)
        lay.addWidget(self.diff)
        lay.addWidget(self.out)
        # a picture the model had made (make_image): shown in the card, kept with the chat
        self.pic, self.save = QPushButton(), button("Save picture…", "mini", self._save)
        self.pic.setObjectName("mini")
        self.pic.setCursor(Qt.PointingHandCursor)
        self.pic.setToolTip("Click to see it in full size")
        self.pic.clicked.connect(self._enlarge)
        self.pix = QPixmap()
        lay.addWidget(self.pic, 0, Qt.AlignLeft)
        lay.addWidget(self.save, 0, Qt.AlignLeft)
        self.refresh(it)

    def _save(self):
        from PySide6.QtWidgets import QFileDialog
        name, _ = QFileDialog.getSaveFileName(self, "Save picture", "picture.jpg", "JPEG picture (*.jpg)")
        if name:
            try:
                with open(name if name.lower().endswith((".jpg", ".jpeg")) else name + ".jpg", "wb") as f:
                    f.write(base64.b64decode(self.it.get("picture") or ""))
            except OSError as e:
                self.word.setText(f"Not saved: {e.strerror or e}")

    def _enlarge(self):
        if self.pix.isNull():
            return
        from PySide6.QtWidgets import QDialog
        d, big = QDialog(self.window()), QLabel()
        d.setWindowTitle("Picture")
        room = self.screen().availableGeometry().size() * 0.85
        big.setPixmap(self.pix.scaled(room, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                      if self.pix.width() > room.width() or self.pix.height() > room.height() else self.pix)
        box = QVBoxLayout(d)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(big)
        d.exec()

    @staticmethod
    def _colour(diff):
        rows = []
        for line in diff.splitlines():
            safe = (line[:400].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                    .replace("  ", "&nbsp; ")) or "&nbsp;"
            bg = {"+": "#16382A", "-": "#44211B"}.get(line[:1])
            rows.append(f'<div style="background:{bg}">{safe}</div>' if bg else f"<div>{safe}</div>")
        return "".join(rows)

    def refresh(self, it):
        self.it = it
        self.setObjectName("asking" if it["status"] == "waiting" else "card")
        self.style().polish(self)
        self.act.setText(it["label"] if len(it["label"]) < 1500 else it["label"][:1500] + "…")
        self.word.setText("" if it.get("name") == "plan" and it["status"] == "ok" else WORDS.get(it["status"], ""))
        self.word.setObjectName("bad" if it["status"] == "failed" else "muted")
        self.word.style().polish(self.word)
        self._show()

    def _flip(self):
        self.open = not self._is_open()
        self._show()

    def _is_open(self):
        if self.open is not None:
            return self.open
        return bool(self.it.get("diff")) or self.it["status"] == "failed"

    def _show(self):
        it, on = self.it, self._is_open()
        res = it["result"] if it["result"] != "Done." else ""
        self.toggle.setVisible(bool(res or it.get("diff")))
        self.toggle.setText("Hide" if on else "Show")
        self.diff.setVisible(on and bool(it.get("diff")))
        if on and it.get("diff"):
            self.diff.setText(self._colour(it["diff"]))
        self.out.setVisible(on and bool(res))
        if on:
            self.out.setText(res if len(res) < 6000 else res[:6000] + "\n…")
        has = bool(it.get("picture"))
        if has and self.pix.isNull():
            self.pix.loadFromData(base64.b64decode(it["picture"]))
            small = self.pix.scaled(440, 440, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.pic.setIcon(QIcon(small))
            self.pic.setIconSize(small.size())
            self.pic.setFixedSize(small.size())
        self.pic.setVisible(has and not self.pix.isNull())
        self.save.setVisible(has and not self.pix.isNull())


class StepCard(QFrame):
    def __init__(self, it):
        super().__init__()
        self.pix = QPixmap()
        if it.get("image"):
            self.pix.loadFromData(base64.b64decode(it["image"]))
            self._mark(it["points"])
        self.thumb = QPushButton()
        self.thumb.setFixedSize(176, 104)
        self.thumb.setAccessibleName(f"Open the screenshot of step {it['n']}")
        self.thumb.setCursor(Qt.PointingHandCursor)
        self.thumb.setStyleSheet("padding:0; border-radius:6px;")
        self.thumb.setIconSize(self.thumb.size())
        self.thumb.setVisible(not self.pix.isNull())
        if not self.pix.isNull():
            self.thumb.setIcon(self.pix.scaled(176, 104, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.thumb.clicked.connect(self.enlarge)
        self.num, self.act = label("", "muted"), label("", "act", True, True)
        self.thought, self.result = label("", "", True, True), label("", "output", True, True)
        col = QVBoxLayout()
        col.setSpacing(4)
        for w in (self.num, self.act, self.thought, self.result):
            col.addWidget(w)
        col.addStretch()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 14, 10)
        lay.setSpacing(14)
        lay.addWidget(self.thumb, 0, Qt.AlignTop)
        lay.addLayout(col, 1)
        self.refresh(it)

    def _mark(self, pts):
        if not pts:
            return
        p = QPainter(self.pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(MARK), 6))
        at = [QPointF(x * self.pix.width(), y * self.pix.height()) for x, y in pts]
        for q in at:
            p.drawEllipse(q, 26, 26)
        if len(at) == 2:
            p.drawLine(*at)
        p.end()

    def refresh(self, it):
        self.setObjectName("asking" if it["status"] == "waiting" else "card")
        self.style().polish(self)
        self.num.setText(f"Screen step {it['n']}. {WORDS.get(it['status'], '')}")
        self.num.setObjectName("bad" if it["status"] == "failed" else "muted")
        self.num.style().polish(self.num)
        self.act.setText(clip(it["label"], 500))
        self.thought.setText(clip(it["thought"], 600))
        self.thought.setVisible(bool(it["thought"]))
        self.result.setText(it["result"][:1500])
        self.result.setVisible(bool(it["result"]))

    def enlarge(self):
        d = QDialog(self.window())
        d.setWindowTitle("What the model saw")
        area = self.screen().availableGeometry()
        pic = QLabel()
        pic.setPixmap(self.pix.scaled(int(area.width() * .85), int(area.height() * .8), Qt.KeepAspectRatio,
                                      Qt.SmoothTransformation))
        QVBoxLayout(d).addWidget(pic)
        d.exec()


class Thought(Prose):
    """What the model thought before it did something. A very long one is cut, with a button for the rest."""
    LONG = 3000

    def __init__(self, it):
        super().__init__(who="Thinking")
        self.setObjectName("thinking")
        self.more = button("Show all of it", "mini", self._all)
        self.refresh(it)

    def refresh(self, it):
        self.it, long = it, len(it["text"]) > self.LONG
        self.set(it["text"][:self.LONG].rsplit(" ", 1)[0] + " …" if long else it["text"])
        if long:
            self.lay.addWidget(self.more, 0, Qt.AlignLeft)
        self.more.setVisible(long)

    def _all(self):
        self.lay.removeWidget(self.more)
        self.more.hide()
        self.set(self.it["text"])


def deeds(its) -> str:
    """A run of finished steps in a few plain words: "ran 2 commands, changed a file"."""
    kinds = (("ran", "a command", "commands", ("run_command",)), ("changed", "a file", "files", ("write_file", "edit_file", "delete_file")),
             ("looked at", "a file or folder", "files and folders", ("read_file", "list_files", "search")),
             ("looked on", "the web", "the web", ("read_web", "web_search")))
    out, rest = [], len(its)
    for verb, one, many, names in kinds:
        n = sum(it.get("name") in names for it in its)
        rest -= n
        if n:
            out.append(f"{verb} {one if n == 1 or one == many else f'{n} {many}'}")
    if rest:
        out.append("did one other step" if rest == 1 else f"did {rest} other steps")
    return ", ".join(out)


CARDS = {"thought": Thought, "user": User, "note": Note, "tool": ToolCard, "step": StepCard}


def draw_pointer(p, x, y, who, scale=1.0):
    """A mouse pointer with a name tag, the way shared documents show who is where."""
    arrow = QPolygonF([QPointF(x, y), QPointF(x, y + 20 * scale), QPointF(x + 5.5 * scale, y + 15 * scale),
                       QPointF(x + 13 * scale, y + 15 * scale)])
    p.setPen(QPen(QColor("white"), 1.6))
    p.setBrush(QColor(MARK))
    p.drawPolygon(arrow)
    if who:
        draw_tag(p, x + 12 * scale, y + 20 * scale, who)


def draw_tag(p, x, y, text):
    f = QFont(p.font())
    f.setPointSizeF(9.5)
    f.setBold(True)
    p.setFont(f)
    w = p.fontMetrics().horizontalAdvance(text) + 14
    box = QRectF(x, y, w, 20)
    path = QPainterPath()
    path.addRoundedRect(box, 6, 6)
    p.fillPath(path, QColor(MARK))
    p.setPen(QColor("white"))
    p.drawText(box, Qt.AlignCenter, text)


class LiveView(QWidget):
    """The other machine's screen, live: where its pointer is, whose hand is on it, and where it is about to act."""
    zoom = Signal()

    def __init__(self):
        super().__init__()
        self.pix, self.points, self.note = QPixmap(), [], "Waiting for the first picture…"
        self.mouse, self.who, self.big = None, "", False
        self.setMinimumWidth(300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAccessibleName("Live screen")
        self.setToolTip("Double-click to make the screen large, and again to bring the chat back.")

    def frame(self, jpeg, mouse=None, who=""):
        self.pix.loadFromData(base64.b64decode(jpeg))
        self.mouse, self.who = mouse, who or self.who if mouse else ""
        self.update()

    def point(self, points, size, who=""):
        self.points = [(x / size[0], y / size[1]) for x, y in points]
        self.who = who or self.who
        self.update()

    def say(self, text):
        self.pix, self.note = QPixmap(), text
        self.update()

    def mouseDoubleClickEvent(self, _):
        self.zoom.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#08090A" if not self.pix.isNull() else "#0F1113"))
        if self.pix.isNull():
            p.setPen(QColor(MUTED))
            p.drawText(self.rect().adjusted(24, 24, -24, -24), Qt.AlignCenter | Qt.TextWordWrap, self.note)
            return
        size = self.pix.size().scaled(self.size(), Qt.KeepAspectRatio)
        box = QRectF((self.width() - size.width()) / 2, (self.height() - size.height()) / 2, size.width(), size.height())
        p.drawPixmap(box, self.pix, QRectF(self.pix.rect()))
        for x, y in self.points:
            at = QPointF(box.x() + x * box.width(), box.y() + y * box.height())
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(MARK), 4))
            p.drawEllipse(at, 16, 16)
        if self.mouse:
            draw_pointer(p, box.x() + self.mouse[0] * box.width(), box.y() + self.mouse[1] * box.height(), self.who)
        elif self.points and self.who:
            draw_tag(p, box.x() + self.points[0][0] * box.width() + 20, box.y() + self.points[0][1] * box.height() + 14, self.who)


class Marker(QWidget):
    """A ring around the spot the model is about to click, with the model's name. The mouse goes straight through it."""
    D, W = 64, 260

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowTransparentForInput
                         | Qt.WindowDoesNotAcceptFocus | Qt.BypassWindowManagerHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.who, self.tag = "", 0
        self.setFixedSize(self.W, self.D + 26)
        self.name("")

    def name(self, who):
        """The window is a ring, plus a tag under it when we know whose hand this is."""
        self.who = who
        f = QFont(self.font())
        f.setPointSizeF(9.5)
        f.setBold(True)
        self.setFont(f)
        self.tag = min(self.W - self.D // 2, self.fontMetrics().horizontalAdvance(who) + 14) if who else 0
        ring = (QRegion(0, 0, self.D, self.D, QRegion.Ellipse) - QRegion(7, 7, self.D - 14, self.D - 14, QRegion.Ellipse))
        self.setMask(ring + QRegion(self.D // 2, self.D + 4, self.tag, 20) if who else ring)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(MARK))
        if self.who:
            p.setPen(QColor("white"))
            p.drawText(QRectF(self.D // 2, self.D + 4, self.tag, 20), Qt.AlignCenter, self.who)


def app_picture(side) -> QPixmap:
    """Sparky's mark: a bolt on a dark tile. Drawn here, so there is no picture file to ship or lose."""
    pix = QPixmap(side, side)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(side / 256, side / 256)
    small = side <= 24                               # hardly any edge around it, and a thicker bolt: it stays readable
    tile, dark = QPainterPath(), QLinearGradient(0, 0, 0, 256)
    edge = 0 if small else 8
    tile.addRoundedRect(QRectF(edge, edge, 256 - 2 * edge, 256 - 2 * edge), 56, 56)
    dark.setColorAt(0, QColor("#23272C"))
    dark.setColorAt(1, QColor("#0E1012"))
    p.fillPath(tile, dark)
    glow = QLinearGradient(0, 28, 0, 228)
    glow.setColorAt(0, QColor("#FFD27A"))
    glow.setColorAt(1, QColor("#F0852B"))
    p.setPen(QPen(glow, 24 if small else 12, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(glow)
    p.drawPolygon(QPolygonF([QPointF(150, 34), QPointF(70, 140), QPointF(118, 140), QPointF(98, 222), QPointF(188, 108),
                             QPointF(136, 108)]))
    p.end()
    return pix


def app_icon() -> QIcon:
    icon = QIcon()
    for side in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        icon.addPixmap(app_picture(side))
    return icon


def save_ico(path):
    """The mark as a Windows icon file, for the shortcut on the desktop."""
    from PIL import Image
    pics = []
    for side in (256, 128, 64, 48, 32, 24, 16):
        q = app_picture(side).toImage().convertToFormat(QImage.Format_RGBA8888)
        pics.append(Image.frombytes("RGBA", (side, side), bytes(q.constBits()), "raw", "RGBA", q.bytesPerLine()))
    pics[0].save(path, format="ICO", append_images=pics[1:], sizes=[p.size for p in pics])


def picture64(image: QImage) -> str:
    """A pasted or chosen picture as text for the engine, shrunk if it is huge."""
    if max(image.width(), image.height()) > 2200:
        image = image.scaled(2200, 2200, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    buf = QBuffer()
    buf.open(QBuffer.WriteOnly)
    image.convertToFormat(QImage.Format_RGB888).save(buf, "JPEG", 88)
    return base64.b64encode(bytes(buf.data())).decode()


def corner_screen(widget, on=None, other=False):
    """The screen a small panel should sit on: the one being worked on (`on`), else the one the widget is on.
    Another monitor only when the owner chose that (`other`) and there is one: nothing of Sparky's goes to a
    second screen unasked."""
    home = on or widget.screen() or QGuiApplication.primaryScreen()
    if other:
        rest = [s for s in QGuiApplication.screens() if s is not home]
        if rest:
            return rest[0]
    return home


def keep_visible(widget):
    """Move a panel wholly inside a real screen if any part of it is outside all of them. A panel that holds
    Stop must never be out of reach. Returns whether it had to be moved."""
    g = widget.frameGeometry()
    areas = [s.availableGeometry() for s in QGuiApplication.screens()]
    if not areas or any(a.contains(g) for a in areas):
        return False

    def shared(a):
        i = a.intersected(g)
        return max(0, i.width()) * max(0, i.height())
    best = max(areas, key=shared)
    if not shared(best):                             # on no screen at all: back to the main one's corner
        best = QGuiApplication.primaryScreen().availableGeometry()
        widget.move(best.right() - g.width() - 16, best.bottom() - g.height() - 16)
        return True
    widget.move(max(best.left(), min(g.x(), best.right() - g.width() + 1)),
                max(best.top(), min(g.y(), best.bottom() - g.height() + 1)))
    return True


def fit_window(widget):
    """A main window that is not wholly on a real screen (Windows restored one 300% too large, below every
    monitor) is made to fit the main screen and centred there. Returns whether it had to be."""
    g = widget.frameGeometry()
    if any(s.availableGeometry().contains(g) for s in QGuiApplication.screens()):
        return False
    screen = QGuiApplication.primaryScreen()
    try:
        if widget.windowHandle() is not None:
            widget.windowHandle().setScreen(screen)
    except Exception:
        pass
    a = screen.availableGeometry()
    w, h = min(g.width(), a.width() - 40), min(g.height(), a.height() - 60)
    widget.resize(w, h)
    widget.move(a.left() + (a.width() - w) // 2, a.top() + (a.height() - h) // 2)
    return True


def put_in_corner(widget, screen, right=True):
    """The bottom corner of that screen, then checked: with monitors of different scaling the first move can land
    somewhere else, and the window system may shift it again a moment later."""
    try:
        if widget.windowHandle() is not None:
            widget.windowHandle().setScreen(screen)
    except Exception:
        pass
    a = screen.availableGeometry()
    widget.move(a.right() - widget.width() - 16 if right else a.left() + 16, a.bottom() - widget.height() - 16)
    keep_visible(widget)
    QTimer.singleShot(400, lambda: widget.isVisible() and keep_visible(widget) and hasattr(widget, "moved") and widget.moved.emit())


class MiniWatch(QFrame):
    """A small window that stays on top while a model works on another machine's screen: the live picture,
    what it is doing, and Stop. For watching with half an eye while you do something else."""
    stop, back = Signal(), Signal()

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setObjectName("panel")
        self.live, self.state = LiveView(), label("", "pstate", False)
        self.live.setMinimumSize(400, 225)
        self.live.setToolTip("")
        self.live.zoom.connect(self.back.emit)
        self.stop_btn = button("Stop", "stop", self.stop.emit)
        row = QHBoxLayout()
        row.addWidget(self.state, 1)
        row.addWidget(button("Open Sparky", "", self.back.emit))
        row.addWidget(self.stop_btn)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)
        lay.addWidget(self.live, 1)
        lay.addLayout(row)
        self.resize(440, 300)
        self._grab = None

    def place(self, on=None, other=False):
        put_in_corner(self, corner_screen(self, on, other))

    def mousePressEvent(self, e):
        self._grab = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        if self._grab is not None:
            self.move(e.globalPosition().toPoint() - self._grab)

    def mouseReleaseEvent(self, e):
        self._grab = None
        keep_visible(self)


class Panel(QFrame):
    """Shows the current step on the machine being used. It never takes keyboard focus,
    so typing still reaches the right program."""
    allow, skip, pause, stop, moved = Signal(), Signal(), Signal(), Signal(), Signal()

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setObjectName("panel")
        self.setFixedWidth(340)
        self.state, self.act, self.thought = label("", "pstate"), label("", "pact"), label("", "pthought")
        self.buttons = {}
        for name, text, sig in (("allow", "Allow", self.allow), ("skip", "Skip", self.skip),
                                ("pause", "Pause", self.pause), ("stop", "Stop", self.stop)):
            b = button(text, name, sig.emit)
            b.setFocusPolicy(Qt.NoFocus)
            self.buttons[name] = b
        ask, run = QHBoxLayout(), QHBoxLayout()
        ask.addWidget(self.buttons["allow"], 2)
        ask.addWidget(self.buttons["skip"], 1)
        run.addWidget(self.buttons["pause"], 1)
        run.addWidget(self.buttons["stop"], 1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 14)
        lay.setSpacing(8)
        for w in (self.state, self.act, self.thought):
            lay.addWidget(w)
        lay.addLayout(ask)
        lay.addLayout(run)
        self._grab = None

    def fit(self):
        bottom = self.y() + self.height()
        self.layout().activate()
        self.setFixedHeight(self.layout().totalHeightForWidth(self.width()))
        area = self.screen().availableGeometry()
        if self.y() > area.center().y() - self.height() // 2:     # sits low: grow upwards
            self.move(self.x(), max(area.top(), bottom - self.height()))
        keep_visible(self)
        self.moved.emit()

    def dock(self, right=True, on=None, other=False):
        """Bottom corner of the screen being worked on (it is greyed out of the model's screenshots). On another
        monitor only if the owner chose that."""
        put_in_corner(self, corner_screen(self, on, other), right)
        self.moved.emit()

    def set_waiting(self, on):
        for n in ("allow", "skip"):
            self.buttons[n].setVisible(on)

    def mousePressEvent(self, e):
        self._grab = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        if self._grab is not None:
            self.move(e.globalPosition().toPoint() - self._grab)
            self.moved.emit()

    def mouseReleaseEvent(self, _):
        self._grab = None
        if keep_visible(self):
            self.moved.emit()


class Input(QPlainTextEdit):
    """Enter sends, Shift+Enter starts a new line. Grows with the text."""
    submit, picture = Signal(), Signal(object)

    def canInsertFromMimeData(self, source):
        return source.hasImage() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source):
        if source.hasImage():                    # a pasted or dropped picture goes with the message, not into the text
            self.picture.emit(source.imageData())
        elif source.hasUrls() and all(u.isLocalFile() and u.toLocalFile().lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")) for u in source.urls()):
            self.picture.emit(QImage(source.urls()[0].toLocalFile()))
        else:
            super().insertFromMimeData(source)

    def __init__(self):
        super().__init__()
        self.setAccessibleName("Message")
        self.textChanged.connect(self._fit)
        self._fit()

    def _fit(self):
        rows = max(2, min(9, int(self.document().size().height())))
        self.setFixedHeight(rows * self.fontMetrics().lineSpacing() + 16)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not e.modifiers() & Qt.ShiftModifier:
            self.submit.emit()
        else:
            super().keyPressEvent(e)


ON_LINUX = sys.platform.startswith("linux")
