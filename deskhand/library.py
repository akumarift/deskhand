"""Finds the models on this machine and adds new ones."""
import ipaddress
import json
import os
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlparse

import requests

from .model import Cancelled, Model, ModelError, _message, session

OLLAMA = "http://127.0.0.1:11434"
CLAUDE = "claude-cli|default"
CANDIDATES = [OLLAMA, "http://127.0.0.1:1234", "http://127.0.0.1:8080"]   # Ollama, LM Studio, llama.cpp
_FAILS = (requests.RequestException, ValueError, AttributeError, KeyError, TypeError)


def clean_url(url: str) -> str:
    url = url.strip().rstrip("/")
    if url and "://" not in url:
        url = "http://" + url
    return url[:-3] if url.endswith("/v1") else url


def is_near(url: str) -> bool:
    """This computer or a private network, as opposed to somewhere on the internet."""
    host = urlparse(url).hostname or ""
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return host == "localhost" or "." not in host or host.endswith((".local", ".lan", ".home.arpa"))


def clean_name(text: str) -> str:
    """Accepts what people paste: a name, an `ollama run …` line or a Hugging Face link."""
    t = re.sub(r"^\s*(ollama\s+(run|pull)\s+)", "", text.strip())
    t = t.split()[0] if t.split() else ""
    t = re.sub(r"^https?://", "", t)
    t = re.sub(r"^(huggingface\.co|hf\.co)/", "hf.co/", t)
    t = re.sub(r"^ollama\.com/(library/)?", "", t)
    if t.startswith("hf.co/"):
        t = "/".join(t.split("/")[:3])
    return t.rstrip("/")


def real_name(path: str) -> str:
    """A model's own name from the file its server loaded: "…/Qwen4-35B-A3B-Uncensored-AD-Q6_K-00001-of-00002.gguf"
    becomes "Qwen4 35B A3B Uncensored". Servers are often started under a made-up name ("slot-b", "default");
    the file says what the model really is."""
    base = re.sub(r"\.gguf$", "", str(path).replace("\\", "/").rstrip("/").split("/")[-1], flags=re.I)
    base = re.sub(r"-\d{5}-of-\d{5}$", "", base)
    parts = [p for p in re.split(r"[-_ ]+", base) if p]
    quant = re.compile(r"^(i\d+|q\d+(k|km|ks|kl|k_m|k_s|k_l)?|k|m|s|l|f16|bf16|fp16|f32|gguf|ad|imat(rix)?)$", re.I)
    while len(parts) > 1 and quant.match(parts[-1]):
        parts.pop()
    return " ".join(parts)[:60]


def short(name: str) -> str:
    base = name.replace("\\", "/").rstrip("/").split("/")[-1]
    base = re.sub(r"\.gguf$", "", base, flags=re.I)
    return re.sub(r"-GGUF(?=:|$)", "", base, flags=re.I).removesuffix(":latest").replace(":", " ")


