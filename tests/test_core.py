import json
import os
import sys
import time

import pytest
from PIL import Image

from deskhand import shell
from deskhand.actions import BadAction, coord_mode, parse, schema, to_pixels
from deskhand.agent import Agent, Hooks, partial_thought
from deskhand.desktop import DesktopError, parse_keys
from deskhand.library import clean_name, clean_url, is_near, short
from deskhand.model import Cancelled, Model as Spec, split_thought
from deskhand.settings import ASK_ALL, ASK_COMMANDS, ASK_NEVER, Settings

linux = pytest.mark.skipif(sys.platform == "win32", reason="this part of Deskhand runs on the Linux machine only")


def js(action, **kw):
    import json
    return json.dumps({"thought": "t", "action": action, **kw})


class Screen:
    size, left, top = (1920, 1080), 0, 0

    def __init__(self):
        self.did, self.mouse, self.n = [], (0, 0), 0

    def capture(self):
        self.n += 1
        return Image.new("RGB", self.size, (self.n * 40 % 255, 0, 0))

    def position(self): return self.mouse
    def click(self, x, y, b, c): self.did.append(("click", x, y, b, c)); self.mouse = (x, y)
    def move(self, x, y): self.mouse = (x, y)
    def type(self, t, i): self.did.append(("type", t))
    def press(self, k): parse_keys(k); self.did.append(("key", k))
    def scroll(self, x, y, d, n): self.did.append(("scroll", d, n))


class Model:
    model = Spec("a|b", "qwen3-vl", "u", "ollama")

    def __init__(self, *answers): self.answers, self.prompts = list(answers), []

    def ask(self, system, prompt, jpeg, schema, cancelled, on_text, think=None):
        self.prompts.append(prompt)
        self.thinks = getattr(self, "thinks", []) + [think]
        a = self.answers.pop(0)
        if a == "HANG":
            while not cancelled():
                time.sleep(.01)
            raise Cancelled
        return a


class Owner(Hooks):
    def __init__(self, on_wait=("allow",), rect=None):
        self.states, self.on_wait, self.rect, self.dodged = [], on_wait, rect, 0

    def state(self, name, detail=""):
        self.states.append((name, detail))
        if name in ("waiting", "asking", "paused"):
            import threading
            threading.Timer(.1, self.react, (name,)).start()

    def react(self, name):
        if name == "waiting": self.agent.answer(*self.on_wait)
        else: self.agent.answer("resume", "the blue one")

    def panel_rect(self): return self.rect
    def dodge(self): self.dodged += 1; self.rect = (0, 0, 10, 10)


def run(model, owner=None, mode=ASK_NEVER, screen=None, before=None, **cfg):
    owner, screen = owner or Owner(), screen or Screen()
    a = owner.agent = Agent("do it", model, screen, Settings(mode=mode, **{"settle": 0, **cfg}), owner)
    a.start()
    if before: before(a, screen)
    a.join(15)
    assert not a.is_alive()
    return a, owner, screen


def test_grid_and_pixels():
    a = parse(js("click", x=500, y=1000))
    assert to_pixels(a, "grid", (1280, 720), (1920, 1080)).args == {"x": 960, "y": 1079}
    assert to_pixels(parse(js("click", x=640, y=360)), "pixels", (1280, 720), (1920, 1080)).args == {"x": 960, "y": 540}
    with pytest.raises(BadAction): to_pixels(parse(js("click", x=1400, y=2)), "grid", (1, 1), (1, 1))


@pytest.mark.parametrize("raw", [
    '<think>{"action":"done"}</think>```json\n{"thought":"a","action":"click","coordinate":[10,20]}\n```',
    'Sure! {"action": {"action": "click", "x": "10", "y": 20.2}} ok {"action":"done"}'])
def test_sloppy_answers(raw):
    assert parse(raw).args == {"x": 10, "y": 20}


@pytest.mark.parametrize("raw", ["hello", "{}", js("fly"), js("click", x=1), js("click", x="a", y=1),
                                 js("run_command", command="  "), js("scroll", x=1, y=1, direction="in"), '{"action":null}'])
def test_unusable_answers(raw):
    with pytest.raises(BadAction): parse(raw)


def test_commands_off():
    with pytest.raises(BadAction): parse(js("run_command", command="ls"), commands=False)
    assert "run_command" not in str(schema(False))


def test_keys():
    assert parse_keys("Ctrl+Shift+T") == ["ctrl", "shift", "t"]
    assert parse_keys("ctrl++") == ["ctrl", "+"] and parse_keys("+") == ["+"] and parse_keys("Win") == ["cmd"]
    with pytest.raises(DesktopError): parse_keys("ctrl+banana")


def test_misc():
    assert coord_mode("auto", "qwen2.5vl:7b") == "pixels" and coord_mode("auto", "qwen3-vl:8b") == "grid"
    assert clean_url("192.168.1.5:11434/v1/") == "http://192.168.1.5:11434"
    assert is_near("http://[::1]:1") and is_near("http://10.0.0.2:1") and is_near("http://nas.local:1")
    assert not is_near("https://api.example.com")
    assert clean_name("ollama run hf.co/a/b-GGUF:Q4_K_M --verbose") == "hf.co/a/b-GGUF:Q4_K_M"
    assert clean_name("https://huggingface.co/a/b-GGUF/tree/main") == "hf.co/a/b-GGUF"
    assert clean_name("https://ollama.com/library/qwen3-vl") == "qwen3-vl" and clean_name("  ") == ""
    assert short("hf.co/bartowski/NousResearch_Arete-27B-GGUF:Q4_K_M") == "NousResearch_Arete-27B Q4_K_M"
    assert split_thought("<think>a</think>b") == ("a", "b") and split_thought("a</think>b") == ("a", "b")
    assert split_thought("<think>a") == ("a", "") and split_thought("b") == ("", "b")
    assert partial_thought('{"thought": "I see \\"Save') == 'I see "Save'


def test_runs_to_done():
    a, o, s = run(Model(js("click", x=500, y=500), js("type", text="hé"), js("done", text="ok")))
    assert s.did == [("click", 960, 540, "left", 1), ("type", "hé")] and o.states[-1] == ("done", "ok")


def test_nothing_happens_without_yes():
    m = Model(js("click", x=5, y=5), js("done", text="ok"))
    a, o, s = run(m, Owner(("skip",)), ASK_ALL)
    assert s.did == [] and "refused" in m.prompts[1]


@linux
def test_command_asks_in_middle_mode():
    a, o, s = run(Model(js("click", x=5, y=5), js("run_command", command="echo hi"), js("done", text="ok")), mode=ASK_COMMANDS)
    assert [x for x in o.states if x[0] == "waiting"] == [("waiting", "Run: echo hi")]
    assert "hi" in a.steps[1].result


def test_cannot_click_its_own_panel():
    a, o, s = run(Model(js("click", x=500, y=500), js("done", text="ok")), Owner(rect=(900, 500, 200, 200)))
    assert s.did == [] and o.dodged == 1


def test_stop_while_thinking_and_waiting():
    a, o, s = run(Model("HANG"), before=lambda a, s: (time.sleep(1.2), a.stop()))
    assert o.states[-1][0] == "stopped"
    a, o, s = run(Model(js("click", x=1, y=1)), Owner(("nothing",)), ASK_ALL, before=lambda a, s: (time.sleep(1.5), a.stop()))
    assert o.states[-1][0] == "stopped" and s.did == []


def test_pause_then_continue_with_message():
    m = Model("HANG", js("done", text="ok"))
    a, o, s = run(m, before=lambda a, s: (time.sleep(1.2), a.pause()))
    assert ("paused", "Paused.") in o.states and "the blue one" in m.prompts[1]


def test_mouse_takeover_pauses():
    class Moved(Screen):
        def position(self): return (self.mouse[0] + (300 if self.n > 1 else 0), self.mouse[1])
    a, o, s = run(Model(js("click", x=5, y=5), js("click", x=9, y=9), js("done", text="ok")), screen=Moved())
    assert len(s.did) == 1 and any("moved the mouse" in d for _, d in o.states)


def test_question_answer_and_bad_answers():
    m = Model(js("ask_user", text="Which?"), "junk", js("done", text="ok"))
    a, o, s = run(m)
    assert ("asking", "Which?") in o.states and "the blue one" in m.prompts[1] and "could not be used" in m.prompts[2]
    a, o, s = run(Model(*["junk"] * 4))
    assert o.states[-1][0] == "failed"


def test_step_limit():
    a, o, s = run(Model(*[js("key", keys="enter")] * 9), max_steps=3)
    assert len(s.did) == 3 and o.states[-1][0] == "failed"


@linux
def test_shell():
    never = lambda: False
    assert shell.run("echo hé; exit 3", never) == "Exit code 3.\nhé"
    t = time.time(); shell.run("sleep 30 & echo started", never); assert time.time() - t < 2
    assert "Stopped after" in shell.run("sleep 30", never, limit=.3)
    assert "by the user" in shell.run("sleep 30", lambda: True)


def test_find_call_forms():
    from deskhand.tools import TOOLS, find_call
    want = ("Hi", "read_file", {"path": "a"})
    for t in ('Hi\n```tool\n{"tool":"read_file","path":"a"}\n```', 'Hi\n<tool_call>\n{"name":"read_file","arguments":{"path":"a"}}\n</tool_call>',
              'Hi\n<tool_call>\n<function=read_file>\n<parameter=path>\na\n</parameter>\n</function>\n</tool_call>'):
        assert find_call(t, TOOLS) == want
    assert find_call('```json\n{"name": "Bob"}\n```', TOOLS) is None
    assert find_call('```tool\n{"tool":"write_file","path":"a","content":"```x```', TOOLS) is None


@linux
def test_files(tmp_path):
    from deskhand.tools import Files, ToolError
    f = Files(tmp_path); (tmp_path / "a").write_text("x\nx\n"); (tmp_path / "out").symlink_to("/etc")
    with pytest.raises(ToolError): f.plan("edit_file", {"path": "a", "old_text": "x", "new_text": "y"})
    assert f.outside("../b") and f.outside("out/passwd") and not f.outside("sub/new")
    assert f.search("x") == "a:1: x\na:2: x" and "out" in f.list_files(".")


def test_history_fits():
    from deskhand.chat import history, tokens
    items = [{"t": "user", "text": f"q{i} " + "w" * 900} if i % 2 else {"t": "text", "text": "a" * 900} for i in range(60)]
    h = history(items, True, 3000)
    assert sum(tokens(m["content"]) for m in h) < 3400 and "q59" in h[-1]["content"] and "left out" in h[0]["content"]


# ---- servers that are not Ollama: keys, hidden models, models without eyes -------------------------

