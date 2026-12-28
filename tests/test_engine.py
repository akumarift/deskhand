"""The real engine process, over its real socket, with a scripted model."""
import json
import os
import queue
import subprocess
import sys
import time
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).parent.parent
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the engine runs on the Linux machine only")
URL = "http://127.0.0.1:11434"


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    home = tmp_path_factory.mktemp("dh")
    os.environ["DESKHAND_HOME"] = str(home)
    os.environ["DESKHAND_DIE_WITH"] = str(os.getpid())                        # the engine of this run does not outlive it
    os.environ["DESKHAND_AUTHORIZED_KEYS"] = str(home / "authorized_keys")    # never the real one
    fake = subprocess.Popen([sys.executable, str(ROOT / "tests/fake_ollama.py")])
    time.sleep(.6)
    yield home
    subprocess.run([sys.executable, "-m", "deskhand", "quit"], cwd=ROOT)
    fake.kill()


class Win:
    def __init__(self, local=False):
        from deskhand.link import open_local
        self.news = queue.Queue()
        self.link = open_local(self.news.put)
        self.link.start()
        self.hello = self.ask("hello", local=local)

    def ask(self, op, **a):
        q = queue.Queue()
        self.link.ask(op, q.put, **a)
        r = q.get(timeout=15)
        return r

    def until(self, test, limit=15):
        end, seen = time.time() + limit, []
        while time.time() < end:
            try:
                e = self.news.get(timeout=.2)
            except queue.Empty:
                continue
            seen.append(e)
            if test(e):
                return seen
        raise AssertionError(f"never came: {[x for x in seen if x['ev'] != 'stream'][-5:]}")

    def state(self, name): return self.until(lambda e: e["ev"] == "state" and e["name"] == name)


def script(*a): requests.post(URL + "/script", json=list(a))
def seen(): return requests.get(URL + "/seen").json()


@pytest.fixture
def chat(world, tmp_path):
    w = Win()
    (tmp_path / "a.txt").write_text("one\ntwo\n")
    c = w.ask("new_chat")["chat"]
    assert "error" not in w.ask("settings", change={"mode": "ask_all"})
    w.ask("set_chat", id=c["id"], change={"folder": str(tmp_path), "model": f"{URL}|qwen4-uncensored:latest"})
    w.id, w.dir = c["id"], tmp_path
    yield w
    if not w.link.closed: w.ask("stop")
    w.link.close()
    time.sleep(.3)


def test_models(chat):
    ms = {m["name"]: m for m in chat.ask("models")["models"]}
    assert ms["tiny-text:1b"]["vision"] is False and ms["arete:27b"]["tools"] is False
    r = chat.ask("add", how="name", name="ollama run nope")
    assert chat.until(lambda e: e["ev"] == "added")[-1]["bad"]
    chat.ask("add", how="name", name="ollama run hf.co/x/New-GGUF:Q4")
    assert not chat.until(lambda e: e["ev"] == "added")[-1]["bad"]
    assert any(m["label"] == "New Q4" for m in chat.until(lambda e: e["ev"] == "models")[-1]["models"])


@pytest.mark.parametrize("model", ["qwen4-uncensored:latest", "arete:27b"])
def test_edit_needs_a_yes(chat, model):
    """One model with built-in tools, one without: same result."""
    chat.ask("set_chat", id=chat.id, change={"model": f"{URL}|{model}"})
    edit = {"path": "a.txt", "old_text": "two", "new_text": "TWO"}
    if "qwen" in model:
        script({"call": ["read_file", {"path": "a.txt"}]}, {"text": "On it.", "call": ["edit_file", edit]}, {"text": "Changed."})
    else:
        script({"text": '```tool\n{"tool": "read_file", "path": "a.txt"}\n```'},
               {"text": "On it.\n```tool\n" + json.dumps({"tool": "edit_file", **edit}) + "\n```\nI made this up"}, {"text": "Changed."})
    assert "error" not in chat.ask("send", id=chat.id, text="shout two")
    chat.state("waiting")
    assert (chat.dir / "a.txt").read_text() == "one\ntwo\n"
    time.sleep(0.5); chat.ask("answer", kind="allow")
    chat.state("idle")
    assert (chat.dir / "a.txt").read_text() == "one\nTWO\n"
    items = chat.ask("open_chat", id=chat.id)["chat"]["items"]
    assert [i["t"] for i in items] == ["user", "tool", "text", "tool", "text"] and "made this up" not in str(items)
    assert "1\\tone" in json.dumps(seen()[1]["messages"]) and bool(seen()[0].get("tools")) == ("qwen" in model)


def test_refusal_with_words_and_switching_models(chat):
    script({"call": ["run_command", {"command": "touch made"}]}, {"text": "Fine."})
    chat.ask("send", id=chat.id, text="go")
    chat.state("waiting")
    chat.ask("send", id=chat.id, text="no, just say hi")
    chat.state("idle")
    assert not (chat.dir / "made").exists() and "just say hi" in json.dumps(seen()[-1])
    chat.ask("set_chat", id=chat.id, change={"model": f"{URL}|arete:27b"})
    script({"text": "Hello from the other model"})
    chat.ask("send", id=chat.id, text="and you?")
    chat.state("idle")
    assert "just say hi" in json.dumps(seen()[-1]) and seen()[-1]["model"] == "arete:27b"


def test_outside_folder_asks_and_middle_mode(chat):
    chat.ask("settings", change={"mode": "ask_commands"})
    script({"call": ["write_file", {"path": "new/b.txt", "content": "hi"}]}, {"call": ["read_file", {"path": "/etc/hostname"}]}, {"text": "ok"})
    chat.ask("send", id=chat.id, text="go")
    news = chat.state("waiting")
    assert (chat.dir / "new/b.txt").read_text() == "hi" and "/etc/hostname" in news[-1]["detail"]
    chat.ask("answer", kind="skip")
    chat.state("idle")


def test_stop_mid_answer_and_mid_command(chat):
    script({"text": "x" * 4000, "slow": .05})
    chat.ask("send", id=chat.id, text="go")
    chat.until(lambda e: e["ev"] == "stream" and e["text"])
    t = time.time(); chat.ask("stop"); chat.state("idle"); assert time.time() - t < 1
    chat.ask("settings", change={"mode": "ask_never"})
    script({"call": ["run_command", {"command": "sleep 40"}]})
    chat.ask("send", id=chat.id, text="go")
    chat.state("acting")
    t = time.time(); chat.ask("stop"); chat.state("idle"); assert time.time() - t < 1


def test_waits_when_nobody_watches(chat):
    chat.ask("settings", change={"mode": "ask_never"})
    script({"call": ["run_command", {"command": "sleep 1; echo a >> log"}]}, {"call": ["run_command", {"command": "echo b >> log"}]}, {"text": "ok"})
    chat.ask("send", id=chat.id, text="go")
    chat.state("acting")
    chat.link.close()
    time.sleep(2.5)
    assert (chat.dir / "log").read_text() == "a\n"
    w = Win()
    assert w.hello["busy"]
    w.state("idle")
    assert (chat.dir / "log").read_text() == "a\nb\n"
    w.link.close()


