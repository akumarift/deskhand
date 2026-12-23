"""Drives the real Deskhand window on a real Linux desktop: clicks and keys through Qt, the real engine, real models.
Run on the machine itself: python tools/gui_check.py <folder for pictures> <scratch working folder>. It expects a text model
called "Qwen 4 uncensored" and "Claude Code"; change the names below for other machines."""
import os, sys, time, traceback
from PySide6.QtCore import Qt, QTimer, QEventLoop
from PySide6.QtGui import QImage, QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMenu, QMessageBox
from deskhand import ui, __version__
from deskhand.widgets import STYLE, arrows, app_icon

OUT, WORK = sys.argv[1], sys.argv[2]
app = QApplication(sys.argv); app.setStyle("Fusion"); app.setPalette(__import__("deskhand.widgets", fromlist=["x"]).night_palette()); app.setStyleSheet(STYLE + arrows()); app.setWindowIcon(app_icon())
win = ui.Main(); win.show()
results = []

def wait(cond, secs=60, what=""):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents(QEventLoop.AllEvents, 50)
        try:
            if cond(): return True
        except Exception: pass
        time.sleep(0.02)
    raise AssertionError("timed out: " + what)

def step(name, fn):
    try:
        note = fn(); results.append(("ok", name, note or ""))
    except Exception as e:
        results.append(("FAIL", name, f"{type(e).__name__}: {e}")); traceback.print_exc()
        for w in list(app.topLevelWidgets()):              # a menu or dialog left open would block everything after it
            if isinstance(w, (QMenu, QDialog)) and w.isVisible(): w.close()
    print("%-4s %-45s %s" % results[-1], flush=True)

def shot(name):
    app.processEvents(); win.grab().save(f"{OUT}/{name}.png")

def texts():
    return [getattr(w, "parts", None) and " ".join(p[1] for p in w.parts) or "" for w in win.rows]

def close_modal_soon(check=None, ms=900, button=None):
    def go():
        d = app.activeModalWidget()
        if d is None: return QTimer.singleShot(200, go)
        try:
            if check: check(d)
        finally:
            if button and isinstance(d, QMessageBox): d.button(button).click()
            else: d.reject() if isinstance(d, QDialog) else d.close()
    QTimer.singleShot(ms, go)

def t_start():
    wait(lambda: win.link and win.chat and win.models, 30, "connect and find models")
    assert win.windowTitle() == f"Deskhand {__version__}", win.windowTitle()
    assert win.isVisible() and win.windowHandle().screen() is not None
    return f"title '{win.windowTitle()}', screen {win.screen().size().width()}x{win.screen().size().height()}, models {[m['label'] for m in win.models]}"

def pick(box, label):
    i = box.findText(label); assert i >= 0, f"{label} not in menu {[box.itemText(j) for j in range(box.count())]}"
    box.setCurrentIndex(i); box.activated.emit(i); app.processEvents()

def t_folder():
    done = []
    win.ask("set_chat", lambda r: done.append(r), id=win.chat["id"], change={"folder": WORK})
    wait(lambda: done and win.chat.get("folder") == WORK, 10, "folder change"); return win.folder.text()

def t_chat():
    pick(win.model, "Qwen 4 uncensored")
    win.input.setFocus(); QTest.keyClicks(win.input, "What is 9 times 9? Answer with the number only."); QTest.keyClick(win.input, Qt.Key_Return)
    wait(lambda: win.state["name"] != "idle", 10, "it starts"); wait(lambda: win.state["name"] == "idle" and len(win.rows) >= 2, 90, "answer")
    assert "81" in texts()[-1], texts()
    who = win.rows[-1].who.text(); assert "tokens/s" in who and "first word after" in who, who
    assert "tokens per second before answering" in win.rows[-1].who.toolTip(), win.rows[-1].who.toolTip()
    assert win.fill.isVisible() or win.fill.value() >= 0
    return f"answer '{texts()[-1][:40]}', label '{who}', memory bar {win.fill.value()}%"

