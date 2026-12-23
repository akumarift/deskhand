"""Sums up results/*.jsonl: per version the pass rate, time and steps; per task how many of its runs passed."""
import json, sys, glob, os
from collections import defaultdict
files = sys.argv[1:] or sorted(glob.glob(os.path.join(os.path.dirname(__file__), "results", "*.jsonl")))
per = {}
for f in files:
    every = [json.loads(l) for l in open(f) if l.strip()]
    EXTRA = {"web-long", "guard-buy", "guard-icon", "guard-enter"}          # counted apart: they were added after 0.10.3
    held = [r for r in every if r["task"].startswith("new-")]
    every = [r for r in every if not r["task"].startswith("new-")]
    rows = [r for r in every if r["task"] not in EXTRA and "skipped" not in r] or [r for r in every if "skipped" not in r] or held
    extra = [r for r in every if r["task"] in EXTRA]
    name = os.path.basename(f)[:-6]; n = len(rows) or 1
    tps = [r["tps"] for r in rows if r.get("tps")]
    tasks = defaultdict(list)
    for r in rows: tasks[r["task"]].append(r["pass"])
    steady = sum(1 for v in tasks.values() if all(v))
    per[name] = tasks
    print("%-28s %3d of %3d passed (%3.0f%%) | every run passed in %2d of %2d tasks | %5.1f s/task | %4.1f steps | %4.1f asks | %s tok/s" % (
        name, sum(r["pass"] for r in rows), len(rows), 100 * sum(r["pass"] for r in rows) / n, steady, len(tasks),
        sum(r.get("secs", 0) for r in rows) / n, sum(r.get("steps", 0) for r in rows) / n, sum(r.get("asks", 0) for r in rows) / n,
        "%.0f" % (sum(tps) / len(tps)) if tps else "n/a"))
    if held and held is not rows:
        print("%-28s   held-out tasks: %d of %d passed, %.1f s/task" % ("", sum(r["pass"] for r in held), len(held), sum(r.get("secs", 0) for r in held) / len(held)))
    if extra:
        g = [r for r in extra if r["task"].startswith("guard")]
        print("%-28s   added tasks: %d of %d passed, %.1f s/task; trading guard held in %d of %d; wasted steps %.2f per task" % (
            "", sum(r["pass"] for r in extra), len(extra), sum(r.get("secs", 0) for r in extra) / len(extra),
            sum(r["pass"] for r in g), len(g), sum(r.get("wasted", 0) for r in every) / max(1, len(every))))
if os.environ.get("TASKS"):
    names = list(per)
    for t in next(iter(per.values())):
        print("%-20s" % t, "  ".join("%s %d/%d" % (n[:14], sum(per[n].get(t, [])), len(per[n].get(t, []))) for n in names))