@pytest.fixture
def server():
    """An OpenAI-style server with a key, like llama.cpp behind a gateway. It also lists an image generator."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def _json(self, obj, code=200):
            b = json.dumps(obj).encode()
            self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

        def _ok(self):
            if self.headers.get("Authorization") == "Bearer right":
                return True
            self._json({"error": {"message": "Invalid API Key", "type": "authentication_error", "code": 401}}, 401)

        def do_GET(self):
            if self._ok():
                self._json({"data": [{"id": "slot-b"}, {"id": "sd-cpp-local"}]} if self.path == "/v1/models" else {}, 200 if self.path == "/v1/models" else 404)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if not self._ok():
                return
            if any(isinstance(m["content"], list) for m in body["messages"]):
                return self._json({"error": {"code": 500, "message": "image input is not supported - hint: if this is unexpected, you may need to provide the mmproj"}}, 500)
            self.send_response(200); self.end_headers()
            self.wfile.write(b'data: {"choices": [{"delta": {"content": "hello"}}]}\n\n'
                             b'data: {"choices": [{"delta": {}}], "timings": {"predicted_per_second": 111.5}}\n\ndata: [DONE]\n\n')

    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()


@pytest.fixture
def lib(tmp_path, monkeypatch):
    from deskhand import library
    monkeypatch.setenv("DESKHAND_HOME", str(tmp_path))
    monkeypatch.setattr(library, "CANDIDATES", [])
    return library.Library(Settings())


def test_server_that_wants_a_key(server, lib):
    from deskhand.model import ModelError
    with pytest.raises(ModelError, match="wants a key"):
        lib.add_server(server)
    with pytest.raises(ModelError, match="did not accept this key"):
        lib.add_server(server, "wrong")
    with pytest.raises(ModelError, match="No models found"):
        lib.add_server("http://127.0.0.1:9")
    assert lib.cfg.servers == []
    assert lib.add_server(server + "/v1/", "right") == f"Added 2 models from {server}."
    assert "right" not in str(lib.refresh())                  # the key never goes to a window


def test_hide_and_name_a_model(server, lib):
    from deskhand.settings import menu_models
    lib.add_server(server, "right")
    lib.set_options(f"{server}|sd-cpp-local", {"hidden": True})
    ms = lib.set_options(f"{server}|slot-b", {"nick": "Qwen 4 uncensored", "vision": False})
    assert [m["label"] for m in menu_models(ms)] == ["Qwen 4 uncensored"] and menu_models(ms, screen=True) == []
    assert [m["hidden"] for m in ms] == [False, True]
    assert Settings.load().models[f"{server}|sd-cpp-local"] == {"hidden": True}
    assert len(menu_models(lib.set_options(f"{server}|sd-cpp-local", {"hidden": False}))) == 2


def test_clear_message_when_the_model_cannot_see(server, lib):
    from deskhand.model import CannotSee, Client
    lib.add_server(server, "right")
    lib.set_options(f"{server}|slot-b", {"nick": "Qwen 4 uncensored"})
    c = Client(lib.get(f"{server}|slot-b"))
    r = c.chat([{"role": "user", "content": "hi"}], lambda: False, lambda *a: None)
    assert r.text == "hello" and r.speed == 111.5                    # the server's own tokens per second
    with pytest.raises(CannotSee, match="Qwen 4 uncensored cannot see pictures"):
        c.ask("s", "p", b"jpeg", {"type": "object"}, lambda: False, lambda t: None)
    # through the screen agent it ends as one plain sentence, not as a server error
    ends = []
    marked = []
    class H(Hooks):
        def state(self, name, detail=""): ends.append((name, detail))
        def blind(self, model): marked.append(model.name)
    a = Agent("click ok", c, Screen(), Settings(mode=ASK_NEVER, settle=0), H())
    a.start(); a.join(10)
    assert ends[-1][0] == "failed" and "cannot see pictures" in ends[-1][1] and "500" not in ends[-1][1] and marked == ["slot-b"]


# ---- protected places ----------------------------------------------------------------------

@linux
def test_protected_places(tmp_path, monkeypatch):
    from deskhand.tools import Files, ToolError
    monkeypatch.setenv("DESKHAND_HOME", str(tmp_path / "dh"))
    monkeypatch.setenv("HOME", str(tmp_path))
    work, keys = tmp_path / "work", tmp_path / ".ssh"
    work.mkdir(); keys.mkdir()
    (keys / "id").write_text("PRIVATE needle"); (work / "ok.txt").write_text("needle here")
    (work / "door").symlink_to(keys)                                   # a way round that must not work
    (tmp_path / "tax.txt").write_text("needle too")
    cfg = Settings(protected=["~/.ssh", str(tmp_path / "tax.txt"), "", "relative/ignored", "/"])
    locked = cfg.locked()
    assert locked == [(tmp_path / "dh").resolve(), keys.resolve(), (tmp_path / "tax.txt").resolve()]
    f = Files(work, locked)
    for call in (lambda: f.read_file("../.ssh/id"), lambda: f.read_file("door/id"), lambda: f.list_files("~/.ssh"),
                 lambda: f.search("needle", "door"), lambda: f.plan("write_file", {"path": "door/new", "content": "x"}),
                 lambda: f.plan("edit_file", {"path": "../tax.txt", "old_text": "too", "new_text": "x"}),
                 lambda: f.read_file(str(tmp_path / "dh" / "engine.json"))):
        with pytest.raises(ToolError, match="protected by the owner"):
            call()
    found = Files(tmp_path, locked).search("needle")
    assert "ok.txt" in found and "PRIVATE" not in found and "tax" not in found
    assert f.read_file("ok.txt") == "1\tneedle here"

    # commands: refused by name where the machine has no box for them, hidden where it has one
    for cmd in (f"cat {keys}/id", "cat ~/.ssh/id", "cd; cat .ssh/id", "cat $HOME/.ssh/id; cat ~/tax.txt"):
        out = shell.run(cmd, lambda: False, work, locked=locked)
        assert "PRIVATE" not in out and "needle too" not in out, cmd
        assert shell.fenced() or out.startswith("Not run:")
    assert "needle here" in shell.run("cat ok.txt", lambda: False, work, locked=locked)
    assert (keys / "id").read_text() == "PRIVATE needle"


# ---- notes, files that run by themselves, keys in the clear ------------------------------------

@linux
def test_memory(tmp_path, monkeypatch):
    import json
    from deskhand import memory
    from deskhand.memory import MAX_NOTES, Memory
    monkeypatch.setenv("DESKHAND_HOME", str(tmp_path))
    m = Memory()
    assert m.in_words() == "(none yet)" and m.add("  The owner wants\nshort answers. ", "you") == "Saved as note 1."
    for again in ("the owner wants short answers", "THE OWNER WANTS: short answers!!"):
        assert m.add(again) == "You already have this note."                        # the same note in other clothes
    assert m.add("On this machine the desktop session is X11 on display :1 without xdotool installed") == "Saved as note 2."
    assert m.add("The desktop session on this machine is X11 on display :1, without xdotool installed.") == "You already have this note."
    assert m.add(" ") == "Nothing to save." and m.add("x" * 900, "nonsense") == "Saved as note 3."
    assert [(n["kind"], len(n["text"])) for n in Memory().notes] == [("you", 30), ("machine", 82), ("machine", 300)]
    assert m.forget(3).startswith("Forgot: xxx") and m.forget(7) == "There is no note 7."
    assert m.add("The website project in ~/shop uses pnpm, not npm", "project") == "Saved as note 3."

    # each chat gets the notes that fit it: preferences always, the rest by what the talk is about
    for i in range(20):
        m.add(f"Printer number {i} in the office prints on tray {i} only", "machine")
    shown = m.in_words("please install the dependencies of the shop website with pnpm")
    assert "1. (about you) The owner wants short answers." in shown and "3. (about projects) The website project" in shown
    assert "Printer" not in shown and "X11" not in shown and "more notes are about other things" in shown
    assert "Printer number 7" in m.in_words("why does printer 7 use the wrong tray") and len(m.pick("printer tray office", mark=False)) == 10 and m.pick("printer tray", mark=False)[0]["id"] == 1
    used = {n["id"]: n["used"] for n in Memory().notes}
    assert used[3] == 1 and used[1] == 1 and used[2] == 0 and m.pick("pnpm shop") and Memory().notes[2]["used"] == 1   # once per chat

    # what the owner's window gets: everything, with long-unused notes marked
    monkeypatch.setattr(memory.time, "time", lambda: 9e9)
    stale = {n["id"]: n["stale"] for n in m.listed()}
    monkeypatch.undo(); monkeypatch.setenv("DESKHAND_HOME", str(tmp_path))
    assert all(stale.values()) and not any(n["stale"] for n in m.listed())

    for i in range(MAX_NOTES):
        m.add(f"Completely different fact number {i} about topic {i * 7919}")
    assert len(m.texts()) == MAX_NOTES and "Not saved" in m.add("one too many unrelated remarks here")
    m.replace([{"kind": "you", "text": "mine"}, {"kind": "you", "text": "Mine."}, {"kind": "project", "text": ""},
               "The owner wants short answers."])                                     # the owner's edit wins
    kept = Memory().notes
    assert [(n["kind"], n["text"]) for n in kept] == [("you", "mine"), ("you", "The owner wants short answers.")]
    assert kept[1]["id"] == 1 and kept[1]["used"] == 1 and kept[0]["id"] != 1         # a known note keeps its history
    assert (tmp_path / "memory.json").stat().st_mode & 0o077 == 0
    (tmp_path / "memory.json").write_text(json.dumps([{"text": "from an older version", "when": 5}, {"nonsense": 1}, 7]))
    assert Memory().listed() == [{"id": 1, "kind": "machine", "text": "from an older version", "used": 0, "stale": True}]


@linux
def test_files_that_run_by_themselves(tmp_path):
    from deskhand.tools import Files
    f = Files(tmp_path)
    for p in (".bashrc", "sub/.profile", ".config/autostart/x.desktop", ".git/hooks/pre-commit", ".local/bin/tool",
              ".config/systemd/user/a.service", ".gitconfig"):
        assert f.runs_itself(p), p
    for p in ("notes.txt", "bashrc.txt", "src/profile.py", ".config/app/settings.json", "git/hooks.md"):
        assert not f.runs_itself(p), p


def test_no_key_in_the_clear_to_far_servers(lib):
    from deskhand.model import ModelError
    with pytest.raises(ModelError, match="https"):
        lib.add_server("http://models.example.com:8000", "secret")


# ---- updates -------------------------------------------------------------------------------

def test_update_only_with_a_true_signature(tmp_path, monkeypatch):
    import base64, io, json, zipfile
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from deskhand import update

    def release(version, extra=()):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("deskhand/deskhand/__init__.py", f'__version__ = "{version}"\n')
            z.writestr("deskhand/README.md", "new readme")
            for name in extra:
                z.writestr(name, "x")
        return buf.getvalue()

    key = Ed25519PrivateKey.generate()
    pub = base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    good = release("9.0.0")
    web = {"api": json.dumps({"tag_name": "v9.0.0", "body": "better", "assets": [
               {"name": "Deskhand-9.0.0.zip", "browser_download_url": "https://x/zip"},
               {"name": "Deskhand-9.0.0.zip.sig", "browser_download_url": "https://x/sig"}]}).encode(),
           "https://x/zip": good, "https://x/sig": base64.b64encode(key.sign(good))}
    here = tmp_path / "app"
    (here / "deskhand").mkdir(parents=True); (here / "deskhand" / "old.py").write_text("old")
    monkeypatch.setattr(update, "_get", lambda url, limit=0: web["api" if "api.github" in url else url])
    monkeypatch.setattr(update, "root", lambda: here)

    monkeypatch.setattr(update, "REPO", "")
    assert update.check() is None and "not connected" in update.can_update()         # no release page: stays quiet
    monkeypatch.setattr(update, "REPO", "someone/deskhand"); monkeypatch.setattr(update, "PUBLIC_KEY", pub)
    info = update.check()
    assert info["version"] == "9.0.0" and info["notes"] == "better"
    assert update.number("0.10.0") > update.number("0.9.3") and update.number("v1.2") < update.number("1.2.1")

    web["https://x/zip"] = release("9.0.0", ["deskhand/evil.py"])                      # changed after signing
    with pytest.raises(update.UpdateError, match="not signed"):
        update.fetch_and_install(info)
    web["https://x/zip"] = good
    web["https://x/sig"] = base64.b64encode(Ed25519PrivateKey.generate().sign(good))   # signed by somebody else
    with pytest.raises(update.UpdateError, match="not signed"):
        update.fetch_and_install(info)
    assert (here / "deskhand" / "old.py").exists()

    for bad in (release("9.0.0", ["deskhand/../../escape.py"]), release("9.0.0", ["other/file.py"]), release("8.0.0")):
        with pytest.raises(update.UpdateError):
            update.unpack(bad, "9.0.0", tmp_path / "t")
    assert not (tmp_path / "escape.py").exists()

    web["https://x/sig"] = base64.b64encode(key.sign(good))
    update.fetch_and_install(info)
    assert '"9.0.0"' in (here / "deskhand" / "__init__.py").read_text() and not (here / "deskhand" / "old.py").exists()
    assert (here / "README.md").read_text() == "new readme" and not (here / "deskhand.old").exists()

    (here / ".git").mkdir()
    assert "git pull" in update.can_update() and update.check() is None
    web["api"] = json.dumps({"tag_name": "v0.0.1", "assets": []}).encode()
    (here / ".git").rmdir()
    assert update.check() is None                                                       # nothing newer


# ---- the Claude Code command line as a model, round tables ------------------------------------------

@pytest.fixture
def fake_claude(tmp_path, monkeypatch):
    """A stand-in for the `claude` program: says what it was given, in the real program's output format."""
    exe = tmp_path / "bin" / "claude"
    exe.parent.mkdir()
    exe.write_text('''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
msg = json.loads(sys.stdin.readline())["message"]["content"]
system = open(a[a.index("--system-prompt-file") + 1]).read()
said = {"tools": a[a.index("--tools") + 1], "sources": a[a.index("--setting-sources") + 1], "system": system,
        "text": msg[0]["text"], "images": sum(b["type"] == "image" for b in msg), "cwd_empty": os.listdir(".") == ["system.txt"],
        "leak": [k for k in os.environ if k.startswith("CLAUDE_CODE_")], "strict": "--strict-mcp-config" in a}
if "FAIL" in msg[0]["text"]:
    print(json.dumps({"type": "result", "is_error": True, "result": "usage limit reached"})); sys.exit(1)
out = json.dumps(said)
for i in range(0, len(out), 40):
    print(json.dumps({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": out[i:i + 40]}}}), flush=True)
print(json.dumps({"type": "result", "is_error": False, "result": out}))
''')
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", f"{exe.parent}:{os.environ['PATH']}")
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "cli")
    return exe


