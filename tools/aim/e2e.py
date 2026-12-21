"""Whole tasks on the real Calculator, with the real screen agent: does it finish, in how many steps, how fast."""
import json, os, subprocess, sys, time
sys.path.insert(0, sys.argv[1])                      # which Deskhand: the source tree or an older copy
from deskhand.agent import Agent, Hooks
from deskhand.desktop import Desktop
from deskhand.library import Library
from deskhand.model import Client
from deskhand.settings import ASK_NEVER, Settings
import wm
cfg = Settings.load(); cfg.mode, cfg.max_steps, cfg.commands = ASK_NEVER, 14, False
for k, v in (a.split("=") for a in sys.argv[3:]): setattr(cfg, k, json.loads(v))
lib = Library(cfg); lib.refresh(); model = lib.get("http://127.0.0.1:8082|slot-b")
desk = Desktop(); KNOWN = set(wm.titles())
def display():
    out = subprocess.run(["/usr/bin/python3", os.path.dirname(__file__) + "/calc_text.py"], capture_output=True, text=True, timeout=20).stdout
    t = [t for role, name, t in json.loads(out or "[]") if role == "text" and t]
    return t[-1].strip() if t else ""
TASKS = [("work out 12 times 12", "144")] if os.environ.get("VERBOSE") else [("work out 12 times 12", "144"), ("work out 9 minus 4", "5"), ("work out 7 times 8 and then add 5 to the result", "61"), ("work out 25 times 4", "100")]
class H(Hooks):
    def __init__(self): self.steps = []
    def step(self, s):
        if s.status in ("ok", "failed") and (not self.steps or self.steps[-1][0] != s.number):
            self.steps.append((s.number, s.action.label()[:40]))
            if os.environ.get("VERBOSE"):
                if s.number == 1: s.image.save("step1.png")
                print("     %2d %-34s %s | %s" % (s.number, s.action.label()[:34], s.action.points(), s.action.thought[:150]), flush=True)
tot = {"ok": 0, "steps": 0, "secs": 0.0}
for task, want in TASKS:
    for t in set(wm.titles()) - KNOWN - {"Calculator"}: wm.close(t)
    if "Calculator" not in wm.titles():
        subprocess.Popen(["gnome-calculator"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True); time.sleep(3)
    assert wm.activate("Calculator"), "no Calculator window"
    desk.press("esc"); time.sleep(0.3)
    h = H(); a = Agent(f"The Calculator is open. In it, {task} by clicking its buttons with the mouse (do not type). Leave the result on its display and then finish.", Client(model), desk, cfg, h)
    t = time.time()
    try: ok, text = a.work()
    except Exception as e: ok, text = False, f"{type(e).__name__}: {e}"
    dt = time.time() - t; got = display(); good = got.replace(",", "") == want
    n = len(a.steps); tot["ok"] += good; tot["steps"] += n; tot["secs"] += dt
    print("  %-48s %s | display %-6r | %2d steps | %5.1f s | %.1f s/step | %s" % (task, "RIGHT" if good else "wrong", got, n, dt, dt / max(1, n), (text or "")[:50].replace("\n", " ")), flush=True)
for t in set(wm.titles()) - KNOWN - {"Calculator"}: wm.close(t)
print("%s: %d of %d tasks right, %d steps, %.0f s, %.1f s per step" % (sys.argv[2], tot["ok"], len(TASKS), tot["steps"], tot["secs"], tot["secs"] / max(1, tot["steps"])), flush=True)