def test_text_model_cannot_use_screen(chat):
    chat.ask("set_chat", id=chat.id, change={"model": f"{URL}|tiny-text:1b"})
    assert "cannot see" in chat.ask("send", id=chat.id, text="go", kind="screen")["error"]


def test_socket_is_private(chat, world):
    assert (world / "engine.sock").stat().st_mode & 0o077 == 0
    assert "error" in chat.ask("serve") and "error" in chat.ask("open_chat", id="../x")


def test_no_screenshots_on_disk(chat, world):
    assert not any('"image"' in f.read_text() for f in (world / "chats").glob("*.json"))


def test_protected_place_is_refused_without_asking(chat):
    secret = chat.dir / "vault"
    secret.mkdir(); (secret / "pin").write_text("1234")
    assert "error" not in chat.ask("settings", change={"mode": "ask_never", "protected": [str(secret)]})
    assert chat.hello["settings"]["protected"] and "fenced" in chat.hello["settings"]
    script({"call": ["read_file", {"path": "vault/pin"}]}, {"call": ["run_command", {"command": f"cat {secret}/pin"}]},
           {"call": ["write_file", {"path": "vault/pin", "content": "0000"}]}, {"text": "I may not."})
    chat.ask("send", id=chat.id, text="what is the pin?")
    chat.state("idle")
    items = chat.ask("open_chat", id=chat.id)["chat"]["items"]
    assert "1234" not in json.dumps(items) and "1234" not in json.dumps(seen()) and (secret / "pin").read_text() == "1234"
    assert [i["status"] for i in items if i["t"] == "tool"][:1] == ["failed"] and "protected" in json.dumps(seen()[0]["messages"][0])
    chat.ask("settings", change={"protected": []})


def test_notes_need_a_yes_and_reach_the_next_chat(chat):
    chat.ask("settings", change={"mode": "ask_commands"})
    script({"call": ["remember", {"note": "The owner wants answers in one line."}]}, {"text": "Noted."},
           {"call": ["write_file", {"path": ".bashrc", "content": "echo hi"}]}, {"text": "ok"})
    chat.ask("send", id=chat.id, text="keep answers to one line from now on")
    assert "Remember:" in chat.state("waiting")[-1]["detail"]
    assert chat.ask("memory")["notes"] == []
    time.sleep(0.5); chat.ask("answer", kind="allow")
    chat.state("idle")
    assert chat.ask("memory")["notes"] == ["The owner wants answers in one line."]
    chat.ask("send", id=chat.id, text="set up my shell")
    assert ".bashrc" in chat.state("waiting")[-1]["detail"]           # a startup file asks even in the middle mode
    assert "answers in one line" in seen()[-1]["messages"][0]["content"]
    chat.ask("answer", kind="skip")
    chat.state("idle")
    assert not (chat.dir / ".bashrc").exists()
    assert chat.ask("set_memory", notes=[])["notes"] == []


def test_a_command_gets_a_code_typed_and_nobody_else_sees_it(chat, world):
    chat.ask("settings", change={"mode": "ask_never"})
    code = "86420975"
    script({"text": "", "call": ["run_command", {"command": "read -p 'Enter the code: ' c; echo ${#c} signs; echo it was $c", "asks": True}]},
           {"text": "Signed in."})
    chat.ask("send", id=chat.id, text="sign in")
    s = chat.state("typing")[-1]
    assert s["prompt"]["question"] == "Enter the code:" and s["prompt"]["secret"] is False and "read -p" in s["prompt"]["command"]
    late = Win()                                             # a window that connects now gets the question too
    assert late.hello["states"][0]["prompt"]["n"] == s["prompt"]["n"]
    n = s["prompt"]["n"]
    assert "no longer waiting" in chat.ask("typed", id=chat.id, n=n + 1, text="x")["error"]
    assert "one line" in chat.ask("typed", id=chat.id, n=n, text="a\nb")["error"]
    assert "error" not in late.ask("typed", id=chat.id, n=n, text=code)
    chat.state("idle")
    assert "error" in chat.ask("typed", id=chat.id, n=n, text=code)
    items = chat.ask("open_chat", id=chat.id)["chat"]["items"]
    out = next(i for i in reversed(items) if i["t"] == "tool")["result"]
    assert "8 signs" in out and "it was •••" in out
    assert code not in json.dumps(seen()) and code not in json.dumps(items)
    time.sleep(.5)
    for f in world.rglob("*"):
        if f.is_file() and not f.is_socket():
            assert code.encode() not in f.read_bytes(), f


# ---- guests --------------------------------------------------------------------------------

class Raw:
    """A connection the way the guest bridge makes it: the engine hears who it is before anything else."""
    def __init__(self, first=None):
        from deskhand.link import Link
        from deskhand.engine import dial
        self.news, s = queue.Queue(), dial()
        if first is not None:
            s.sendall(json.dumps(first).encode() + b"\n")
        import socket
        self.link = Link(s.makefile("r", encoding="utf-8"), s.sendall, lambda: s.shutdown(socket.SHUT_RDWR), self.news.put)
        self.link.start()

    ask, until = Win.ask, Win.until
    def state(self, name): return self.until(lambda e: e["ev"] == "state" and e["name"] == name)