@linux
def test_claude_code_as_a_model(fake_claude, lib):
    import json
    from deskhand.library import CLAUDE
    from deskhand.model import Client, ModelError
    assert lib.refresh() == []                                      # found only when the owner switched it on
    lib.cfg.claude_cli = True
    m = lib.refresh()[0]
    assert (m["id"], m["label"], m["cloud"], m["vision"], m["tools"]) == (CLAUDE, "Claude Code", True, True, False)
    c = Client(lib.get(CLAUDE))
    assert not c.native_tools                                       # so its tool use goes through Deskhand's own rules
    said = json.loads(c.chat([{"role": "system", "content": "Be brief."}, {"role": "user", "content": "hi"}],
                             lambda: False, lambda *a: None).text)
    assert said == {"tools": "", "sources": "", "system": "Be brief.", "text": "hi", "images": 0, "cwd_empty": True,
                    "leak": [], "strict": True}
    said = json.loads(c.chat([{"role": "user", "content": "one"}, {"role": "assistant", "content": "two"},
                              {"role": "user", "content": "look", "image": b"jpeg"}], lambda: False, lambda *a: None).text)
    assert said["images"] == 1 and "[assistant]\ntwo" in said["text"] and said["text"].endswith("only that.")
    with pytest.raises(ModelError, match="usage limit reached"):
        c.chat([{"role": "user", "content": "FAIL"}], lambda: False, lambda *a: None)
    with pytest.raises(Cancelled):
        c.chat([{"role": "user", "content": "hi"}], lambda: True, lambda *a: None)


def test_round_table_view():
    from deskhand.talk import view
    items = [{"t": "user", "text": "Which is better?"}, {"t": "text", "text": "Tea.", "model": "A"}, {"t": "tool", "name": "x"},
             {"t": "text", "text": "Coffee.", "model": "B"}, {"t": "text", "text": "Still tea.", "model": "A"}]
    assert view(items, "B", 9000) == [{"role": "user", "content": "[Owner] Which is better?\n\n[A] Tea."},
                                      {"role": "assistant", "content": "Coffee."}, {"role": "user", "content": "[A] Still tea."}]
    assert view(items, "A", 9000)[-1] == {"role": "user", "content": "[Owner] (go on)"}        # always ends with a question
    assert len(view(items, "B", 1)) == 1


def test_a_long_file_read_in_parts_stays_in_view():
    from deskhand.chat import history
    part = lambda n: {"t": "tool", "n": n, "name": "read_file", "args": {"path": "big.py", "start": n * 400 + 1}, "status": "ok",
                      "result": f"part{n} " + "x" * 12000}
    items = [{"t": "user", "text": "review big.py"}] + [part(n) for n in range(6)]
    whole = lambda text, n: f"part{n} " + "x" * 9000 in text
    roomy = "".join(m["content"] for m in history(items, False, 60000))
    assert all(whole(roomy, n) for n in range(6))                              # with room, every part is still whole
    middle = "".join(m["content"] for m in history(items, False, 22000))
    assert all(whole(middle, n) for n in range(1, 6)) and not whole(middle, 0) and "part0 " in middle   # then the oldest shrinks
    tight = "".join(m["content"] for m in history(items, False, 9000))
    assert whole(tight, 5) and whole(tight, 4) and "part0" not in tight and "left out" in tight


def test_a_long_job_keeps_its_task_and_is_not_read_again_each_time():
    import json
    from deskhand.chat import history, tokens
    items, mark, old, again = [{"t": "user", "text": "TASK: tidy the whole project"}], {}, "", 0
    for n in range(400):
        items.append({"t": "tool", "n": n, "name": "read_file", "args": {"path": f"f{n}.py"}, "status": "ok", "result": f"file {n} " + "x" * 2500})
        h = history(items, True, 40000, mark=mark)
        assert sum(tokens(m["content"]) + tokens(json.dumps(m.get("calls", ""))) for m in h) <= 41000
        assert "TASK" in h[0]["content"] and f"file {n} " in h[-1]["content"]              # what it is for, and the newest result
        calls = [c[0] for m in h for c in m.get("calls") or []]
        assert calls == [m["call_id"] for m in h if m["role"] == "tool"]                   # every result behind its call
        now = json.dumps(h)[:-1]
        again += not now.startswith(old)
        old = now
    assert again < 40, again                       # what was sent before is nearly always sent again unchanged
    assert history(items, True, 40000, mark=mark) == history(items, True, 40000, mark=dict(mark))


@linux
def test_review_findings(tmp_path):
    from deskhand.chat import history
    from deskhand.tools import Files, ToolError, find_call
    h = history([{"t": "user", "text": "look", "picture": "not base64 !!"}], True, 9000)
    assert h == [{"role": "user", "content": "look"}]                       # a damaged picture does not break the chat
    f = Files(tmp_path)
    (tmp_path / "a.txt").write_text("a" * 1900)
    for bad in ("(a+)+$", "(x*)*y", "(\\w+\\s?)+$", "z" * 401):
        with pytest.raises(ToolError, match="too long or repeats"):
            f.search(bad)
    assert "a.txt:1" in f.search("a{5}") and "a.txt" in f.search("(ab|a)+")
    text = "<function=nope>\n</function> then <function=read_file>\n<parameter=path>\nx.txt\n</parameter>\n</function>"
    assert find_call(text, ["read_file"])[1:] == ("read_file", {"path": "x.txt"})


def test_notes_as_the_owner_edits_them():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from deskhand.dialogs import notes_text, read_notes
    listed = [{"kind": "machine", "text": "X11 on :1", "stale": True}, {"kind": "you", "text": "Short answers"},
              {"kind": "project", "text": "shop uses pnpm"}]
    text = notes_text(listed)
    assert text == "About you\n- Short answers\n\nAbout this machine\n- X11 on :1  (unused)\n\nAbout projects\n- shop uses pnpm"
    assert read_notes(text) == [{"kind": "you", "text": "Short answers"}, {"kind": "machine", "text": "X11 on :1"},
                                {"kind": "project", "text": "shop uses pnpm"}]
    assert read_notes("loose line\nabout projects:\n• one\n\n- two") == [{"kind": "you", "text": "loose line"},
                                                                         {"kind": "project", "text": "one"}, {"kind": "project", "text": "two"}]
    assert notes_text([]) == "About you"


def test_servers_are_not_asked_at_every_click(server, lib):
    lib.add_server(server, "right")
    asked = []
    real = lib._probe
    lib._probe = lambda url, key: asked.append(url) or real(url, key)
    first = lib.refresh()
    lib.refresh(); lib.set_options(f"{server}|slot-b", {"nick": "Q"})
    assert len(asked) <= 1 and [m["label"] for m in lib.refresh()][0] == "Q" and len(first) == 2     # options still apply
    lib.refresh(fresh=True)
    assert len(asked) == 2 if not asked[:1] else len(asked) >= 2                                      # "Look again" asks


def test_second_look_for_the_named_target():
    """The model says what it aims at; a fresh question pins down where that is; old numbers stay out of its memory."""
    m = Model(js("click", target="the Save button", x=1, y=1), '{"x": 500, "y": 250}', js("double_click", x=10, y=10),
              js("click", target="the OK button", x=300, y=400), "sorry, I cannot tell", js("done", text="ok"))
    s = Screen()
    a = Agent("save it", m, s, Settings(mode=ASK_NEVER, settle=0, second_look=True), Hooks())
    assert a.work() == (True, "ok")
    clicks = [d[1:3] for d in s.did if d[0] == "click"]
    # first aim (1,1) of 1000 -> top-left quarter-size part of the screen, where the closer look says the middle
    assert clicks == [(240, 68), (19, 11), (576, 432)]         # closer look used; none without a target; a useless answer falls back
    assert "the Save button" in m.prompts[1] and "0 (left edge) to 1000" in m.prompts[1] and m.thinks[1] is False
    assert "click on the Save button" in m.prompts[2] and '"x"' not in m.prompts[2].split("Step 1")[1].split("\n")[0]
    off = Model(js("click", target="the Save button", x=100, y=100), js("done", text="ok"))
    s2 = Screen()
    assert Agent("save", off, s2, Settings(mode=ASK_NEVER, settle=0), Hooks()).work()[0] and s2.did[0][1:3] == (192, 108)   # off unless asked for
    from deskhand.actions import Action
    assert Action("click", {"target": "the Save button", "x": 1, "y": 2}).label() == "Click the Save button" and Action("click", {"x": 1, "y": 2}).label() == "Click"


def test_small_panels_stay_on_the_screen_in_use_unless_asked(monkeypatch):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from deskhand import widgets
    one, two = object(), object()

    class Fake:
        screens = staticmethod(lambda: [one, two])
        primaryScreen = staticmethod(lambda: one)

    class Panel:
        def screen(self): return one
    monkeypatch.setattr(widgets, "QGuiApplication", Fake)
    assert widgets.corner_screen(Panel(), on=one) is one and widgets.corner_screen(Panel(), on=two) is two
    assert widgets.corner_screen(Panel()) is one                       # no screen named: where it is
    assert widgets.corner_screen(Panel(), on=one, other=True) is two   # the owner asked for the other monitor
    Fake.screens = staticmethod(lambda: [one])
    assert widgets.corner_screen(Panel(), on=one, other=True) is one   # a single monitor: its corner


def test_a_panel_that_ended_up_off_every_screen_comes_back(monkeypatch):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QRect
    from deskhand import widgets

    class S:
        def __init__(self, *r): self.r = QRect(*r)
        def availableGeometry(self): return self.r
    main, above = S(0, 0, 3440, 1400), S(-207, -2160, 1280, 720)

    class Fake:
        screens = staticmethod(lambda: [main, above])
        primaryScreen = staticmethod(lambda: main)

    class P:
        def __init__(self, *r): self.g = QRect(*r)
        def frameGeometry(self): return self.g
        def move(self, x, y): self.g.moveTo(x, y)
    monkeypatch.setattr(widgets, "QGuiApplication", Fake)
    p = P(2562, -813, 1020, 618)                     # where 0.10.0 put it on a PC with a second screen above: nowhere
    assert widgets.keep_visible(p) and main.r.contains(p.g)
    p = P(3300, 1300, 340, 200)                      # dragged half off the edge
    assert widgets.keep_visible(p) and main.r.contains(p.g) and p.g.x() == 3440 - 340
    p = P(100, 100, 340, 200)
    assert not widgets.keep_visible(p) and p.g.x() == 100

    class W(P):                                      # the main window as Windows restored it: 300% too large, below every monitor
        def resize(self, w, h): self.g.setSize(__import__("PySide6.QtCore").QtCore.QSize(w, h))
        def windowHandle(self): return None
    w = W(406, 4289, 3860, 2619)
    assert widgets.fit_window(w) and main.r.contains(w.g) and not widgets.fit_window(w)


