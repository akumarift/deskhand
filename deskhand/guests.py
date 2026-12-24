"""Guests: people the owner invites to chat with models on this machine, and nothing else.

A guest gets a key of their own in the owner's ~/.ssh/authorized_keys. The line pins that key to one
command, the guest bridge, and switches off everything else SSH can do (shell, forwarding, terminal).
The engine then treats the connection as that guest: chats of their own with the models the owner
allows. No files, no commands, no screen, no settings, no notes."""
import os
import re
import threading
import time
from pathlib import Path

MARK = "deskhand-guest:"
_lock = threading.Lock()                   # one change to the keys file at a time
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,23}")


class GuestError(ValueError):
    pass


def clean_name(text: str) -> str:
    name = re.sub(r"[^a-z0-9]+", "-", str(text).strip().lower()).strip("-")[:24]
    if not NAME.fullmatch(name):
        raise GuestError("Give the guest a short name made of letters and numbers.")
    return name


def keys_file() -> Path:
    return Path(os.environ.get("DESKHAND_AUTHORIZED_KEYS") or Path.home() / ".ssh" / "authorized_keys")


def _lines() -> list:
    try:
        return keys_file().read_text("utf-8").splitlines()
    except OSError:
        return []


def _write(lines) -> None:
    f = keys_file()
    if f.is_symlink():                              # a key file kept elsewhere and linked here: that file is written, the link stays
        f = f.resolve()
    f.parent.mkdir(mode=0o700, exist_ok=True)
    backup = f.with_name("authorized_keys.before-deskhand")
    if f.exists() and not backup.exists() and MARK not in f.read_text("utf-8", "replace"):
        backup.write_bytes(f.read_bytes())          # the file as it was before Deskhand first touched it
        backup.chmod(0o600)
    tmp = f.with_name(f".authorized_keys.{os.getpid()}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        h.write("\n".join(lines) + ("\n" if lines else ""))
    os.replace(tmp, f)
    if not lines and not backup.exists():
        f.unlink()                                  # there was no such file before the first guest: leave none behind


def invite(name: str, run: Path) -> dict:
    """Make a key for this guest and let it start the guest bridge, and only that. Returns what the guest needs."""
    from cryptography.hazmat.primitives import serialization as s
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    if not re.fullmatch(r"[A-Za-z0-9_./-]+", str(run)):
        raise GuestError("Deskhand is installed in a folder with unusual characters, so guests cannot be invited.")
    try:
        host_key = " ".join(Path("/etc/ssh/ssh_host_ed25519_key.pub").read_text().split()[:2])
    except OSError:
        host_key = ""
    if len(host_key.split()) != 2:
        raise GuestError("This machine's SSH key could not be read (/etc/ssh/ssh_host_ed25519_key.pub), so an "
                         "invitation could not say which machine it is for. Is the SSH server installed?")
    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes(s.Encoding.OpenSSH, s.PublicFormat.OpenSSH).decode()
    private = key.private_bytes(s.Encoding.PEM, s.PrivateFormat.OpenSSH, s.NoEncryption()).decode()
    line = f'command="{run} bridge-guest {name}",restrict {public} {MARK}{name}'
    with _lock:
        _write([x for x in _lines() if not x.rstrip().endswith(MARK + name)] + [line])
    return {"name": name, "key": private, "hostkey": host_key, "user": os.environ.get("USER") or Path.home().name,
            "added": int(time.time())}


def remove(name: str) -> None:
    with _lock:
        lines = _lines()
        kept = [x for x in lines if not x.rstrip().endswith(MARK + name)]
        if kept != lines:
            _write(kept)


def has_key(name: str) -> bool:
    return any(x.rstrip().endswith(MARK + name) for x in _lines())