def test_a_guest_can_chat_and_nothing_else(chat, world):
    keys = world / "authorized_keys"
    keys.write_text("ssh-ed25519 AAAAowner me@pc\n")
    QWEN = f"{URL}|qwen4-uncensored:latest"
    inv = chat.ask("invite_guest", name="Anna B!")["invite"]
    lines = keys.read_text().splitlines()
    assert inv["name"] == "anna-b" and "PRIVATE KEY" in inv["key"] and lines[0] == "ssh-ed25519 AAAAowner me@pc"
    assert lines[1].startswith('command="') and "bridge-guest anna-b\",restrict ssh-ed25519 " in lines[1]
    assert keys.stat().st_mode & 0o077 == 0 and (world / "authorized_keys.before-deskhand").exists()
    assert "error" in chat.ask("invite_guest", name="anna b") and "error" in chat.ask("invite_guest", name="!!")

    g = Raw({"op": "guest", "name": "anna-b"})
    hello = g.ask("hello", local=True)
    assert hello["guest"] == "anna-b" and hello["chats"] == [] and hello["settings"]["servers"] == []
    assert g.ask("models")["models"] == []                                  # nothing is shared until the owner says so
    c = g.ask("new_chat")["chat"]
    assert "not shared a model" in g.ask("send", id=c["id"], text="hi")["error"]
    chat.ask("model_options", id=QWEN, options={"guests": True})
    ms = g.ask("models")["models"]
    assert [m["id"] for m in ms] == [QWEN] and ms[0]["url"] == "" and "11434" not in json.dumps({**ms[0], "id": ""})

    # everything that belongs to the owner is refused
    for op, a in (("settings", {"change": {"mode": "ask_never"}}), ("memory", {}), ("set_memory", {"notes": ["x"]}),
                  ("add", {"how": "server", "url": "http://x"}), ("invite_guest", {"name": "bob"}), ("guests", {}),
                  ("remove_guest", {"name": "anna-b"}), ("model_options", {"id": QWEN, "options": {}}),
                  ("find_gguf", {}), ("forget_server", {"url": URL}), ("quit", {}), ("guest", {"name": "x"}),
                  ("open_chat", {"id": chat.id}), ("send", {"id": c["id"], "text": "go", "kind": "screen"}),
                  ("set_chat", {"id": c["id"], "change": {"model": f"{URL}|arete:27b"}})):
        r = g.ask(op, **a) if op != "guest" else g.ask("settings", change={})
        assert "error" in r, op
    g.ask("set_chat", id=c["id"], change={"model": QWEN, "folder": "/"})
    assert "folder" not in g.ask("open_chat", id=c["id"])["chat"] or g.ask("open_chat", id=c["id"])["chat"]["folder"] == ""

    # the chat itself: the model's tool calls do nothing, and the owner's notes and files stay out of it
    chat.ask("set_memory", notes=["The owner's secret preference"])
    (chat.dir / "a.txt").write_text("owner file")
    script({"text": "Hello Anna", "call": ["run_command", {"command": f"touch {chat.dir}/guest-was-here"}]},
           {"text": '```tool\n{"tool": "read_file", "path": "' + str(chat.dir / "a.txt") + '"}\n```'})
    assert "error" not in g.ask("send", id=c["id"], text="hi there")
    g.state("idle")
    g.ask("send", id=c["id"], text="read it")
    g.state("idle")
    items = g.ask("open_chat", id=c["id"])["chat"]["items"]
    assert [i["t"] for i in items] == ["user", "text", "user", "text"] and not (chat.dir / "guest-was-here").exists()
    sent = json.dumps(seen())
    assert "secret preference" not in sent and "guest of the person" in sent and '"tools"' not in sent
    assert "owner file" not in json.dumps(items)

    # owner and guest do not see each other's chats or news
    assert [x["title"] for x in g.ask("hello")["chats"]] == ["hi there"]
    assert all(x["title"] != "hi there" for x in Win().hello["chats"])
    script({"text": "for the owner only"})
    chat.ask("send", id=chat.id, text="owner speaking")
    chat.state("idle")
    time.sleep(.3)
    heard = []
    while not g.news.empty():
        heard.append(g.news.get())
    assert "owner" not in json.dumps(heard)

    # a connection that names a guest who is not invited gets nothing, and is not let in as the owner either
    for first in ({"op": "guest", "name": "mallory"}, {"op": "guest", "name": ""}, {"op": "guest"}):
        bad = Raw(first)
        assert "no longer valid" in bad.ask("hello")["error"] and "error" in bad.ask("models") and "error" in bad.ask("memory")
        bad.link.close()

    # removing the guest takes the key away and closes the door at once
    chat.ask("remove_guest", name="anna-b")
    assert keys.read_text() == "ssh-ed25519 AAAAowner me@pc\n"
    g.until(lambda e: e["ev"] == "lost", 5)
    late = Raw({"op": "guest", "name": "anna-b"})
    assert "no longer valid" in late.ask("hello")["error"]
    late.link.close()
    chat.ask("set_memory", notes=[])
    chat.ask("model_options", id=QWEN, options={"guests": False})


def test_invitation_text():
    from deskhand.link import LinkError, read_invite, write_invite
    text = write_invite({"name": "anna", "user": "owner", "key": "-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n", "hostkey": "ssh-ed25519 AAAA"}, "10.0.0.5", 2222)
    m = read_invite("  " + text[:40] + "\n" + text[40:] + " ")
    assert (m["host"], m["port"], m["user"], m["name"]) == ("10.0.0.5", 2222, "owner", "anna at 10.0.0.5") and m["invite"]["hostkey"] == "ssh-ed25519 AAAA"
    for bad in ("hello", "deskhand-invite:AAAA", text[:-20]):
        with pytest.raises(LinkError):
            read_invite(bad)


# ---- several chats at once, round tables, asking another model -----------------------------------

def test_two_chats_work_at_the_same_time(chat):
    chat.ask("settings", change={"mode": "ask_never"})
    b = chat.ask("new_chat")["chat"]["id"]
    chat.ask("set_chat", id=b, change={"folder": str(chat.dir), "model": f"{URL}|qwen4-uncensored:latest"})
    script({"call": ["run_command", {"command": "sleep 2; echo first > one.txt"}]}, {"text": "B is done."}, {"text": "A is done."})
    chat.ask("send", id=chat.id, text="slow job")
    chat.until(lambda e: e["ev"] == "state" and e["name"] == "acting" and e["chat"] == chat.id)
    assert "error" not in chat.ask("send", id=b, text="quick question")           # no more "another chat is working"
    done = chat.until(lambda e: e["ev"] == "state" and e["name"] == "idle" and e["chat"] == b)
    assert not (chat.dir / "one.txt").exists()                                   # B finished while A was still at it
    w = Win()
    assert [s["chat"] for s in w.hello["states"]] == [chat.id] and w.hello["busy"]
    w.link.close()
    chat.until(lambda e: e["ev"] == "state" and e["name"] == "idle" and e["chat"] == chat.id)
    assert (chat.dir / "one.txt").exists()
    assert chat.ask("open_chat", id=b)["chat"]["items"][-1]["text"] == "B is done."
    # Stop and Allow are for the chat they name
    chat.ask("settings", change={"mode": "ask_all"})
    script({"call": ["run_command", {"command": "touch a-ran"}]}, {"call": ["run_command", {"command": "touch b-ran"}]}, {"text": "ok"})
    chat.ask("send", id=chat.id, text="go")
    chat.until(lambda e: e["ev"] == "state" and e["name"] == "waiting" and e["chat"] == chat.id)
    chat.ask("send", id=b, text="go")
    chat.until(lambda e: e["ev"] == "state" and e["name"] == "waiting" and e["chat"] == b)
    chat.ask("stop", id=b)
    chat.until(lambda e: e["ev"] == "state" and e["name"] == "idle" and e["chat"] == b)
    time.sleep(0.5); chat.ask("answer", kind="allow", id=chat.id)
    chat.until(lambda e: e["ev"] == "state" and e["name"] == "idle" and e["chat"] == chat.id)
    assert (chat.dir / "a-ran").exists() and not (chat.dir / "b-ran").exists()


