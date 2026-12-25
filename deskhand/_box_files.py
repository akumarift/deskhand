"""Runs INSIDE a person's container (see box.py): their file tools. One request as JSON on stdin, one answer as
JSON on stdout. Everything it can reach is the container's own file system, so a link that points "outside" only
ever points at another place inside the box."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tools import Files, ToolError  # noqa: E402  (the same file tools the owner's chats use, copied into the image)

HOME = "/home/me"


def listing(f, path):
    """What is in one folder: folders first, then by name."""
    p, rows = f.path(path or "."), []
    for e in sorted(os.scandir(p), key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()))[:2000]:
        try:
            st = e.stat(follow_symlinks=False)
            rows.append({"name": e.name, "dir": e.is_dir(follow_symlinks=False), "size": st.st_size, "mtime": int(st.st_mtime)})
        except OSError:
            continue
    return p, rows


def inside(f, path):
    """The thing itself (a link stays a link), in the folder it really is in, and only inside the person's own folder."""
    raw = str(path).rstrip("/")
    name = os.path.basename(raw)
    p = f.path(os.path.dirname(raw) or ".") / name
    if name in ("", ".", "..") or len(name.encode()) > 200 or str(p) == HOME or not str(p).startswith(HOME + "/"):
        raise ToolError("Only things inside your own folder can be changed here, by their own name.")
    return p


def zipped(p, most):
    """A folder as one .zip. Links are left out: they could lead anywhere."""
    import io
    import zipfile
    out, total = io.BytesIO(), 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for at, folders, files in os.walk(p):
            folders[:] = sorted(d for d in folders if not os.path.islink(os.path.join(at, d)))
            for n in sorted(files):
                q = os.path.join(at, n)
                if os.path.islink(q) or not os.path.isfile(q):
                    continue
                total += os.path.getsize(q)
                if total > 200_000_000 or out.tell() > most:
                    raise ToolError("That folder is too large to fetch in one go (10 MB zipped at most). Fetch its parts.")
                z.write(q, os.path.join(p.name, os.path.relpath(q, p)))
    if out.tell() > most:
        raise ToolError("That folder is too large to fetch in one go (10 MB zipped at most). Fetch its parts.")
    return out.getvalue()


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
            p, rows = listing(f, a.get("path"))
            out = {"path": str(p), "parent": str(p.parent) if str(p) != HOME else "", "rows": rows}
        elif op == "trees":                      # the open folders of a file tree, all in one request
            out = {"folders": {}}
            for path in list(a["paths"])[:80]:
                try:
                    out["folders"][str(path)] = listing(f, str(path))[1]
                except (OSError, ToolError):
                    continue                     # (gone since)
        elif op == "find":                       # files and folders by a part of their name
            base, words = f.path(a.get("path") or "."), str(a["words"]).lower().split()
            if not base.is_dir():
                raise ToolError("There is no such folder.")
            rows, seen = [], 0
            for at, folders, files in os.walk(base):
                folders[:] = sorted(d for d in folders if d not in (".git", "node_modules", "__pycache__", ".venv", ".next"))
                here = os.path.relpath(at, base)
                for n, is_dir in [(d, True) for d in folders] + [(n, False) for n in sorted(files)]:
                    q, seen = n if here == "." else here + "/" + n, seen + 1
                    if words and all(w in q.lower() for w in words):
                        rows.append({"path": q, "dir": is_dir})
                if len(rows) >= 200 or seen > 200_000:
                    break
            out = {"rows": rows[:200]}
        elif op == "mkdir":
            p = inside(f, a["path"])
            if os.path.lexists(p):
                raise ToolError("There is already something with that name.")
            p.mkdir(parents=True)
            out = {"result": "Made."}
        elif op == "move":                       # rename, or put in another folder; never over something that is there
            p, to = inside(f, a["path"]), inside(f, a["to"])
            if not os.path.lexists(p):
                raise ToolError("That is not there any more.")
            if os.path.lexists(to):
                raise ToolError("There is already something with that name.")
            if str(to).startswith(str(p) + "/"):
                raise ToolError("A folder cannot be put inside itself.")
            if not to.parent.is_dir():
                raise ToolError("There is no such folder to put it in.")
            os.rename(p, to)
            out = {"result": "Moved."}
        elif op == "get":                        # one file, to be saved on the person's own computer
            import base64
            p = f.path(a["path"])
            if p.is_dir() and a.get("zip"):
                data = zipped(p, int(a.get("most") or 10_000_000))
                sys.stdout.write(json.dumps({"name": p.name + ".zip", "data": base64.b64encode(data).decode()}))
                return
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
