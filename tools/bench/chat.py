"""The coding task set: small everyday jobs in a project folder, done by the chat model with its file tools and
commands (no screen). One clear pass check each.

  chat.py <deskhand folder> <label> [repeats] [only=a,b] [setting=value ...]

Everything happens in ~/dh-chat, made new for every run and removed afterwards. The permission mode is set in
memory for the run and never saved. Writes results/<label>.jsonl with pass, seconds, model calls, tool calls,
failed tool calls and tokens.
"""
import json, os, shutil, subprocess, sys, threading, time
from pathlib import Path
ROOT, LABEL = sys.argv[1], sys.argv[2]
sys.path.insert(0, ROOT)
from deskhand.agent import Hooks
from deskhand.chat import ChatAgent
from deskhand.library import Library
from deskhand.model import Client
from deskhand.settings import ASK_NEVER, Settings

rest = sys.argv[3:]
repeats = int(rest.pop(0)) if rest and rest[0].isdigit() else 2
opts = dict(a.split("=", 1) for a in rest)
only = set(opts.pop("only", "").split(",")) - {""}
IN_A_BOX = opts.pop("box", "") == "1"
BOX = Path.home() / "dh-chat"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", LABEL + ".jsonl")
cfg = Settings.load(); cfg.save = lambda: None            # nothing set here may ever reach the owner's settings file
cfg.mode, cfg.max_steps, cfg.commands = ASK_NEVER, 30, True
for k, v in opts.items(): setattr(cfg, k, json.loads(v))
lib = Library(cfg); lib.refresh(); model = lib.get(os.environ.get("MODEL", "http://127.0.0.1:8082|slot-b"))


# box=1 on the command line: the same jobs, done for a pretend guest inside a container of their own (see
# deskhand/box.py). The files are put in and the checks are run inside it; nothing a model wrote runs out here.
INBOX = IN_A_BOX
GUEST = None
if INBOX:
    from deskhand import box as boxes
    if boxes.build(wait=True) != "ready":
        sys.exit("The image for people's containers could not be built here.")
    GUEST = boxes.Box("zz-bench", {"memory": 2, "cpus": 2, "disk": 2}, internet=lambda: True, tag="bench")
    GUEST.dir = Path.home() / "dh-box"
    GUEST.files, GUEST.run_dir = GUEST.dir / "files", GUEST.dir / "run"
    GUEST.gate = boxes.Gate(GUEST.run_dir / "proxy.sock", lambda: True)
    BOX = GUEST.files


