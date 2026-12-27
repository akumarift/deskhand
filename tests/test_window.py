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
    assert seen(win) == [0, 1, 6] and win.bunches[2].text().endswith("4 steps done, 1 did not work the first time")   # the newest stays in sight
    win._bunch(2)
    assert seen(win) == list(range(7))
    win._bunch(2)
    win._event({"ev": "item", "chat": "c", "i": 7, "item": tool("delete_file", "Delete old.html", "waiting")})
    assert 7 in seen(win) and 2 not in seen(win)        # a question to the owner is never folded away
    win._event({"ev": "item", "chat": "c", "i": 8, "item": tool("make_image", "A cat", picture="AAAA")})
    assert 8 in seen(win)
    show(win, its[:4], "idle")
    assert seen(win) == [0, 1, 2, 3] and not win.bunches   # two commands need no folding