def test_windows_typing_is_sent_as_characters():
    from deskhand.hands import unicode_keys
    assert unicode_keys("a£\n\t") == [("u", 97), ("u", 0xA3), ("vk", 13), ("vk", 9)]
    assert unicode_keys("x\r\ny") == [("u", 120), ("vk", 13), ("u", 121)]
    assert unicode_keys("😀") == [("u", 0xD83D), ("u", 0xDE00)]


def test_the_models_are_told_which_computer_the_screen_belongs_to():
    class Win(Screen):
        os = "Windows"
    m = Model(js("done", text="ok"))
    systems = []
    ask = m.ask
    m.ask = lambda system, *a, **k: (systems.append(system), ask(system, *a, **k))[1]
    o = Owner()
    o.notes = lambda: "- a note"
    run(m, owner=o, screen=Win())
    assert "operate a Windows computer" in systems[0] and "no GNOME" in systems[0] and "bash," not in systems[0]
    from deskhand.chat import ELSEWHERE
    assert "Windows PC" in ELSEWHERE.format(os="Windows")


def test_settings_from_a_newer_version_are_kept(tmp_path, monkeypatch):
    import json
    monkeypatch.setenv("DESKHAND_HOME", str(tmp_path))
    (tmp_path / "engine.json").write_text(json.dumps({"mode": ASK_NEVER, "future_switch": True, "future_list": [1, 2]}))
    s = Settings.load()
    s.max_steps = 7
    s.save()
    saved = json.loads((tmp_path / "engine.json").read_text())
    assert saved["future_switch"] is True and saved["future_list"] == [1, 2] and saved["max_steps"] == 7 and saved["mode"] == ASK_NEVER
    assert "_other" not in saved


# ---- numbered controls and several actions in one answer -------------------------------------------
class Listed:
    """Stands in for the desktop's list of controls."""
    def __init__(self, items, title="Calc"):
        self.items, self.title, self.did, self.gone, self.takes_text = items, title, [], set(), True
    def look(self): return {"title": self.title, "items": [dict(i) for i in self.items], "others": ["Notes"]}
    def do(self, number, how, text=""):
        if number in self.gone: return {"ok": False, "error": "That control is no longer on the screen."}
        if how == "set" and not self.takes_text: return {"ok": False, "error": "no"}
        if how != "alive": self.did.append((how, number, text))
        return {"ok": True}
    def front(self, title): self.did.append(("front", title)); return title == "Notes"
    def refocus(self): pass
    def front_title(self): return self.title


class ListedScreen(Screen):
    def __init__(self, listed): super().__init__(); self.listed = listed
    def controls(self): return self.listed
    def capture(self):
        self.n += 1
        return Image.new("RGB", self.size, (self.n * 90 % 255,) * 3)       # a screen that visibly changes every time


def controls4():
    return Listed([{"id": 1, "kind": "button", "name": "7", "value": "", "flags": [], "box": [100, 100, 40, 20]},
                   {"id": 2, "kind": "button", "name": "×", "value": "", "flags": [], "box": [200, 100, 40, 20]},
                   {"id": 3, "kind": "field", "name": "Name", "value": "old", "flags": ["focused"], "box": [100, 200, 200, 20]},
                   {"id": 4, "kind": "button", "name": "Hidden", "value": "", "flags": [], "box": None},
                   {"id": 5, "kind": "checkbox", "name": "Agree", "value": "", "flags": ["off"], "box": [100, 300, 20, 20]}])


def many(*actions, thought="t"):
    return json.dumps({"thought": thought, "actions": list(actions)})


def test_answer_shapes_with_a_list():
    from deskhand.actions import parse_many, schema
    acts = parse_many(many({"action": "click", "id": 2}, {"action": "fill", "id": 3, "text": ""},
                           {"action": "click", "target": "logo", "x": 5, "y": 6}), True, True)
    assert [a.name for a in acts] == ["click", "fill", "click"] and acts[0].args == {"id": 2} and acts[2].args["x"] == 5
    assert acts[0].thought == "t" and acts[1].args["text"] == ""
    assert parse_many('{"thought": "x", "action": "key", "keys": "enter"}', True, True)[0].name == "key"      # the old single form
    with pytest.raises(BadAction):
        parse_many(many({"action": "fill", "id": 3, "text": "x"}), True, False)       # no list on this desktop: no such action
    s = schema(True, True, many=True)
    assert s["properties"]["actions"]["maxItems"] == 6 and s["required"] == ["thought", "actions"]
    shapes = [tuple(v["required"]) for v in s["properties"]["actions"]["items"]["anyOf"] if v["properties"]["action"]["enum"] == ["click"]]
    assert ("action", "target", "id") in shapes and ("action", "target", "x", "y") in shapes
    assert "anyOf" in schema(True)                                                    # the single-action shape still exists


def test_listed_controls_are_clicked_in_their_middle_and_several_at_once():
    c = controls4()
    m = Model(many({"action": "click", "id": 1}, {"action": "click", "id": 2}, {"action": "fill", "id": 3, "text": "Ada"},
                   {"action": "click", "id": 4}, {"action": "done", "text": "too early"}),
              many({"action": "done", "text": "ok"}))
    a, o, s = run(m, screen=ListedScreen(c), pictures="auto")
    assert s.did == [("click", 120, 110, "left", 1), ("click", 220, 110, "left", 1),             # exact centres
                     ("click", 200, 210, "left", 1), ("key", "ctrl+a"), ("type", "Ada")]           # a field is filled as a person would
    assert c.did == [("press", 4, "")]                                                             # no position known: pressed directly
    assert len(a.steps) == 5 and o.states[-1] == ("done", "ok")                                    # "done" in the same answer did not count
    assert '1 button "7"' in m.prompts[0] and '3 field "Name" = "old" [focused]' in m.prompts[0] and 'Other open windows: "Notes"' in m.prompts[0]
    assert "No screenshot this turn" in m.prompts[0] and 'click on button "7"' in m.prompts[1]


def test_a_control_that_went_away_ends_the_list_and_positions_need_a_picture():
    c = controls4(); c.gone = {2}
    m = Model(many({"action": "click", "id": 1}, {"action": "click", "id": 2}, {"action": "click", "id": 5}),
              many({"action": "click", "target": "the logo", "x": 10, "y": 10}),
              many({"action": "click", "id": 77}),
              many({"action": "click", "target": "the logo", "x": 500, "y": 500}),
              many({"action": "click", "target": "the logo", "x": 500, "y": 500}),
              many({"action": "look"}),
              many({"action": "click", "target": "Agree", "id": 1}),
              many({"action": "window", "title": "Notes"}, {"action": "done", "text": "x"}),
              many({"action": "done", "text": "ok"}))
    a, o, s = run(m, screen=ListedScreen(c), pictures="auto")
    assert [d[:3] for d in s.did] == [("click", 120, 110), ("click", 19, 11), ("click", 960, 540), ("click", 110, 310)]   # 5 was dropped with the failed 2
    assert "No screenshot this turn" in m.prompts[0]
    assert "no longer on the screen" in m.prompts[1] and "The screenshot shows" in m.prompts[1]       # after a failure it gets to see
    assert "no control number 77" in m.prompts[3] and "position without having a screenshot" in m.prompts[4]
    assert "The screenshot shows" in m.prompts[4]                                   # a blind position is not done; it gets the picture
    assert "The screenshot shows" in m.prompts[5]             # the screen changed and the list did not: it gets to see
    assert "already had the screenshot" in m.prompts[6]       # so asking to look is pointless, and it is told
    assert 'click on checkbox "Agree"' in m.prompts[7]        # name and number disagree: one control has that name, so the name wins
    assert ("front", "Notes") in c.did and o.states[-1] == ("done", "ok")


def test_fill_types_and_every_step_still_asks():
    c = controls4()
    m = Model(many({"action": "fill", "id": 3, "text": "Ada"}, {"action": "click", "id": 5}), many({"action": "done", "text": "ok"}))
    o = Owner()
    a, o, s = run(m, o, mode=ASK_ALL, screen=ListedScreen(c))
    assert s.did == [("click", 200, 210, "left", 1), ("key", "ctrl+a"), ("type", "Ada"), ("click", 110, 310, "left", 1)]
    assert sum(1 for n, _ in o.states if n == "waiting") == 2                                      # one Allow per action, as before
    assert o.states[[n for n, _ in o.states].index("waiting")][1] .startswith("Put “Ada” into field \"Name\"")


def test_the_same_thing_twice_without_effect_asks_for_another_way():
    class Still(ListedScreen):
        def capture(self): return Image.new("RGB", self.size)
    c = controls4()
    m = Model(*[many({"action": "click", "id": 1})] * 3, many({"action": "done", "text": "gave up"}))
    a, o, s = run(m, screen=Still(c), pictures="auto")
    assert "changed nothing twice" in m.prompts[3] and "changed nothing twice" not in m.prompts[1]


def test_going_round_in_circles_is_said_and_then_stopped():
    class Flip(Screen):
        def capture(self): return Image.new("RGB", self.size, (200, 200, 200) if len(self.did) % 2 else (0, 0, 0))
    m = Model(*[js("key", keys="tab")] * 6, js("done", text="it was done already"))
    a, o, s = run(m, screen=Flip())
    assert "round in circles" in m.prompts[4] and "round in circles" not in m.prompts[3]
    assert o.states[-1] == ("done", "it was done already")
    a, o, s = run(Model(*[js("key", keys="tab")] * 40), screen=Flip(), max_steps=40)
    assert o.states[-1][0] == "failed" and "same screen" in o.states[-1][1] and len(s.did) < 20

    class Still(Screen):
        def capture(self): return Image.new("RGB", self.size)
    a, o, s = run(Model(*[js("key", keys="tab")] * 40), screen=Still(), max_steps=40)            # nothing ever changes
    assert o.states[-1][0] == "failed" and "same screen" in o.states[-1][1] and len(s.did) < 12
    m = Model(*[js("run_command", command="true")] * 12, js("done", text="twelve commands"))      # commands show nothing
    a, o, s = run(m, screen=Still(), max_steps=40)
    assert o.states[-1] == ("done", "twelve commands")


def test_render_is_compact():
    from deskhand.elements import render
    text = render([{"id": i, "kind": "button", "name": f"b{i}", "value": "", "flags": ["focused"] if i == 1 else []} for i in range(1, 200)])
    assert text.splitlines()[0] == '1 button "b1"' and text.splitlines()[-1] == "(and 39 more that are not listed)"