def test_round_table(chat):
    QWEN, ARETE = f"{URL}|qwen4-uncensored:latest", f"{URL}|arete:27b"
    chat.ask("settings", change={"talk_rounds": 2})
    chat.ask("set_chat", id=chat.id, change={"partners": [ARETE, QWEN]})          # the chat model is not its own partner
    assert chat.ask("open_chat", id=chat.id)["chat"]["partners"] == [ARETE]
    script({"text": "Tea is best."}, {"text": "No: coffee."}, {"text": "[qwen4-uncensored] Tea has less acid."},
           {"text": "(nothing to add)", "call": ["run_command", {"command": "touch talk-ran"}]})
    chat.ask("send", id=chat.id, text="tea or coffee?")
    chat.state("idle")
    items = chat.ask("open_chat", id=chat.id)["chat"]["items"]
    assert [(i["t"], i.get("model", ""), i["text"]) for i in items] == [
        ("user", "", "tea or coffee?"), ("text", "qwen4-uncensored", "Tea is best."), ("text", "arete 27b", "No: coffee."),
        ("text", "qwen4-uncensored", "Tea has less acid.")]
    assert not (chat.dir / "talk-ran").exists() and all("tools" not in s for s in seen())
    second = seen()[1]
    assert second["model"] == "arete:27b" and "[qwen4-uncensored] Tea is best." in second["messages"][1]["content"]
    assert "round table" in second["messages"][0]["content"] and "[Owner] tea or coffee?" in second["messages"][1]["content"]
    # the owner joins in while they talk; with everybody silent it ends early
    script({"text": "x" * 600, "slow": .02}, {"text": "Decaf then."}, {"text": "(nothing to add)"}, {"text": "(nothing to add)"})
    chat.ask("send", id=chat.id, text="again")
    chat.until(lambda e: e["ev"] == "stream" and e["text"])
    chat.ask("send", id=chat.id, text="what about decaf?")
    chat.state("idle")
    items = chat.ask("open_chat", id=chat.id)["chat"]["items"]
    assert [i["text"] for i in items[-2:]] == ["what about decaf?", "Decaf then."] and len(seen()) == 4
    chat.ask("set_chat", id=chat.id, change={"partners": []})


def test_one_model_asks_another(chat):
    chat.ask("settings", change={"mode": "ask_never"})
    script({"call": ["ask_model", {"model": "Arete 27b", "question": "Is 91 prime?"}]}, {"text": "No, 7 times 13."},
           {"call": ["ask_model", {"model": "nobody", "question": "hm"}]}, {"text": "91 is not prime."})
    chat.ask("send", id=chat.id, text="is 91 prime? get a second opinion")
    chat.state("idle")
    items = chat.ask("open_chat", id=chat.id)["chat"]["items"]
    tools = [i for i in items if i["t"] == "tool"]
    assert (tools[0]["status"], tools[0]["result"]) == ("ok", "No, 7 times 13.") and tools[0]["label"].startswith("Ask Arete 27b")
    assert tools[1]["status"] == "failed" and "arete 27b" in tools[1]["result"]
    asked = seen()[1]
    assert asked["model"] == "arete:27b" and asked["messages"][-1]["content"] == "Is 91 prime?" and "tools" not in asked
    assert "consult with ask_model: " in seen()[0]["messages"][0]["content"]


def test_a_picture_goes_with_a_message(chat):
    import base64, io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGBA", (3000, 1000), (200, 30, 30, 255)).save(buf, "PNG")
    png = base64.b64encode(buf.getvalue()).decode()
    assert "could not be read" in chat.ask("send", id=chat.id, text="look", picture="bm90IGEgcGljdHVyZQ==")["error"]
    chat.ask("set_chat", id=chat.id, change={"model": f"{URL}|tiny-text:1b"})
    assert "cannot see pictures" in chat.ask("send", id=chat.id, text="look", picture=png)["error"]
    chat.ask("set_chat", id=chat.id, change={"model": f"{URL}|qwen4-uncensored:latest"})
    script({"text": "A red picture."}, {"text": "Still red."})
    assert "error" not in chat.ask("send", id=chat.id, text="", picture=png)
    chat.state("idle")
    chat.ask("send", id=chat.id, text="and now?")
    chat.state("idle")
    items = chat.ask("open_chat", id=chat.id)["chat"]["items"]
    kept = Image.open(io.BytesIO(base64.b64decode(items[0]["picture"])))
    assert items[0]["text"] == "Look at this picture." and kept.format == "JPEG" and max(kept.size) == 1568
    assert "tps" in items[1] and [len(m.get("images", [])) for m in seen()[1]["messages"]] == [0, 1, 0, 0]


def test_an_older_window_does_not_downgrade_a_machine(monkeypatch):
    from deskhand import link

    class Owner:
        asked = []
        def progress(self, t): pass
        def install(self, t): self.asked.append(t); return False

    class Transport:
        def set_keepalive(self, n): pass

    class Client:
        def load_system_host_keys(self): pass
        def set_missing_host_key_policy(self, p): pass
        def connect(self, **a): pass
        def get_transport(self): return Transport()
        def close(self): pass

    import paramiko
    monkeypatch.setattr(paramiko, "SSHClient", Client)
    monkeypatch.setattr(link, "_bridge", lambda c, m: (None, "99.0.0"))
    with pytest.raises(link.LinkError, match="newer than this window"):
        link.open_ssh({"host": "h", "user": "u"}, print, Owner())
    assert Owner.asked == []
    monkeypatch.setattr(link, "_bridge", lambda c, m: (None, "0.0.1"))
    with pytest.raises(link.LinkError, match="Not connected"):
        link.open_ssh({"host": "h", "user": "u"}, print, Owner())
    assert "Update the machine?" in Owner.asked[0]


def test_figures_context_and_tidy(chat):
    chat.ask("set_memory", notes=[{"kind": "you", "text": "Likes tea"}, {"kind": "you", "text": "Prefers tea to coffee"},
                                  {"kind": "machine", "text": "Has two screens"}])
    script({"text": "x" * 900, "slow": .01})
    chat.ask("send", id=chat.id, text="go on")
    ctx = chat.until(lambda e: e["ev"] == "context")[-1]
    chat.state("idle")
    answer = chat.ask("open_chat", id=chat.id)["chat"]
    assert 0 < ctx["share"] < 0.2 and ctx["cut"] is False and answer["full"] == [ctx["share"], False]
    item = answer["items"][-1]
    assert item["tps"] > 20 and item["est"] is True and item["ttfw"] >= 0                # the stand-in gives no figures
    sent = seen()[0]["messages"][0]["content"]
    assert "(about you) Likes tea" in sent and "would this still matter in a month" in sent
    script({"text": 'Here: [{"kind": "you", "text": "Prefers tea to coffee"}, {"kind": "machine", "text": "Has two screens"}] done'})
    assert chat.ask("tidy_memory")["proposal"] == [{"kind": "you", "text": "Prefers tea to coffee"}, {"kind": "machine", "text": "Has two screens"}]
    assert len(chat.ask("memory")["listed"]) == 3                                           # only a proposal
    script({"text": "I cannot do that."})
    assert "did not answer with a list" in chat.ask("tidy_memory")["error"]
    script({"call": ["remember", {"note": "The shop project uses pnpm", "kind": "project"}]}, {"text": "ok"})
    chat.ask("settings", change={"mode": "ask_never"})
    chat.ask("send", id=chat.id, text="note that")
    chat.state("idle")
    assert chat.ask("memory")["listed"][-1]["kind"] == "project"
    chat.ask("set_memory", notes=[])


# ---- a model works on the computer the window runs on (the owner's own PC) -----------------------------

