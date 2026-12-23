"""A computer of their own for each person the owner invites: a container (Podman, run without root) with a
private folder, in which the model's file tools and commands work for that person.

What is not in the container does not exist for them: the owner's files, other users, keys, Deskhand's settings,
other people's containers. The container has NO network of its own. Programs in it are pointed at a proxy
that leads through a socket file to `Gate` here, which checks every destination: public addresses on the web
ports pass, everything private, local or on the owner's own networks is refused. So `pip`, `apt`, `git` over
https and web pages work, and the owner's network cannot be seen from inside.

Limits are per person and enforced by the system (memory, processors, number of processes). Disk space is checked
by Deskhand before each command, since nothing else can cap a folder without root.

Podman calls are plain command lines: nothing here needs a daemon, a socket or special rights."""
import hashlib
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from .settings import data_dir

BASE = "docker.io/library/ubuntu:24.04"
HOME = "/home/me"
PORTS = {80, 443}
AT_ONCE = 3                                  # people's commands running at the same moment; the next one waits
IDLE = 900                                   # a container nobody has used for this long is stopped
DEFAULTS = {"memory": 2, "cpus": 2, "disk": 5}             # GB, processors, GB
FILES_MOST = 300_000                         # entries in a person's folder: a million empty files are a full disk too
GATE_MOST = 32                               # connections one person may have open through the gate
GATE_IDLE = 300                              # seconds a connection may stay silent
FILE = '''FROM {base}
ENV DEBIAN_FRONTEND=noninteractive HOME=/home/me LANG=C.UTF-8 PIP_BREAK_SYSTEM_PACKAGES=1 PIP_USER=1 \
    PYTHONUSERBASE=/home/me/.local NPM_CONFIG_PREFIX=/home/me/.npm-global PATH=/home/me/.local/bin:/home/me/.npm-global/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip python3-venv git curl wget \\
    ca-certificates build-essential nano less unzip zip jq nodejs npm procps file && rm -rf /var/lib/apt/lists/*
COPY tools.py files.py net.py /usr/local/lib/dh/
RUN mkdir -p /home/me /run/dh && chown 1000:1000 /home/me
USER 1000:1000
WORKDIR /home/me
CMD ["python3", "/usr/local/lib/dh/net.py"]
'''
PROXY = {"http_proxy": "http://127.0.0.1:3128", "https_proxy": "http://127.0.0.1:3128",
         "HTTP_PROXY": "http://127.0.0.1:3128", "HTTPS_PROXY": "http://127.0.0.1:3128", "no_proxy": "localhost,127.0.0.1"}
_turn = threading.Semaphore(AT_ONCE)
_lock = threading.RLock()
_boxes = {}                                  # name -> Box
_building = {"state": "", "error": ""}       # "", "building", "ready", "failed"


class BoxError(Exception):
    pass


def podman(*args, timeout=60, stdin=None) -> subprocess.CompletedProcess:
    return subprocess.run(["podman", *args], capture_output=True, input=stdin, timeout=timeout)


def available() -> str:
    """Why people cannot have containers on this machine, or ""."""
    if not shutil.which("podman"):
        return "Podman is not installed on this machine (sudo apt install podman)."
    try:
        if podman("info", "--format", "{{.Host.Security.Rootless}}", timeout=20).stdout.strip() != b"true":
            return "Podman does not run without root for this user."
    except (OSError, subprocess.SubprocessError):
        return "Podman did not answer."
    return ""


def _sources() -> dict:
    here = Path(__file__).parent
    return {"tools.py": (here / "tools.py").read_bytes(), "files.py": (here / "_box_files.py").read_bytes(),
            "net.py": (here / "_box_net.py").read_bytes()}


def image() -> str:
    """The name of the image for this version of the tools inside (their content is in the name)."""
    h = hashlib.sha256(FILE.encode() + b"".join(v for _, v in sorted(_sources().items()))).hexdigest()[:12]
    return f"localhost/deskhand-box:{h}"


