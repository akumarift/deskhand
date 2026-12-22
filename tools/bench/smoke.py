"""One task with the screen agent from the source tree, printing every step. For trying things by hand."""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from deskhand.agent import Agent, Hooks
from deskhand.desktop import open_desktop
from deskhand.library import Library
from deskhand.model import Client
from deskhand.settings import ASK_NEVER, Settings
cfg = Settings.load(); cfg.save = lambda: None      # nothing set here may ever reach the owner's settings file
cfg.mode, cfg.max_steps = ASK_NEVER, 20      # in memory only: nothing is saved
task = sys.argv[1]
for k, v in (a.split("=", 1) for a in sys.argv[2:]): setattr(cfg, k, json.loads(v))
lib = Library(cfg); lib.refresh(); model = lib.get(os.environ.get("MODEL", "http://127.0.0.1:8082|slot-b"))
class H(Hooks):
    def step(self, s):
        if s.status in ("ok", "failed"):
            print("  %2d %-6s %-50s %s" % (s.number, s.status, s.action.label()[:50], (s.result or "")[:80].replace("\n", " ")), flush=True)
class Loud(Client):
    def ask(self, system, prompt, jpeg, *a, **k):
        r = super().ask(system, prompt, jpeg, *a, **k)
        if os.environ.get("LOUD"): print("-----", "PICTURE" if jpeg else "no picture", "\n" + prompt[-int(os.environ["LOUD"]):], "\n>>>", r, flush=True)
        return r
from deskhand.desktop import join_session
if os.environ.get("SSH_CONNECTION"): os.environ.pop("DISPLAY", None)
join_session()
c = Loud(model); a = Agent(task, c, open_desktop(), cfg, H())
if os.environ.get("SHOW"):
    a.view = a._list(); print(a._system((1600, 900))); print(a._prompt(False, False)); sys.exit()
t = time.time(); print(a.work(), "%.1f s, %d steps" % (time.time() - t, len(a.steps)), c.stats)