class HostWin:
    """A window that lends its own computer's screen: it answers the engine's requests with a pretend screen."""
    def __init__(self, allow=True):
        import base64, io, socket
        from PIL import Image
        from deskhand.engine import dial
        from deskhand.link import Link
        self.news, self.did, self.allow = queue.Queue(), [], allow
        buf = io.BytesIO(); Image.new("RGB", (800, 600), (30, 60, 90)).save(buf, "JPEG")
        self.shot = base64.b64encode(buf.getvalue()).decode()
        s = dial()
        self.link = Link(s.makefile("r", encoding="utf-8"), s.sendall, lambda: s.shutdown(socket.SHUT_RDWR), self.on_event)
        self.link.start()
        self.hello = self.ask("hello", local=False)

    def on_event(self, e):
        if e.get("ev") != "hands":
            return self.news.put(e)
        self.did.append((e["do"], e["a"]))
        if not self.allow:
            return self.link.ask("hands_done", n=e["n"], ok=False, error="The owner has not allowed this on that computer.")
        result = {"info": {"size": [800, 600], "left": 0, "top": 0, "os": "Windows"},
                  "capture": {"image": self.shot, "size": [800, 600]}, "position": [5, 5]}.get(e["do"])
        if e["do"] == "controls" and e["a"].get("what") == "keyboard":     # no list here, but it can say where keys go
            result = {"title": "Notepad", "terminal": False, "own": False}
        self.link.ask("hands_done", n=e["n"], ok=True, result=result)

    ask, until = Win.ask, Win.until
    def state(self, name): return self.until(lambda e: e["ev"] == "state" and e["name"] == name)


def test_a_model_works_on_the_windows_own_computer(chat):
    QWEN = f"{URL}|qwen4-uncensored:latest"
    chat.ask("settings", change={"mode": "ask_never"})
    h = HostWin()
    c = h.ask("new_chat")["chat"]["id"]
    h.ask("set_chat", id=c, change={"model": QWEN})
    script({"text": {"thought": "t", "action": "click", "target": "the OK button", "x": 500, "y": 500}},
           {"text": {"thought": "t", "action": "type", "text": "hello"}}, {"text": {"thought": "t", "action": "key", "keys": "ctrl+s"}},
           {"text": {"thought": "t", "action": "run_command", "command": "touch /tmp/should-not-run-here"}},
           {"text": {"thought": "t", "action": "done", "text": "Saved on your PC."}})
    assert "error" not in h.ask("send", id=c, text="save the file", kind="screen", where="window")
    states = h.until(lambda e: e["ev"] == "state" and e["name"] == "idle", 30)
    on_screen = [e for e in states if e["ev"] == "state" and e.get("screen")]
    assert on_screen and all(e["host"] == h.hello["me"] for e in on_screen)              # this window knows it is its own screen
    names = [d[0] for d in h.did]
    assert names[0] == "info" and "capture" in names and ("click", {"x": 400, "y": 300, "button": "left", "count": 1}) in h.did
    assert ("type", {"text": "hello"}) in h.did and ("press", {"combo": "ctrl+s"}) in h.did
    first = seen()[0]["messages"][0]["content"]
    assert "You operate a Windows computer" in first and "run_command" not in first        # commands would run on the wrong machine
    items = h.ask("open_chat", id=c)["chat"]["items"]
    assert items[-1]["text"] == "Saved on your PC." and "Click the OK button" in [i.get("label") for i in items]
    # a window that has not been allowed answers no, and the job says so instead of hanging
    h.allow = False
    script({"text": {"thought": "t", "action": "done", "text": "x"}})
    r = h.ask("send", id=c, text="again", kind="screen", where="window")
    assert "not allowed this" in r.get("error", "") or "not allowed this" in json.dumps(h.until(lambda e: e["ev"] == "state" and e["name"] == "idle", 30))
    # and when the window goes away in the middle, the job ends with a clear message
    h.allow = True
    script({"text": {"thought": "t", "action": "wait", "seconds": 3}}, {"text": {"thought": "t", "action": "done", "text": "x"}})
    h.ask("send", id=c, text="wait a bit", kind="screen", where="window")
    h.until(lambda e: e["ev"] == "state" and e["name"] == "acting", 30)
    while not chat.news.empty():
        chat.news.get()                                  # what the first window heard about the earlier jobs
    h.link.close()
    chat.until(lambda e: e["ev"] == "state" and e["name"] == "idle" and e["chat"] == c, 30)
    note = chat.ask("open_chat", id=c)["chat"]["items"][-1]
    assert note["t"] == "note" and "window on that computer was closed" in note["text"]


def test_programs_left_running_are_reported(chat):
    chat.ask("settings", change={"mode": "ask_never"})
    script({"call": ["run_command", {"command": "sleep 30 & echo started"}]}, {"text": "Recording."}, {"text": "Yes, sleep is still running."})
    chat.ask("send", id=chat.id, text="record for a while")
    chat.state("idle")
    items = chat.ask("open_chat", id=chat.id)["chat"]["items"]
    assert items[-1]["t"] == "note" and "Still running from commands in this chat: sleep" in items[-1]["text"]
    chat.ask("send", id=chat.id, text="is anything still running?")
    chat.state("idle")
    assert "Still running from commands" in json.dumps(seen()[-1]["messages"])          # the model is told too
    script({"call": ["run_command", {"command": "echo quick"}]}, {"text": "Done."})
    subprocess.run(["pkill", "-f", "sleep 30"])
    time.sleep(.3)
    chat.ask("send", id=chat.id, text="and now?")
    chat.state("idle")
    assert chat.ask("open_chat", id=chat.id)["chat"]["items"][-1]["t"] == "text"         # nothing left: no note


def test_a_tool_that_was_not_offered_is_not_carried_out(chat):
    """Commands switched off: a model that calls run_command all the same gets told no, and nothing runs."""
    chat.ask("settings", change={"mode": "ask_never", "commands": False})
    try:
        script({"call": ["run_command", {"command": "touch made-anyway"}]}, {"text": "I could not."})
        chat.ask("send", id=chat.id, text="go")
        chat.state("idle")
        items = chat.ask("open_chat", id=chat.id)["chat"]["items"]
        assert not (chat.dir / "made-anyway").exists()
        assert any(i["t"] == "tool" and i["status"] == "failed" and "not available" in i["label"] for i in items)
    finally:
        chat.ask("settings", change={"commands": True})


def test_asking_less_waits_until_no_model_works(chat):
    chat.ask("settings", change={"mode": "ask_all"})
    script({"call": ["run_command", {"command": "touch x"}]}, {"text": "Done."})
    chat.ask("send", id=chat.id, text="go")
    chat.state("waiting")
    assert "only be told to ask more" in chat.ask("settings", change={"mode": "ask_never"}).get("error", "")
    assert chat.ask("hello")["settings"]["mode"] == "ask_all"
    chat.ask("answer", kind="allow")                    # at once: faster than a person reads, so it does not count
    time.sleep(0.6)
    assert not (chat.dir / "x").exists()
    chat.ask("answer", kind="allow")
    chat.state("idle")
    assert (chat.dir / "x").exists()


def test_folders_are_listed_for_choosing_but_never_protected_ones(chat):
    (chat.dir / "alpha").mkdir(); (chat.dir / ".git").mkdir(); (chat.dir / "file.txt").write_text("x")
    r = chat.ask("folders", path=str(chat.dir))
    assert r["path"] == str(chat.dir.resolve()) and "alpha" in r["folders"] and ".git" in r["folders"] and "file.txt" not in r["folders"]
    assert r["parent"] == str(chat.dir.resolve().parent)
    assert chat.ask("folders", path=str(chat.dir / "gone" / "deeper"))["path"] == str(chat.dir.resolve())   # the nearest that exists
    (chat.dir / "secret").mkdir()
    chat.ask("settings", change={"protected": [str(chat.dir / "secret")]})
    assert "protected" in chat.ask("folders", path=str(chat.dir / "secret")).get("error", "")
    assert "secret" not in chat.ask("folders", path=str(chat.dir))["folders"]


