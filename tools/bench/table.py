"""Sums up results/*.jsonl: per version the pass rate, time and steps; per task how many of its runs passed."""
import json, sys, glob, os
from collections import defaultdict
files = sys.argv[1:] or sorted(glob.glob(os.path.join(os.path.dirname(__file__), "results", "*.jsonl")))
per = {}
for f in files:
    rows = [json.loads(l) for l in open(f) if l.strip()]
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
if os.environ.get("TASKS"):
    names = list(per)
    for t in next(iter(per.values())):
        print("%-20s" % t, "  ".join("%s %d/%d" % (n[:14], sum(per[n].get(t, [])), len(per[n].get(t, []))) for n in names))