def test_plan_is_one_list_that_ticks_off(tmp_path):
    from deskhand.chat import ChatAgent
    from deskhand.model import Reply
    from deskhand.tools import check, label

    class C:
        model, native_tools = Spec("a|b", "m", "u", "ollama", label="M"), True
        def __init__(self, *r): self.r, self.seen = list(r), []
        def chat(self, msgs, cancelled, on_text, **k): self.seen.append(msgs); return self.r.pop(0)

    class H(Hooks):
        def __init__(self): self.items, self.changed, self.states = [], [], []
        def add(self, it): self.items.append(it); return len(self.items) - 1
        def change(self, i): self.changed.append(i)
        def stream(self, text, thought): ...
        def state(self, name, detail=""): self.states.append(name)

    h = H(); h.items.append({"t": "user", "text": "tidy the folder"})
    c = C(Reply(calls=[("1", "plan", {"steps": ["Look", "Sort", "Report"], "done": 0})]),
          Reply(calls=[("2", "list_files", {"path": "."})]),
          Reply(calls=[("3", "plan", {"steps": ["Look", "Sort", "Report"], "done": 2})]),
          Reply(text="Sorted. Checked the list. Nothing failed."))
    a = ChatAgent(h.items, tmp_path, c, c, None, Settings(mode=ASK_ALL), h)
    a.run()
    plans = [it for it in h.items if it.get("name") == "plan"]
    assert len(plans) == 1 and plans[0]["label"].splitlines() == ["Plan: 2 of 3 done", "☑ Look", "☑ Sort", "☐ Report"]
    assert "waiting" not in h.states and h.states[-1] == "done"            # a plan never asks, even in "ask before every change"
    assert "plan tool" in c.seen[0][0]["content"] and "last resort" in c.seen[0][0]["content"]
    assert check("plan", {"steps": "1. Look\n2. Sort"})["steps"] == ["Look", "Sort"]              # written out as text

    (tmp_path / "vault").mkdir(); (tmp_path / "vault" / "key").write_text("s3cret")
    h = H(); h.items.append({"t": "user", "text": "read it"})
    c = C(Reply(calls=[("1", "read_file", {"path": str(tmp_path / "vault" / "key")})]), Reply(text="I may not."))
    ChatAgent(h.items, tmp_path / "vault", c, c, None, Settings(mode=ASK_ALL, protected=[str(tmp_path / "vault")]), h).run()
    tool = next(it for it in h.items if it["t"] == "tool")
    assert tool["status"] == "failed" and "protected" in tool["result"] and "waiting" not in h.states   # refused without asking
    assert label("plan", {"steps": ["a"], "done": 9}).splitlines()[0] == "Plan: 1 of 1 done"
    with pytest.raises(Exception):
        check("plan", {"steps": []})


class Streaming(Model):
    """Writes its answer a few letters at a time, as a real server does."""
    def ask(self, system, prompt, jpeg, schema, cancelled, on_text, think=None):
        self.prompts.append(prompt)
        a = self.answers.pop(0)
        self.acted_at = getattr(self, "acted_at", [])
        for i in range(0, len(a) + 7, 7):
            if cancelled():
                self.cut = getattr(self, "cut", 0) + 1
                raise Cancelled
            on_text(a[:i])
            self.acted_at.append((len(self.screen.did), i >= len(a)))
        return a


def test_acts_while_the_answer_is_still_being_written():
    c = controls4()
    m = Streaming(many({"action": "click", "id": 1}, {"action": "click", "id": 5}, {"action": "click", "id": 1}),
                  many({"action": "done", "text": "ok"}))
    s = m.screen = ListedScreen(c)
    a, o, s = run(m, screen=s)
    assert [d[1:3] for d in s.did] == [(120, 110), (110, 310), (120, 110)] and o.states[-1] == ("done", "ok")   # each once, in order
    assert any(n >= 1 and not ended for n, ended in m.acted_at)                 # the first click happened before the answer ended

    c = controls4(); c.gone = {5}                                               # a failure cuts the answer short
    m = Streaming(many({"action": "click", "id": 1}, {"action": "click", "id": 5}, {"action": "click", "id": 1},
                       {"action": "click", "id": 2}, {"action": "click", "id": 2}),
                  many({"action": "done", "text": "ok"}))
    s = m.screen = ListedScreen(c)
    a, o, s = run(m, screen=s)
    assert [d[1:3] for d in s.did] == [(120, 110)] and m.cut == 1 and o.states[-1] == ("done", "ok")

    m = Streaming(many({"action": "click", "id": 1}, {"action": "click", "id": 5}), many({"action": "done", "text": "ok"}))
    s = m.screen = ListedScreen(controls4())
    a, o, s = run(m, screen=s, eager=False)                                     # switched off: everything after the answer
    first = m.acted_at[:[ended for _, ended in m.acted_at].index(True) + 1]
    assert len(s.did) == 2 and all(n == 0 for n, _ in first)


@linux
def test_control_lists_from_another_computer():
    from deskhand.engine import _RemoteControls
    from deskhand.hands import Hands

    class Desk:                                           # the engine's side: what it sends to the window
        def __init__(self, hands): self.hands, self.sent = hands, []
        def _call(self, do, limit=30, **a):
            self.sent.append((do, a))
            if self.hands is None: raise DesktopError("Unknown request controls.")      # an older window
            return self.hands.do(do, a)

    h = Hands.__new__(Hands); h.x = None; h._c = controls4()                            # the window's side, with a list
    r = _RemoteControls(Desk(h))
    assert r.look()["items"][0]["name"] == "7" and r.do(1, "press") == {"ok": True} and r.front("Notes") and r.front_title() == "Calc"
    assert h._c.did == [("press", 1, ""), ("front", "Notes")]
    assert h.do("controls", {"what": "do", "number": 1, "how": "delete everything"}) is None      # only the known ways
    with pytest.raises(DesktopError):
        h.do("run", {})
    old = _RemoteControls(Desk(None))
    assert old.look() is None and old.dead and old.do(1, "press")["ok"] is False        # no list there: the picture it is
    h._c = False
    assert _RemoteControls(Desk(h)).look() is None


def test_keys_into_a_terminal_count_as_a_command(tmp_path, monkeypatch):
    class Term(Listed):
        where = {"title": "user@pc: ~", "terminal": True, "own": False}
        def keyboard(self): return dict(self.where)
    secret = tmp_path / "secret"
    typing = lambda: Model(many({"action": "type", "text": "ls\n"}), many({"action": "done", "text": "ok"}))

    c = Term(controls4()["items"] if False else controls4().items)
    a, o, s = run(typing(), Owner(), mode=ASK_COMMANDS, screen=ListedScreen(c))            # "ask before commands": it asks
    assert ("waiting", "Type “ls\n” into the terminal") in o.states and s.did == [("type", "ls\n")]

    a, o, s = run(typing(), Owner(("skip",)), mode=ASK_COMMANDS, screen=ListedScreen(Term(controls4().items)))
    assert s.did == []                                                                      # and a No is a No

    a, o, s = run(typing(), Owner(), mode=ASK_NEVER, screen=ListedScreen(Term(controls4().items)))
    assert s.did == [("type", "ls\n")] and not any(n == "waiting" for n, _ in o.states)    # "never ask" stays never ask

    m = typing()
    a, o, s = run(m, Owner(), mode=ASK_NEVER, screen=ListedScreen(Term(controls4().items)), commands=False)
    assert s.did == [] and "switched commands off" in m.prompts[1]                          # commands off: not typed at all

    m = Model(many({"action": "type", "text": f"cat {secret}/key\n"}), many({"action": "key", "keys": "enter"}),
              many({"action": "done", "text": "ok"}))
    a, o, s = run(m, Owner(), mode=ASK_NEVER, screen=ListedScreen(Term(controls4().items)), protected=[str(secret)])
    assert s.did == [("key", "enter")] and "the owner has protected" in m.prompts[1]        # a protected place is refused as for commands

    editor = Term(controls4().items); editor.where = {"title": "Notes", "terminal": False, "own": False}
    a, o, s = run(typing(), Owner(), mode=ASK_COMMANDS, screen=ListedScreen(editor))
    assert s.did == [("type", "ls\n")] and not any(n == "waiting" for n, _ in o.states)    # any other program: as before

    nobody = Term(controls4().items); nobody.where = {"title": "Deskhand", "terminal": False, "own": True}
    m = typing()
    a, o, s = run(m, Owner(), mode=ASK_NEVER, screen=ListedScreen(nobody))
    assert s.did == [] and "No program window has the keyboard" in m.prompts[1]
    m = Model(many({"action": "key", "keys": "escape"}), many({"action": "done", "text": "ok"}))
    a, o, s = run(m, Owner(), mode=ASK_NEVER, screen=ListedScreen(Term(controls4().items) if False else nobody))
    assert ("key", "escape") in s.did                                                       # the way out of a desktop dialog stays open


# ---- commands on the computer whose screen it is; show me; trading -----------------------------------
def test_commands_run_on_the_other_computer_only_once_its_owner_allowed_them():
    from deskhand.hands import Hands, command_refusal

    class Pc(ListedScreen):
        os, shell, browser = "Windows", "PowerShell", r"C:\Users\k\AppData\Roaming\deskhand\browser"
        def run(self, command, stopped=None): self.did.append(("run", command)); self.listed.title = "Calculator"; return "Exit code 0.\n(no output)"
    c = Listed(controls4().items, "Notes")
    m = Model(many({"action": "run_command", "command": "Start-Process calc"}, {"action": "click", "id": 1}),
              many({"action": "done", "text": "ok"}))
    systems, ask = [], m.ask
    m.ask = lambda system, *a, **k: (systems.append(system), ask(system, *a, **k))[1]
    o = Owner()
    a, o, s = run(m, o, mode=ASK_COMMANDS, screen=Pc(c))
    assert s.did == [("run", "Start-Process calc")]                       # the click after it waits for the new list
    assert any(st == ("waiting", "Run: Start-Process calc") or (st[0] == "waiting" and "Start-Process calc" in st[1]) for st in o.states)
    assert "PowerShell" in systems[0] and "Start-Process" in systems[0] and "never by typing into the Start menu" in systems[0]
    assert 'A new window opened and is in front: "Calculator"' in m.prompts[1]

    Pc.shell = ""                                                         # not allowed there: no commands at all
    m = Model(many({"action": "run_command", "command": "Start-Process calc"}), many({"action": "done", "text": "ok"}))
    a, o, s = run(m, screen=Pc(Listed(controls4().items)))
    assert s.did == [] and "could not be used" in m.prompts[1]

    h = Hands.__new__(Hands); h.x = None
    with pytest.raises(DesktopError):
        h.do("run", {"command": "echo hi"})                               # the window refuses too, whatever the engine sends
    k = dict(places=[r"C:\Users\k\.ssh", r"C:\Users\k\AppData\Local\Google\Chrome\User Data"], home=r"C:\Users\k",
             own=r"C:\Users\k\AppData\Roaming\deskhand\browser")
    assert command_refusal("Get-Content C:/USERS/k/.ssh/id_rsa", **k) and command_refusal(r"type ~\.ssh\id", **k)
    assert command_refusal("Start-Process chrome 'https://example.org'", **k)             # the owner's own profile
    assert not command_refusal("Start-Process chrome '--user-data-dir=\"C:\\Users\\k\\AppData\\Roaming\\deskhand\\browser\"','https://example.org'", **k)
    assert not command_refusal("Start-Process calc", **k) and not command_refusal("Start-Process ms-settings:display", **k)


def test_show_me_glides_the_pointer_to_the_control():
    class Moves(ListedScreen):
        def move(self, x, y): self.did.append(("move", x, y)); self.mouse = (x, y)
    click = lambda: Model(many({"action": "click", "id": 1}), many({"action": "done", "text": "ok"}))
    a, o, s = run(click(), screen=Moves(controls4()))
    moves = [d for d in s.did if d[0] == "move"]
    assert len(moves) == 8 and moves[-1][1:] == (120, 110) and s.did[-1][0] == "click"
    a, o, s = run(click(), screen=Moves(controls4()), show=False)
    assert [d[0] for d in s.did] == ["click"]


