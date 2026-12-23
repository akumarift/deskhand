"""Runs INSIDE a person's container (see box.py): their file tools. One request as JSON on stdin, one answer as
JSON on stdout. Everything it can reach is the container's own file system, so a link that points "outside" only
ever points at another place inside the box."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tools import Files, ToolError  # noqa: E402  (the same file tools the owner's chats use, copied into the image)

HOME = "/home/me"


def main():
    req = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    f, op, a = Files(HOME, []), req.get("op"), req.get("args") or {}
    try:
        if op in ("list_files", "read_file", "search"):
            out = {"result": getattr(f, op)(**a)}
        elif op == "stat":
            p = f.path(a["path"])
            out = {"is_file": p.is_file(), "mtime": p.stat().st_mtime if p.exists() else 0}
        elif op == "plan":                       # work out a change without making it
            p, new, diff = f.plan(a["name"], a["args"])
            out = {"path": str(p), "new": new, "diff": diff}
        elif op == "apply":
            f.apply(f.path(a["path"]), a["new"])
            out = {"result": "Done."}
        else:
            out = {"error": "Unknown request."}
    except ToolError as e:
        out = {"error": str(e)}
    except (OSError, ValueError, KeyError, TypeError) as e:
        out = {"error": f"{type(e).__name__}: {e}"}
    sys.stdout.write(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