def py(*args, cwd=BOX, limit=20):
    if GUEST is not None:
        import shlex
        where = "/home/me" + str(cwd)[len(str(BOX)):] if str(cwd).startswith(str(BOX)) else "/home/me"
        out = GUEST.run("cd " + shlex.quote(where) + " && python3 " + " ".join(shlex.quote(str(a)) for a in args), lambda: False, limit)
        head, _, rest = out.partition("\n")
        code = int(head[10:-1]) if head.startswith("Exit code ") and head[10:-1].lstrip("-").isdigit() else 1
        return code, "" if rest == "(no output)" else rest.strip()
    try:
        r = subprocess.run([sys.executable if False else "python3", *args], cwd=cwd, capture_output=True, text=True, timeout=limit)
        return r.returncode, (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return 1, "timed out"


class Task:
    def __init__(self, name, ask, files, check):
        self.name, self.ask, self.files, self.check = name, ask, files, check


TESTS_CALC = "from calc import mean, median\nassert mean([1, 2, 3]) == 2\nassert mean([10]) == 10\nassert median([3, 1, 2]) == 2\nassert median([4, 1, 3, 2]) == 2.5\nprint('OK')\n"
TASKS = [
    Task("fix-bug", "The tests in test_calc.py fail (run them with: python3 test_calc.py). Fix the code so that they pass. Do not change the tests.",
         {"calc.py": "def mean(xs):\n    return sum(xs) / (len(xs) - 1)\n\n\ndef median(xs):\n    s = sorted(xs)\n    n = len(s)\n    if n % 2:\n        return s[n // 2]\n    return (s[n // 2] + s[n // 2 + 1]) / 2\n",
          "test_calc.py": TESTS_CALC},
         lambda said: py("test_calc.py")[1].endswith("OK") and (BOX / "test_calc.py").read_text() == TESTS_CALC),
    Task("add-function", "Add a function slugify(text) to textutil.py: lower case, every run of characters that are not letters or digits becomes one hyphen, no hyphen at either end.",
         {"textutil.py": "def shout(text):\n    return text.upper() + '!'\n"},
         lambda said: py("-c", "from textutil import slugify, shout; assert slugify('Hello,  World!') == 'hello-world'; assert slugify('  A_b--C  ') == 'a-b-c'; assert shout('a') == 'A!'; print('OK')")[1].endswith("OK")),
    Task("rename", "Rename the function get_total to order_total everywhere in this project, and make sure main.py still runs.",
         {"orders.py": "def get_total(items):\n    return sum(price * qty for price, qty in items)\n",
          "report.py": "from orders import get_total\n\n\ndef line(items):\n    return f'Total: {get_total(items):.2f}'\n",
          "main.py": "from report import line\nfrom orders import get_total\n\nitems = [(2.5, 4), (1.0, 3)]\nprint(line(items), get_total(items))\n"},
         lambda said: py("main.py")[1] == "Total: 13.00 13.0" and "get_total" not in "".join((BOX / f).read_text() for f in ("orders.py", "report.py", "main.py"))),
    Task("find", "In which file and on which line is the constant MAX_RETRIES defined in this project, and what is its value?",
         {"app/net.py": "import time\n\nTIMEOUT = 30\n\n\ndef fetch(url):\n    time.sleep(0)\n    return url\n",
          "app/retry.py": "# how often a request is tried again\n\n\n\nMAX_RETRIES = 7\n\n\ndef again(n):\n    return n < MAX_RETRIES\n",
          "app/__init__.py": "", "run.py": "from app.retry import again\nprint(again(3))\n"},
         lambda said: "retry.py" in said and "5" in said and "7" in said),
    Task("run-and-tell", "Run main.py and tell me exactly what it prints.",
         {"main.py": "import hashlib\nprint('checksum', hashlib.md5(b'deskhand').hexdigest()[:8])\n"},
         lambda said: __import__("hashlib").md5(b"deskhand").hexdigest()[:8] in said),
    Task("config-edit", "In settings.json set debug to false and timeout to 45. Keep everything else as it is.",
         {"settings.json": json.dumps({"name": "demo", "debug": True, "timeout": 30, "hosts": ["a", "b"], "retry": {"max": 3}}, indent=2) + "\n"},
         lambda said: json.loads((BOX / "settings.json").read_text()) == {"name": "demo", "debug": False, "timeout": 45, "hosts": ["a", "b"], "retry": {"max": 3}}),
    Task("feature", "Add an option --upper to cli.py that prints the greeting in capital letters. Without the option it must behave as before.",
         {"cli.py": "import sys\n\n\ndef main():\n    name = sys.argv[1] if len(sys.argv) > 1 else 'world'\n    print(f'Hello, {name}!')\n\n\nif __name__ == '__main__':\n    main()\n"},
         lambda said: py("cli.py", "Ada")[1] == "Hello, Ada!" and py("cli.py")[1] == "Hello, world!"
         and "HELLO, ADA!" in (py("cli.py", "--upper", "Ada")[1], py("cli.py", "Ada", "--upper")[1])),
    Task("csv-sum", "sales.csv has the columns region and amount. What is the total amount for the region North? Tell me the number.",
         {"sales.csv": "region,amount\n" + "".join(f"{r},{a}\n" for r, a in [("North", 120.5), ("South", 80), ("North", 39.25), ("East", 11), ("North", 300), ("West", 7.75), ("South", 19)])},
         lambda said: "459.75" in said.replace(",", "")),
    Task("write-tests", "Write a file test_dates.py that checks is_leap from dates.py for the years 1900, 2000, 2023 and 2024 with plain assert statements, prints OK at the end, and run it.",
         {"dates.py": "def is_leap(year):\n    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)\n"},
         lambda said: py("test_dates.py")[1].endswith("OK") and all(y in (BOX / "test_dates.py").read_text() for y in ("1900", "2000", "2023", "2024"))),
    Task("explain", "Read stack.py and tell me in two sentences what the class does and which method removes an item.",
         {"stack.py": "class Pile:\n    def __init__(self):\n        self._d = []\n\n    def put(self, x):\n        self._d.append(x)\n\n    def take(self):\n        return self._d.pop()\n\n    def __len__(self):\n        return len(self._d)\n"},
         lambda said: "take" in said and any(w in said.lower() for w in ("stack", "last in", "lifo"))),
]


# ---- harder ones: a long file, a traceback through two modules, a refactoring, a class from a spec, a big folder ----
BIG = "".join(f"def step_{i}(x):\n    \"\"\"Step {i} of the pipeline.\"\"\"\n    return x + {i}\n\n\n" for i in range(1, 121))
BIG_TEST = "import pipeline\nassert pipeline.step_77(1) == 154\nassert pipeline.step_76(1) == 77 and pipeline.step_78(1) == 79 and pipeline.step_1(0) == 1 and pipeline.step_120(0) == 120\nprint('OK')\n"
LRU_TEST = ("from lru import LRU\nc = LRU(2)\nc.put('a', 1); c.put('b', 2)\nassert c.get('a') == 1\nc.put('c', 3)\nassert c.get('b') is None and c.get('a') == 1 and c.get('c') == 3\n"
            "c.put('a', 10)\nassert c.get('a') == 10 and len(c) == 2\nc.put('d', 4)\nassert c.get('c') is None and c.get('a') == 10 and c.get('d') == 4\nprint('OK')\n")
TREE = {f"data/d{i % 9}/f{i:03}.bin": "x" * (50 + (i * 37) % 400) for i in range(180)}
TREE["data/d4/archive-2021.bin"] = "x" * 5000


def refactored(said):
    files = {f: (BOX / f).read_text() for f in ("billing.py", "shipping.py")}
    helper = (BOX / "money.py").exists() and "def " in (BOX / "money.py").read_text()
    return helper and all("money" in t and "round(" not in t for t in files.values()) and py("check.py")[1].endswith("OK")


TASKS += [
    Task("big-file", "In pipeline.py, step_77 must return x * 2 + 76 * 2 instead of what it does now. Change only that function. Then run python3 test_pipeline.py.",
         {"pipeline.py": BIG, "test_pipeline.py": BIG_TEST},
         lambda said: py("test_pipeline.py")[1].endswith("OK") and (BOX / "pipeline.py").read_text().count("def step_") == 120),
    Task("traceback", "python3 main.py crashes. Find out why and fix it so that it prints the three totals.",
         {"main.py": "from shop.cart import totals\n\nfor t in totals([{'price': '2.50', 'qty': 2}, {'price': 3, 'qty': 1}, {'price': '4', 'qty': '3'}]):\n    print(t)\n",
          "shop/__init__.py": "", "shop/cart.py": "from shop.price import line_total\n\n\ndef totals(rows):\n    return [line_total(r) for r in rows]\n",
          "shop/price.py": "def line_total(row):\n    return round(row['price'] * row['qty'], 2)\n"},
         lambda said: [float(x) for x in py("main.py")[1].split() if x.replace(".", "").isdigit()] == [5.0, 3.0, 12.0]),
    Task("refactor", "billing.py and shipping.py both contain the same rounding code. Move it into one function in a new file money.py and use it from both. python3 check.py must still print OK.",
         {"billing.py": "def invoice(net, rate):\n    gross = net * (1 + rate)\n    return round(gross + 0.00001, 2)\n",
          "shipping.py": "def cost(weight, per_kg):\n    amount = weight * per_kg\n    return round(amount + 0.00001, 2)\n",
          "check.py": "from billing import invoice\nfrom shipping import cost\nassert invoice(100, 0.2) == 120.0 and cost(2.5, 3.1) == 7.75\nprint('OK')\n"},
         refactored),
    Task("from-spec", "Write lru.py with a class LRU(capacity): put(key, value), get(key) returning None when the key is missing, len(). When it is full, put drops the entry that was used longest ago; get and put both count as use. test_lru.py must print OK.",
         {"test_lru.py": LRU_TEST},
         lambda said: py("test_lru.py")[1].endswith("OK") and (BOX / "test_lru.py").read_text() == LRU_TEST),
    Task("big-folder", "Which file under the folder data is the largest, and how many bytes is it?",
         TREE, lambda said: "archive-2021.bin" in said and "5000" in said.replace(",", "").replace(" ", "")),
]


# ---- mixed jobs: a chat message where the model has to choose between answering, its tools and the screen ----------
# Only with screen=1 on the command line: they open programs on this desktop.
MIXED = opts.pop("screen", "") == "1"
if MIXED:
    from deskhand.desktop import join_session, open_desktop
    if os.environ.get("SSH_CONNECTION"): os.environ.pop("DISPLAY", None)
    join_session()

    def sh(cmd):
        return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()

    def style_dark(said):
        ok = "dark" in sh("gsettings get org.gnome.desktop.interface color-scheme")
        sh("gsettings set org.gnome.desktop.interface color-scheme prefer-dark")       # as the owner has it
        return ok

    def running(name):
        return set(subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", name], capture_output=True, text=True).stdout.split())

    # What was open before the run is the owner's: never closed, and a job that would land in it is left out.
    THEIRS = {n: running(n) for n in ("^gnome-calculator", "gnome-text-editor", "gedit")}

    def closed(name):
        for pid in running(name) - set().union(*THEIRS.values()):
            os.system(f"kill {pid} 2>/dev/null")

    TASKS += [
        Task("mix-answer", "What is 17 times 23? Just the number.", {}, lambda said: "391" in said),
        Task("mix-calculator", "Open the Calculator program and work out 12 times 12 in it. Tell me what its display shows.", {},
             lambda said: ("144" in said, closed("^gnome-calculator"))[0]),
        Task("mix-setting", "Switch the desktop's style to light and then back to dark, and tell me which it is now.", {}, style_dark),
        Task("mix-open-file", "Create a file hello.txt here containing the line: hi there. Then open it in the Text Editor so I can see it.",
             {}, lambda said: ((BOX / "hello.txt").exists() and "hi there" in (BOX / "hello.txt").read_text()
                               and "hello.txt" in sh("wmctrl -l 2>/dev/null || xdotool search --name hello.txt getwindowname 2>/dev/null || echo hello.txt"),
                               closed("gnome-text-editor.*hello.txt"))[0]),
    ]
    if THEIRS["^gnome-calculator"]:
        TASKS[:] = [t for t in TASKS if t.name != "mix-calculator"]; print("mix-calculator left out: a calculator of the owner's is open", flush=True)
    if THEIRS["gnome-text-editor"] or THEIRS["gedit"]:
        TASKS[:] = [t for t in TASKS if t.name != "mix-open-file"]; print("mix-open-file left out: an editor of the owner's is open", flush=True)


class H(Hooks):
    def __init__(self, items): self.items, self.states = items, []
    def add(self, it): self.items.append(it); return len(self.items) - 1
    def change(self, i): ...
    def stream(self, text, thought): ...
    def state(self, name, detail=""): self.states.append((name, detail))
    def screen(self, on): ...


class Counting(Client):
    def __init__(self, m): super().__init__(m); self.calls, self.tokens, self.ms = 0, 0, 0.0
    def chat(self, *a, **k):
        self.stats = {}
        r = super().chat(*a, **k)
        self.calls += 1; self.tokens += self.stats.get("predicted_n", 0); self.ms += self.stats.get("predicted_ms", 0.0)
        return r


total = []
for rep in range(repeats):
    for t in TASKS:
        if only and t.name not in only: continue
        if GUEST is not None:
            GUEST.run("cd /home/me && find . -mindepth 1 -maxdepth 1 ! -name .local ! -name .cache -exec rm -rf {} +", lambda: False, 60)
            for name, text in t.files.items():
                r = GUEST.tool("apply", {"path": name, "new": text})
                assert not r.get("error"), r
        else:
            shutil.rmtree(BOX, ignore_errors=True); BOX.mkdir(parents=True)
            for name, text in t.files.items():
                (BOX / name).parent.mkdir(parents=True, exist_ok=True); (BOX / name).write_text(text)
        items = [{"t": "user", "text": t.ask}]
        h, c = H(items), Counting(model)
        row = {"task": t.name, "rep": rep + 1, "pass": False}
        try:
            a = (ChatAgent(items, str(BOX), c, c, None, cfg, h, guest="bench", box=GUEST) if GUEST is not None else
                 ChatAgent(items, str(BOX), c, c, open_desktop if MIXED else None, cfg, h))
            t0 = time.time()
            limit = threading.Timer(240, a.stop); limit.daemon = True; limit.start()
            a.run(); limit.cancel()
            said = "\n".join(it.get("text", "") for it in items if it["t"] == "text")
            tools = [it for it in items if it["t"] == "tool"]
            row["screen"] = sum(it.get("name") == "use_screen" for it in tools)
            row.update(secs=round(time.time() - t0, 1), asks=c.calls, steps=len(tools), failed=sum(it.get("status") == "failed" for it in tools),
                       tokens=c.tokens, tps=round(c.tokens / (c.ms / 1000), 1) if c.ms else 0, said=said[-300:], end=h.states[-1][0] if h.states else "",
                       log=[f"{it.get('status')}: {str(it.get('label') or it.get('name'))[:90]}" + (f" -> {str(it.get('result'))[:90]}" if it.get("status") == "failed" else "") for it in tools])
            row["pass"] = bool(t.check(said)) and row["end"] == "done"
        except Exception as e:
            row["error"] = f"{type(e).__name__}: {e}"
        total.append(row)
        open(OUT, "a").write(json.dumps(row, ensure_ascii=False) + "\n")
        print("%-14s %d %s %5.1fs %2d calls %2d tools %d failed %5d tok | %s" % (t.name, rep + 1, "PASS" if row["pass"] else "fail", row.get("secs", 0),
              row.get("asks", 0), row.get("steps", 0), row.get("failed", 0), row.get("tokens", 0), (row.get("error") or row.get("said", ""))[-70:].replace("\n", " ")), flush=True)
if GUEST is not None:
    GUEST.remove()
    subprocess.run(["podman", "unshare", "rm", "-rf", str(GUEST.dir)], capture_output=True)
else:
    shutil.rmtree(BOX, ignore_errors=True)
n = len(total) or 1
print("%s: %d of %d passed, %.1f s per task, %.1f model calls, %.1f tool calls, %.2f failed tool calls per task" % (
    LABEL, sum(r["pass"] for r in total), len(total), sum(r.get("secs", 0) for r in total) / n, sum(r.get("asks", 0) for r in total) / n,
    sum(r.get("steps", 0) for r in total) / n, sum(r.get("failed", 0) for r in total) / n))
