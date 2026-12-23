"""The window's side of the connection: to this machine, or to another one over SSH."""
import io
import itertools
import json
import shlex
import socket
import tarfile
import threading
from pathlib import Path

from . import __version__
from .settings import data_dir

APP = "$HOME/.local/share/deskhand/app"


class LinkError(RuntimeError):
    pass


def _number(version: str) -> tuple:
    import re
    return tuple(int(n) for n in re.findall(r"\d+", str(version))[:3])


class Link:
    """Sends requests and hands replies and news to callbacks, always from its own reading thread."""

    def __init__(self, reader, writer, close, on_event):
        self._r, self._w, self._close, self._on_event = reader, writer, close, on_event
        self._ids, self._waiting, self._lock = itertools.count(1), {}, threading.Lock()
        self.closed = False

    def start(self):
        threading.Thread(target=self._read, daemon=True).start()

    def ask(self, op, then=None, **args):
        """`then(reply)` runs when the answer is here; reply["error"] is set if it failed."""
        n = next(self._ids)
        with self._lock:
            self._waiting[n] = then
            try:
                self._w(json.dumps({"op": op, "re": n, **args}, ensure_ascii=False).encode() + b"\n")
            except (OSError, EOFError):
                pass                              # the reading side reports the loss

    def close(self):
        self.closed = True
        self._close()

    def _read(self):
        try:
            for line in self._r:
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue                      # something a login script printed: not ours
                if not isinstance(msg, dict):
                    continue
                # One message that a handler chokes on must not end the reading: the window would look frozen
                # with nothing said. It is reported like any other error and the next message is read.
                try:
                    if "ev" in msg:
                        self._on_event(msg)
                        continue
                    then = self._waiting.pop(msg.get("re"), None)
                    if then:
                        then(msg)
                    elif msg.get("error"):
                        self._on_event({"ev": "error", "text": msg["error"]})
                except (OSError, EOFError):
                    raise
                except Exception as e:
                    try:
                        self._on_event({"ev": "error", "text": f"Deskhand could not handle a message from the machine "
                                                               f"({type(e).__name__}: {e}). If this repeats, update both sides."[:300]})
                    except Exception:
                        pass
        except (OSError, ValueError, EOFError):
            pass
        if not self.closed:
            self._on_event({"ev": "lost"})


def open_local(on_event) -> Link:
    from .engine import dial
    s = dial()
    return Link(s.makefile("r", encoding="utf-8"), s.sendall, lambda: s.shutdown(socket.SHUT_RDWR), on_event)


def bundle() -> bytes:
    """This program, packed to be installed on another machine."""
    root, buf = Path(__file__).resolve().parent.parent, io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        t.add(root / "install.sh", "install.sh")
        for f in sorted((root / "deskhand").glob("*.py")):
            t.add(f, f"deskhand/{f.name}")
    return buf.getvalue()


def read_invite(text: str) -> dict:
    """An invitation as the owner's window wrote it -> a machine for this window's list."""
    import base64
    try:
        raw = "".join(text.split())
        d = json.loads(base64.b64decode(raw.removeprefix("deskhand-invite:"), validate=True))
        m = {"name": f"{d['name']} at {d['host']}", "host": str(d["host"]), "user": str(d["user"]),
             "port": int(d.get("port") or 22), "key": "", "invite": {"key": str(d["key"]), "hostkey": str(d["hostkey"])}}
        if "PRIVATE KEY" not in m["invite"]["key"] or len(m["invite"]["hostkey"].split()) != 2 or not m["host"]:
            raise ValueError
        return m
    except (ValueError, KeyError, TypeError):
        raise LinkError("That is not a Deskhand invitation. Copy all of it, from deskhand-invite: to the end.") from None


def write_invite(got: dict, host: str, port: int) -> str:
    import base64
    d = {"name": got["name"], "host": host, "port": port, "user": got["user"], "key": got["key"], "hostkey": got["hostkey"]}
    return "deskhand-invite:" + base64.b64encode(json.dumps(d).encode()).decode()


def _open_invited(m, on_event, owner) -> Link:
    """A guest's connection: their own key, and only to the machine whose key is written in the invitation."""
    import base64
    import io as _io
    import paramiko
    inv = m["invite"]
    c = paramiko.SSHClient()
    kind, blob = inv["hostkey"].split()
    port = int(m.get("port") or 22)
    c.get_host_keys().add(m["host"] if port == 22 else f"[{m['host']}]:{port}", kind,
                          paramiko.PKey.from_type_string(kind, base64.b64decode(blob)))
    c.set_missing_host_key_policy(paramiko.RejectPolicy())
    owner.progress(f"Connecting to {m['host']}…")
    try:
        c.connect(hostname=m["host"], port=port, username=m["user"], timeout=10, banner_timeout=15, auth_timeout=30,
                  pkey=paramiko.Ed25519Key.from_private_key(_io.StringIO(inv["key"])), look_for_keys=False,
                  allow_agent=False)
        c.get_transport().set_keepalive(15)
        chan, version = _bridge(c, m)
    except paramiko.BadHostKeyException:
        c.close()
        raise LinkError(f"{m['host']} is not the machine this invitation was made for, so I did not connect.") from None
    except paramiko.AuthenticationException:
        c.close()
        raise LinkError("The machine did not accept this invitation. The owner may have withdrawn it.") from None
    except LinkError:
        c.close()
        raise
    except (OSError, paramiko.SSHException, EOFError) as e:
        c.close()
        raise LinkError(f"Could not connect to {m['host']}. {e}") from None
    if version != __version__:
        c.close()
        raise LinkError(f"{m['host']} runs Deskhand {version or '?'} and this window is {__version__}. "
                        "Both must be the same version: update the older one.")
    return Link(chan.makefile("rb", 1 << 16), chan.sendall, c.close, on_event)


