"""What the chat model can do with files and the terminal."""
import difflib
import json
import os
import re
import sys
from pathlib import Path


class ToolError(ValueError):
    """Told to the model so it can correct itself."""


def _p(**props):
    return {k: {"type": t, "description": d} for k, (t, d) in props.items()}


TOOLS = {
    "list_files": ("List a folder.", _p(path=("string", "folder; . is the working folder")), ["path"]),
    "read_file": ("Read a text file. Long files come in parts.",
                  _p(path=("string", "file to read"), start=("integer", "first line, default 1")), ["path"]),
    "search": ("Find a regular expression in the files of a folder.",
               _p(pattern=("string", "what to find"), path=("string", "folder or file, default .")), ["pattern"]),
    "write_file": ("Create a file or replace all of it.",
                   _p(path=("string", "file to write"), content=("string", "the whole new content")), ["path", "content"]),
    "edit_file": ("Replace one piece of a file. old_text must match the file exactly and occur once.",
                  _p(path=("string", "file to change"), old_text=("string", "text to replace"),
                     new_text=("string", "text to put there")), ["path", "old_text", "new_text"]),
    "run_command": ("Run a bash command in the working folder and read its output. End it with & to open a program.",
                    _p(command=("string", "the command"),
                       asks=("boolean", "true only when the command stops to have something typed that the owner alone knows or "
                                        "decides (a login code, a password): a box opens in their window and what they type goes "
                                        "straight to the command, not to you")), ["command"]),
    "use_screen": ("Hand a job to the screen operator, who sees this computer's screen and uses its mouse and keyboard. "
                   "Use it for things that need a program's window or a website.",
                   _p(task=("string", "the complete job in words, with everything the operator needs to know")), ["task"]),
    "remember": ("Save one short note for future chats: a lasting preference the owner stated, a correction, or how "
                 "something is done on this computer. Never passwords, keys or other secrets.",
                 _p(note=("string", "one fact in one sentence"),
                    kind=("string", "you = about the owner and their preferences; machine = how things work on this "
                                    "computer; project = about one project or folder")), ["note"]),
    "ask_model": ("Ask another AI model on this computer a question and read its answer: for a second opinion, "
                  "a check of your work, or something you do not know.",
                  _p(model=("string", "the model's name"),
                     question=("string", "the complete question, with everything it needs to know")), ["model", "question"]),
    "forget": ("Delete one of your saved notes.", _p(number=("integer", "the number of the note")), ["number"]),
    "plan": ("Show the owner your plan for a job of several steps as a short list, and tick steps off as you go. "
             "Call it before you start, with done 0, and again each time a step is finished: the owner follows the work by it "
             "(\"Working on 2 of 5: …\"), so name each step for what it achieves, not for a command.",
             {"steps": {"type": "array", "items": {"type": "string"}, "description": "the steps, a few words each; 2 to 8"},
              "done": {"type": "integer", "description": "how many of the steps are finished, counted from the first"}},
             ["steps"]),
    "read_web": ("Read one public web page as plain text (its links are written as [words](address)). Fast: use it, not the "
                 "screen, whenever you know or can work out the address (documentation, an encyclopedia article, a news "
                 "page, a site's own search page). Long pages come in parts.",
                 _p(url=("string", "the page's address"), part=("integer", "which part of a long page, default 1")), ["url"]),
    "web_search": ("Search the web with the owner's search service. Gives titles, addresses and a line of text; read the "
                   "page itself with read_web before you rely on it.",
                   _p(query=("string", "the words to search for")), ["query"]),
    "delete_file": ("Delete one file or folder (with everything in it) from the person's own space.",
                    _p(path=("string", "the file or folder to delete")), ["path"]),
    "make_image": ("Make a picture with the image model on this machine and show it in the chat. Write the prompt yourself "
                   "from what the person asked for: one paragraph of plain English that names the subject, where it is, the "
                   "light, the style (photo, painting, drawing...) and how it is framed; be concrete, and leave out "
                   "instructions like 'make' or 'please'. One picture per call, in full HD; it takes about five minutes, so do not make one unless a picture is asked for, and tell the person it will take that long. Afterwards say in a "
                   "sentence what you asked for. If they want a change, call it again with the changed prompt.",
                   {"prompt": {"type": "string", "description": "what the picture shows, in English, 20 to 120 words"},
                    "shape": {"type": "string", "enum": ["wide", "tall", "square"],
                              "description": "wide 1920x1080 (default), tall 1080x1920, square 1080x1080"}},
                   ["prompt"]),
}
READERS = {"list_files", "read_file", "search"}
NOTES = {"remember", "forget"}
FREE = {"plan", "make_image"}                               # changes nothing on the computer: never asks, never fails the turn
# Files that the system runs by itself: changing one is as good as running a command.
STARTUP = re.compile(r"(^|/)\.(bashrc|bash_profile|bash_login|bash_logout|bash_aliases|profile|zshrc|zprofile|zshenv|zlogin|xprofile|"
                     r"xsessionrc|xinitrc|xsession|pam_environment|inputrc|gitconfig|envrc|npmrc|pythonrc|pythonstartup)$|"
                     r"(^|/)\.config/(autostart|systemd|fish|git|environment\.d)(/|$)|"
                     r"(^|/)\.local/(bin|share/applications)(/|$)|(^|/)\.git/(hooks(/|$)|config$)|(^|/)\.vscode/tasks\.json$|"
                     r"(^|/)bin/[^/]+$|(^|/)site-packages/[^/]+\.pth$|(^|/)sitecustomize\.py$|(^|/)usercustomize\.py$|"
                     r"/Start Menu/Programs/Startup/|(^|/)Microsoft\.PowerShell_profile\.ps1$|(^|/)profile\.ps1$", re.I)
SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", "target", "dist", "build"}


def specs(names, typing=True):
    """`typing`: a command may ask the owner for something. Not in a person's container: there it has no window to ask in."""
    props = lambda n: {k: v for k, v in TOOLS[n][1].items() if typing or k != "asks"}
    return [{"type": "function", "function": {"name": n, "description": TOOLS[n][0], "parameters":
             {"type": "object", "properties": props(n), "required": TOOLS[n][2]}}} for n in names]


def in_words(names) -> str:
    """For models without built-in tool support."""
    lines = []
    for n in names:
        about, props, need = TOOLS[n]
        args = ", ".join(f"{k}{'' if k in need else ' (optional)'}: {v['description']}" for k, v in props.items())
        lines.append(f"- {n}: {about} Arguments: {args}")
    return ("To use a tool, end your message with exactly one block like this, then stop and wait for the result:\n\n"
            '```tool\n{"tool": "read_file", "path": "notes.txt"}\n```\n\nThe block holds one JSON object.\n\nTools:\n'
            + "\n".join(lines))


_OPEN = re.compile(r"```(?:tool|tool_call|json)?\s*\n?\s*(?=\{)|<tool_call>\s*(?=\{)")
_XML = re.compile(r"(?:<tool_call>\s*)?<function=([\w-]+)>(.*?)</function>(?:\s*</tool_call>)?", re.S)


def find_call(text: str, names):
    """Look for a tool call written into the text. Returns (text before it, name, args) or None."""
    for m in _OPEN.finditer(text):
        try:
            obj, _ = json.JSONDecoder(strict=False).raw_decode(text, m.end())
        except ValueError:
            continue
        name = obj.get("tool") or obj.get("name")
        if name not in names:
            continue
        args = obj.get("arguments") or obj.get("args") or obj.get("parameters")
        if not isinstance(args, dict):
            args = {k: v for k, v in obj.items() if k not in ("tool", "name")}
        return text[:m.start()].rstrip(), name, args
    for m in _XML.finditer(text):
        if m[1] in names:
            args = {k: v for k, v in re.findall(r"<parameter=([\w-]+)>\n?(.*?)\n?</parameter>", m[2], re.S)}
            return text[:m.start()].rstrip(), m[1], args
    return None


