"""Talks to one local model: through Ollama, or anything with an OpenAI-style API."""
import base64
import json
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field

import requests


class ModelError(RuntimeError):
    pass


class Cancelled(Exception):
    pass


def session(key=""):
    s = requests.Session()
    s.trust_env = False          # never send chats or screenshots through a system proxy
    if key:
        s.headers["Authorization"] = f"Bearer {key}"
    return s


@dataclass
class Model:
    id: str
    name: str                    # what the server calls it
    url: str
    kind: str                    # "ollama" | "openai" | "claude" (the Claude Code command line)
    key: str = ""
    label: str = ""
    size: int = 0
    cloud: bool = False          # runs on somebody else's computer
    vision: bool | None = None   # None = the server does not say
    tools: bool | None = None
    thinks: bool | None = None
    context: int = 16384
    coords: str = "auto"
    think: bool = False
    hidden: bool = False         # the owner took it out of the menus
    guests: bool = False         # the owner lets invited guests chat with it


@dataclass
class Reply:
    text: str = ""
    thought: str = ""
    calls: list = field(default_factory=list)    # [(id, name, args)]
    speed: float = 0.0                           # tokens per second, measured by the server or estimated
    exact: bool = False                          # the speed is the server's own figure, not our estimate
    first: float = 0.0                           # seconds until the first word came
    read: tuple = ()                             # (tokens of the request, tokens per second) where the server says


def split_thought(text: str) -> tuple:
    """Pull <think>…</think> out of the text; some builds leave it in."""
    m = re.match(r"\s*(?:<think>)?(.*?)</think>\s*", text, re.S)
    if m:
        return m[1].strip(), text[m.end():]
    m = re.match(r"\s*<think>(.*)", text, re.S)
    return (m[1].strip(), "") if m else ("", text)


