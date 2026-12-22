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
cfg = Settings.load(); cfg.save = lambda: None      # nothing set here may ever reach the owner's settings file
cfg.mode, cfg.max_steps = ASK_NEVER, 25
for k, v in opts.items(): setattr(cfg, k, json.loads(v))
lib = Library(cfg); lib.refresh(); model = lib.get(os.environ.get("MODEL", "http://127.0.0.1:8082|slot-b"))
desk = open_desktop()
OUT = os.path.join(os.path.dirname(__file__), "results", LABEL + ".jsonl")
os.makedirs(os.path.dirname(OUT), exist_ok=True)


class H(Hooks):
    def __init__(self): self.log = []
    def step(self, s):
        if s.status in ("ok", "failed"): self.log.append(f"{s.status}: {s.action.label()[:60]}" + (f" -> {s.result[:80]}" if s.result else ""))


class Counting(Client):
    """Adds up what the server says about each answer."""
    def __init__(self, m): super().__init__(m); self.asks, self.tokens, self.ms = 0, 0, 0.0
    def ask(self, *a, **k):
        self.stats = {}
        r = super().ask(*a, **k)
        if os.environ.get("LOUD"): print("-----", "PICTURE" if a[2] else "no picture", "\n" + a[1][-int(os.environ["LOUD"]):], "\n>>>", r, flush=True)
        self.asks += 1; self.tokens += getattr(self, "stats", {}).get("predicted_n", 0); self.ms += getattr(self, "stats", {}).get("predicted_ms", 0.0)
        return r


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
        known = set(wm.titles()) - {"Calculator"}
        row = {"task": t.name, "rep": rep + 1, "pass": False}
        h = H()
        try:
            t.setup()
            cfg.commands = t.commands
            c = Counting(model); a = Agent(t.ask, c, desk, cfg, h)
            t0 = time.time()
            limit = threading.Timer(300, a.stop); limit.daemon = True; limit.start()      # no task may take over five minutes
            try: ok, said = a.work()
            except Exception as e: ok, said = False, f"{type(e).__name__}: {e}"
            limit.cancel()
            row.update(secs=round(time.time() - t0, 1), steps=len(a.steps), asks=c.asks, said=(said or "")[:200],
                       tps=round(c.tokens / (c.ms / 1000), 1) if c.ms else 0)
            time.sleep(0.8)
            row["pass"] = bool(t.check(said or ""))
        except Exception as e:
            row["error"] = f"{type(e).__name__}: {e}"
        finally:
            try: t.cleanup()
            except Exception: pass
            tidy(known)
        row["log"] = h.log
        total.append(row)
        open(OUT, "a").write(json.dumps(row, ensure_ascii=False) + "\n")
        print("%-20s %d %s %5.1fs %2d steps %2d asks %5.1f tok/s | %s" % (t.name, rep + 1, "PASS" if row["pass"] else "fail", row.get("secs", 0),
              row.get("steps", 0), row.get("asks", 0), row.get("tps", 0), (row.get("error") or row.get("said", ""))[:70].replace("\n", " ")), flush=True)
n = len(total); p = sum(r["pass"] for r in total)
print("%s: %d of %d passed (%.0f%%), %.1f s per task, %.1f steps per task" % (LABEL, p, n, 100 * p / max(1, n),
      sum(r.get("secs", 0) for r in total) / max(1, n), sum(r.get("steps", 0) for r in total) / max(1, n)))
backdrop.terminate()