def check(name, args) -> dict:
    if name not in TOOLS:
        raise ToolError(f'There is no tool called "{name}".')
    if "_broken" in args:
        raise ToolError("The arguments were not valid JSON.")
    _, props, need = TOOLS[name]
    clean = {}
    for k, spec in props.items():
        v = args.get(k)
        if v is None:
            if k in need:
                raise ToolError(f'"{name}" needs "{k}".')
            continue
        if spec["type"] == "array":
            if isinstance(v, str):                       # written out by a model without built-in tools
                try:
                    v = json.loads(v)
                except ValueError:
                    v = [line.lstrip("-*0123456789. ") for line in v.splitlines()]
            if not isinstance(v, list):
                raise ToolError(f'"{k}" must be a list.')
            v = [" ".join(str(x).split())[:160] for x in v if str(x).strip()][:12]
            if not v:
                raise ToolError(f'"{k}" must not be empty.')
        elif spec["type"] == "integer":
            try:
                v = int(v)
            except (TypeError, ValueError, OverflowError):
                raise ToolError(f'"{k}" must be a number.') from None
        elif spec["type"] == "boolean":
            v = v is True or str(v).strip().lower() in ("true", "1", "yes")
        elif not isinstance(v, str):
            v = json.dumps(v, ensure_ascii=False, indent=2)
        clean[k] = v
    for k in ("command", "task", "path", "pattern", "note", "model", "question"):
        if k in need and not clean[k].strip():
            raise ToolError(f'"{k}" must not be empty.')
    return clean


def label(name, a) -> str:
    return _label(name, a)[:2000]                 # what is stored and shown of a call, however long its arguments


def _label(name, a) -> str:
    verb = {"list_files": "List", "read_file": "Read", "write_file": "Write", "edit_file": "Edit"}
    if name in verb:
        return f"{verb[name]} {a.get('path', '')}"
    if name == "search":
        return f"Search for “{a.get('pattern', '')}” in {a.get('path') or 'the folder'}"
    if name == "run_command":
        return f"Run: {a.get('command', '')}"
    if name == "ask_model":
        return f"Ask {a.get('model', '')}: {a.get('question', '')}"
    if name == "remember":
        return f"Remember: {a.get('note', '')}"
    if name == "forget":
        return f"Forget note {a.get('number', '')}"
    if name == "use_screen":
        return f"Use the screen: {a.get('task', '')}"
    if name == "read_web":
        return f"Read the web page {a.get('url', '')}" + (f" (part {a['part']})" if a.get("part") else "")
    if name == "web_search":
        return f"Search the web for “{a.get('query', '')}”"
    if name == "delete_file":
        return f"Delete {a.get('path', '')}"
    if name == "make_image":
        return f"Make a picture ({a.get('shape') or 'wide'}): {a.get('prompt', '')}"
    if name == "plan":
        steps, done = a.get("steps") or [], a.get("done") or 0
        if not isinstance(steps, list):
            return "Plan"
        done = max(0, min(len(steps), done if isinstance(done, int) else 0))
        return "\n".join([f"Plan: {done} of {len(steps)} done"] + [("☑ " if i < done else "☐ ") + str(t) for i, t in enumerate(steps)])
    return name