def open_ssh(m, on_event, owner) -> Link:
    """`owner` answers questions: password(text), trust(text), install(text) and hears progress(text)."""
    import paramiko
    if m.get("invite"):
        return _open_invited(m, on_event, owner)
    known = data_dir() / "known_hosts"
    c = paramiko.SSHClient()
    c.load_system_host_keys()
    if known.exists():
        c.load_host_keys(str(known))

    class AskOnce(paramiko.MissingHostKeyPolicy):
        def missing_host_key(self, client, hostname, key):
            if not owner.trust(f"First connection to {m['host']}.\n\nIts {key.get_name()} key fingerprint is\n"
                               f"{key.fingerprint}\n\nConnect only if this is really your machine."):
                raise LinkError("Not connected.")
            client.get_host_keys().add(hostname, key.get_name(), key)
            client.save_host_keys(str(known))

    c.set_missing_host_key_policy(AskOnce())
    base = dict(hostname=m["host"], port=int(m.get("port") or 22), username=m["user"], timeout=10, banner_timeout=15,
                auth_timeout=30)
    owner.progress(f"Connecting to {m['host']}…")
    try:
        try:
            c.connect(**base, key_filename=m.get("key") or None)
        except paramiko.SSHException as e:
            # Without any key, paramiko reports "No authentication methods available" as a plain error.
            if not isinstance(e, paramiko.AuthenticationException) and "No authentication methods" not in str(e):
                raise
            for attempt in range(3):
                pw = owner.password(("That did not work. " if attempt else "")
                                    + f"Password for {m['user']}@{m['host']} (or the passphrase of your key file):")
                if pw is None:
                    raise LinkError("Not connected.") from None
                try:
                    c.connect(**base, password=pw, passphrase=pw, key_filename=m.get("key") or None)
                    break
                except (paramiko.AuthenticationException, paramiko.PasswordRequiredException):
                    continue
            else:
                raise LinkError("The machine did not accept the password.") from None
        c.get_transport().set_keepalive(15)
        for _ in range(2):
            chan, version = _bridge(c, m)
            if version == __version__:
                break
            if chan:
                chan.close()
            if version is not None and _number(version) > _number(__version__):
                # Never push an older Deskhand onto a machine that already has a newer one.
                raise LinkError(f"{m['host']} runs Deskhand {version}, which is newer than this window ({__version__}). "
                                "Update this window first: use its Update button, or get the latest release.")
            ask = (f"Deskhand is not on {m['host']} yet. Install it there now?\n\nIt goes into your own user folder "
                   "(~/.local/share/deskhand) and needs no administrator rights." if version is None else
                   f"{m['host']} runs Deskhand {version}, this window is {__version__}. Update the machine?\n\n"
                   "Work in progress there will be stopped.")
            if not owner.install(ask):
                raise LinkError("Not connected: Deskhand is missing or a different version there.")
            owner.progress(f"Installing Deskhand on {m['host']}…")
            _install(c)
        else:
            raise LinkError("Deskhand was installed there but does not start.")
    except LinkError:
        c.close()
        raise
    except paramiko.BadHostKeyException:
        c.close()
        raise LinkError(f"{m['host']} has a different key than last time, so I did not connect. If you reinstalled "
                        f"that machine, remove its line from {known} and try again.") from None
    except (OSError, paramiko.SSHException, EOFError) as e:
        c.close()
        raise LinkError(f"Could not connect to {m['host']}. {e}") from None
    return Link(chan.makefile("rb", 1 << 16), chan.sendall, c.close, on_event)


def _bridge(c, m):
    """Start the far end. Returns (channel, version); version is None when Deskhand is not there."""
    chan = c.get_transport().open_session()
    script = f'if [ -x "{APP}/run" ]; then exec "{APP}/run" bridge; else echo DESKHAND-MISSING; fi'
    chan.exec_command("sh -c " + shlex.quote(script))
    chan.settimeout(40)
    line = b""
    try:
        for _ in range(200_000):                 # skip anything the login scripts print
            b = chan.recv(1)
            if not b:
                break
            if b != b"\n":
                line += b
                continue
            if line.strip() == b"DESKHAND-MISSING":
                chan.close()
                return None, None
            if line.startswith(b'{"ev": "bridge"'):
                chan.settimeout(None)
                return chan, json.loads(line)["version"]
            line = b""
    except TimeoutError:
        pass
    err = chan.recv_stderr(2000).decode("utf-8", "replace").strip() if chan.recv_stderr_ready() else ""
    raise LinkError(f"Deskhand on {m['host']} did not start. {err[-400:]}")


def _install(c):
    chan = c.get_transport().open_session()
    chan.set_combine_stderr(True)
    chan.exec_command("sh -c " + shlex.quote(
        'd=$(mktemp -d) && cd "$d" && tar xzf - && sh install.sh engine; r=$?; rm -rf "$d"; exit $r'))
    chan.sendall(bundle())
    chan.shutdown_write()
    out = b""
    while data := chan.recv(4096):
        out = (out + data)[-3000:]
    if chan.recv_exit_status():
        raise LinkError("The installation there failed:\n" + out.decode("utf-8", "replace").strip()[-900:])
