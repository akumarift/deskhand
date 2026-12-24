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
            if op == "read_file":
                out["mtime"] = f.path(a["path"]).stat().st_mtime
        elif op == "stat":
            p = f.path(a["path"])
            out = {"is_file": p.is_file(), "mtime": p.stat().st_mtime if p.exists() else 0}
        elif op == "change":                     # write_file or edit_file in one go: checked, worked out, made
            p = f.path(a["args"]["path"])
            if a["name"] == "write_file" and p.is_file() and a.get("seen") != p.stat().st_mtime:
                raise ToolError("Not written: this file already exists and you have not read it as it is now in this "
                                "chat. Read it first. Then use edit_file for a change, or write_file if it really is to "
                                "be replaced.")
            p, new, diff = f.plan(a["name"], a["args"])
            f.apply(p, new)
            out = {"diff": diff, "mtime": p.stat().st_mtime}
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
            if p.stat().st_size > int(a.get("most") or 10_000_000):
                raise ToolError("That file is too large to fetch this way (10 MB at most). Ask the model to zip or split it.")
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
        elif op == "remove":                     # one file or folder of the person's, from their "My files" window
            import shutil
            raw = str(a["path"]).rstrip("/")
            # the folder it is in is followed to where it really is; the thing itself is not, so that deleting a
            # link deletes the link and not what it points at
            p = f.path(os.path.dirname(raw) or ".") / os.path.basename(raw)
            if os.path.basename(raw) in ("", ".", "..") or str(p) == HOME or not str(p).startswith(HOME + "/"):
                raise ToolError("Only things inside your own folder can be deleted here, by their own name.")
            if p.is_dir() and not p.is_symlink():
                # by the system's own tools: they open folders their owner locked against themselves (chmod 000)
                # and delete trees of any depth, which a walk from here did not
                import subprocess
                subprocess.run(["/usr/bin/chmod", "-R", "u+rwx", "--", str(p)], capture_output=True, timeout=25)
                r = subprocess.run(["/usr/bin/rm", "-rf", "--", str(p)], capture_output=True, timeout=25)
                if r.returncode or p.exists():
                    raise ToolError("It could not be deleted completely: " + r.stderr.decode("utf-8", "replace").strip()[-200:])
            else:
                p.unlink()
            out = {"result": "Deleted."}
        elif op == "apply":
            f.apply(f.path(a["path"]), a["new"])
            out = {"result": "Done."}
        else:
            out = {"error": "Unknown request."}
    except ToolError as e:
        out = {"error": str(e)}
    except (OSError, ValueError, KeyError, TypeError) as e:
        out = {"error": f"{type(e).__name__}: {e}"}
    except Exception as e:                       # a tool of the system that took too long, or anything else: said, not dropped
        out = {"error": f"That did not finish ({type(e).__name__}). Part of it may have been done: look again."}
    sys.stdout.write(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
