"""Building blocks: the look, the transcript cards, the floating panel, the marker and the live picture."""
import base64
import re
import sys

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QPainter, QPen, QPixmap, QRegion, QTextDocument
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from .settings import data_dir

INK, PAPER, CARD, LINE, MUTED, MARK = "#12302B", "#EEF2F0", "#FFFFFF", "#D3DCD8", "#566B66", "#FF5A36"
MONO = 'Consolas, "DejaVu Sans Mono", "Liberation Mono", monospace'

STYLE = f"""
QWidget {{ color: {INK}; font-size: 14px; }}
#main, #feed, QDialog {{ background: {PAPER}; }}
QScrollArea {{ border: none; background: {PAPER}; }}
QLabel, QCheckBox {{ background: transparent; }}
#title {{ font-size: 16px; font-weight: 700; }}
#big {{ font-size: 24px; font-weight: 700; }}
#muted {{ color: {MUTED}; font-size: 13px; }}
#bad {{ color: #A8320F; }}
#warn {{ background: #FFE9E2; border-radius: 8px; padding: 8px 12px; }}
#card, #composer {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 10px; }}
#asking {{ background: {CARD}; border: 2px solid {MARK}; border-radius: 10px; }}
#user {{ background: {INK}; border-radius: 10px; }}
#user QLabel {{ color: white; font-size: 15px; }}
#act {{ font-weight: 600; }}
#say {{ font-size: 15px; }}
#code {{ background: #E2E9E6; border-radius: 8px; }}
#code QLabel, #output {{ font-family: {MONO}; font-size: 12px; }}
#output {{ background: {PAPER}; border-radius: 6px; padding: 8px; }}
#mini {{ background: transparent; border: none; color: {MUTED}; padding: 2px 6px; font-size: 12px; }}
#mini:hover {{ color: {INK}; text-decoration: underline; }}
QPlainTextEdit {{ border: none; background: transparent; font-size: 15px; }}
QComboBox, QLineEdit, QSpinBox {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 7px;
           padding: 6px 10px; min-height: 20px; }}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus {{ border: 1px solid {INK}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QCheckBox {{ spacing: 10px; padding: 4px 0; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 2px solid {MUTED}; border-radius: 4px; background: {CARD}; }}
QCheckBox::indicator:checked {{ background: {INK}; border-color: {INK}; }}
QCheckBox:focus::indicator {{ border-color: {MARK}; }}
QDialogButtonBox {{ dialogbuttonbox-buttons-have-icons: 0; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {CARD}; selection-background-color: {INK}; selection-color: white; }}
QPushButton {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 7px; padding: 7px 14px; }}
QPushButton:hover {{ border-color: {INK}; }}
QPushButton:focus {{ border: 2px solid {INK}; padding: 6px 13px; }}
QPushButton:checked {{ background: {INK}; color: white; }}
QPushButton:disabled {{ color: #9AA9A5; }}
#go, #allow {{ background: {INK}; color: white; border: none; font-weight: 600; padding: 8px 20px; }}
#go:hover, #allow:hover {{ background: #1D4A42; }}
#go:disabled {{ background: #A9B8B4; color: white; }}
#go:focus, #allow:focus {{ border: 2px solid {MARK}; padding: 6px 18px; }}
#side {{ background: {INK}; }}
#side QLabel, #side QPushButton {{ color: white; }}
#side #muted {{ color: #A9C4BD; }}
#side QPushButton {{ background: #23463F; border: none; }}
#side QPushButton:hover {{ background: #2F5A51; }}
#side QPushButton:focus {{ border: 2px solid white; padding: 5px 12px; }}
#side QComboBox {{ background: #23463F; color: white; border: 1px solid #3B5A54; }}
#side QComboBox QAbstractItemView {{ background: #23463F; color: white; selection-background-color: white;
           selection-color: {INK}; }}
QListWidget {{ background: transparent; border: none; outline: none; }}
#side QListWidget::item {{ color: #DCE8E4; padding: 8px 10px; border-radius: 6px; }}
#side QListWidget::item:selected {{ background: white; color: {INK}; }}
#side QListWidget::item:hover:!selected {{ background: #1D4039; }}
QDialog QListWidget {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 8px; padding: 4px; }}
QDialog QListWidget::item {{ padding: 8px; border-radius: 6px; }}
QDialog QListWidget::item:selected {{ background: {INK}; color: white; }}
QTabWidget::pane {{ border: 1px solid {LINE}; border-radius: 8px; background: {CARD}; }}
QTabBar::tab {{ padding: 8px 14px; color: {MUTED}; }}
QTabBar::tab:selected {{ color: {INK}; font-weight: 600; border-bottom: 3px solid {INK}; }}
QProgressBar {{ border: none; background: {LINE}; border-radius: 4px; max-height: 8px; }}
QProgressBar::chunk {{ background: {INK}; border-radius: 4px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: #B4C2BD; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QSplitter::handle {{ background: {LINE}; }}
#panel {{ background: {INK}; border: 1px solid #3B5A54; border-radius: 12px; }}
#panel QLabel {{ color: white; }}
#panel #pstate {{ color: #A9C4BD; font-size: 12px; }}
#panel #pact {{ font-size: 15px; font-weight: 600; }}
#panel #pthought {{ color: #DCE8E4; font-size: 13px; }}
#panel QPushButton {{ background: #23463F; color: white; border: none; padding: 9px 12px; }}
#panel QPushButton:hover {{ background: #2F5A51; }}
#panel #allow {{ background: white; color: {INK}; font-weight: 700; }}
#panel #allow:hover {{ background: #DCE8E4; }}
#stop, #panel #stop {{ background: {MARK}; color: #2A0B03; font-weight: 700; border: none; padding: 8px 16px; }}
#stop:hover, #panel #stop:hover {{ background: #FF7657; }}
"""


