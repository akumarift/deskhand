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
