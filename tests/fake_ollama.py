"""A stand-in for Ollama: answers from a script instead of a model. POST /script sets the answers."""
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCRIPT, SEEN, PULLED = [], [], []
CAPS = {"qwen4-uncensored:latest": ["completion", "vision", "tools", "thinking"], "arete:27b": ["completion", "vision"],
        "tiny-text:1b": ["completion"]}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if self.path == "/api/tags":
            return self._json({"models": [{"name": n, "size": 18_000_000_000} for n in [*CAPS, *PULLED]]})
        if self.path == "/seen":
            return self._json(SEEN)
        self._json({"error": "no"}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/script":
            SCRIPT[:] = body; SEEN.clear()
            return self._json({})
        if self.path == "/api/show":
            return self._json({"capabilities": CAPS.get(body["model"], ["completion", "vision"])})
        if self.path == "/api/pull":
            if "nope" in body["model"]:
                return self._json({"error": "pull model manifest: file does not exist"}, 500)
            self.send_response(200); self.end_headers()
            for i in range(5):
                self.wfile.write(json.dumps({"status": "pulling", "total": 100, "completed": i * 25}).encode() + b"\n")
                self.wfile.flush(); time.sleep(.1)
            PULLED.append(body["model"])
            return
        caps = CAPS.get(body["model"], [])
        if body.get("tools") and "tools" not in caps:
            return self._json({"error": f"registry.ollama.ai/library/{body['model']} does not support tools"}, 400)
        if body.get("think") is not None and "thinking" not in caps:
            return self._json({"error": f"\"{body['model']}\" does not support thinking"}, 400)
        for m in body["messages"]:
            if "images" in m:
                m["images"] = [len(i) for i in m["images"]]
        SEEN.append(body)
        a = SCRIPT.pop(0) if SCRIPT else {"text": "Nothing left in the script."}
        self.send_response(200); self.end_headers()

        def out(msg):
            self.wfile.write(json.dumps({"message": msg}).encode() + b"\n"); self.wfile.flush()
        try:
            time.sleep(a.get("wait", 0))
            if a.get("thinking"):
                out({"thinking": a["thinking"]})
            t = a.get("text", "") if isinstance(a.get("text", ""), str) else json.dumps(a["text"])
            for i in range(0, len(t), 12):
                out({"content": t[i:i + 12]}); time.sleep(a.get("slow", .004))
            if a.get("call"):
                out({"content": "", "tool_calls": [{"function": {"name": a["call"][0], "arguments": a["call"][1]}}]})
        except BrokenPipeError:
            pass


def _leave_with_parent():
    """Ends this stand-in when the test run that started it is gone. One whose test run was killed stayed on port
    11434 for a day, and Deskhand listed its pretend models next to the owner's real ones."""
    import os, threading, time
    born = os.getppid()
    def watch():
        while os.getppid() == born:
            time.sleep(1)
        os._exit(0)
    threading.Thread(target=watch, daemon=True).start()


if __name__ == "__main__":
    _leave_with_parent()
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 11434), H).serve_forever()