def arrows() -> str:
    """Style sheets can only show an arrow from a picture file, so draw the pictures once."""
    out = ""
    for name, colour, where in (("dark", INK, "QComboBox"), ("light", "#FFFFFF", "#side QComboBox")):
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
    p.setPen(QPen(QColor("#FFFFFF"), 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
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
        self.parts, self.who = [], label(who, "muted")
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
        lay.addWidget(label(it["text"], "", True, True))


class Note(QWidget):
    def __init__(self, it):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 0)
        lay.addWidget(label(it["text"], "bad" if it.get("bad") else "muted", True, True))


WORDS = {"waiting": "Waiting for you", "running": "Working", "ok": "Done", "skipped": "Not done", "failed": "Failed"}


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
        self.refresh(it)

    @staticmethod
    def _colour(diff):
        rows = []
        for line in diff.splitlines():
            safe = (line[:400].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                    .replace("  ", "&nbsp; ")) or "&nbsp;"
            bg = {"+": "#D6EFDC", "-": "#FBDDD5"}.get(line[:1])
            rows.append(f'<div style="background:{bg}">{safe}</div>' if bg else f"<div>{safe}</div>")
        return "".join(rows)

    def refresh(self, it):
        self.it = it
        self.setObjectName("asking" if it["status"] == "waiting" else "card")
        self.style().polish(self)
        self.act.setText(it["label"] if len(it["label"]) < 1500 else it["label"][:1500] + "…")
        self.word.setText(WORDS.get(it["status"], ""))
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


CARDS = {"user": User, "note": Note, "tool": ToolCard, "step": StepCard}


class LiveView(QWidget):
    """The other machine's screen, with a ring where the model is about to act."""

    def __init__(self):
        super().__init__()
        self.pix, self.points, self.note = QPixmap(), [], "Waiting for the first picture…"
        self.setMinimumWidth(300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAccessibleName("Live screen")

    def frame(self, jpeg):
        self.pix.loadFromData(base64.b64decode(jpeg))
        self.update()

    def point(self, points, size):
        self.points = [(x / size[0], y / size[1]) for x, y in points]
        self.update()

    def say(self, text):
        self.pix, self.note = QPixmap(), text
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#DDE5E2"))
        if self.pix.isNull():
            p.setPen(QColor(MUTED))
            p.drawText(self.rect().adjusted(24, 24, -24, -24), Qt.AlignCenter | Qt.TextWordWrap, self.note)
            return
        size = self.pix.size().scaled(self.size(), Qt.KeepAspectRatio)
        box = QRectF((self.width() - size.width()) / 2, 0, size.width(), size.height())
        p.drawPixmap(box, self.pix, QRectF(self.pix.rect()))
        p.setPen(QPen(QColor(MARK), 4))
        for x, y in self.points:
            p.drawEllipse(QPointF(box.x() + x * box.width(), box.y() + y * box.height()), 16, 16)


class Marker(QWidget):
    """A ring around the spot the model is about to click. The mouse goes straight through it."""
    D = 64

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowTransparentForInput
                         | Qt.WindowDoesNotAcceptFocus | Qt.BypassWindowManagerHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(self.D, self.D)
        self.setMask(QRegion(0, 0, self.D, self.D, QRegion.Ellipse)
                     - QRegion(7, 7, self.D - 14, self.D - 14, QRegion.Ellipse))

    def paintEvent(self, _):
        QPainter(self).fillRect(self.rect(), QColor(MARK))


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
        self.moved.emit()

    def dock(self, right=True):
        a = self.screen().availableGeometry()
        self.move(a.right() - self.width() - 16 if right else a.left() + 16, a.bottom() - self.height() - 16)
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


class Input(QPlainTextEdit):
    """Enter sends, Shift+Enter starts a new line. Grows with the text."""
    submit = Signal()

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
