"""The owner's "Files" window, on the machine's side: look through folders, fetch, add, rename, put in the trash.
Protected places (settings) are neither shown nor touched, and nothing here ever writes over something that exists."""
import base64
import os
import subprocess
from pathlib import Path

SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", ".next"}
MOST = 10_000_000


class FilesError(ValueError):
    """Told to the person as it is."""


class Files:
    def __init__(self, locked, start="", work=""):
        self.locked, self.start, self.work = [Path(p) for p in locked], start, work

    # ---- where may it look, what may it change
    def _shown(self, p: Path) -> bool:
        return not any(p == r or p.is_relative_to(r) for r in self.locked)

    def _real(self, path) -> Path:
        """Where this path really leads."""
        try:
            p = Path(str(path or "") or self.start or "~").expanduser().resolve()
        except (OSError, RuntimeError):
            raise FilesError("There is no such place.") from None
        if not self._shown(p):
            raise FilesError(f"{p} is one of your protected places, so it is not shown.")
        return p

    def _thing(self, path) -> Path:
        """The thing itself: a link stays a link, but the folder it is in is followed to where it really is."""
        raw = os.path.expanduser(str(path or "")).rstrip("/")
        name = os.path.basename(raw)
        if name in ("", ".", "..") or "\0" in raw or not os.path.isabs(raw):
            raise FilesError("Give the whole path, with its own name at the end.")
        return self._real(os.path.dirname(raw)) / name

    def _mine_to_move(self, path) -> Path:
        p = self._thing(path)
        if not os.path.lexists(p):
            raise FilesError("That is no longer there. Refresh the list.")
        home, whole = Path.home().resolve(), p if p.is_symlink() else p.resolve()
        if any(whole == r or r.is_relative_to(whole) or whole.is_relative_to(r) for r in self.locked):
            raise FilesError("That is a protected place, or has one in it.")
        if home.is_relative_to(whole) or os.path.ismount(p):
            raise FilesError("That is a folder the machine needs. It is left alone.")
        if self.work and Path(self.work).is_relative_to(whole):
            raise FilesError("Your chats work in this folder. Choose another working folder first.")
        return p

    # ---- what the window asks for
    def tree(self, path="") -> dict:
        p = self._real(path)
        if not p.is_dir():
            raise FilesError(f"There is no folder {p}.")
        rows = []
        try:
            with os.scandir(p) as found:
                for e in found:
                    try:
                        is_dir = e.is_dir()
                        if (is_dir or e.is_symlink()) and not self._shown(Path(e.path).resolve()):
                            continue
                        st = e.stat()
                    except (OSError, RuntimeError):
                        is_dir, st = False, None         # (a link that leads nowhere is still shown)
                    rows.append({"name": e.name, "dir": is_dir, "size": st.st_size if st else 0, "mtime": int(st.st_mtime) if st else 0})
        except PermissionError:
            raise FilesError(f"This user may not look into {p}.") from None
        rows.sort(key=lambda r: (not r["dir"], r["name"].lower()))
        return {"path": str(p), "parent": str(p.parent) if p.parent != p else "", "home": str(Path.home()),
                "rows": rows[:5000], "more": max(0, len(rows) - 5000)}

    def find(self, path, words) -> dict:
        base, words, rows, seen = self._real(path), str(words).lower().split(), [], 0
        if not base.is_dir():
            raise FilesError(f"There is no folder {base}.")
        for at, folders, files in os.walk(base):
            folders[:] = sorted(d for d in folders if d not in SKIP and self._shown(Path(at) / d))
            for n, is_dir in [(d, True) for d in folders] + [(n, False) for n in sorted(files)]:
                q, seen = os.path.relpath(os.path.join(at, n), base), seen + 1
                if words and all(w in q.lower() for w in words):
                    rows.append({"path": q, "dir": is_dir})
            if len(rows) >= 200 or seen > 200_000:
                break
        return {"path": str(base), "rows": rows[:200]}

    def get(self, path) -> dict:
        p = self._real(path)
        if not p.is_file():
            raise FilesError("That is not a file.")
        if p.stat().st_size > MOST:
            raise FilesError("That file is larger than 10 MB. Copy it another way.")
        with open(p, "rb") as f:
            data = f.read(MOST + 1)
        if len(data) > MOST:
            raise FilesError("That file is larger than 10 MB. Copy it another way.")
        return {"name": os.path.basename(str(path).rstrip("/")) or p.name, "data": base64.b64encode(data).decode()}

    def put(self, name, data, path="") -> dict:
        folder = self._real(path)
        name = os.path.basename(str(name).replace("\\", "/")).strip() or "file"
        if name in (".", "..") or "\0" in name:
            raise FilesError("That name cannot be used.")
        if not folder.is_dir():
            raise FilesError(f"There is no folder {folder}.")
        raw = base64.b64decode(data)
        if len(raw) > MOST:
            raise FilesError("That file is too large to add this way (10 MB at most).")
        stem, dot, ext = name.rpartition(".")
        for n in range(1, 1000):
            target = folder / (name if n == 1 else f"{stem} ({n}).{ext}" if dot and stem else f"{name} ({n})")
            try:
                with open(target, "xb") as f:        # never over something that is there
                    f.write(raw)
                return {"name": target.name}
            except FileExistsError:
                continue
        raise FilesError("There are too many files with that name already.")

    def make(self, path) -> dict:
        p = self._thing(path)
        if os.path.lexists(p):
            raise FilesError("There is already something with that name.")
        p.mkdir()
        return {"result": "Made."}

    def move(self, path, to) -> dict:
        p, to = self._mine_to_move(path), self._thing(to)
        if os.path.lexists(to):
            raise FilesError("There is already something with that name.")
        if not to.parent.is_dir():
            raise FilesError(f"There is no folder {to.parent}.")
        if to.is_relative_to(p):
            raise FilesError("A folder cannot be put inside itself.")
        try:
            os.rename(p, to)
        except OSError as e:
            raise FilesError(f"Not moved: {e.strerror or e}.") from None
        return {"result": "Moved."}

    def drop(self, path) -> dict:
        """Into the machine's trash, from where it can be put back. Never deleted for good from here."""
        p = self._mine_to_move(path)
        try:
            r = subprocess.run(["gio", "trash", "--", str(p)], capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
        except FileNotFoundError:
            raise FilesError("This machine has no trash, so nothing was deleted. (It comes with the package libglib2.0-bin.)") from None
        except subprocess.TimeoutExpired:
            raise FilesError("That took too long. Look again whether it is gone.") from None
        if r.returncode or os.path.lexists(p):
            raise FilesError("It could not be put in the trash: " + (r.stderr.decode("utf-8", "replace").strip()[-200:] or "unknown reason"))
        return {"result": "In the trash."}