class Files:
    def __init__(self, folder, locked=()):
        self.root = Path(folder).expanduser().resolve()
        self.locked_roots = list(locked)

    def locked(self, f: Path) -> bool:
        return any(f == r or f.is_relative_to(r) for r in self.locked_roots)

    def runs_itself(self, p) -> bool:
        return bool(STARTUP.search(self.path(p).as_posix()))    # as_posix: on Windows the path has backslashes

    def free(self, p) -> Path:
        """The path, unless the owner has protected it."""
        f = self.path(p)
        if self.locked(f):
            raise ToolError(f"{p} is protected by the owner: you may not read or change it. "
                            "Do not look for another way in. Say so if the task needs it.")
        return f

    def path(self, p) -> Path:
        return (self.root / Path(p).expanduser()).resolve()

    def outside(self, p) -> bool:
        return not self.path(p or ".").is_relative_to(self.root)

    def _text(self, p) -> str:
        f = self.free(p)
        if f.is_dir():
            raise ToolError(f"{p} is a folder.")
        if not f.is_file():
            raise ToolError(f"There is no file {p}.")
        if f.stat().st_size > 5_000_000:
            raise ToolError(f"{p} is too large to read whole. Use run_command with head, tail or grep.")
        data = f.read_bytes()
        if b"\0" in data[:8000]:
            raise ToolError(f"{p} is not a text file.")
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            raise ToolError(f"{p} is not in UTF-8.") from None

    def list_files(self, path):
        d = self.free(path)
        if not d.is_dir():
            raise ToolError(f"There is no folder {path}.")
        rows = sorted(d.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower()))
        out = [e.name + "/" if e.is_dir() else e.name for e in rows[:300]]
        return "\n".join(out + ([f"… and {len(rows) - 300} more"] if len(rows) > 300 else [])) or "(empty)"

    def read_file(self, path, start=1):
        lines, start, out, size = self._text(path).splitlines(), max(1, start), [], 0
        for n, line in enumerate(lines[start - 1:], start):
            size += len(line) + 6
            if size > 14000 or len(out) >= 400:
                out.append(f"… {len(lines) - n + 1} more lines. Read on with start={n}.")
                break
            out.append(f"{n}\t{line}")
        return "\n".join(out) or "(empty)"

    def search(self, pattern, path="."):
        if len(pattern) > 400 or re.search(r"\([^()]*[+*][^()]*\)\s*[+*{]", pattern):
            # Such patterns can keep a processor busy for hours on one long line.
            raise ToolError("That pattern is too long or repeats a repeated group, like (a+)+. Use a simpler one.")
        try:
            re.compile(pattern)
        except re.error as e:
            raise ToolError(f"Not a valid pattern: {e}") from None
        base = self.free(path)
        if not base.exists():
            raise ToolError(f"There is no {path}.")
        # In a process of its own with a time limit: a pattern the check above does not catch, like (a|aa)+$, would
        # otherwise hold the whole engine, Stop included, for as long as it likes.
        import subprocess
        job = json.dumps({"pattern": pattern, "base": str(base), "root": str(self.root), "locked": [str(r) for r in self.locked_roots]})
        try:
            # This very file, by its path, with a python that takes nothing from the folder it works in or from the
            # user's own packages: in a person's container a planted "deskhand" package answered in its place.
            code = ("import importlib.util as u, sys; s = u.spec_from_file_location('dh_tools', sys.argv[1]); "
                    "m = u.module_from_spec(s); s.loader.exec_module(m); m._search_main()")
            r = subprocess.run([sys.executable, "-I", "-c", code, str(Path(__file__).resolve())], input=job.encode(),
                               capture_output=True, timeout=20, cwd="/")
        except subprocess.TimeoutExpired:
            raise ToolError("The search took longer than 20 seconds and was stopped. Use a simpler pattern or a "
                            "smaller folder.") from None
        except OSError:
            raise ToolError("The search could not be started.") from None
        if r.returncode != 0:
            raise ToolError("The search did not finish: " + r.stderr.decode("utf-8", "replace").strip()[-200:])
        return r.stdout.decode("utf-8", "replace")

    def plan(self, name, a) -> tuple:
        """Work out a change without making it: (path, new text, diff)."""
        f = self.free(a["path"])
        old = self._text(a["path"]) if f.exists() else None
        if name == "edit_file":
            if old is None:
                raise ToolError(f"There is no file {a['path']}.")
            n = old.count(a["old_text"]) if a["old_text"] else 0
            if n != 1:
                raise ToolError(f"old_text occurs {n} times in {a['path']}; it must occur exactly once. "
                                "Read the file again and copy the text exactly, with more lines around it if needed.")
            new = old.replace(a["old_text"], a["new_text"], 1)
        else:
            new = a["content"]
        a_lines, b_lines = (old or "").splitlines(), new.splitlines()
        both = len(a_lines) + len(b_lines)
        if both > 20000 or len(old or "") + len(new) > 1_500_000 or (both > 600 and len(set(a_lines) | set(b_lines)) < both / 4):
            # Comparing line by line can take time that grows with the square of the size when lines repeat (43 s for
            # an 85 kB file of repeating lines), during which nothing else moves and Stop is not heard: very large
            # files, and files that mostly repeat themselves, get a count instead.
            return f, new, f"(Too large to show line by line: {len(a_lines)} lines before, {len(b_lines)} after.)"
        diff = list(difflib.unified_diff(a_lines, b_lines, lineterm="", n=2))[2:]
        # at most 400 lines, 300 characters each, 60,000 in all: one small change to a file that is one long line
        # made a diff of megabytes, which then sat in the chat
        shown = "\n".join(line if len(line) <= 300 else line[:300] + "…" for line in diff[:400])
        return f, new, shown[:60000] + ("\n…" if len(diff) > 400 or len(shown) > 60000 else "")

    @staticmethod
    def apply(f: Path, new: str):
        f.parent.mkdir(parents=True, exist_ok=True)
        # Written beside the file and swapped in: a full disk or a crash half-way leaves the old file whole
        # instead of a cut-off one. Where that cannot be done (no right to create files there), the plain way.
        tmp = f.with_name(f".{f.name}.deskhand-{os.getpid()}")
        try:
            with open(tmp, "w", encoding="utf-8", newline="") as h:
                h.write(new)
            if f.exists():
                import shutil
                shutil.copymode(f, tmp)
            os.replace(tmp, f)
        except OSError:
            try:
                tmp.unlink()
            except OSError:
                pass
            with open(f, "w", encoding="utf-8", newline="") as h:
                h.write(new)
        except BaseException:                        # (text that is no text, say): nothing is left lying beside the file
            try:
                tmp.unlink()
            except OSError:
                pass
            raise


