"""Runs the task set with the real screen agent on the real desktop and writes one line of JSON per run.

  run.py <deskhand folder> <label> [repeats] [only=a,b] [setting=value ...]

Give an older copy of Deskhand as the folder to compare versions. It moves the real mouse and opens and
closes programs: run it on a desktop nobody is using. Permission mode and step limit are set in memory only."""
import json, os, sys, threading, time
ROOT, LABEL = sys.argv[1], sys.argv[2]
sys.path.insert(0, ROOT)
from deskhand.desktop import join_session
os.environ.pop("DISPLAY", None) if os.environ.get("SSH_CONNECTION") else None
join_session()
from deskhand.agent import Agent, Hooks
from deskhand.desktop import open_desktop
from deskhand.library import Library
from deskhand.model import Client
from deskhand.settings import ASK_NEVER, Settings
import tasks
from tasks import wm

rest = sys.argv[3:]
repeats = int(rest.pop(0)) if rest and rest[0].isdigit() else 3
opts = dict(a.split("=", 1) for a in rest)
only = set(opts.pop("only", "").split(",")) - {""}
held = opts.pop("held", "") == "1"                   # held=1: only the held-out tasks ("new-..."), which are otherwise left out
cfg = Settings.load(); cfg.save = lambda: None      # nothing set here may ever reach the owner's settings file
cfg.mode, cfg.max_steps = ASK_NEVER, 25
for k, v in opts.items(): setattr(cfg, k, json.loads(v))
lib = Library(cfg); lib.refresh(); model = lib.get(os.environ.get("MODEL", "http://127.0.0.1:8082|slot-b"))
desk = open_desktop()
OUT = os.path.join(os.path.dirname(__file__), "results", LABEL + ".jsonl")
os.makedirs(os.path.dirname(OUT), exist_ok=True)


class H(Hooks):
    def __init__(self): self.log, self.t0 = [], time.time()
    def step(self, s):                                     # with the seconds since the job began: where the time goes
        if s.status in ("ok", "failed"): self.log.append(f"{time.time() - self.t0:5.1f} {s.status}: {s.action.label()[:60]}" + (f" -> {s.result[:80]}" if s.result else "")
                                                         + (f"  [{s.action.thought[:110]}]" if getattr(s.action, "thought", "") else ""))
    def state(self, name, detail=""):
        if name in ("thinking", "looking"): self.log.append(f"{time.time() - self.t0:5.1f} ({name})")
        if name == "waiting" and getattr(self, "agent", None) is not None:
            # "This replaces what is there now" is asked in every mode. Everything here is the run's own test
            # material, so the answer is yes; it is written down, since for an owner it would be one more click.
            self.log.append(f"{time.time() - self.t0:5.1f} (asked: {detail[:90]!r}; allowed)")
            import threading
            threading.Timer(0.2, self.agent.answer, ("allow",)).start()


from common import Counting, Watched


def tidy(known):
    for p in tasks.procs:
        if p.poll() is None: p.terminate()
    time.sleep(0.5)
    for t in set(wm.titles()) - known:
        wm.close(t)
    time.sleep(0.5)
    for t in set(wm.titles()) - known:                       # a "save changes?" question: the program goes
        for p in tasks.procs:
            if p.poll() is None: p.kill()
    os.system("pkill -f 'gnome-text-editor --standalone' 2>/dev/null; pkill -f 'dh-web/profile' 2>/dev/null")
    tasks.procs.clear()


# Leftovers of a run that was cut short (a test window still open) spoil the next one: the model starts in the
# wrong window. Only the test's own programs are named here, never anything the owner might have open.
try:                                                  # a dialog of the desktop itself left open (Alt+F2) blocks every task
    from deskhand.elements import XWindows
    if not any(w.get("active") for w in XWindows().all()):
        desk.press("esc"); time.sleep(0.5)
except Exception:
    pass
for pat in ("nautilus --new-window " + str(tasks.BOX), "gnome-text-editor --standalone", "dh-web/profile", "demo_app.py",
            "zenity .*--title=Question for you", "Test backdrop"):
    os.system(f"pkill -u {os.getuid()} -f '{pat}' 2>/dev/null")
for d in (tasks.BOX, tasks.STATE, tasks.WEB):
    __import__("shutil").rmtree(d, ignore_errors=True)
time.sleep(1.0)

# A plain window under the test programs, so that a key pressed after a dialog has closed lands on nothing
# and not in whatever the owner has open (found the hard way: text ended up in an open terminal).
import subprocess
backdrop = subprocess.Popen([sys.executable, "-c", "import sys\nfrom PySide6.QtWidgets import QApplication, QLabel\n"
                             "a = QApplication(sys.argv); w = QLabel('Deskhand test run in progress'); w.setWindowTitle('Test backdrop')\n"
                             "w.showMaximized(); sys.exit(a.exec())"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(2.5)
total = []
for rep in range(repeats):
    for t in tasks.TASKS:
        if only and t.name not in only: continue
        if not only and t.name.startswith("new-") != held: continue
        known = set(wm.titles()) - {"Calculator"}
        row = {"task": t.name, "rep": rep + 1, "pass": False}
        h = H()
        try:
            t.setup()
            cfg.commands = t.commands
            c = Counting(model); w = Watched(desk); a = Agent(t.ask, c, w, cfg, h); h.agent = a
            t0 = time.time()
            limit = threading.Timer(300, a.stop); limit.daemon = True; limit.start()      # no task may take over five minutes
            try: ok, said = a.work()
            except Exception as e: ok, said = False, f"{type(e).__name__}: {e}"
            limit.cancel()
            tasks.LEFT = ""
            row.update(secs=round(time.time() - t0, 1), steps=len(a.steps), asks=c.asks, said=(said or "")[:200],
                       tps=c.tps(), wasted=w.finish(), tokens=c.tokens)
            time.sleep(0.8)
            row["pass"] = bool(t.check(said or ""))
            if not row["pass"] and tasks.LEFT:
                row["left"] = tasks.LEFT[:300]
        except Exception as e:
            row["error"] = f"{type(e).__name__}: {e}"
        finally:
            try: t.cleanup()
            except Exception: pass
            tidy(known)
        row["log"] = h.log
        total.append(row)
        open(OUT, "a").write(json.dumps(row, ensure_ascii=False) + "\n")
        print("%-20s %d %s %5.1fs %2d steps %2d asks %2d wasted %5.1f tok/s | %s" % (t.name, rep + 1, "PASS" if row["pass"] else "fail", row.get("secs", 0),
              row.get("steps", 0), row.get("asks", 0), row.get("wasted", 0), row.get("tps", 0), (row.get("error") or row.get("said", ""))[:70].replace("\n", " ")), flush=True)
n = len(total); p = sum(r["pass"] for r in total)
print("%s: %d of %d passed (%.0f%%), %.1f s per task, %.1f steps per task" % (LABEL, p, n, 100 * p / max(1, n),
      sum(r.get("secs", 0) for r in total) / max(1, n), sum(r.get("steps", 0) for r in total) / max(1, n)))
backdrop.terminate()