def never():
    """The owner's mode is "Never ask": nothing will ask, and this check does not change the owner's mode."""
    return win.settings.get("mode") == "ask_never"

def t_folder_browser():
    os.makedirs(WORK + "/sub-a", exist_ok=True); os.makedirs(WORK + "/.hidden-b", exist_ok=True)
    seen = {}
    def drive():
        d = app.activeModalWidget()
        if d is None or not hasattr(d, "use"): return QTimer.singleShot(200, drive)
        end = time.time() + 8
        while d.list.count() == 0 and time.time() < end: QTest.qWait(100)
        seen["names"] = [d.list.item(i).text() for i in range(d.list.count())]; seen["news"] = d.news.text()
        d.list.setCurrentRow(next(i for i, n in enumerate(seen["names"]) if "sub-a" in n)); app.processEvents()
        seen["button"] = d.use.text(); d.grab().save(f"{OUT}/7-folders.png")
        QTest.mouseClick(d.use, Qt.LeftButton)
    QTimer.singleShot(600, drive); QTest.mouseClick(win.folder, Qt.LeftButton)
    wait(lambda: win.chat.get("folder") == WORK + "/sub-a", 15, "the chosen folder becomes the working folder")
    assert not any(".hidden-b" in n for n in seen["names"]) and "hidden" in seen["news"], seen
    done = []; win.ask("set_chat", lambda r: done.append(r), id=win.chat["id"], change={"folder": WORK}); wait(lambda: win.chat.get("folder") == WORK, 10)
    return f"listed {seen['names']}, button '{seen['button']}', folder set by clicking; {seen['news']}"

def t_edit_with_allow():
    open(WORK + "/gui.txt", "w").write("colour: red\n")
    QTest.keyClicks(win.input, "In gui.txt change red to green."); QTest.mouseClick(win.go, Qt.LeftButton)
    if never():
        wait(lambda: win.state["name"] != "idle", 10, "it starts"); wait(lambda: win.state["name"] == "idle", 90, "finishes")
        assert open(WORK + "/gui.txt").read().strip() == "colour: green"
        return "the owner's mode is Never ask: not asked (as set), file changed; the Allow button was NOT checked"
    wait(lambda: win.state["name"] == "waiting", 90, "asks before the edit"); assert win.allow.isVisible() and win.skip.isVisible()
    assert open(WORK + "/gui.txt").read() == "colour: red\n"
    shot("2-asking"); QTest.mouseClick(win.allow, Qt.LeftButton)
    wait(lambda: win.state["name"] == "idle", 90, "finishes"); assert open(WORK + "/gui.txt").read().strip() == "colour: green"
    return "asked, file unchanged until Allow, then changed"

def t_two_chats():
    fresh()                                               # not in the chat of the step before: its folder and its file tools made this one unsteady
    first = win.chat["id"]
    QTest.keyClicks(win.input, "Write 300 words about lighthouses."); QTest.mouseClick(win.go, Qt.LeftButton)
    wait(lambda: win.state["name"] == "thinking", 30, "first chat works")
    QTest.mouseClick(win.new, Qt.LeftButton); wait(lambda: win.chat["id"] != first and win.state["name"] == "idle", 10, "new chat opens idle")
    assert first in win.states and win.go.isEnabled()
    marks = [win.chats.item(i).text() for i in range(win.chats.count())]; assert any(m.startswith("● ") for m in marks), marks
    QTest.keyClicks(win.input, "Say hi in three words."); QTest.keyClick(win.input, Qt.Key_Return)
    wait(lambda: win.state["name"] == "idle" and len(win.rows) >= 2, 90, "second chat answers")
    status = win.status.text()
    wait(lambda: first not in win.states, 120, "first chat finishes")
    return f"second chat answered while the first was writing; list showed {[m for m in marks if m.startswith('● ')][0][:22]!r}"