class Client:
    def __init__(self, model: Model):
        self.model = model
        self.use_schema = True
        self.stats = {}
        self.send_think = model.thinks is not False
        self.native_tools = model.tools is not False
        # how freely the model words its chat answers; None leaves it to the server (DESKHAND_TEMP is for measuring)
        t = os.environ.get("DESKHAND_TEMP", "")
        self.temperature = float(t) if t.replace(".", "", 1).isdigit() else None

    def ask(self, system, prompt, jpeg, schema, cancelled, on_text, think=None) -> str:
        """One question with one picture, answered in the given JSON shape."""
        think = self.model.think if think is None else think
        msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt, "image": jpeg}]
        r = self.chat(msgs, cancelled, lambda text, thought: on_text(text), schema=schema,
                      limit=6000 if think else 1024, think=think)
        return r.text or r.thought

    def chat(self, messages, cancelled, on_text, schema=None, tools=None, limit=None, enough=None, think=None) -> Reply:
        """Stream one answer. `cancelled()` is polled so Stop works even mid-answer;
        `enough(text)` can end the answer early."""
        out: queue.Queue = queue.Queue()
        gone = threading.Event()

        def work():
            try:
                for piece in self._stream(messages, schema, tools, limit, gone, think):
                    out.put(piece)
                out.put(("end", None))
            except Exception as e:  # handed to the waiting thread below
                out.put(("error", e))

        threading.Thread(target=work, daemon=True).start()
        raw, thought, calls, speed, first, exact, read, asked = "", "", [], 0.0, 0.0, False, (), time.monotonic()
        try:
            while True:
                if cancelled():
                    raise Cancelled
                try:
                    kind, val = out.get(timeout=0.1)
                except queue.Empty:
                    continue
                if kind in ("text", "thought") and not first:
                    first = time.monotonic()
                if kind == "text":
                    raw += val
                elif kind == "thought":
                    thought += val
                elif kind == "speed":
                    speed, exact = float(val), True
                elif kind == "read":
                    read = val
                elif kind == "stats":
                    self.stats = val                 # the server's own figures for the last answer (for measuring)
                elif kind == "call":
                    calls.append(val)
                elif kind == "error":
                    if isinstance(val, ModelError):
                        raise val
                    raise ModelError(f"Lost contact with the model server at {self.model.url}. ({type(val).__name__})")
                inner, text = split_thought(raw)
                if kind == "end" or (enough and enough(text)):
                    took, wrote = time.monotonic() - first, len(raw) + len(thought)
                    if not speed and first and took > 0.3 and wrote > 60:
                        speed = wrote / 4 / took             # no figure from the server: about four letters a token
                    return Reply(text, thought or inner, calls, speed, exact, first - asked if first else 0.0, read)
                on_text(text, thought or inner)
        finally:
            gone.set()

    # ---- wire formats -------------------------------------------------------------
    def _body(self, messages, schema, tools, limit, think=None):
        m, ollama, wire = self.model, self.model.kind == "ollama", []
        for msg in messages:
            w = {"role": msg["role"], "content": msg["content"]}
            if msg.get("image"):
                b64 = base64.b64encode(msg["image"]).decode()
                if ollama:
                    w["images"] = [b64]
                else:
                    w["content"] = [{"type": "text", "text": msg["content"]},
                                    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]
            if msg.get("calls"):
                w["tool_calls"] = [{"id": i, "type": "function", "function":
                                    {"name": n, "arguments": a if ollama else json.dumps(a, ensure_ascii=False)}}
                                   for i, n, a in msg["calls"]]
            if msg["role"] == "tool":
                w["tool_name" if ollama else "tool_call_id"] = msg["name"] if ollama else msg["call_id"]
            wire.append(w)
        body = {"model": m.name, "stream": True, "messages": wire}
        if tools and self.native_tools:
            body["tools"] = tools
        if ollama:
            body["options"] = {"num_ctx": m.context, "num_predict": limit or max(1024, m.context // 2)}
            if schema:
                body["options"]["temperature"] = 0     # screen steps: the same screen gets the same answer
            if schema and self.use_schema:
                body["format"] = schema
            if self.send_think:
                body["think"] = m.think if think is None else bool(think)
            return m.url + "/api/chat", body
        if think is not None and self.send_think:
            # llama.cpp and vLLM: switch the model's thinking on or off for this one answer
            body["chat_template_kwargs"] = {"enable_thinking": bool(think)}
        if limit:
            body["max_tokens"] = limit
        if not schema and self.temperature is not None:
            body["temperature"] = self.temperature   # for chat and coding; the server's own setting stays as it is
        if schema:
            body["temperature"] = 0
            if self.use_schema:
                body["response_format"] = {"type": "json_schema",
                                           "json_schema": {"name": "step", "strict": True, "schema": schema}}
        return m.url + "/v1/chat/completions", body

    def _stream_claude(self, messages, gone):
        """One answer from the Claude Code command line on this machine. It gets no tools of its own and
        none of the owner's Claude Code settings: whatever it wants done goes through Deskhand's tools and rules."""
        exe = shutil.which("claude")
        if not exe:
            raise ModelError("The Claude Code command line (claude) is not installed on this machine.")
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        rest = [m for m in messages if m["role"] != "system"]
        if len(rest) == 1:
            text = rest[0]["content"]
        else:
            names = {"user": "user", "assistant": "assistant", "tool": "tool result"}
            text = ("The conversation so far:\n\n" + "\n\n".join(f"[{names.get(m['role'], m['role'])}]\n{m['content']}" for m in rest)
                    + "\n\nWrite the assistant's next message, and only that.")
        content = [{"type": "text", "text": text}]
        for m in [m for m in rest if m.get("image")][-3:]:
            if m.get("image"):
                content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                            "data": base64.b64encode(m["image"]).decode()}})
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDECODE", "CLAUDE_CODE_"))}
        with tempfile.TemporaryDirectory() as d:                     # an empty private folder: no project files, no settings
            with open(os.path.join(d, "system.txt"), "w", encoding="utf-8") as f:
                f.write(system or "You are a helpful assistant.")
            cmd = [exe, "-p", "--tools", "", "--system-prompt-file", os.path.join(d, "system.txt"),
                   "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                   "--include-partial-messages", "--no-session-persistence", "--disable-slash-commands",
                   "--strict-mcp-config", "--setting-sources", ""]
            if self.model.name not in ("", "default"):
                cmd += ["--model", self.model.name]
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=d, env=env,
                                 text=True, encoding="utf-8", errors="replace", start_new_session=True)
            watch = threading.Thread(target=lambda: (gone.wait(), p.poll() is None and p.kill()), daemon=True)
            watch.start()
            try:
                p.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n")
                p.stdin.close()
                got, failed, plain = False, "", ""
                for line in p.stdout:
                    try:
                        ev = json.loads(line)
                        if not isinstance(ev, dict):
                            continue
                    except ValueError:
                        plain = (plain + line)[-400:]            # not an event: its own complaint, kept for the message
                        continue
                    if ev.get("type") == "stream_event":
                        delta = (ev.get("event") or {}).get("delta") or {}
                        if delta.get("type") == "text_delta" and delta.get("text"):
                            got = True
                            yield "text", delta["text"]
                        elif delta.get("type") == "thinking_delta" and delta.get("thinking"):
                            yield "thought", delta["thinking"]
                    elif ev.get("type") == "result":
                        if ev.get("is_error"):
                            failed = str(ev.get("result") or ev.get("subtype") or "unknown error")
                        elif not got and ev.get("result"):
                            yield "text", str(ev["result"])
                if gone.is_set():
                    return
                if failed or p.wait(10):
                    raise ModelError("Claude Code could not answer: " + (failed or plain.strip() or "it stopped.")[:300])
            finally:
                if p.poll() is None:
                    p.kill()

    def _stream(self, messages, schema, tools, limit, gone, think=None):
        if self.model.kind == "claude":
            yield from self._stream_claude(messages, gone)
            return
        while True:
            url, body = self._body(messages, schema, tools, limit, think)
            r = session(self.model.key).post(url, json=body, stream=True, timeout=(5, 1800))
            if r.status_code == 200:
                break
            detail = r.text[:400]
            if any(m.get("image") for m in messages) and re.search(r"image|mmproj|multimodal|vision", detail, re.I):
                raise CannotSee(f"{self.model.label or self.model.name} cannot see pictures: its server refused the "
                                "picture. Choose a model that can see. (If this model should be able to, its server "
                                "needs the model's vision file.)")
            # Older servers and some models refuse these extras: drop one and try again.
            if r.status_code in (400, 404, 422, 500, 501):
                if self.send_think and ("think" in detail or "chat_template_kwargs" in detail) \
                        and (self.model.kind == "ollama" or "chat_template_kwargs" in body):
                    self.send_think = False
                    continue
                if "tools" in body and re.search(r"tool|jinja|template", detail, re.I):
                    self.native_tools = False
                    raise ToolsRefused
                # Only when the server's complaint is about the answer's shape: any other error (a full context,
                # a model that is loading) used to switch the shape off for good, and with it the screen agent's footing.
                if schema and self.use_schema and re.search(r"schema|format|grammar|response_format|json", detail, re.I):
                    self.use_schema = False
                    continue
            raise ModelError(f"The model server answered with error {r.status_code}: {_message(detail)}")
        parts = {}                                  # OpenAI sends tool calls in fragments
        with r:
            # Bytes cut at "\n" only, then read as text: cutting text into lines also cuts at the rare characters
            # U+2028, U+2029 and U+0085 inside an answer, and half a line of JSON looked like a lost connection.
            for raw in r.iter_lines(chunk_size=1, delimiter=b"\n"):       # each word as it comes
                if gone.is_set():
                    return
                line = raw.decode("utf-8", "replace").rstrip("\r")
                if not line or "[DONE]" == line[5:].strip():
                    continue
                if self.model.kind == "openai":
                    if not line.startswith("data:"):
                        continue
                    line = line[5:]
                d = json.loads(line)
                if not isinstance(d, dict):
                    continue
                if d.get("error"):
                    raise ModelError(_message(json.dumps(d)))
                t = d.get("timings") or {}
                if d.get("eval_count") and d.get("eval_duration"):                   # Ollama's own count
                    yield "speed", d["eval_count"] / (d["eval_duration"] / 1e9)
                    if d.get("prompt_eval_count") and d.get("prompt_eval_duration"):
                        yield "read", (d["prompt_eval_count"], d["prompt_eval_count"] / (d["prompt_eval_duration"] / 1e9))
                elif t.get("predicted_per_second"):                                  # llama.cpp's
                    yield "stats", t
                    yield "speed", t["predicted_per_second"]
                    if t.get("prompt_n") and t.get("prompt_per_second"):
                        yield "read", (t["prompt_n"], t["prompt_per_second"])
                if self.model.kind == "ollama":
                    msg = d.get("message") or {}
                    for i, c in enumerate(msg.get("tool_calls") or []):
                        f = c.get("function") or {}
                        yield "call", (c.get("id") or f"call_{i}", f.get("name", ""), f.get("arguments") or {})
                else:
                    msg = ((d.get("choices") or [{}])[0]).get("delta") or {}
                    for c in msg.get("tool_calls") or []:
                        p = parts.setdefault(c.get("index", 0), {"id": "", "name": "", "args": ""})
                        f = c.get("function") or {}
                        p["id"] = c.get("id") or p["id"]
                        p["name"] += f.get("name") or ""
                        p["args"] += f.get("arguments") or ""
                if t := msg.get("thinking") or msg.get("reasoning_content") or msg.get("reasoning"):
                    yield "thought", t
                if msg.get("content"):
                    yield "text", msg["content"]
        for i, p in sorted(parts.items()):
            try:
                args = json.loads(p["args"] or "{}", strict=False)
            except ValueError:
                args = {"_broken": p["args"][:500]}
            yield "call", (p["id"] or f"call_{i}", p["name"], args)


class CannotSee(ModelError):
    """The server refused the picture: this model has no eyes."""


class ToolsRefused(ModelError):
    """This model cannot take tool descriptions; describe them in words instead."""


def _message(detail: str) -> str:
    try:
        e = json.loads(detail)["error"]
        return str(e.get("message", e) if isinstance(e, dict) else e)[:300]
    except (ValueError, KeyError, TypeError, AttributeError):
        return detail[:300]