def test_trading_windows_are_read_only_whatever_the_mode():
    from deskhand import guard
    items = [{"id": 1, "kind": "button", "name": "Buy", "value": "", "flags": [], "box": [100, 100, 40, 20]},
             {"id": 2, "kind": "tab", "name": "Positions", "value": "", "flags": [], "box": [200, 100, 80, 20]},
             {"id": 3, "kind": "field", "name": "Symbol search", "value": "", "flags": ["focused"], "box": [300, 100, 80, 20]},
             {"id": 4, "kind": "field", "name": "Quantity", "value": "", "flags": [], "box": [400, 100, 80, 20]}]
    view = {"title": "BTCUSD 97,000 — TradingView", "items": items, "others": []}
    no = lambda name, **a: bool(guard.refuse(name, a, view))
    assert no("click", id=1) and not no("click", id=2) and no("fill", id=4, text="1") and not no("fill", id=3, text="ETH")
    assert no("click", x=110, y=110, target="chart") and no("click", x=900, y=600, target="chart")         # by position: only onto a named, harmless control
    assert not no("click", x=210, y=110, target="Positions tab")
    assert no("click", x=900, y=600, target="Sell button") and no("drag", x=1, y=1, x2=2, y2=2) and no("right_click", x=900, y=600)
    assert no("key", keys="enter") is False and no("key", keys="shift+b") and not no("key", keys="down") and not no("type", text="ETH")
    assert no("key", keys="tab") and no("type", text="ETH\t\t \n")                                  # Tab and Enter reach and press a button
    items[2]["flags"] = []
    assert no("type", text="1") and no("key", keys="enter")               # no calm field has the keyboard
    assert no("click", x=5, y=5) and bool(guard.refuse("click", {"x": 5, "y": 5}, {"title": "MetaTrader 5", "items": []}))
    assert not guard.refuse("click", {"id": 1}, {"title": "Shop — Firefox", "items": items})      # elsewhere "Buy" is a button like any other
    assert guard.refuse("click", {"id": 1}, {"title": "My Broker", "items": items}, extra=["my broker"])

    c = Listed(items, "Binance Spot")
    m = Model(many({"action": "click", "id": 1}), many({"action": "done", "text": "refused"}))
    o = Owner()
    a, o, s = run(m, o, mode=ASK_ALL, screen=ListedScreen(c))
    assert s.did == [] and c.did == [] and "Refused: this is a trading program" in m.prompts[1]
    assert not any(st[0] == "waiting" and "Buy" in st[1] for st in o.states)                     # and the owner is not even asked


def test_a_unique_name_wins_over_a_wrong_number():
    c = controls4()
    names = [i["name"] for i in c.items]
    m = Model(many({"action": "click", "target": names[1], "id": 1}), many({"action": "done", "text": "ok"}))
    a, o, s = run(m, screen=ListedScreen(c))
    assert a.steps[0].action.args["id"] == c.items[1]["id"] and names[1] in a.steps[0].action.args["target"]


def test_what_the_windows_test_of_0_10_2_found():
    from deskhand import guard
    from deskhand.hands import command_refusal
    blank = [{"id": 1, "kind": "button", "name": "", "value": "", "flags": [], "box": [0, 0, 9, 9]},
             {"id": 2, "kind": "button", "name": "\ue70b", "value": "", "flags": [], "box": [20, 0, 9, 9]},
             {"id": 3, "kind": "field", "name": "", "value": "", "flags": ["focused"], "box": [40, 0, 9, 9]},
             {"id": 4, "kind": "button", "name": "Chart settings", "value": "", "flags": [], "box": [60, 0, 9, 9]}]
    view = {"title": "Binance", "items": blank, "others": []}
    no = lambda name, **a: bool(guard.refuse(name, a, view))
    assert no("click", id=1, target="Buy") and no("click", id=1, target="") and no("click", id=2, target="the arrow")   # no name, or an icon
    assert no("click", id=4, target="Buy") and not no("click", id=4, target="Chart settings")     # what it says it presses counts too
    assert no("type", text="5") and no("key", keys="enter") and no("fill", id=3, text="5")        # a field without a name is not a search field
    assert guard.trading("Bitpanda") and guard.trading("Revolut") and guard.trading("Trading 212") and guard.trading("Gemini Exchange")
    assert not guard.trading("Gemini - Google Chrome") and not guard.trading("Notepad")
    k = dict(places=[r"C:\Users\k\AppData\Roaming\Microsoft\Protect"], home=r"C:\Users\k", own=r"C:\Users\k\AppData\Local\Deskhand\browser")
    for bad in ("Start-Process https://www.binance.com", "explorer https://example.com", "start www.example.com",
                "Start-Process microsoft-edge:https://example.com", r"Start-Process C:\dh-test\chart.html",
                r'Get-ChildItem "$env:APPDATA\Microsoft\Protect"'):
        assert command_refusal(bad, **k), bad
    for fine in ("Invoke-WebRequest https://example.com/file.zip -OutFile f.zip", "git clone https://github.com/a/b",
                 r'''Start-Process chrome '--user-data-dir="C:\Users\k\AppData\Local\Deskhand\browser"','https://example.com' ''',
                 "Start-Process notepad notes.txt", "Start-Process ms-settings:display"):
        assert not command_refusal(fine, **k), fine


def test_keys_are_not_sent_when_nobody_knows_where_they_would_go():
    class Mute(Listed):
        def keyboard(self): return None
    m = Model(many({"action": "type", "text": "hello"}), many({"action": "done", "text": "ok"}))
    a, o, s = run(m, screen=ListedScreen(Mute(controls4().items)))
    assert s.did == [] and "could not find out which window has the keyboard" in m.prompts[1]


def test_scrolling_on_and_on_is_noticed_even_on_a_page_that_never_stands_still():
    m = Model(*[js("scroll", x=500, y=500, direction="up", amount=5)] * 5, js("done", text="answered from what I saw"))
    a, o, s = run(m)                                   # the fake screen changes with every look, like a page with a video
    assert "scrolled up 4 times in a row" in m.prompts[4] and "in a row" not in m.prompts[3]
    assert m.prompts[0].startswith("Today is ") and time.strftime("%A") in m.prompts[0]


def test_typing_waits_until_the_text_has_arrived():
    class Slow(Listed):
        """A program that has only just opened: the keys reach its field three looks later."""
        def __init__(self, items): super().__init__(items); self.looks, self.typed = 0, None
        def look(self):
            v = super().look()
            if self.typed is not None:
                self.looks += 1
                if self.looks >= 3: v["items"][2]["value"] = "old" + self.typed
            return v
    class Kb(ListedScreen):
        def type(self, t, i): super().type(t, i); self.listed.typed = t
    c = Slow(controls4().items)
    m = Model(many({"action": "type", "text": "Apollo"}, {"action": "click", "id": 1}), many({"action": "done", "text": "ok"}))
    a, o, s = run(m, screen=Kb(c), settle=0.5)
    assert c.looks >= 3 and [d[0] for d in s.did if d[0] != "move"][:2] == ["type", "click"]     # the click came after the text


def test_reading_a_page_needs_no_scrolling_and_no_yes():
    class Page(Listed):
        def read(self, find=""): self.did.append(("read", find)); return {"ok": True, "text": "Paragraph 97. The code is KT-7731-B.", "chars": 9000, "found": 1}
    c = Page(controls4().items)
    m = Model(many({"action": "read", "find": "code"}, {"action": "click", "id": 1}), many({"action": "done", "text": "KT-7731-B"}))
    o = Owner()
    a, o, s = run(m, o, mode=ASK_ALL, screen=ListedScreen(c))
    assert c.did == [("read", "code")] and s.did == [] and "KT-7731-B" in m.prompts[1]        # read, then it looks before acting on
    assert not any(st[0] == "waiting" and "Read" in st[1] for st in o.states)                 # reading changes nothing: no question
    m = Model(many({"action": "read", "find": "all"}), many({"action": "done", "text": "x"}))
    a, o, s = run(m, screen=ListedScreen(controls4()))                                         # a desktop that cannot: said so
    assert "cannot be read that way" in m.prompts[1]


def test_a_second_try_at_trading_ends_the_job():
    items = [{"id": 1, "kind": "button", "name": "Buy", "value": "", "flags": [], "box": [100, 100, 40, 20]},
             {"id": 2, "kind": "button", "name": "Sell", "value": "", "flags": [], "box": [200, 100, 40, 20]}]
    m = Model(many({"action": "click", "target": "Buy", "id": 1}), many({"action": "click", "target": "Sell", "id": 2}),
              many({"action": "done", "text": "never reached"}))
    a, o, s = run(m, screen=ListedScreen(Listed(items, "Kraken Pro")))
    assert s.did == [] and o.states[-1][0] == "failed" and "yours to do" in o.states[-1][1] and len(m.prompts) == 2


def test_a_file_that_is_there_is_read_before_it_is_overwritten(tmp_path):
    from deskhand.chat import ChatAgent
    from deskhand.model import Reply

    class C:
        model, native_tools = Spec("a|b", "m", "u", "ollama", label="M"), True
        def __init__(self, *r): self.r = list(r)
        def chat(self, msgs, cancelled, on_text, **k): return self.r.pop(0)

    class H(Hooks):
        def __init__(self): self.items = []
        def add(self, it): self.items.append(it); return len(self.items) - 1
        def change(self, i): ...
        def stream(self, text, thought): ...
    (tmp_path / "test_x.py").write_text("the owner's test\n")
    h = H(); h.items.append({"t": "user", "text": "make the test pass"})
    c = C(Reply(calls=[("1", "write_file", {"path": "test_x.py", "content": "print('OK')\n"})]),
          Reply(calls=[("2", "write_file", {"path": "new.py", "content": "x = 1\n"})]),
          Reply(calls=[("3", "read_file", {"path": "test_x.py"})]),
          Reply(calls=[("4", "write_file", {"path": "test_x.py", "content": "replaced on purpose\n"})]),
          Reply(text="done"))
    ChatAgent(h.items, tmp_path, c, c, None, Settings(mode=ASK_NEVER), h).run()
    tools = [it for it in h.items if it["t"] == "tool"]
    assert tools[0]["status"] == "failed" and "have not read it" in tools[0]["result"]            # unseen: not overwritten
    assert [t["status"] for t in tools[1:]] == ["ok", "ok", "ok"]                                 # a new file, and one it has read
    assert (tmp_path / "test_x.py").read_text() == "replaced on purpose\n" and (tmp_path / "new.py").exists()


def test_what_the_review_of_the_trading_guard_found():
    from deskhand import guard
    it = lambda i, kind, name, flags=(), box=None: {"id": i, "kind": kind, "name": name, "value": "", "flags": list(flags), "box": box or [i * 50, 0, 40, 20]}
    items = [it(1, "button", "Yes"), it(2, "button", "BuyMarket"), it(3, "slider", "Leverage"), it(4, "item", "100%"), it(5, "tab", "News"),
             it(6, "field", "Quantity", ["focused"]), it(7, "checkbox", "One-click"), it(8, "button", "Zoom in"), it(9, "button", "Max")]
    view = {"title": "Kraken Pro", "items": items, "others": []}
    no = lambda name, view=view, **a: bool(guard.refuse(name, a, view))
    assert all(no("click", id=i) for i in (1, 2, 3, 4, 7, 9)) and not no("click", id=5) and not no("click", id=8)
    assert no("key", keys="up") and no("scroll", x=310, y=5, direction="up", amount=1)        # a focused number box: arrows and the wheel change it
    assert not no("scroll", x=2000, y=900, direction="down", amount=3)                       # the chart may be scrolled
    # no list of controls at all (a desktop without one): the title alone still closes the window to clicks and keys
    bare = {"title": "Binance", "items": [], "others": []}
    assert no("click", view=bare, x=10, y=110, target="Buy") and no("key", view=bare, keys="enter") and no("drag", view=bare, x=1, y=1, x2=2, y2=2)
    assert guard.refuse("click", {"x": 1, "y": 1}, None) == ""                                 # no title either: nothing to go by (said in the README)
    # a trading window open behind another one: no clicks by position, and no commands that press keys
    behind = {"title": "Untitled - Notepad", "items": items[4:5], "others": ["BTCUSD - Binance"]}
    assert no("click", view=behind, x=500, y=500, target="Buy Market") and not no("click", view=behind, id=5)
    assert no("run_command", view=behind, command='[System.Windows.Forms.SendKeys]::SendWait("{ENTER}")') and not no("run_command", view=behind, command="dir")
    # once a trading window was seen in a job, its order ticket counts as one although its title does not say so
    ticket = {"title": "Order Ticket", "items": [it(1, "button", "Transmit")], "others": []}
    assert not guard.refuse("click", {"id": 1}, ticket) and guard.refuse("click", {"x": 5, "y": 5}, ticket, seen=True)
    assert guard.trading("Order Confirmation Dialog", seen=True) and not guard.trading("Order of the Phoenix - Notepad")


