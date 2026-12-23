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
        elif op == "tree":                       # one folder, for the person's own "My files" window
            p = f.path(a.get("path") or ".")
            rows = []
            for e in sorted(os.scandir(p), key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()))[:2000]:
                try:
                    st = e.stat(follow_symlinks=False)
                    rows.append({"name": e.name, "dir": e.is_dir(follow_symlinks=False), "size": st.st_size, "mtime": int(st.st_mtime)})
                except OSError:
                    continue
            out = {"path": str(p), "parent": str(p.parent) if str(p) != HOME else "", "rows": rows}
        elif op == "get":                        # one file, to be saved on the person's own computer
            import base64
            p = f.path(a["path"])
            if not p.is_file():
                raise ToolError("That is not a file.")
            if p.stat().st_size > int(a.get("most") or 25_000_000):
                raise ToolError("That file is too large to fetch this way (25 MB at most). Ask the model to zip or split it.")
            out = {"name": p.name, "data": base64.b64encode(p.read_bytes()).decode()}
        elif op == "put":                        # one file from the person's own computer
            import base64
            name = os.path.basename(str(a["name"]).replace("\\", "/")) or "file"
            folder = f.path(a.get("path") or ".")
            target, n = folder / name, 1
            while target.exists():               # never over something that is there: "name (2).ext"
                n += 1
                stem, dot, ext = name.rpartition(".")
                target = folder / (f"{stem} ({n}).{ext}" if dot and stem else f"{name} ({n})")
            target.write_bytes(base64.b64decode(a["data"]))
            out = {"name": target.name}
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