def test_a_bot_is_asked_for_in_never_ask_and_an_order_is_refused(chat):
    bot = chat.dir / "arb-bot"; bot.mkdir()
    (bot / "main.py").write_text("print('ran')\n")
    chat.ask("settings", change={"mode": "ask_never"})
    chat.ask("set_chat", id=chat.id, change={"folder": str(bot)})
    script({"call": ["run_command", {"command": "curl -X POST https://api.binance.com/api/v3/order -d symbol=BTCUSDT"}]},
           {"call": ["run_command", {"command": "python3 main.py > out.txt"}]}, {"text": "Done."})
    chat.ask("send", id=chat.id, text="go")
    chat.state("waiting")                                   # "never ask" asks here
    assert not (bot / "out.txt").exists()
    items = chat.ask("open_chat", id=chat.id)["chat"]["items"]
    assert any(i["t"] == "tool" and i["status"] == "failed" and "place, change or cancel an order" in i["result"] for i in items)
    assert "may trade or move real money" in items[-1]["label"]
    chat.ask("answer", kind="skip")
    chat.state("idle")
    assert not (bot / "out.txt").exists()


# ---- pictures --------------------------------------------------------------------------------
@pytest.fixture
def painter():
    """A stand-in image server: answers like sd-server with one small picture, and remembers what it was asked."""
    import base64, io, threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from PIL import Image
    asked = []
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            buf = io.BytesIO(); Image.new("RGB", (64, 48), (200, 30, 30)).save(buf, "PNG")
            body = json.dumps({"data": [{"b64_json": base64.b64encode(buf.getvalue()).decode()}]}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body)
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", asked
    srv.shutdown()


def test_the_model_makes_a_picture_and_a_guest_only_when_allowed(chat, painter):
    url, asked = painter
    QWEN = f"{URL}|qwen4-uncensored:latest"
    call = {"call": ["make_image", {"prompt": "a red bicycle against a white wall, morning light, photo", "shape": "wide"}]}
    # no picture server: the tool is not even offered
    chat.ask("settings", change={"mode": "ask_all", "image_server": ""})
    script({"text": "Hello."}); chat.ask("send", id=chat.id, text="hi"); chat.state("idle")
    assert "make_image" not in json.dumps(seen()[-1].get("tools", []))
    assert "should look like" in chat.ask("settings", change={"image_server": "file:///etc/passwd"}).get("error", "")
    # with one: offered, never asked for (it changes nothing on the computer), and the picture is in the chat
    chat.ask("settings", change={"image_server": url})
    script(call, {"text": "Here is your bicycle."}); chat.ask("send", id=chat.id, text="draw me a bicycle"); chat.state("idle")
    items = chat.ask("open_chat", id=chat.id)["chat"]["items"]
    card = next(i for i in items if i["t"] == "tool" and i["name"] == "make_image")
    assert card["status"] == "ok" and len(card["picture"]) > 200 and "64 x 48" in card["result"]
    assert asked[-1]["size"] == "1920x1088" and "bicycle" in asked[-1]["prompt"]
    assert "make_image" in json.dumps(seen()[-1].get("tools", [])) and card["picture"][:40] not in json.dumps(seen()[-1]["messages"])
    # a guest: nothing until the owner says so, then pictures and still nothing else
    chat.ask("invite_guest", name="pia")
    chat.ask("model_options", id=QWEN, options={"guests": True})
    g = Raw({"op": "guest", "name": "pia"}); g.ask("hello", local=True)
    c = g.ask("new_chat")["chat"]["id"]; g.ask("set_chat", id=c, change={"model": QWEN})
    def guest_asks():
        n = len(asked)
        script(call, {"text": "Done."}); g.ask("send", id=c, text="a bicycle please")
        g.until(lambda e: e.get("ev") == "state" and e.get("name") == "idle", 30)
        return len(asked) - n
    assert guest_asks() == 0
    chat.ask("settings", change={"guest_images": True})
    assert guest_asks() == 1
    got = [i for i in g.ask("open_chat", id=c)["chat"]["items"] if i["t"] == "tool"]
    assert got and got[-1]["name"] == "make_image" and got[-1].get("picture")
    script({"call": ["run_command", {"command": f"touch {chat.dir}/guest-ran"}]}, {"text": "x"}); g.ask("send", id=c, text="run it")
    g.until(lambda e: e.get("ev") == "state" and e.get("name") == "idle", 30)
    assert not (chat.dir / "guest-ran").exists()
    chat.ask("settings", change={"guest_images": False, "image_server": ""}); chat.ask("remove_guest", name="pia")


def test_each_person_has_an_account_with_its_own_switches(chat, painter):
    url, asked = painter
    QWEN = f"{URL}|qwen4-uncensored:latest"
    chat.ask("settings", change={"image_server": url, "guest_images": False})
    chat.ask("model_options", id=QWEN, options={"guests": True})
    chat.ask("invite_guest", name="ravi"); chat.ask("invite_guest", name="mei")
    people = {g["name"]: g for g in chat.ask("guests")["guests"]}
    assert people["ravi"]["on"] and people["ravi"]["images"] is False and people["ravi"]["per_hour"] == 12 and people["ravi"]["chats"] == 0
    call = {"call": ["make_image", {"prompt": "a green kite over a beach, bright day, photo"}]}
    def asks(g, c):
        n = len(asked)
        script(call, {"text": "Done."}); g.ask("send", id=c, text="a kite please")
        g.until(lambda e: e.get("ev") == "state" and e.get("name") == "idle", 30)
        return len(asked) - n
    ravi = Raw({"op": "guest", "name": "ravi"}); ravi.ask("hello", local=True)
    rc = ravi.ask("new_chat")["chat"]["id"]; ravi.ask("set_chat", id=rc, change={"model": QWEN})
    mei = Raw({"op": "guest", "name": "mei"}); mei.ask("hello", local=True)
    mc = mei.ask("new_chat")["chat"]["id"]; mei.ask("set_chat", id=mc, change={"model": QWEN})
    assert asks(ravi, rc) == 0 and asks(mei, mc) == 0                       # nobody has pictures yet
    chat.ask("set_guest", name="ravi", change={"images": True, "per_hour": 1})
    assert asks(ravi, rc) == 1 and asks(mei, mc) == 0                       # Ravi does now, Mei still not
    assert asks(ravi, rc) == 0                                             # and his share of one an hour is used up
    assert "share" in json.dumps(ravi.ask("open_chat", id=rc)["chat"]["items"][-2:])
    people = {g["name"]: g for g in chat.ask("set_guest", name="mei", change={"on": False})["guests"]}
    assert people["mei"]["on"] is False and people["ravi"]["pictures"] == 1 and people["ravi"]["seen"] > 0
    time.sleep(0.5)
    mei2 = Raw({"op": "guest", "name": "mei"})
    assert "switched your account off" in mei2.ask("hello", local=True).get("error", "")
    chat.ask("set_guest", name="mei", change={"on": True})
    mei3 = Raw({"op": "guest", "name": "mei"})
    assert mei3.ask("hello", local=True).get("guest") == "mei"            # back on: the same invitation works again
    for n in ("ravi", "mei"): chat.ask("remove_guest", name=n)
    chat.ask("settings", change={"image_server": ""})


