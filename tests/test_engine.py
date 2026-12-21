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
URL = "http://127.0.0.1:11434"


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    home = tmp_path_factory.mktemp("dh")
    os.environ["DESKHAND_HOME"] = str(home)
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
    chat.ask("answer", kind="allow")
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
    chat.ask("answer", kind="allow")
    chat.state("idle")
    assert chat.ask("memory")["notes"] == ["The owner wants answers in one line."]
    chat.ask("send", id=chat.id, text="set up my shell")
    assert ".bashrc" in chat.state("waiting")[-1]["detail"]           # a startup file asks even in the middle mode
    assert "answers in one line" in seen()[-1]["messages"][0]["content"]
    chat.ask("answer", kind="skip")
    chat.state("idle")
    assert not (chat.dir / ".bashrc").exists()
    assert chat.ask("set_memory", notes=[])["notes"] == []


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