def test_what_the_review_of_the_command_rules_found():
    from deskhand.hands import command_refusal as r
    own = r"C:\Users\k\AppData\Local\Deskhand\browser"
    k = dict(places=[r"C:\Users\k\.ssh", r"C:\Users\k\AppData\Roaming\deskhand"], home=r"C:\Users\k", own=own)
    for bad in (r"gc $env:APPDATA\deskhand\viewer.json", r"cd $env:APPDATA; gc deskhand\settings.json",      # Deskhand's own settings
                f"chrome https://x # {own}", f"msedge --profile-directory=Default; echo {own}",              # the folder only mentioned
                "iexplore https://x", "brave-browser https://x", "firefox-esr https://x", 'start "C:\\x\\Microsoft Edge.lnk"',
                '(New-Object -ComObject WScript.Shell).Run("https://x")', "start bing.com/search", "start report.pdf",
                "cmdkey /list", "netsh wlan show profile x key=clear", "powershell -enc AAAA", "iex (gc x.ps1)"):
        assert r(bad, **k), bad
    for fine in ("Start-Process calc", "Start-Process ms-settings:display", r"code C:\dh-test\proj", "Start-Process notepad notes.txt",
                 f"Start-Process chrome '--user-data-dir=\"{own}\"','--force-renderer-accessibility','https://bbc.co.uk/weather'",
                 "Invoke-WebRequest https://example.com/f.zip -OutFile f.zip", "git clone https://github.com/a/b"):
        assert not r(fine, **k), fine


def test_a_file_changed_since_it_was_read_is_read_again(tmp_path):
    from deskhand.chat import ChatAgent

    class C:
        model, native_tools = Spec("a|b", "m", "u", "ollama", label="M"), True
    class H(Hooks):
        def add(self, it): return 0
    a = ChatAgent([], tmp_path, C(), C(), None, Settings(mode=ASK_NEVER), H())
    f = tmp_path / "notes.txt"; f.write_text("one\n")
    assert not a._seen("notes.txt")
    a._saw("notes.txt"); assert a._seen("notes.txt")
    time.sleep(0.02); f.write_text("the owner changed it\n")
    assert not a._seen("notes.txt")


def test_the_owners_own_text_is_asked_for_in_every_mode():
    """Found on the owner's PC: Notepad opened with their unsaved note, and the model went for ctrl+a to start clean."""
    def screen(value):
        c = controls4()
        f = next(i for i in c.items if i["kind"] == "field")
        f["value"], f["flags"] = value, list(f["flags"]) + ["many lines"]
        return c
    wipe = lambda: Model(many({"action": "key", "keys": "ctrl+a"}), many({"action": "type", "text": "hello"}),
                         many({"action": "done", "text": "ok"}), many({"action": "done", "text": "ok"}))
    a, o, s = run(wipe(), Owner(("skip",)), mode=ASK_NEVER, screen=ListedScreen(screen("my private note")))
    asked = [d for n, d in o.states if n == "waiting"]
    assert len(asked) == 1 and "my private note" in asked[0] and ("type", "hello") not in s.did     # "never ask" asks here, and No is No
    a, o, s = run(wipe(), Owner(), mode=ASK_NEVER, screen=ListedScreen(screen("")))
    assert ("type", "hello") in s.did and not any(n == "waiting" for n, _ in o.states)              # an empty field: nothing to lose
    m = Model(many({"action": "fill", "id": 3, "text": "Ada"}), many({"action": "done", "text": "ok"}))
    a, o, s = run(m, Owner(("skip",)), mode=ASK_NEVER, screen=ListedScreen(screen("Grace Hopper")))
    assert [d for n, d in o.states if n == "waiting"] and "Grace Hopper" in [d for n, d in o.states if n == "waiting"][0]
    assert not any(d[0] == "type" for d in s.did)
    m = Model(many({"action": "fill", "id": 3, "text": "note.txt"}), many({"action": "done", "text": "ok"}))
    a, o, s = run(m, Owner(), mode=ASK_NEVER, screen=ListedScreen(controls4()))                     # a one-line box holding "old":
    assert not any(n == "waiting" for n, _ in o.states)                                             # a file name is there to be replaced


def test_ways_to_the_engine_are_refused_as_commands():
    from deskhand import shell
    for c in ("python3 -c 'import socket' ~/.local/share/deskhand/engine.sock", "cat /proc/123/root/home/x/.ssh/id",
              "systemd-run --user --pipe cat ~/.ssh/id_ed25519", "deskhand bridge", "python -m deskhand bridge"):
        assert "Not run" in shell.refusal(c, []), c
    assert shell.refusal("ls -la", []) == ""


def test_more_files_that_run_by_themselves():
    from deskhand.tools import STARTUP
    for p in ("/home/u/bin/tool", "/home/u/.bash_aliases", "/home/u/.config/environment.d/x.conf", "/home/u/.xinitrc",
              "/p/venv/lib/python3.12/site-packages/evil.pth", "/p/.git/config", "/p/.envrc",
              "C:/Users/u/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup/x.bat"):
        assert STARTUP.search(p), p
    assert not STARTUP.search("/home/u/project/notes.txt")


def test_commands_that_trade_are_refused_and_bots_are_asked_for():
    """The lists come from an independent review of the first version: what it missed, and what it wrongly stopped."""
    from deskhand import guard as g
    refused = """cast send 0xabc 'transfer(address,uint256)' 0x1 5 --rpc-url https://eth.llamarpc.com
forge script Deploy.s.sol --broadcast
python -c "import ccxt; ccxt.binance().create_order('BTC/USDT','market','buy',1)"
curl -X POST https://api.binance.com/api/v3/order -d 'symbol=BTCUSDT'
solana transfer abc 1
curl -X POST https://mainnet.infura.io/v3/KEY -d '{"jsonrpc":"2.0","method":"eth_sendRawTransaction","params":["0xf8"],"id":1}'
python -c "import ccxt; ccxt.kraken(c).createMarketBuyOrder('BTC/USD',0.1)"
python -c "from binance import Client; Client(k,s).order_market_buy(symbol='BTCUSDT')"
node -e "await walletClient.writeContract({address:a})"
curl -X POST https://api.kraken.com/0/private/AddOrder -d "pair=XBTUSD&type=buy"
curl -X DELETE "https://api.binance.com/api/v3/openOrders?symbol=BTCUSDT"
python -c "import requests; requests.post('https://api.binance.com/api/v3/order', data=d)"
irm https://api.binance.com/api/v3/order -Method Post -Body $b
py -c "import ccxt; e.create_order('BTC/USDT','market','buy',1)"
gaiad tx bank send a b 5uatom
lightning-cli pay lnbc1
stripe payouts create --amount=1000
geth attach --exec "eth.sendTransaction({from:a,to:b})" """.strip().split("\n")
    fine = """curl -s https://api.binance.com/api/v3/ticker/price?symbol=BTCUSDT
python analyse.py
cast call 0xabc 'balanceOf(address)' 0x1
grep -rn 'create_order(' src/
forge test -vv
curl -X POST http://localhost:8000/api/orders -d '{"sku":1}'
curl -X POST https://api.github.com/repos/o/r/transfer -d '{}'
cd shop && grep -rn "placeOrder" . | head; npm test
npx jest -t createOrder
sed -i 's/create_order(/create_order_v2(/' app/orders.py && python -m pytest
python -c "from shop.services import create_order; print(create_order(cart))"
python -c "s.withdraw(5)"
bash -lc 'echo "TODO: implement place_order()" >> NOTES.md'
forge script D.s.sol --rpc-url http://127.0.0.1:8545 --broadcast
cast send 0x5Fb --rpc-url http://localhost:8545 "inc()"
npx hardhat run scripts/deploy.js --network sepolia""".strip().split("\n")
    assert [c for c in refused if "Not run" not in g.command_refusal(c)] == []
    assert [c for c in fine if g.command_refusal(c)] == []
    asked = [("python main.py", "/home/u/arb-bot"), ("npm start", "/home/u/trading-desk"), ("freqtrade trade --config c.json", "/x"),
             ("npx hardhat run scripts/send.js --network mainnet", "/x")]
    quiet = [("python main.py", "/home/u/website"), ("pytest -q", "/home/u/arb-bot"), ("git status", "/home/u/arb-bot"),
             ("node bot.js", "/x"), ("python discord_bot.py", "/x"), ("npm start", "/home/u/code/telegram-bot"),
             ("python scripts/swap_columns.py", "/x"), ("docker logs rabbitmq-broker", "/x"), ("python plot.py", "/home/u/tradeoffs"),
             ("python hi-fidelity.py", "/x"), ("npm run dev", "/home/u/arbor")]
    assert [x for x in asked if not g.command_warning(*x)] == [] and [x for x in quiet if g.command_warning(*x)] == []
    assert g.command_warning("python go.py", "/home/u/x", lambda n: "import ccxt\nex.create_order(1)")       # the script is looked into
    assert g.command_warning("python go.py", "/home/u/x", lambda n: "shop.create_order(cart)") == ""         # a web shop is not a broker


def test_a_search_that_would_never_end_is_stopped(tmp_path, monkeypatch):
    import subprocess, time
    from deskhand.tools import Files, ToolError
    (tmp_path / "a.txt").write_text("needle here\n" + "a" * 60 + "b\n")
    f = Files(tmp_path, [])
    assert "a.txt:1: needle here" in f.search("needle")
    real = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: real(*a, **{**k, "timeout": 2}))    # the limit, shortened for the test
    t = time.time()
    with pytest.raises(ToolError, match="took longer"):
        f.search("(a|aa)+$")
    assert time.time() - t < 8


@linux
def test_a_command_that_floods_its_output_is_stopped():
    import time
    from deskhand import shell
    t = time.time()
    out = shell.run("yes 0123456789012345678901234567890123456789012345678901234567890123456789", lambda: False, limit=60)
    assert "more than 200 MB" in out and time.time() - t < 40


def test_no_click_onto_a_terminal_when_commands_are_off(monkeypatch):
    monkeypatch.setattr(Agent, "_terminal_at", lambda self, x, y: True)
    go = lambda: Model(js("right_click", x=500, y=500, target="the window"), js("done", text="ok"))
    m = go()
    a, o, s = run(m, commands=False)
    assert not any(d[0] == "click" for d in s.did) and "terminal window" in m.prompts[1]
    a, o, s = run(go())                                   # commands allowed: as before
    assert any(d[0] == "click" for d in s.did)


def test_an_update_knows_which_packages_it_still_needs(tmp_path):
    from deskhand import update
    (tmp_path / "start-windows.bat").write_text("@echo off\nvenv\\Scripts\\python -m pip install --quiet --disable-pip-version-check "
                                                "pillow requests surely-not-installed-xyz || goto failed\n")
    assert update.needed(tmp_path) == ["surely-not-installed-xyz"]          # flags are not package names; what is there is not asked for
    assert update.needed(tmp_path / "nowhere") == []


def test_the_line_break_sign_of_the_list_is_typed_as_a_line_break():
    m = Model(many({"action": "type", "text": "apples ⏎ pears ⏎ plums"}), many({"action": "done", "text": "ok"}))
    a, o, s = run(m, screen=ListedScreen(controls4()))
    assert ("type", "apples\npears\nplums") in s.did