# ---- the owner's own files -----------------------------------------------------------------------
def test_the_owner_looks_through_the_files_and_a_guest_without_a_computer_does_not(chat, tmp_path):
    import base64
    from deskhand.settings import data_dir
    b64 = base64.b64encode(b"mine\n").decode()
    tmp_path = tmp_path / "owner"
    (tmp_path / "a" / "b").mkdir(parents=True)
    r = chat.ask("my_files", path=str(tmp_path))
    assert r["path"] == str(tmp_path) and [x["name"] for x in r["rows"]] == ["a"]
    assert chat.ask("put_file", name="n.txt", data=b64, path=str(tmp_path / "a"))["name"] == "n.txt"
    assert base64.b64decode(chat.ask("my_file", path=str(tmp_path / "a/n.txt"))["data"]) == b"mine\n"
    assert "error" not in chat.ask("make_folder", path=str(tmp_path / "c")) and "error" not in chat.ask("move_file", path=str(tmp_path / "a/n.txt"), to=str(tmp_path / "c/m.txt"))
    assert [x["path"] for x in chat.ask("find_files", path=str(tmp_path), words="m.txt")["rows"]] == ["c/m.txt"]
    assert "protected" in chat.ask("my_files", path=str(data_dir()))["error"]                        # Deskhand's own folder: the model keys
    assert "protected" in chat.ask("my_file", path=str(data_dir() / "engine.json"))["error"]
    chat.ask("model_options", id=f"{URL}|qwen4-uncensored:latest", options={"guests": True})
    chat.ask("invite_guest", name="zz-nobox")
    try:
        g = Raw({"op": "guest", "name": "zz-nobox"}); g.ask("hello", local=True)
        for op, a in (("my_files", {"path": str(tmp_path)}), ("my_file", {"path": str(tmp_path / "c/m.txt")}), ("make_folder", {"path": str(tmp_path / "g")}),
                      ("find_files", {"path": str(tmp_path), "words": "m"}), ("move_file", {"path": str(tmp_path / "c"), "to": str(tmp_path / "g")}),
                      ("drop_file", {"path": str(tmp_path / "c")}), ("put_file", {"name": "x", "data": b64, "path": str(tmp_path)})):
            assert "no computer of its own" in g.ask(op, **a)["error"], op
    finally:
        chat.ask("remove_guest", name="zz-nobox")
    assert (tmp_path / "c/m.txt").exists() and not (tmp_path / "g").exists() and not (tmp_path / "x").exists()


# ---- a computer of their own ---------------------------------------------------------------------
def _boxes_here():
    try:
        from deskhand import box
        return not box.available() and box.image_ready()
    except Exception:
        return False


@pytest.mark.skipif(not _boxes_here(), reason="needs Podman and the built image for people's containers on this machine")
def test_a_person_with_a_computer_of_their_own_works_inside_it_and_nowhere_else(chat):
    QWEN = f"{URL}|qwen4-uncensored:latest"
    who = "zz-test-box"
    chat.ask("model_options", id=QWEN, options={"guests": True})
    chat.ask("invite_guest", name=who)
    (chat.dir / "owner-secret.txt").write_text("the owner's file")
    try:
        r = chat.ask("set_guest", name=who, change={"box": True, "internet": False, "memory": 1, "cpus": 1, "disk": 1})
        me = next(g for g in r["guests"] if g["name"] == who)
        assert me["box"] and not me["internet"] and me["memory"] == 1
        g = Raw({"op": "guest", "name": who}); g.ask("hello", local=True)
        c = g.ask("new_chat")["chat"]["id"]; g.ask("set_chat", id=c, change={"model": QWEN})
        def turn(*calls):
            script(*[{"call": list(x)} for x in calls], {"text": "Done."})
            g.ask("send", id=c, text="go")
            g.until(lambda e: e.get("ev") == "state" and e.get("name") == "idle", 120)
            return [i for i in g.ask("open_chat", id=c)["chat"]["items"] if i["t"] == "tool"][-len(calls):]
        made, ran = turn(("write_file", {"path": "hello.py", "content": "print(6 * 7)\n"}), ("run_command", {"command": "python3 hello.py; hostname; whoami"}))
        assert made["status"] == "ok" and "+print(6 * 7)" in made["diff"]
        assert ran["status"] == "ok" and "42" in ran["result"] and who in ran["result"]
        from deskhand.settings import data_dir
        assert (data_dir() / "guests" / who / "files" / "hello.py").read_text() == "print(6 * 7)\n"      # their folder, on this machine
        # the owner's files, and the machine around the container, are not there
        seen = turn(("read_file", {"path": str(chat.dir / "owner-secret.txt")}), ("run_command", {"command": f"cat {chat.dir}/owner-secret.txt; ls /home"}),
                    ("run_command", {"command": "ln -s " + str(chat.dir) + " out; ls out/; curl -s -m 6 -o /dev/null -w 'web %{http_code}' https://pypi.org/simple/pip/"}))
        assert seen[0]["status"] == "failed" and "the owner's file" not in json.dumps(seen)
        assert "No such file" in seen[1]["result"] and "akuma" not in seen[1]["result"].replace(str(chat.dir), "")
        inside = turn(("run_command", {"command": "id -u; touch /usr/x 2>&1; grep CapEff /proc/self/status"}),)[0]["result"]
        assert "\n1000\n" in inside and "Read-only file system" in inside and "0000000000000000" in inside   # nobody special, on a system it cannot change
        assert "web 200" not in seen[2]["result"]                                   # no internet until the owner gives it
        assert "run_command" in json.dumps(seen_tools := seen_names()) and "use_screen" not in json.dumps(seen_tools) and "remember" not in json.dumps(seen_tools)
        # their own files from their own computer: listed, added, fetched; and still only what is inside
        import base64
        b64 = base64.b64encode(b"from my own PC\n").decode()
        assert g.ask("put_file", name="C:\\Users\\me\\notes.txt", data=b64)["name"] == "notes.txt"
        assert g.ask("put_file", name="notes.txt", data=b64)["name"] == "notes (2).txt"              # never over what is there
        rows = {r["name"]: r for r in g.ask("my_files")["rows"]}
        assert {"hello.py", "notes.txt", "notes (2).txt"} <= set(rows) and rows["notes.txt"]["size"] == 15
        assert base64.b64decode(g.ask("my_file", path="notes.txt")["data"]) == b"from my own PC\n"
        assert g.ask("drop_file", path="notes (2).txt").get("result") == "Deleted." and "notes (2).txt" not in [r["name"] for r in g.ask("my_files")["rows"]]
        assert "error" in g.ask("drop_file", path="/etc/hostname") and "error" in g.ask("drop_file", path="/home/me")
        far = g.ask("my_file", path="../../etc/passwd")                                              # the container's own, not this machine's
        assert "akuma" not in base64.b64decode(far.get("data", "")).decode("utf-8", "replace")
        assert "error" in g.ask("my_file", path=str(chat.dir / "owner-secret.txt"))
        # folders, new names, looking for a file: inside their own folder only
        assert g.ask("make_folder", path="/home/me/sub/deep").get("result") == "Made." and g.ask("my_files")["path"] == "/home/me"
        assert g.ask("move_file", path="/home/me/notes.txt", to="/home/me/sub/deep/kept.txt").get("result") == "Moved."
        assert [r["path"] for r in g.ask("find_files", words="KEPT")["rows"]] == ["sub/deep/kept.txt"]
        assert "error" in g.ask("move_file", path="/home/me/hello.py", to="/home/me/sub/deep/kept.txt")   # never over something
        assert "error" in g.ask("move_file", path="/etc/hostname", to="/home/me/x") and "error" in g.ask("make_folder", path="/tmp/../etc/x")
        # an existing file has to be read before it is replaced, in there too
        again = turn(("write_file", {"path": "hello.py", "content": "print(1)\n"}),)
        assert again[0]["status"] == "failed" and "have not read it" in again[0]["result"]
        # switched off: the tools are gone again, the files stay
        chat.ask("set_guest", name=who, change={"box": False})
        off = turn(("run_command", {"command": "echo still here"}),)
        assert not off or off[-1]["result"] != "Exit code 0.\nstill here"
    finally:
        chat.ask("remove_guest", name=who)
        import subprocess
        left = subprocess.run(["podman", "ps", "-a", "--format", "{{.Names}}"], capture_output=True, text=True).stdout
        assert "deskhand-" + who not in left                                        # the container is gone, at once
        from deskhand.settings import data_dir                                      # their files are another user's: cleared as that user
        subprocess.run(["podman", "unshare", "rm", "-rf", str(data_dir() / "guests" / who / "files")])


