"""The owner's "Files" window: what the machine's side allows (files.py), and the window itself on a pretend screen."""
import base64
import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the engine runs on the Linux machine only")
b64 = lambda b: base64.b64encode(b).decode()


@pytest.fixture
def place(tmp_path, monkeypatch):
    home = tmp_path / "home"
    for d in ("shop/src/lib", "shop/node_modules/x", "secret/keys", "work"):
        (home / d).mkdir(parents=True)
    for f, t in (("shop/a.txt", "hello"), ("shop/src/lib/stock.py", "x = 1\n"), ("shop/node_modules/x/stock.py", ""), ("secret/keys/k", "KEY"), ("work/w.txt", "w")):
        (home / f).write_text(t)
    (home / "shop/to-secret").symlink_to(home / "secret")
    (home / "shop/to-key").symlink_to(home / "secret/keys/k")
    (home / "shop/nowhere").symlink_to(home / "gone")
    (home / "shop/to-work").symlink_to(home / "work")
    monkeypatch.setenv("HOME", str(home))
    from deskhand.files import Files
    return home, Files([home / "secret"], work=str(home / "work"))


def no(fn, *a):
    from deskhand.files import FilesError
    with pytest.raises(FilesError) as e:
        fn(*a)
    return str(e.value)


def test_looking(place):
    home, f = place
    r = f.tree("~")
    assert [x["name"] for x in r["rows"]] == ["shop", "work"] and r["path"] == str(home)            # the protected place is not even named
    rows = {x["name"]: x for x in f.tree(home / "shop")["rows"]}
    assert rows["src"]["dir"] and rows["a.txt"]["size"] == 5 and "nowhere" in rows and rows["to-work"]["dir"]
    assert "to-secret" not in rows and "to-key" not in rows                                         # nor is a link that leads there
    assert "protected" in no(f.tree, home / "secret") and "protected" in no(f.tree, home / "shop/to-secret/keys")
    assert "protected" in no(f.get, home / "secret/keys/k") and "protected" in no(f.get, home / "shop/to-key")
    assert base64.b64decode(f.get(home / "shop/a.txt")["data"]) == b"hello"
    no(f.get, home / "shop"), no(f.get, home / "gone"), no(f.tree, home / "gone"), no(f.tree, home / "shop/a.txt")
    os.mkfifo(home / "shop/pipe")
    no(f.get, home / "shop/pipe")                                                                   # would wait for ever
    assert [x["path"] for x in f.find(home, "STOCK lib")["rows"]] == ["shop/src/lib/stock.py"]      # node_modules left out
    assert not f.find(home, "keys")["rows"] and not f.find(home, "")["rows"] and "protected" in no(f.find, home / "secret", "k")


def test_changing(place):
    home, f = place
    assert f.put("C:\\x\\a.txt", b64(b"new"), home / "shop")["name"] == "a (2).txt" and (home / "shop/a.txt").read_text() == "hello"
    assert f.put("../../up.txt", b64(b"u"), home / "shop")["name"] == "up.txt" and (home / "shop/up.txt").exists()
    f.make(home / "shop/new one"), no(f.make, home / "shop/new one"), no(f.make, home / "secret/x"), no(f.make, "relative"), no(f.make, home / "shop/..")
    f.move(home / "shop/a.txt", home / "shop/new one/b.txt")
    assert (home / "shop/new one/b.txt").read_text() == "hello"
    assert "already" in no(f.move, home / "shop/up.txt", home / "shop/new one/b.txt") and "inside itself" in no(f.move, home / "shop/src", home / "shop/src/lib/x")
    no(f.move, home / "shop/up.txt", home / "none/x"), no(f.move, home / "shop/up.txt", home / "secret/x"), no(f.move, home / "secret/keys", home / "k"), no(f.move, home / "gone", home / "x")
    for bad in (home, "/", home.parent, home / "secret", home / "secret/keys/k", home / "work", home / ".."):    # and nothing that holds one of these
        no(f.move, bad, home / "shop/away"), no(f.drop, bad)
    assert (home / "secret/keys/k").exists() and (home / "work/w.txt").exists()