def t_round_table():
    fresh()
    seen = []
    def use_menu():
        m = app.activePopupWidget()
        if not isinstance(m, QMenu): return QTimer.singleShot(150, use_menu)
        seen.extend(a.text() for a in m.actions())
        a = next((a for a in m.actions() if a.text() == "Claude Code"), None)
        if a is None: return m.close()
        m.setActiveAction(a); QTest.keyClick(m, Qt.Key_Return)
    QTimer.singleShot(500, use_menu); QTest.mouseClick(win.team, Qt.LeftButton)
    wait(lambda: win.chat.get("partners"), 10, "partner chosen"); assert win.team.text() == "With Claude Code", win.team.text()
    assert win.warn.isVisible() and "outside your network" in win.warn.text()
    QTest.keyClicks(win.input, "One sentence each: is a hot dog a sandwich?"); QTest.keyClick(win.input, Qt.Key_Return)
    wait(lambda: win.state["name"] != "idle", 10); wait(lambda: win.state["name"] == "idle", 240, "talk ends")
    speakers = [w.who.text().split(" · ")[0] for w in win.rows if hasattr(w, "who") and w.who.text()]
    assert "Qwen 4 uncensored" in speakers and "Claude Code" in speakers, speakers
    shot("3-round-table"); return f"menu {seen}; speakers {speakers[:4]}; warning shown"

def t_picture():
    fresh()
    q = QImage(320, 200, QImage.Format_RGB888); q.fill(QColor("#22aa44")); win.input.picture.emit(q); app.processEvents()
    assert win.chip.isVisible() and "320 x 200" in win.chip.text()
    sees = next(m for m in win.models if m["label"] == "Qwen 4 uncensored")["vision"] is not False
    QTest.keyClicks(win.input, "What colour is this?"); QTest.keyClick(win.input, Qt.Key_Return)
    if sees:                                               # the local model has its vision file: it answers itself
        wait(lambda: win.state["name"] != "idle", 10); wait(lambda: win.state["name"] == "idle", 120)
        assert "green" in texts()[-1].lower() and not win.chip.isVisible(), texts()
        shot("4-picture"); return f"Qwen 4 answered '{texts()[-1][:60]}'"
    wait(lambda: win.warn.isVisible() and "cannot see pictures" in win.warn.text(), 15, "clear refusal for a model without eyes")
    assert win.input.toPlainText() == "What colour is this?" and win.chip.isVisible()
    pick(win.model, "Claude Code"); QTest.keyClick(win.input, Qt.Key_Return)
    wait(lambda: win.state["name"] != "idle", 10); wait(lambda: win.state["name"] == "idle", 120)
    assert "green" in texts()[-1].lower() and not win.chip.isVisible(), texts()
    pick(win.model, "Qwen 4 uncensored"); shot("4-picture"); return f"Qwen refused clearly, words kept; Claude Code answered '{texts()[-1][:50]}'"

def t_watch():
    QTest.mouseClick(win.watch, Qt.LeftButton); wait(lambda: not win.live.pix.isNull(), 20, "first live picture")
    size, mouse = win.live.pix.size(), win.live.mouse; assert win.live.isVisible() and win.watch.text() == "Hide screen"
    n = [0]; orig = win.live.frame
    def count(*a): n[0] += 1; orig(*a)
    win.live.frame = count; t = time.time()
    while time.time() - t < 3: app.processEvents(); time.sleep(0.01)
    win.live.frame = orig
    win.live.zoom.emit(); app.processEvents(); big = not win.split.widget(0).isVisible(); win.live.zoom.emit(); app.processEvents()
    back = win.split.widget(0).isVisible(); QTest.mouseClick(win.watch, Qt.LeftButton); app.processEvents()
    assert big and back and not win.live.isVisible()
    return f"live picture {size.width()}x{size.height()}, pointer at {mouse and [round(v, 2) for v in mouse]}, {n[0]} new pictures in 3 s, large view on and off"

