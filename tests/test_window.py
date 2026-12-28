"""The window, off screen: the step it works on, and finished commands folded away."""
import os

import pytest

pytest.importorskip("PySide6")


def tool(name, label, status="ok", **k):
    return {"t": "tool", "name": name, "label": label, "status": status, "result": "some output", "diff": "", **k}


def plan(done, steps=("Look at the code", "Fix the login page", "Test everything")):
    return tool("plan", "\n".join([f"Plan: {done} of {len(steps)} done"] + [("☑ " if i < done else "☐ ") + s for i, s in enumerate(steps)]))


@pytest.fixture
def win(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("DESKHAND_HOME", str(tmp_path))
    from PySide6.QtWidgets import QApplication
    from deskhand import ui
    monkeypatch.setattr(ui.Main, "connect_to", lambda s: None)
    app = QApplication.instance() or QApplication([])
    w = ui.Main()
    w.ask = lambda *a, **k: None
    w.show()
    w.app = app
    yield w
    w.hide()


def show(w, items, name="acting", chat="c"):
    w.state = {"ev": "state", "name": name, "detail": "", "chat": chat, "screen": False}
    w.states = {chat: w.state} if name != "idle" else {}
    w._show_chat({"chat": {"id": chat, "title": "Shop", "folder": "/shop", "items": items, "model": "", "screen_model": ""}})


def seen(w):
    return [i for i, r in enumerate(w.rows) if not r.isHidden()]


def test_step_line(win):
    say = lambda i, it: win._event({"ev": "item", "chat": "c", "i": i, "item": it})
    show(win, [{"t": "user", "text": "Fix the login."}, plan(1)])
    assert not win.steps.isHidden() and win.steps.head == "Working on 2 of 3: Fix the login page" and win.steps.bar.value() == 1
    say(1, plan(3))
    assert win.steps.head == "All 3 steps done, finishing up"
    win._event({"ev": "state", "name": "idle", "chat": "c", "detail": "", "screen": False})
    assert win.steps.head == "All 3 steps done"
    say(2, {"t": "user", "text": "Thanks! And the footer?"})
    assert win.steps.isHidden()                         # an old list says nothing about a new question
    show(win, [{"t": "user", "text": "Fix it."}, plan(1)], "idle")
    assert win.steps.head.startswith("Stopped at 2 of 3")
    show(win, [{"t": "user", "text": "hi"}, {"t": "text", "text": "Hello"}], "idle", "d")
    assert win.steps.isHidden()


def test_commands_fold(win):
    its = [{"t": "user", "text": "Go"}, plan(0), *[tool("run_command", f"Run: {i}", "failed" if i == 2 else "ok") for i in range(5)]]
    show(win, its)
    assert seen(win) == [0, 1] and win.bunches[2].text() == "▸ Ran 5 commands (1 did not work)"
    win._bunch(2)
    assert seen(win) == list(range(7))
    win._bunch(2)
    win._event({"ev": "item", "chat": "c", "i": 7, "item": tool("edit_file", "Edit a.py", "running")})
    assert 7 not in seen(win) and win.bunches[2].text() == "▸ Ran 5 commands, changing a file now (1 did not work)"
    win._event({"ev": "item", "chat": "c", "i": 7, "item": tool("delete_file", "Delete old.html", "waiting")})
    assert 7 in seen(win) and 2 not in seen(win)        # a question to the owner is never folded away
    win._event({"ev": "item", "chat": "c", "i": 8, "item": tool("make_image", "A cat", picture="AAAA")})
    assert 8 in seen(win)


def test_thoughts_stay_and_commands_do_not(win):
    show(win, [{"t": "user", "text": "Go"}])
    win._event({"ev": "stream", "chat": "c", "text": "", "thought": "First I look at the login page.", "tps": 5})
    assert win.live_row.objectName() == "thinking" and win.live_row.parts[0][1] == "First I look at the login page."
    win._event({"ev": "stream", "chat": "c", "text": "", "thought": "", "tps": 0})
    win._event({"ev": "item", "chat": "c", "i": 1, "item": {"t": "thought", "text": "First I look at the login page."}})
    win._event({"ev": "item", "chat": "c", "i": 2, "item": tool("read_file", "Read login.py")})
    win._event({"ev": "item", "chat": "c", "i": 3, "item": {"t": "thought", "text": "word " * 1000}})
    assert win.live_row is None and seen(win) == [0, 1, 3] and win.bunches[2].text() == "▸ Looked at a file or folder"
    long = win.rows[3]
    assert len(long.parts[0][1]) < 3100 and long.more.isVisibleTo(long)
    long._all()
    assert len(long.parts[0][1]) > 4900 and not long.more.isVisibleTo(long)


def waits(n=7, chat="c", secret=False, name="typing"):
    return {"ev": "state", "name": name, "detail": "", "chat": chat, "screen": False, "host": "",
            "prompt": {"n": n, "question": "Signed out\nEnter the code:", "secret": secret, "command": "python3 login.py"}}


def test_the_box_for_a_command_that_waits(win):
    from PySide6.QtWidgets import QLineEdit
    said = []
    win.ask, win.link = (lambda op, then=None, **a: said.append((op, a))), object()
    show(win, [tool("run_command", "Run: python3 login.py", "running")])
    win._event(waits())
    box = win.typing
    assert box.isVisible() and box.question.text() == "Enter the code:" and box.command.toPlainText() == "python3 login.py"
    assert box.text.echoMode() == QLineEdit.Normal
    win._event(waits())                                      # told twice: still one box
    assert win.typing is box
    box.text.setText("24680"); box.text.returnPressed.emit(); win.app.processEvents()
    assert [s for s in said if s[0] == "typed"] == [("typed", {"id": "c", "n": 7, "text": "24680"})] and win.typing is None
    win._event(waits(8, secret=True))
    assert win.typing.text.echoMode() == QLineEdit.Password
    win.typing.reject(); win.app.processEvents()
    assert said[-1] == ("typed", {"id": "c", "n": 8, "text": None})
    win.link = None


def test_the_box_goes_when_it_was_answered_elsewhere(win):
    said = []
    win.ask, win.link = (lambda op, then=None, **a: said.append((op, a))), object()
    show(win, [tool("run_command", "Run: x", "running")])
    win._event(waits(9, chat="other"))                       # a chat that is not the one shown asks too
    box = win.typing
    assert box is not None
    win._event(waits(9, chat="other", name="acting")); win.app.processEvents()
    assert win.typing is None and not box.isVisible() and not [s for s in said if s[0] == "typed"]
    win.link = None