def test_trash(place, monkeypatch):
    home, f = place
    done = []
    def trash(cmd, **_):
        done.append(cmd)
        os.rename(cmd[-1], home / "in-the-trash")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")
    monkeypatch.setattr("deskhand.files.subprocess.run", trash)
    f.drop(home / "shop/to-work")                                                                   # a link: the link goes, not what it leads to
    assert done == [["gio", "trash", "--", str(home / "shop/to-work")]] and (home / "work/w.txt").exists()
    def none(*_, **__):
        raise FileNotFoundError
    monkeypatch.setattr("deskhand.files.subprocess.run", none)
    assert "nothing was deleted" in no(f.drop, home / "shop/a.txt") and (home / "shop/a.txt").exists()


def test_window(place, monkeypatch, tmp_path):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox, QPlainTextEdit, QWidget
    from deskhand import dialogs
    from deskhand.widgets import STYLE
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(STYLE)
    home, f = place
    asked = []

    class Win(QWidget):
        guest, where, chat = "", "spark", {"id": "c1", "folder": str(home / "shop")}

        def __init__(self):
            super().__init__()
            self.warn, self.input = QWidget(self), QPlainTextEdit(self)

        def ask(self, op, then=None, **a):
            asked.append((op, a))
            do = {"my_files": f.tree, "my_file": f.get, "put_file": f.put, "make_folder": f.make, "move_file": f.move, "find_files": f.find,
                  "drop_file": lambda path: (os.rename(path, home / "in-the-trash"), {})[1], "set_chat": lambda id, change: {}}.get(op)
            try:
                r = do(**a) if do else {"error": f"Unknown request {op}. Update Deskhand on both machines."}
            except ValueError as e:
                r = {"error": str(e)}
            QTimer.singleShot(0, lambda: then(r))

    def settle():
        for _ in range(30):
            app.processEvents()
    names = lambda parent=None: [(parent or d.tree.invisibleRootItem()).child(i).text(0).replace("📁  ", "") for i in range((parent or d.tree.invisibleRootItem()).childCount())]
    win = Win()
    d = dialogs.FilesDialog(win, str(home / "shop"))
    d.show()
    settle()
    assert d.root == str(home / "shop") and names()[:2] == ["node_modules", "src"] and "a.txt" in names() and "to-key" not in names()
    d._at(str(home / "shop/src")).setExpanded(True)
    settle()
    d._at(str(home / "shop/src/lib")).setExpanded(True)
    settle()
    d.tree.setCurrentItem(d._at(str(home / "shop/src/lib/stock.py")))
    assert d.look.isEnabled() and "lib" in d.work.text()
    if out := os.environ.get("SHOT"):
        d.grab().save(out)
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("fresh", True)))
    d._make()
    settle()
    assert (home / "shop/src/lib/fresh").is_dir() and d._it().data(0, dialogs.PATH) == str(home / "shop/src/lib/fresh")       # still open, and chosen
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("older", True)))
    d._move()
    settle()
    assert (home / "shop/src/lib/older").is_dir() and "older" in names(d._at(str(home / "shop/src/lib")))
    mine = tmp_path / "mine.txt"
    mine.write_bytes(b"from my own PC")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(mine), "")))
    d._put()
    settle()
    assert (home / "shop/src/lib/older/mine.txt").read_bytes() == b"from my own PC"
    d.tree.setCurrentItem(d._at(str(home / "shop/src/lib/older/mine.txt")))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(tmp_path / "back.txt"), "")))
    d._get()
    settle()
    assert (tmp_path / "back.txt").read_bytes() == b"from my own PC"
    d._say()
    assert win.input.toPlainText() == f"`{home}/shop/src/lib/older/mine.txt` "
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.No))
    d._drop()
    settle()
    assert (home / "shop/src/lib/older/mine.txt").exists()
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    d._drop()
    settle()
    assert not (home / "shop/src/lib/older/mine.txt").exists()
    d.seek.setText("stock")
    d._find()
    settle()
    assert names() == ["src/lib/stock.py"]
    d.seek.setText("")
    settle()
    assert names()[:2] == ["node_modules", "src"]
    d.go(str(home / "secret"))
    settle()
    assert "protected" in d.news.text() and d.root == str(home / "shop")
    d._work()
    settle()
    assert asked[-1] == ("set_chat", {"id": "c1", "change": {"folder": str(home / "shop")}})
    d._ask("something_new", lambda r: None)
    settle()
    assert "older" in d.news.text()
    d.close()