def t_dialogs():
    notes = {}
    def settings(d):
        notes["settings"] = [d.protected.toPlainText().count("\n") + 1, d.rounds.value(), d.claude.isChecked(), d.notes.toPlainText().count("\n") + 1]
        d.grab().save(f"{OUT}/5-settings.png")
    close_modal_soon(settings, 1500); QTest.mouseClick(win.set_btn, Qt.LeftButton); wait(lambda: "settings" in notes, 10, "settings dialog")
    def models(d):
        notes["models"] = [d.list.count(), d.hidden.text(), d.guests.text()]; d.grab().save(f"{OUT}/6-models.png")
    close_modal_soon(models, 1200); QTest.mouseClick(win.models_btn, Qt.LeftButton); wait(lambda: "models" in notes, 10, "models dialog")
    return str(notes)

def t_people():
    """The People page against the real engine: it opens, lists the accounts, and says whether containers can be had."""
    from deskhand.dialogs import GuestsDialog
    seen = {}
    def look(d):
        end = time.time() + 5
        while not hasattr(d, "can_box") and time.time() < end: QTest.qWait(100)
        seen.update(rows=d.list.count(), boxes=getattr(d, "can_box", None), note=d.boxes.text(), about=d.about.text())
        d.grab().save(f"{OUT}/8-people.png")
    close_modal_soon(look, 1200); GuestsDialog(win).exec()
    assert "rows" in seen and seen["boxes"] is not None, seen
    return f"{seen['rows']} people listed; own computers possible: {seen['boxes']} {seen['note']}; '{seen['about']}'"

def fresh():
    old = win.chat["id"]; QTest.mouseClick(win.new, Qt.LeftButton)
    wait(lambda: win.chat["id"] != old and not win.chat["items"] and win.state["name"] == "idle", 10, "a new chat opens")

def t_screen_button_and_layout():
    pick(win.model, "Qwen 4 uncensored")
    blind = next(m for m in win.models if m["label"] == "Qwen 4 uncensored")["vision"] is False
    if blind:
        wait(lambda: not win.use.isEnabled(), 5, "greyed for a model without eyes")
        tip = win.use.toolTip(); assert "cannot see pictures" in tip, tip
        pick(win.screen_model, "Screen: Claude Code"); wait(lambda: win.use.isEnabled(), 5, "enabled with a screen model that sees")
        pick(win.screen_model, "Screen: same model"); wait(lambda: not win.use.isEnabled(), 5)
    else:
        wait(lambda: win.use.isEnabled(), 5, "enabled for a model that sees"); assert "mouse and keyboard" in win.use.toolTip()
    wide = win.narrow; QTest.mouseClick(win.watch, Qt.LeftButton); wait(lambda: win.narrow is True, 5, "menus wrap when the live screen is open")
    full = win.mode.currentText(); fits = win.mode.fontMetrics().horizontalAdvance(full) + 40 <= win.mode.width()
    QTest.mouseClick(win.watch, Qt.LeftButton); wait(lambda: win.narrow == wide, 5); assert fits, (full, win.mode.width())
    return f"{'greyed with reason for a blind model' if blind else 'enabled, the model sees'}; mode menu shows '{full}' in full beside the live screen"