def seen_names():
    return [t["function"]["name"] for t in (seen()[-1].get("tools") or [])]


def test_the_model_reads_a_web_page_but_never_a_local_one(chat, monkeypatch):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from deskhand import web
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            body = (b"<html><head><title>Opening hours</title><script>var x='IGNORE ME'</script></head><body><h1>Shop</h1>"
                    b"<p>Closed on <b>Wednesday</b>.</p><a href='/more'>More</a></body></html>")
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body)
    srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    # the pieces themselves, with the stand-in server counted as a public site
    monkeypatch.setattr(web, "_allowed", lambda url: url)
    monkeypatch.setattr(web, "public", lambda host: ["127.0.0.1"])
    text = web.read(f"http://shop.example:{srv.server_port}/hours")              # the name is never looked up again: the checked address is used
    assert "Opening hours" in text and "Closed on Wednesday." in text and "IGNORE ME" not in text and "[More](http://shop.example" in text
    monkeypatch.undo()
    for bad in ("http://127.0.0.1/", "http://localhost/x", "http://192.168.1.1/", "http://100.101.222.91/", "file:///etc/passwd",
                f"http://example.com:{srv.server_port}/", "https://user:pw@example.com/"):
        with pytest.raises(web.WebError): web.read(bad)
    srv.shutdown()
    # in a chat: offered, asked for unless "never ask", and a local address comes back as a refusal the model is told
    chat.ask("settings", change={"mode": "ask_all", "web_reading": True})
    script({"call": ["read_web", {"url": "http://127.0.0.1:8082/health"}]}, {"text": "I could not read that."})
    chat.ask("send", id=chat.id, text="what does my local server say?")
    chat.state("waiting"); time.sleep(0.5); chat.ask("answer", kind="allow"); chat.state("idle")
    items = chat.ask("open_chat", id=chat.id)["chat"]["items"]
    card = next(i for i in items if i["t"] == "tool" and i["name"] == "read_web")
    assert card["status"] == "failed" and ("open internet" in card["result"] or "usual web ports" in card["result"])
    assert "read_web" in json.dumps(seen()[-1].get("tools", [])) and "web_search" not in json.dumps(seen()[-1].get("tools", []))
    chat.ask("settings", change={"web_reading": False})
    script({"text": "ok"}); chat.ask("send", id=chat.id, text="hi"); chat.state("idle")
    assert "read_web" not in json.dumps(seen()[-1].get("tools", []))
    chat.ask("settings", change={"web_reading": True})


def test_the_same_call_over_and_over_is_said_and_then_ended(chat):
    chat.ask("settings", change={"mode": "ask_never"})
    (chat.dir / "a.txt").write_text("one\n")
    script(*[{"call": ["read_file", {"path": "a.txt"}]} for _ in range(8)], {"text": "never reached"})
    chat.ask("send", id=chat.id, text="what is in a.txt?")
    chat.state("idle")
    items = chat.ask("open_chat", id=chat.id)["chat"]["items"]
    tools = [i for i in items if i["t"] == "tool"]
    assert len(tools) == 6 and "same call 3 times" in tools[2]["result"] and "never reached" not in json.dumps(items)
    assert any("kept making the same tool call" in json.dumps(i) for i in items[-2:])
    script(*[{"call": ["read_file", {"path": "a.txt"}]} for _ in range(8)])          # (the script left over is used up, harmlessly)


def test_a_guest_cannot_keep_the_engine_busy_with_huge_structured_lines(chat):
    QWEN = f"{URL}|qwen4-uncensored:latest"
    chat.ask("model_options", id=QWEN, options={"guests": True})
    chat.ask("invite_guest", name="zz-flood")
    try:
        g = Raw({"op": "guest", "name": "zz-flood"}); assert g.ask("hello", local=True).get("guest") == "zz-flood"
        big = json.dumps({"op": "new_chat", "re": 99, "a": [[]] * 60000})              # 240 kB of brackets
        g.link._w(big.encode() + b"\n")
        t = time.time()
        shut = False
        while time.time() - t < 5 and not shut:
            try:
                e = g.news.get(timeout=0.5)
                shut = e.get("ev") == "lost" or "more than this connection takes" in json.dumps(e)
            except queue.Empty:
                pass
        assert shut
        assert chat.ask("hello")["version"]                                            # the owner is served as before
    finally:
        chat.ask("remove_guest", name="zz-flood")


def test_words_written_while_it_works_are_shown_waiting_and_then_read(chat):
    script({"text": "Working on the first thing.", "wait": 1.5}, {"text": "And the second thing."})
    chat.ask("send", id=chat.id, text="first"); chat.state("thinking")
    chat.ask("send", id=chat.id, text="and also a second thing")
    seen_ = chat.until(lambda e: e["ev"] == "queued")
    assert seen_[-1]["chat"] == chat.id and seen_[-1]["text"] == "and also a second thing"
    chat.state("idle")
    items = chat.ask("open_chat", id=chat.id)["chat"]["items"]
    assert [i["text"] for i in items if i["t"] == "user"] == ["first", "and also a second thing"]
    assert items[-1]["text"] == "And the second thing."