class Library:
    def __init__(self, cfg):
        self.cfg, self.models, self._caps, self._locked = cfg, {}, {}, set()
        self._real = {}                              # model id -> its own name, where the server says which file it loaded
        self._seen = {}                              # server -> (when, its models): asked again only after a while

    def _offered(self, url, key, fresh):
        """What this server offers. A server that is down takes seconds to say nothing, so do not ask at every click."""
        import copy
        import time
        when, ms = self._seen.get((url, key), (0, []))
        if fresh or time.monotonic() - when > (45 if ms else 20):
            ms = self._probe(url, key)
            self._seen[(url, key)] = (time.monotonic(), ms)
        return copy.deepcopy(ms)

    def refresh(self, fresh=False) -> list:
        if fresh:
            self._caps.clear()                       # a server can be restarted with new abilities, such as a vision file
        servers = {u: "" for u in CANDIDATES}
        servers.update({s["url"]: s.get("key", "") for s in self.cfg.servers})
        with ThreadPoolExecutor(8) as pool:
            found = [m for ms in pool.map(lambda kv: self._offered(*kv, fresh), servers.items()) for m in ms]
            list(pool.map(self._learn, found))
        if self.cfg.claude_cli and shutil.which("claude"):
            # Not a local model: it runs at Anthropic, through the Claude Code login of this machine's owner.
            found.append(Model(CLAUDE, "default", "", "claude", label="Claude Code", cloud=True, vision=True, tools=False,
                               context=120000))
        for m in found:
            self._options(m)
        self.models = {m.id: m for m in found}
        return self.public()

    def public(self) -> list:
        return [{k: v for k, v in asdict(m).items() if k != "key"} for m in self.models.values()]

    def get(self, id_: str) -> Model:
        if id_ not in self.models:
            self.refresh(fresh=True)
        if id_ not in self.models:
            raise ModelError("That model is not available right now. Is its server running?" if id_ else
                             "Pick a model first.")
        return self.models[id_]

    def set_options(self, id_, opts):
        clean = {k: opts[k] for k in ("nick", "context", "coords", "think", "vision", "hidden", "guests") if k in opts}
        self.cfg.models[id_] = {**self.cfg.models.get(id_, {}), **clean}
        self.cfg.save()
        return self.refresh()

    def _options(self, m):
        o = self.cfg.models.get(m.id, {})
        # the name the owner gave it; else the model's own name from its file (not "slot-b"); else the server's word
        m.label = str(o.get("nick") or (m.label if m.kind == "claude" else self._real.get(m.id) or short(m.name)))
        m.context = max(2048, int(o.get("context") or m.context))
        m.think = bool(o.get("think", m.think))
        m.hidden = bool(o.get("hidden", False))
        m.guests = bool(o.get("guests", False))
        if o.get("coords") in ("grid", "pixels"):
            m.coords = o["coords"]
        if isinstance(o.get("vision"), bool):
            m.vision = o["vision"]

    def _probe(self, url, key):
        s, far = session(key), not is_near(url)
        self._locked.discard(url)
        try:
            data = s.get(url + "/api/tags", timeout=2).json()
            if isinstance(data.get("models"), list):
                return [Model(f"{url}|{m['name']}", m["name"], url, "ollama", key, size=m.get("size") or 0,
                              cloud=far or bool(m.get("remote_host")) or m["name"].endswith("cloud"))
                        for m in data["models"]]
        except _FAILS:
            pass
        try:
            r = s.get(url + "/v1/models", timeout=3)
            if r.status_code in (401, 403):
                self._locked.add(url)            # it is there, but wants a key (or another one)
            data = r.json()
            if isinstance(data.get("data"), list):
                return [Model(f"{url}|{m['id']}", m["id"], url, "openai", key, cloud=far)
                        for m in data["data"] if "embed" not in m["id"].lower()]
        except _FAILS:
            pass
        return []

    def _learn(self, m):
        """Ask the server what the model can do, where it can say."""
        key = (m.id, m.size)
        if key not in self._caps:
            caps = (None, None, None)
            s = session(m.key)
            try:
                if m.kind == "ollama":
                    c = s.post(m.url + "/api/show", json={"model": m.name}, timeout=5).json().get("capabilities")
                    if c:
                        caps = ("vision" in c, "tools" in c, "thinking" in c)
                else:
                    r = s.get(m.url + "/api/v0/models", timeout=2)            # LM Studio
                    kinds = {x["id"]: x.get("type") for x in r.json()["data"]} if r.ok else {}
                    if m.name in kinds:
                        caps = (kinds[m.name] == "vlm", None, None)
                    else:
                        r = s.get(m.url + "/props", timeout=2)                # llama.cpp
                        if r.ok and "modalities" in r.json():
                            caps = (bool(r.json()["modalities"].get("vision")), None, None)
                        if r.ok and r.json().get("model_path"):
                            self._real[m.id] = real_name(r.json()["model_path"])
            except _FAILS:
                pass
            if caps == (None, None, None):
                m.vision, m.tools, m.thinks = caps       # no answer (the server may be asleep): ask again next time
                return
            self._caps[key] = caps
        m.vision, m.tools, m.thinks = self._caps[key]

    # ---- adding ---------------------------------------------------------------------
    def add_server(self, url, key=""):
        url = clean_url(url)
        if not re.match(r"https?://[^/\s]+", url):
            raise ModelError("That does not look like an address. Example: 192.168.1.20:8080")
        if key and url.startswith("http://") and not is_near(url):
            raise ModelError("That server is outside your network and the address is not https, so the key would "
                             "travel unprotected. Use its https address.")
        n = len(self._probe(url, key))
        if not n and url in self._locked:
            raise ModelError(f"The server at {url} did not accept this key. Check the key and try again." if key else
                             f"The server at {url} wants a key. Fill in the key and try again.")
        if not n:
            raise ModelError(f"No models found at {url}. Check the address and that the server is running.")
        self.cfg.servers = [s for s in self.cfg.servers if s["url"] != url] + [{"url": url, "key": key}]
        self.cfg.save()
        return f"Added {n} model{'s' if n > 1 else ''} from {url}."

    def download(self, text, progress, cancelled):
        name = clean_name(text)
        if not name:
            raise ModelError("Type the name of a model.")
        try:
            r = session().post(OLLAMA + "/api/pull", json={"model": name}, stream=True, timeout=(5, 600))
            with r:
                if r.status_code != 200:
                    raise ModelError(_message(r.text))
                for line in r.iter_lines():
                    if cancelled():
                        raise Cancelled
                    try:
                        d = json.loads(line) if line else {}
                    except ValueError:
                        continue
                    if not isinstance(d, dict):
                        continue
                    if d.get("error"):
                        raise ModelError(str(d["error"]))
                    total, done = d.get("total") or 0, d.get("completed") or 0
                    progress(f"{done / 1e9:.1f} of {total / 1e9:.1f} GB" if total else d.get("status", ""),
                             done / total if total else None)
        except requests.ConnectionError:
            raise ModelError("Ollama is not running on this machine. Start it, or install it from ollama.com.") from None
        except requests.RequestException as e:
            raise ModelError(f"The download broke off ({type(e).__name__}). Start it again to continue.") from None
        return f"Added {short(name)}."

    def import_gguf(self, path, eyes, name, progress, cancelled):
        """Give Ollama a GGUF file, plus the separate vision file (mmproj) if there is one."""
        exe = shutil.which("ollama") or next((p for p in ("/usr/local/bin/ollama", "/usr/bin/ollama")
                                             if os.path.exists(p)), None)
        if not exe:
            raise ModelError("Importing a file needs Ollama on this machine.")
        files = [Path(p).expanduser() for p in (path, eyes) if p.strip()]
        if not files:
            raise ModelError("Choose a GGUF file.")
        for f in files:
            if not f.is_file():
                raise ModelError(f"There is no file at {f}")
            with open(f, "rb") as h:
                if h.read(4) != b"GGUF":
                    raise ModelError(f"{f.name} is not a GGUF file.")
            if '"' in str(f) or "\n" in str(f):
                raise ModelError("Rename the file so its path has no quotes.")
        tidy = lambda t: re.sub(r"[^a-z0-9._-]+", "-", t.lower()).strip("-.")
        name = tidy(name) or tidy(files[0].stem) or "model"
        with tempfile.TemporaryDirectory() as d:
            mf = Path(d) / "Modelfile"
            mf.write_text("".join(f'FROM "{f.resolve()}"\n' for f in files))
            p = subprocess.Popen([exe, "create", name, "-f", str(mf)], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, errors="replace")
            last = ""
            for line in p.stdout:
                if cancelled():
                    p.kill()
                    raise Cancelled
                line = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", line).strip()
                if line:
                    last = line
                    progress(line[:120], None)
            if p.wait():
                raise ModelError(f"Ollama could not import it: {last}")
        return f"Added {name}."