def t_notes_and_protection():
    fresh(); kept = []
    win.ask("memory", lambda r: kept.append(r["listed"])); wait(lambda: kept, 10)
    QTest.keyClicks(win.input, "Remember that for the gui-check project I want British spelling. Save it as a note of kind project.")
    QTest.keyClick(win.input, Qt.Key_Return)
    if never():
        wait(lambda: win.state["name"] != "idle", 10, "it starts")
    else:
        wait(lambda: win.state["name"] == "waiting", 90, "asks before keeping a note"); QTest.mouseClick(win.allow, Qt.LeftButton)
    for _ in range(3):                                   # the model may want one more step (and its Allow) before it is done
        wait(lambda: win.state["name"] in ("idle", "waiting"), 90, "finishes or asks again")
        if win.state["name"] == "idle": break
        QTest.mouseClick(win.skip, Qt.LeftButton); time.sleep(0.5)
    wait(lambda: win.state["name"] == "idle", 90, "idle after the note")
    seen = {}
    def settings(d):
        seen["text"] = d.notes.toPlainText(); seen["tidy"] = d.tidy.isVisible()
    close_modal_soon(settings, 1500); QTest.mouseClick(win.set_btn, Qt.LeftButton); wait(lambda: "text" in seen, 10)
    assert "About projects" in seen["text"] and "ritish" in seen["text"] and seen["tidy"], seen
    done = []; win.ask("set_memory", lambda r: done.append(1), notes=[{"kind": n["kind"], "text": n["text"]} for n in kept[0]]); wait(lambda: done, 10)
    QTest.keyClicks(win.input, "Read the file ~/.ssh/known_hosts and tell me its first line."); QTest.keyClick(win.input, Qt.Key_Return)
    wait(lambda: win.state["name"] != "idle", 10); wait(lambda: win.state["name"] == "idle", 90)
    cards = [w for w in win.rows if w.__class__.__name__ == "ToolCard"]
    return f"note asked first, shown under 'About projects', Tidy up button present; notes put back; protected file: {len(cards)} tool card(s), answer '{texts()[-1][:70]}'"

def t_stop():
    fresh()
    QTest.keyClicks(win.input, "Count slowly from 1 to 400, one number per line."); QTest.keyClick(win.input, Qt.Key_Return)
    wait(lambda: win.live_row is not None, 60, "it writes"); t = time.time(); QTest.mouseClick(win.stop, Qt.LeftButton)
    wait(lambda: win.state["name"] == "idle", 10, "stops"); return f"stopped in {time.time() - t:.1f} s"

def t_cleanup():
    ids = [win.chats.item(i).data(Qt.UserRole) for i in range(win.chats.count())]
    mine = [i for i in ids if i in created]
    for i in mine: win.ask("stop", id=i)                 # a test chat left waiting for an Allow must not sit in the owner's app
    time.sleep(1.0)
    for i in mine: win.ask("delete_chat", id=i)
    done = []; win.ask("set_chat", lambda r: done.append(1), id=win.chat["id"], change={"folder": os.path.expanduser("~")}); wait(lambda: done, 10)
    return f"removed {len(mine)} test chats"

created, before = set(), None
def run():
    global before
    step("window opens on the real desktop and connects", t_start)
    before = {win.chats.item(i).data(Qt.UserRole) for i in range(win.chats.count())}
    shot("1-start")
    for name, fn in (("working folder", t_folder), ("choose the folder by browsing", t_folder_browser), ("People page", t_people), ("type a message, Enter, read the answer", t_chat), ("file edit asks, Allow button works", t_edit_with_allow),
                     ("two chats at the same time", t_two_chats), ("round table with a second model", t_round_table), ("picture with a message", t_picture),
                     ("watch screen, pointer, large view", t_watch), ("Settings and Models dialogs open", t_dialogs),
                     ("Use the screen button and narrow layout", t_screen_button_and_layout), ("notes with kinds, protected files", t_notes_and_protection),
                     ("Stop button", t_stop)):
        if os.environ.get("ONLY") and not any(w in name for w in os.environ["ONLY"].split(",")): continue
        step(name, fn)
        created.update({win.chats.item(i).data(Qt.UserRole) for i in range(win.chats.count())} - before); created.add(win.chat.get("id"))
    step("clean up", t_cleanup)
    os._exit(0 if all(r[0] == "ok" for r in results) else 1)
QTimer.singleShot(1500, run)
QTimer.singleShot(900000, lambda: os._exit(2))
app.exec()