def image_ready() -> bool:
    try:
        return podman("image", "exists", image(), timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def build(wait=False) -> str:
    """Make the image if it is not there yet (a few minutes, once per version). Returns the state:
    "ready", "building" or "failed: why"."""
    with _lock:
        if image_ready():
            _building["state"] = "ready"
            return "ready"
        if _building["state"] == "building":
            started = False
        else:
            _building.update(state="building", error="")
            started = True

    def work():
        try:
            with tempfile.TemporaryDirectory() as d:
                for name, data in _sources().items():
                    (Path(d) / name).write_bytes(data)
                (Path(d) / "Containerfile").write_text(FILE.format(base=BASE))
                r = podman("build", "-q", "-t", image(), d, timeout=1800)
            if r.returncode:
                raise BoxError((r.stderr or r.stdout).decode("utf-8", "replace").strip()[-400:])
            _building["state"] = "ready"
        except (OSError, subprocess.SubprocessError, BoxError) as e:
            _building.update(state="failed", error=str(e) or type(e).__name__)
    if started:
        t = threading.Thread(target=work, daemon=True)
        t.start()
        if wait:
            t.join()
    elif wait:
        while _building["state"] == "building":
            time.sleep(0.5)
    return _building["state"] + (": " + _building["error"] if _building["state"] == "failed" else "")


# ---- the way out to the internet -----------------------------------------------------------------------
def public(host: str) -> list:
    """The addresses of this name that are on the open internet. Empty if any of them is not: a name that
    answers with a private address among its public ones is refused whole. IPv4 only: the special forms of IPv6
    that wrap a local address (::127.0.0.1, 64:ff9b::…, 2002::…) are not worth the risk for the few sites without IPv4."""
    try:
        infos = socket.getaddrinfo(host, None, family=socket.AF_INET, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return []
    out = []
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        # is_global is False for private, loopback, link-local, shared (100.64/10: Tailscale), multicast, reserved
        if not ip.is_global or ip.is_multicast:
            return []
        out.append(str(ip))
    return out


class Gate:
    """Listens on one person's socket file and lets their web traffic out, to public addresses only."""

    def __init__(self, path: Path, allowed=lambda: True):
        self.path, self.allowed, self.srv, self.count = path, allowed, None, 0
        self.room, self.open_now = threading.Semaphore(GATE_MOST), set()

    def open(self):
        self.close()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.unlink(missing_ok=True)
        s = socket.socket(socket.AF_UNIX)
        s.bind(str(self.path))
        os.chmod(self.path, 0o666)               # the container's users are other user ids as seen from outside
        s.listen(64)
        self.srv = s
        threading.Thread(target=self._accept, args=(s,), daemon=True).start()

    def close(self):
        s, self.srv = self.srv, None
        if s:
            try:
                s.close()
            except OSError:
                pass
        self.path.unlink(missing_ok=True)

    def cut(self):
        """Close what is open now: the owner switched this person's internet off, or their account."""
        for c in list(self.open_now):
            try:
                c.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def _accept(self, s):
        while self.srv is s:
            try:
                c, _ = s.accept()
            except OSError:
                if self.srv is not s:
                    return
                time.sleep(0.5)                  # out of file handles for a moment: the gate stays, the caller waits
                continue
            if not self.room.acquire(blocking=False):   # too many at once from this person: the newest is turned away
                self._say(c, 429, "Too many connections at once")
                continue
            threading.Thread(target=self._guarded, args=(c,), daemon=True).start()

    def _guarded(self, c):
        self.open_now.add(c)
        try:
            self._serve(c)
        finally:
            self.open_now.discard(c)
            self.room.release()

    @staticmethod
    def _say(c, code, words):
        try:
            c.sendall(f"HTTP/1.1 {code} {words}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
        except OSError:
            pass
        c.close()

    def _serve(self, c):
        try:
            c.settimeout(10)
            head, until = b"", time.monotonic() + 20          # the whole request line and headers within 20 s, not 20 s a byte
            while b"\r\n\r\n" not in head and len(head) < 65536:
                if time.monotonic() > until:
                    return c.close()
                part = c.recv(4096)
                if not part:
                    return c.close()
                head += part
            first, rest = head.split(b"\r\n", 1)
            method, target, _ = first.decode("latin-1").split(" ", 2)
        except (OSError, ValueError):
            return c.close()
        if not self.allowed():
            return self._say(c, 403, "The owner has not given this account internet")
        tunnel = method.upper() == "CONNECT"
        if tunnel:
            host, _, port = target.rpartition(":")
            path = ""
        else:
            m = re.fullmatch(r"http://([^/]+)(/.*)?", target, re.I)
            if not m:
                return self._say(c, 400, "Only web addresses pass")
            host, _, port = m.group(1).rpartition(":") if ":" in m.group(1).split("]")[-1] else (m.group(1), "", "80")
            path = m.group(2) or "/"
        host = host.strip("[]")
        try:
            port = int(port or 80)
        except ValueError:
            return self._say(c, 400, "Bad port")
        if port not in PORTS:
            return self._say(c, 403, "Only web ports 80 and 443 pass")
        ips = public(host)
        if not ips:
            return self._say(c, 403, "Not an address on the open internet")
        try:
            up = socket.create_connection((ips[0], port), timeout=15)     # the address that was checked, not the name again
        except OSError:
            return self._say(c, 502, "Could not connect")
        self.count += 1
        try:
            if tunnel:
                c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                lead = head.split(b"\r\n\r\n", 1)[1]
            else:                                # the request goes on as written, to the path only; one request per connection
                lines = [l for l in rest.split(b"\r\n\r\n", 1)[0].split(b"\r\n")
                         if not l.lower().startswith((b"proxy-", b"connection:"))]
                body = rest.split(b"\r\n\r\n", 1)[1] if b"\r\n\r\n" in rest else b""
                lead = (f"{method} {path} HTTP/1.1\r\n".encode("latin-1") + b"\r\n".join(lines)
                        + b"\r\nConnection: close\r\n\r\n" + body)
            if lead:
                up.sendall(lead)
            self.open_now.add(up)
            c.settimeout(GATE_IDLE)              # a connection that says nothing for this long is closed
            up.settimeout(GATE_IDLE)
            t = threading.Thread(target=_pipe, args=(c, up), daemon=True)
            t.start()
            _pipe(up, c)
            t.join(2)
        except OSError:
            pass
        finally:
            self.open_now.discard(up)
            for s in (c, up):
                try:
                    s.close()
                except OSError:
                    pass


def usage(folder: Path) -> tuple:
    """(bytes on disk, entries) of a person's folder, as the system counts them: every file and folder takes at
    least a block, and nothing they do to permissions hides it (the count runs with the rights of their container)."""
    try:
        a = podman("unshare", "du", "-s", "--block-size=1", str(folder), timeout=60).stdout.split()
        b = podman("unshare", "du", "-s", "--inodes", str(folder), timeout=60).stdout.split()
        return int(a[0]), int(b[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return 0, 0


def _pipe(a, b):
    try:
        while data := a.recv(65536):
            b.sendall(data)
    except OSError:
        pass
    for s in (a, b):
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


# ---- one person's container ------------------------------------------------------------------------------
class Box:
    def __init__(self, name: str, limits: dict | None = None, internet=lambda: False, tag: str = ""):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", name) or not re.fullmatch(r"[a-z0-9]{0,12}", tag):
            raise BoxError("That name cannot have a container.")
        # the tag belongs to one invitation: a new person under an old name never gets the old one's container
        self.name, self.id, self.lock = name, "deskhand-" + name + ("-" + tag if tag else ""), threading.RLock()
        self.dir = data_dir() / "guests" / name
        self.files, self.run_dir = self.dir / "files", self.dir / "run"
        self.limits = {**DEFAULTS, **{k: v for k, v in (limits or {}).items() if k in DEFAULTS and v}}
        self.gate = Gate(self.run_dir / "proxy.sock", internet)
        self.used, self._size = 0.0, (0.0, 0, 0)

    # -- life
    def _state(self) -> str:
        r = podman("container", "inspect", "-f", "{{.State.Status}}|{{.ImageName}}|{{.HostConfig.Memory}}|{{.HostConfig.NanoCpus}}",
                   self.id, timeout=20)
        return r.stdout.decode().strip() if r.returncode == 0 else ""

    def up(self):
        """Make sure the container is there and running, with the limits it should have."""
        if (why := available()):
            raise BoxError(why)
        state = build()
        if state != "ready":
            raise BoxError("The computers for people are still being set up on this machine (once, a few minutes). "
                           "Try again shortly." if state == "building" else f"Setting up did not work: {state}")
        try:
            with self.lock:
                self._up()
        except subprocess.SubprocessError as e:
            raise BoxError(f"The container did not answer in time ({type(e).__name__}). Try again.") from None

    def _up(self):
        self.files.mkdir(parents=True, exist_ok=True)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        if self.gate.srv is None:
            self.gate.open()
        want = f"{image()}|{int(self.limits['memory'] * 1024 ** 3)}|{int(self.limits['cpus'] * 1e9)}"
        status, _, have = self._state().partition("|")
        if status and have != want:                # another version of the tools, or other limits: made again (the files stay)
            podman("rm", "-f", "-t", "0", self.id, timeout=60)
            status = ""
        if not status:
            r = podman(
                "run", "-d", "--name", self.id, "--hostname", self.name, "--network", "none",
                "--memory", f"{self.limits['memory']}g", "--memory-swap", f"{self.limits['memory']}g",
                "--cpus", str(self.limits["cpus"]), "--pids-limit", "512",
                # An ordinary user inside, with no special rights at all: outside it is a user id that owns nothing
                # but this person's folder (not the owner's own id, which root in the container would be).
                "--user", "1000:1000", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                # The system inside cannot be written to. What a person keeps is in their folder, where it is counted;
                # scratch space is memory, inside their memory limit.
                "--read-only", "--read-only-tmpfs=false",
                "--tmpfs", "/tmp:rw,nosuid,nodev,size=256m,mode=1777", "--tmpfs", "/var/tmp:rw,nosuid,nodev,size=64m,mode=1777",
                "--tmpfs", "/run:rw,nosuid,nodev,size=8m,mode=755",
                "-v", f"{self.files}:{HOME}:rw,U,nosuid,nodev", "-v", f"{self.run_dir}:/run/dh:ro",
                "--label", "deskhand=box", image(), timeout=180)
            if r.returncode:
                raise BoxError("The container could not be started: " + r.stderr.decode("utf-8", "replace").strip()[-300:])
        elif status != "running":
            r = podman("start", self.id, timeout=60)
            if r.returncode:
                raise BoxError("The container could not be started: " + r.stderr.decode("utf-8", "replace").strip()[-300:])
        self.used = time.monotonic()

    def down(self):
        with self.lock:
            try:
                podman("stop", "-t", "0", self.id, timeout=60)
            except (OSError, subprocess.SubprocessError):
                pass
            self.gate.cut()
            self.gate.close()

    def remove(self):
        """The container goes; the person's files stay where they are (the caller sets them aside)."""
        with self.lock:
            try:
                podman("rm", "-f", "-t", "0", self.id, timeout=90)
            except (OSError, subprocess.SubprocessError):
                pass
            self.gate.cut()
            self.gate.close()
            try:
                return podman("container", "exists", self.id, timeout=20).returncode != 0
            except (OSError, subprocess.SubprocessError):
                return False

    # -- space
    def size(self) -> int:
        """Bytes on disk in the person's folder, counted at most twice a minute."""
        now = time.monotonic()
        if now - self._size[0] > 30:
            self._size = (now, *usage(self.files))
        return self._size[1]

    def full(self) -> str:
        size = self.size()
        if size > self.limits["disk"] * 1024 ** 3:
            return (f"Your space here is full ({size / 1024 ** 3:.1f} of {self.limits['disk']:g} GB). "
                    "Delete something first.")
        if self._size[2] > FILES_MOST:
            return f"There are more than {FILES_MOST:,} files and folders in your space here. Delete some first."
        return ""

    # -- work
    def run(self, command: str, stopped, limit: float = 120) -> str:
        """One command inside, as shell.run does it outside: with a time limit and a Stop that works."""
        out = self._run(command, stopped, limit)
        # podman's own complaint and nothing else (a command that merely prints these words is not meant)
        if re.match(r"Exit code (125|126|127|255)\.\nError: (OCI runtime error|container state improper|can only create exec)", out) \
                and len(out) < 600:
            # The container cannot take another process (a command filled it with its own: a fork bomb) or has
            # fallen over. It is started afresh, the files stay, and the command gets one more go.
            self.down()
            out = self._run(command, stopped, limit)
        return out

    def _run(self, command: str, stopped, limit: float) -> str:
        self.up()
        waited = time.monotonic()
        while not _turn.acquire(timeout=0.2):
            if stopped():
                return "Stopped by the user."
            if time.monotonic() - waited > 600:
                return "Not run: other people's commands kept this machine busy for ten minutes. Try again."
        try:
            env = [x for k, v in PROXY.items() for x in ("-e", f"{k}={v}")]
            with tempfile.TemporaryFile() as out:
                p = subprocess.Popen(["podman", "exec", "-w", HOME, *env, self.id, "bash", "-lc", command],
                                     stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
                end, note, look, over = time.monotonic() + limit, "", time.monotonic() + 10, ""
                while p.poll() is None:
                    flood = os.fstat(out.fileno()).st_size > 200_000_000
                    if time.monotonic() > look:      # a command that fills the person's space is stopped while it runs
                        self._size, look = (0.0, self._size[1], self._size[2]), time.monotonic() + 15
                        over = self.full()
                    if stopped() or time.monotonic() > end or flood or over:
                        note = ("Stopped by the user." if stopped() else "Stopped: it wrote more than 200 MB of output."
                                if flood else "Stopped: " + over if over else f"Stopped after {limit:g} seconds.")
                        p.kill()
                        # what it started inside goes too: the container is stopped and comes back with the next command
                        self.down()
                        try:
                            p.wait(10)
                        except subprocess.TimeoutExpired:
                            pass
                        break
                    time.sleep(0.05)
                size = out.seek(0, os.SEEK_END)
                out.seek(max(0, size - 12000))
                text = out.read().decode("utf-8", "replace").strip()
            self.used = time.monotonic()
            self._size = (0.0, self._size[1], self._size[2])   # count again next time: the command may have written a lot
            return f"{note or f'Exit code {p.returncode}.'}\n{text or '(no output)'}"
        finally:
            _turn.release()

    def tool(self, op: str, args: dict, timeout=40, again=True, most=6_000_000) -> dict:
        """One request to the file tools inside."""
        self.up()
        # The answer is read up to a few megabytes and no further: whatever sits at that path inside, it cannot
        # make the engine hold gigabytes.
        try:
            p = subprocess.Popen(["podman", "exec", "-i", "-w", HOME, self.id, "python3", "/usr/local/lib/dh/files.py"],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as e:
            return {"error": f"The container could not be reached ({type(e).__name__})."}
        got, err, end = [], [], time.monotonic() + timeout

        def read(pipe, into, cap):
            n = 0
            while chunk := pipe.read(65536):
                n += len(chunk)
                if n <= cap:
                    into.append(chunk)
                else:
                    into.append(None)
                    break
        readers = [threading.Thread(target=read, args=(p.stdout, got, most), daemon=True),
                   threading.Thread(target=read, args=(p.stderr, err, 20000), daemon=True)]
        for t in readers:
            t.start()
        try:
            p.stdin.write(json.dumps({"op": op, "args": args}).encode())
            p.stdin.close()
        except OSError:
            pass
        while p.poll() is None and time.monotonic() < end and None not in got:
            time.sleep(0.02)
        if p.poll() is None:
            p.kill()
            return {"error": "That took too long and was stopped." if None not in got else "The answer was too large."}
        for t in readers:
            t.join(2)
        self.used = time.monotonic()
        if None in got:
            return {"error": "The answer was too large."}
        out, said = b"".join(got), b"".join(x for x in err if x)
        try:
            return json.loads(out.decode("utf-8", "replace"))
        except ValueError:
            if again and b"OCI runtime error" in said:                    # full of processes: afresh, once
                self.down()
                return self.tool(op, args, timeout, again=False, most=most)
            return {"error": "The file tools in the container did not answer: "
                             + (said or out).decode("utf-8", "replace").strip()[-200:]}


def box(name: str, limits: dict | None = None, internet=lambda: False, tag: str = "") -> Box:
    """The one Box object of a person (so that its gate and its counters are shared by all their chats), with the
    limits and the internet switch as they are set now. To look only, use `peek`."""
    with _lock:
        b = _boxes.get(name)
        if b is not None and b.id != Box(name, tag=tag).id:           # the same name, another invitation
            _boxes.pop(name)
            threading.Thread(target=b.remove, daemon=True).start()
            b = None
        if b is None:
            b = _boxes[name] = Box(name, limits, internet, tag)
        else:
            b.limits = {**DEFAULTS, **{k: v for k, v in (limits or {}).items() if k in DEFAULTS and v}}
            b.gate.allowed = internet
        return b


def peek(name: str):
    """The Box of this person if they have used theirs since the engine started, else None. Changes nothing."""
    return _boxes.get(name)


def forget(name: str, tag: str = "") -> bool:
    """The container goes, now. True when it is really gone. The person's files stay in their folder."""
    with _lock:
        b = _boxes.pop(name, None)
    return bool((b or Box(name, tag=tag)).remove())


def sweep():
    """Stop the containers nobody has used for a while, and any whose person has filled their space meanwhile
    (a program left running in the background can do that). Called every few seconds by the engine."""
    for b in list(_boxes.values()):
        if not b.used:
            continue
        if time.monotonic() - b.used > IDLE:
            b.used = 0.0
            b.down()
        elif time.monotonic() - b._size[0] > 60 and b.full():
            b.down()                             # their next command says why and starts it again


def stop_all():
    for b in list(_boxes.values()):
        b.down()


def stop_strays():
    """Containers left running by an engine that is gone: nobody is behind their internet gate any more.
    They are stopped; each comes back with its person's next command."""
    try:
        ids = podman("ps", "-q", "--filter", "label=deskhand=box", timeout=30).stdout.decode().split()
        known = {b.id for b in _boxes.values() if b.used}
        names = podman("ps", "--format", "{{.Names}}", "--filter", "label=deskhand=box", timeout=30).stdout.decode().split()
        for n in names:
            if n not in known:
                podman("stop", "-t", "0", n, timeout=60)
        return len(ids)
    except (OSError, subprocess.SubprocessError):
        return 0