def find_gguf() -> list:
    """GGUF files in the usual places, newest first: [{"path", "eyes"}]"""
    home, seen = Path.home(), {}
    spots = [(home, 2), (home / "Downloads", 3), (home / "models", 4), (home / ".lmstudio/models", 4),
             (home / ".cache/lm-studio/models", 4), (home / ".cache/huggingface/hub", 5), (home / ".cache/llama.cpp", 2),
             (Path("/opt/models"), 3), (Path("/mnt"), 4), (Path("/data"), 3)]
    for root, depth in spots:
        for folder, dirs, files in os.walk(root, onerror=None):
            level = len(Path(folder).relative_to(root).parts)
            dirs[:] = [] if level >= depth else [d for d in dirs if not (root == home and d.startswith("."))]
            for f in files:
                if f.lower().endswith(".gguf"):
                    p = Path(folder) / f
                    seen[str(p)] = p
    eyes = {p.parent: str(p) for p in seen.values() if "mmproj" in p.name.lower()}
    main = [p for p in seen.values() if "mmproj" not in p.name.lower()
            and not re.search(r"-0000[2-9]-of-|-000[1-9]\d-of-", p.name)]
    main.sort(key=lambda p: -p.stat().st_mtime if p.exists() else 0)
    return [{"path": str(p), "eyes": eyes.get(p.parent, "")} for p in main[:200]]