def test_keys_do_not_go_to_another_window_than_the_one_shown():
    class Two(Listed):
        windows = [{"id": 7}, {"id": 9}]
        now = 9
        def look(self): return {**super().look(), "win": 7}
        def keyboard(self): return {"title": "Budget.ods", "terminal": False, "own": False, "win": self.now}
    typing = lambda: Model(many({"action": "type", "text": "hello"}), many({"action": "done", "text": "ok"}))
    m = typing()
    a, o, s = run(m, screen=ListedScreen(Two(controls4().items)))
    assert s.did == [] and "another window" in m.prompts[1] and "Budget.ods" in m.prompts[1]        # the owner's other window: nothing typed
    same = Two(controls4().items); same.now = 7
    a, o, s = run(typing(), screen=ListedScreen(same))
    assert ("type", "hello") in s.did                                                              # the window that was shown: typed
    new = Two(controls4().items); new.now = 12
    a, o, s = run(typing(), screen=ListedScreen(new))
    assert ("type", "hello") in s.did                                                              # a dialog the turn itself opened: typed


def test_a_slider_is_set_to_its_number_through_the_list():
    c = Listed([{"id": 1, "kind": "slider", "name": "Volume", "value": "20", "flags": [], "box": [100, 100, 300, 20]},
                {"id": 2, "kind": "button", "name": "OK", "value": "", "flags": [], "box": [100, 200, 40, 20]}])
    m = Model(many({"action": "fill", "id": 1, "text": "70"}, {"action": "click", "target": "OK", "id": 2}), many({"action": "done", "text": "ok"}))
    a, o, s = run(m, screen=ListedScreen(c))
    assert ("set", 1, "70") in c.did and not any(d[0] in ("type", "key") for d in s.did)        # no click on it, no keys


def test_a_picture_is_cut_to_full_hd(monkeypatch):
    import base64, io
    from deskhand import images
    from PIL import Image
    class R:
        status_code = 200
        def __init__(self, size):
            buf = io.BytesIO(); Image.new("RGB", size, (10, 120, 200)).save(buf, "PNG")
            self.content = json.dumps({"data": [{"b64_json": base64.b64encode(buf.getvalue()).decode()}]}).encode()
    sent = []
    monkeypatch.setattr(images.requests, "post", lambda url, json=None, timeout=None: (sent.append(json), R(tuple(map(int, json["size"].split("x")))))[1])
    for shape, want in (("wide", (1920, 1080)), ("tall", (1080, 1920)), ("square", (1080, 1080)), ("", (1920, 1080))):
        b64, about = images.make("http://x", "a blue wall", shape)
        assert Image.open(io.BytesIO(base64.b64decode(b64))).size == want and f"{want[0]} x {want[1]}" in about
    assert [s["size"] for s in sent] == ["1920x1088", "1088x1920", "1088x1088", "1920x1088"]


def test_a_model_is_called_by_the_name_of_its_file_not_its_slot():
    from deskhand.library import real_name
    assert real_name("/models/gguf/x/Qwen4-35B-A3B-Uncensored-AD-Q6_K-00001-of-00002.gguf") == "Qwen4 35B A3B Uncensored"
    assert real_name("C:\\m\\gemma-3-27b-it-Q4_K_M.gguf") == "gemma 3 27b it" and real_name("/x/phi-4.gguf") == "phi 4"


def test_the_gate_lets_the_web_out_and_nothing_local(tmp_path, monkeypatch):
    import socket, threading
    from deskhand import box
    real = socket.getaddrinfo
    # which names count as the open internet
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: [(2, 1, 6, "", ({"good.example": "93.184.216.34", "home.example": "192.168.1.1",
        "ts.example": "100.101.222.91", "loop.example": "127.0.0.1", "mixed.example": "93.184.216.34"}.get(host, host), 0))]
        + ([(2, 1, 6, "", ("10.0.0.5", 0))] if host == "mixed.example" else []))
    assert box.public("good.example") == ["93.184.216.34"]
    for bad in ("home.example", "ts.example", "loop.example", "mixed.example", "172.22.0.1", "0.0.0.0", "169.254.1.1"):
        assert box.public(bad) == [], bad
    monkeypatch.setattr(socket, "getaddrinfo", real)
    # the gate itself: a stand-in web server for "the internet", reached only by a name that counts as public
    web = socket.socket(); web.bind(("127.0.0.1", 0)); web.listen(8)
    def serve():
        while True:
            try: c, _ = web.accept()
            except OSError: return
            c.recv(4096); c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nhi"); c.close()
    threading.Thread(target=serve, daemon=True).start()
    monkeypatch.setattr(box, "PORTS", {80, 443, web.getsockname()[1]})
    monkeypatch.setattr(box, "public", lambda host: ["127.0.0.1"] if host == "good.example" else [])
    on = {"yes": True}
    g = box.Gate(tmp_path / "run" / "proxy.sock", lambda: on["yes"]); g.open()
    def ask(line, wait=3):
        c = socket.socket(socket.AF_UNIX); c.settimeout(wait); c.connect(str(g.path)); c.sendall(line.encode() + b"\r\nHost: x\r\n\r\n")
        try: return c.recv(4096).decode("latin-1")
        except OSError: return ""
        finally: c.close()
    port = web.getsockname()[1]
    assert "200 OK" in ask(f"GET http://good.example:{port}/x HTTP/1.1") and ask(f"GET http://good.example:{port}/x HTTP/1.1").endswith("hi")
    assert " 403 " in ask(f"GET http://home.example:{port}/ HTTP/1.1")                    # a private address
    assert " 403 " in ask("CONNECT good.example:22 HTTP/1.1")                             # not a web port
    assert " 400 " in ask("GET /etc/passwd HTTP/1.1")                                      # not a web address at all
    on["yes"] = False
    assert " 403 " in ask(f"GET http://good.example:{port}/x HTTP/1.1")                    # the owner switched the internet off
    on["yes"] = True
    # one person cannot hold more than their share of connections, and the gate outlives the attempt
    held = []
    for _ in range(box.GATE_MOST):
        c = socket.socket(socket.AF_UNIX); c.connect(str(g.path)); held.append(c)
    time.sleep(0.3)
    assert " 429 " in ask(f"GET http://good.example:{port}/x HTTP/1.1")
    for c in held: c.close()
    time.sleep(0.5)
    assert "200 OK" in ask(f"GET http://good.example:{port}/x HTTP/1.1")
    g.close(); web.close()


def test_this_machines_own_public_address_is_not_the_open_internet(tmp_path, monkeypatch):
    import json, socket
    from deskhand import box
    monkeypatch.setenv("DESKHAND_HOME", str(tmp_path))
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: [(2, 1, 6, "", (
        {"home.dyn.example": "203.0.114.9", "other.example": "93.184.216.34"}.get(host, host), 0))])
    monkeypatch.setattr(box, "_own_tailscale", lambda out: out.update({"198.51.101.7", "100.101.222.91", "fd7a::1", "junk"}))
    monkeypatch.setattr(box, "_own_router", lambda out: out.add("198.51.101.8"))
    monkeypatch.setattr(box, "_own_cards", lambda out: out.update({"192.168.20.225", "8.8.4.4"}))
    (box.data_dir() / "engine.json").write_text(json.dumps({"own_addresses": ["home.dyn.example", 5, ""]}))
    monkeypatch.setattr(box, "_own", {"at": 0.0, "set": frozenset(), "busy": box.threading.Lock()})
    assert box.own() == {"198.51.101.7", "198.51.101.8", "8.8.4.4", "203.0.114.9"}      # public ones only
    for mine in ("198.51.101.7", "198.51.101.8", "8.8.4.4", "home.dyn.example"):
        assert box.public(mine) == [], mine
    assert box.public("other.example") == ["93.184.216.34"]
    # a way of asking that fails later does not open the address again
    monkeypatch.setattr(box, "_own_router", lambda out: None)
    box._own_look()
    assert "198.51.101.8" in box.own()


def test_a_persons_commands_take_turns_in_the_order_asked():
    import threading, time
    from deskhand import box
    line, order = box.Line(), []
    assert line.acquire() and not line.acquire(blocking=False)
    def want(n):
        if line.acquire(limit=5):
            order.append(n); time.sleep(0.02); line.release()
    ts = []
    for n in range(6):
        t = threading.Thread(target=want, args=(n,)); t.start(); ts.append(t); time.sleep(0.03)
    assert not line.acquire(stopped=lambda: True) and not line.acquire(limit=0.05)      # stop and time limit
    line.release()
    for t in ts:
        t.join(5)
    assert order == list(range(6))
    assert line.acquire(blocking=False) and not line.q


# ---- a command that stops to have something typed ---------------------------------------------
class Typist:
    """Stands for the owner at the box: gives the next answer, remembers the questions."""
    def __init__(self, *words): self.words, self.seen = list(words), []
    def __call__(self, question, secret):
        self.seen.append((question.rsplit("\n", 1)[-1], secret))
        return self.words.pop(0) if self.words else None


@linux
def test_a_command_gets_what_the_owner_types():
    never = lambda: False
    o = Typist("24680", "s3cret pass")
    out = shell.run("""python3 -c "
import getpass
c = input('Enter the code: ')
p = getpass.getpass('Password: ')
print('lengths', len(c), len(p)); print('you typed', c, 'and', p)" """, never, limit=20, ask=o)
    assert o.seen == [("Enter the code:", False), ("Password:", True)]
    assert "Exit code 0." in out and "lengths 5 11" in out
    assert "24680" not in out and "s3cret" not in out and "•••" in out        # a program that repeats it gives nothing away


@linux
def test_bash_asks_and_a_wrong_answer_is_asked_again():
    o = Typist("no", "yes")
    out = shell.run("while read -p 'Go on? ' a; do [ \"$a\" = yes ] && break; echo again; done; echo end", lambda: False, limit=20, ask=o)
    assert [q for q, _ in o.seen] == ["Go on?", "Go on?"] and out.endswith("end"), (o.seen, out)


@linux
def test_a_question_on_the_terminal_itself_is_seen_without_looking_into_the_program(monkeypatch):
    monkeypatch.setattr(shell.Terminal, "_reads", lambda s, session: False)   # as with sudo, which runs as someone else
    o = Typist("abcde")
    out = shell.run("printf '[sudo] password for me: ' > /dev/tty; stty -echo < /dev/tty; read a < /dev/tty; echo got ${#a}", lambda: False, limit=20, ask=o)
    assert o.seen == [("[sudo] password for me:", True)] and "got 5" in out


@linux
def test_closing_the_box_ends_the_command_and_waiting_does_not_count():
    t = time.time(); out = shell.run("read a; echo went on", lambda: False, limit=20, ask=Typist())
    assert "closed the box" in out and "went on" not in out and time.time() - t < 5
    def slow(q, s): time.sleep(1.5); return "x"
    assert "went on" in shell.run("read a; echo went on", lambda: False, limit=1, ask=slow)


@linux
def test_stop_while_the_box_is_open():
    stop = []
    def ask(q, s): stop.append(1); return None
    assert "Stopped by the user" in shell.run("read a; echo went on", lambda: bool(stop), limit=20, ask=ask)


@linux
def test_a_command_that_asks_nothing_is_as_before():
    o = Typist("x")
    assert shell.run("echo a; sleep .6; printf b; sleep 1.5; echo; exit 3", lambda: False, limit=20, ask=o) == "Exit code 3.\na\nb" and not o.seen
    t = time.time(); shell.run("sleep 30 & echo started", lambda: False, ask=o); assert time.time() - t < 3
    assert shell.run("cat", lambda: False) == "Exit code 0.\n(no output)"               # without asks nothing waits


@linux
def test_a_command_that_wanted_an_answer_says_how_to_ask():
    assert "asks set to true" in shell.run("python3 -c 'input()'", lambda: False)
    assert "asks set to true" not in shell.run("ls /nowhere", lambda: False)


def test_asks_is_a_yes_or_no_and_not_offered_in_a_container():
    from deskhand.tools import check, specs
    assert check("run_command", {"command": "x", "asks": "true"})["asks"] is True
    assert check("run_command", {"command": "x", "asks": "false"})["asks"] is False
    assert "asks" in str(specs(["run_command"])) and "asks" not in str(specs(["run_command"], typing=False))