def scan(pattern, base, root, locked) -> str:
    """Search files under base for the pattern. The work behind Files.search; runs in a process of its own."""
    rx, base, root, locked = re.compile(pattern), Path(base), Path(root), [Path(r) for r in locked]
    is_locked = lambda f: any(f == r or f.is_relative_to(r) for r in locked)
    hits, looked = [], 0
    walk = [(base.parent, [], [base.name])] if base.is_file() else os.walk(base)
    for folder, dirs, files in walk:
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not is_locked((Path(folder) / d).resolve()))
        for name in sorted(files):
            f = Path(folder) / name
            looked += 1
            if locked and is_locked(f.resolve()):
                continue
            try:
                if looked > 20000 or f.stat().st_size > 1_000_000 or not f.is_file():
                    continue
                data = f.read_bytes()
            except OSError:
                continue
            if b"\0" in data[:2000]:
                continue
            for n, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
                if rx.search(line[:2000]):
                    shown = f.relative_to(root) if f.is_relative_to(root) else f
                    hits.append(f"{shown}:{n}: {line.strip()[:200]}")
                    if len(hits) >= 100:
                        return "\n".join(hits) + "\n… more matches; narrow the search."
    return "\n".join(hits) or "No matches."


def _search_main():
    job = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    sys.stdout.buffer.write(scan(job["pattern"], job["base"], job["root"], job["locked"]).encode("utf-8"))
