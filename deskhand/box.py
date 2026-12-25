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

# The base system, by its exact content (Ubuntu 24.04 as of 23 December 2026): a changed image under the same tag
# would otherwise supply the very programs the limits rely on.
BASE = "docker.io/library/ubuntu@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09"
SECCOMP = "/usr/share/containers/seccomp.json"
HOME = "/home/me"
PORTS = {80, 443}
PERIOD = 10000                                   # microseconds in which a container's processor share is dealt out
AT_ONCE = 3                                  # people's commands running at the same moment; the next one waits
IDLE = 900                                   # a container nobody has used for this long is stopped
DEFAULTS = {"memory": 2, "cpus": 2, "disk": 5}             # GB, processors, GB
FILES_MOST = 300_000                         # entries in a person's folder: a million empty files are a full disk too
GATE_MOST = 32                               # connections one person may have open through the gate
GATE_IDLE = 300                              # seconds a connection may stay silent in BOTH directions
RESERVE = 20 * 1024 ** 3                     # free space the machine keeps whatever people's containers do
PY = ["/usr/bin/python3", "-I"]              # the file tools inside: this python, deaf to what is in the person's folder
FILE = '''FROM {base}
ENV DEBIAN_FRONTEND=noninteractive HOME=/home/me LANG=C.UTF-8 PIP_BREAK_SYSTEM_PACKAGES=1 PIP_USER=1 \
    PYTHONUSERBASE=/home/me/.local NPM_CONFIG_PREFIX=/home/me/.npm-global PATH=/home/me/.local/bin:/home/me/.npm-global/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip python3-venv git curl wget \\
    ca-certificates build-essential nano less unzip zip jq nodejs npm procps file && rm -rf /var/lib/apt/lists/*
COPY tools.py files.py net.py /usr/local/lib/dh/
RUN mkdir -p /home/me /run/dh && chown 1000:1000 /home/me
USER 1000:1000
WORKDIR /home/me
CMD ["/usr/bin/python3", "-I", "/usr/local/lib/dh/net.py"]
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


_can = [0.0, ""]


def available() -> str:
    """Why people cannot have containers on this machine, or "". A yes is remembered for a while: asking podman
    takes more than half a second, and this is asked before every command."""
    if _can[0] and time.monotonic() - _can[0] < 600:
        return ""
    why = _available()
    _can[0] = 0.0 if why else time.monotonic()
    return why


def _available() -> str:
    if not shutil.which("podman"):
        return "Podman is not installed on this machine (sudo apt install podman)."
    try:
        if podman("info", "--format", "{{.Host.Security.Rootless}}", timeout=20).stdout.strip() != b"true":
            return "Podman does not run without root for this user."
    except (OSError, subprocess.SubprocessError):
        return "Podman did not answer."
    return ""


def filter_file() -> str:
    """A system-call filter for people's containers: the machine's usual one for containers, minus everything
    that makes new namespaces or mounts. Inside a namespace of its own a program is "root" there, which is no way
    out by itself but opens parts of the kernel that most ways out have come through. "" where it cannot be made."""
    out = data_dir() / "box-seccomp.json"
    try:
        if out.exists() and out.stat().st_mtime >= os.stat(SECCOMP).st_mtime and out.stat().st_mtime >= os.stat(__file__).st_mtime:
            return str(out)
        d = json.loads(Path(SECCOMP).read_text())
        gone = {"unshare", "setns", "mount", "umount", "umount2", "pivot_root", "clone", "clone3", "move_mount", "open_tree",
                "fsopen", "fsmount", "fsconfig", "fspick", "mount_setattr", "chroot", "bpf", "perf_event_open", "userfaultfd",
                "keyctl", "add_key", "request_key", "ptrace", "process_vm_readv", "process_vm_writev", "kexec_load",
                "init_module", "finit_module", "delete_module", "swapon", "swapoff", "reboot", "name_to_handle_at",
                "open_by_handle_at", "io_uring_setup", "io_uring_enter", "io_uring_register", "socket", "fallocate"}
        rules = []
        for r in d.get("syscalls", []):
            names = [n for n in r.get("names", []) if n not in gone]
            if names:
                rules.append({**r, "names": names})
        # new threads and processes, yes; with a new namespace of any kind, no (the mask is every CLONE_NEW* flag)
        rules.append({"names": ["clone"], "action": "SCMP_ACT_ALLOW",
                      "args": [{"index": 0, "value": 0x7E020000, "valueTwo": 0, "op": "SCMP_CMP_MASKED_EQ"}]})
        rules.append({"names": ["clone3"], "action": "SCMP_ACT_ERRNO", "errnoRet": 38})      # "not there": programs fall back to clone
        # Reserving disk space without writing it takes a gigabyte a millisecond, faster than anything can watch.
        # "Not supported here": programs then write the space out, which can be seen and stopped.
        rules.append({"names": ["fallocate"], "action": "SCMP_ACT_ERRNO", "errnoRet": 95})
        # Sockets of the ordinary kinds only (local, internet, the kernel's own notices). The container has no
        # network, but some kinds of socket do not ask whether there is one: AF_VSOCK reached the machine itself.
        for family in (1, 2, 10, 16):
            rules.append({"names": ["socket"], "action": "SCMP_ACT_ALLOW",
                          "args": [{"index": 0, "value": family, "op": "SCMP_CMP_EQ"}]})
        d["syscalls"] = rules
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(d))
        return str(out)
    except (OSError, ValueError, KeyError):
        return ""


def filter_mark() -> str:
    """A few letters that change when the filter does, kept on each container: one made under an older filter is made again."""
    try:
        return hashlib.sha256(Path(filter_file()).read_bytes()).hexdigest()[:10]
    except OSError:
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
    if _building["state"] == "ready" and _building.get("image") == image():
        return "ready"                           # known already: no question to podman, no lock
    if image_ready():
        _building.update(state="ready", image=image())
        return "ready"
    with _lock:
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
            _building.update(state="ready", image=image())
            try:                                     # earlier versions of the image: gone, unless a container still uses one
                tags = podman("images", "--format", "{{.Repository}}:{{.Tag}}", "localhost/deskhand-box", timeout=30).stdout.decode().split()
                for t in tags:
                    if t != image():
                        podman("rmi", t, timeout=60)
            except (OSError, subprocess.SubprocessError):
                pass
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
_own = {"at": 0.0, "set": frozenset(), "busy": threading.Lock()}
OWN_EVERY = 600


def _own_tailscale(out: set) -> None:
    """Tailscale's local service knows how this machine is seen from outside. Nothing leaves the machine for it."""
    exe = shutil.which("tailscale")
    if not exe:
        return
    try:
        r = subprocess.run([exe, "status", "--json"], capture_output=True, text=True, timeout=3)
        for a in (json.loads(r.stdout).get("Self") or {}).get("Addrs") or []:
            out.add(a.rsplit(":", 1)[0].strip("[]"))
    except (OSError, ValueError, subprocess.SubprocessError, AttributeError):
        pass


def _own_router(out: set) -> None:
    """Ask the router for its outside address (NAT-PMP: one small packet to the gateway; many home routers answer)."""
    try:
        gate = ""
        for line in Path("/proc/net/route").read_text().splitlines()[1:]:
            f = line.split()
            if len(f) > 2 and f[1] == "00000000":
                gate = socket.inet_ntoa(bytes.fromhex(f[2])[::-1])
                break
        if not gate:
            return
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(1.0)
            s.sendto(b"\0\0", (gate, 5351))
            r, frm = s.recvfrom(64)
            if frm[0] == gate and len(r) >= 12 and r[1] == 128 and r[2:4] == b"\0\0":
                out.add(socket.inet_ntoa(r[8:12]))
    except (OSError, ValueError):
        pass


def _own_cards(out: set) -> None:
    """Addresses on this machine's own network cards: on a server with a public address, that address is this machine."""
    try:
        r = subprocess.run(["ip", "-j", "-4", "addr"], capture_output=True, text=True, timeout=3)
        for card in json.loads(r.stdout):
            for a in card.get("addr_info") or []:
                out.add(a.get("local") or "")
    except (OSError, ValueError, subprocess.SubprocessError, AttributeError, TypeError):
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))            # sends nothing: only asks which address would be used
            out.add(s.getsockname()[0])
    except OSError:
        pass


def _own_listed(out: set) -> None:
    """What the owner wrote down: "own_addresses" in engine.json, addresses or names (a dynamic-DNS name, say)."""
    try:
        listed = json.loads((data_dir() / "engine.json").read_text("utf-8")).get("own_addresses") or []
    except (OSError, ValueError, AttributeError):
        return
    for item in listed if isinstance(listed, list) else []:
        if not isinstance(item, str) or not item.strip():
            continue
        try:
            for info in socket.getaddrinfo(item.strip(), None, family=socket.AF_INET, type=socket.SOCK_STREAM):
                out.add(info[4][0])
        except (OSError, UnicodeError):
            pass


def _own_look() -> None:
    found = [set(), set(), set(), set()]
    ways = [threading.Thread(target=f, args=(found[i],), daemon=True)
            for i, f in enumerate((_own_tailscale, _own_router, _own_cards, _own_listed))]
    for t in ways:
        t.start()
    end = time.monotonic() + 4
    for t in ways:
        t.join(max(0.0, end - time.monotonic()))
    got = set()
    for one in found:
        for a in list(one):
            try:
                ip = ipaddress.ip_address(a)
            except ValueError:
                continue
            if ip.version == 4 and ip.is_global:
                got.add(str(ip))
    # An address seen once stays refused for this run: a way of asking that fails now and then must not open it again.
    _own["set"] = frozenset(_own["set"] | got)
    _own["at"] = time.monotonic()


def own() -> frozenset:
    """This machine's and its router's own addresses on the open internet. They pass every "is it public" test and
    still lead home: to the router's settings page, to a forwarded port, to this machine's own services. Looked up
    by local means only, the first time in line (a few seconds at most), afterwards in the background."""
    if not _own["at"]:
        with _own["busy"]:
            if not _own["at"]:
                _own_look()
    elif time.monotonic() - _own["at"] > OWN_EVERY and _own["busy"].acquire(blocking=False):
        def again():
            try:
                _own_look()
            finally:
                _own["busy"].release()
        _own["at"] = time.monotonic()
        threading.Thread(target=again, daemon=True).start()
    return _own["set"]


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
        if not ip.is_global or ip.is_multicast or str(ip) in own():
            return []
        out.append(str(ip))
    return out


class Line:
    """A lock that is handed on in the order people asked for it. With a plain lock a chat that runs one command
    after another could keep taking it, and a second chat of the same person waited its five minutes for nothing."""

    def __init__(self):
        self.c = threading.Condition()
        self.q = []
        self.held = False

    def acquire(self, blocking=True, stopped=lambda: False, limit=300.0) -> bool:
        with self.c:
            if not blocking:
                if self.held or self.q:
                    return False
                self.held = True
                return True
            me = object()
            self.q.append(me)
            end = time.monotonic() + limit
            try:
                while self.held or self.q[0] is not me:
                    if stopped() or time.monotonic() > end:
                        return False
                    self.c.wait(0.2)
                self.held = True
                return True
            finally:
                self.q.remove(me)
                self.c.notify_all()

    def release(self) -> None:
        with self.c:
            self.held = False
            self.c.notify_all()


class Gate:
    """Listens on one person's socket file and lets their web traffic out, to public addresses only."""

    def __init__(self, path: Path, allowed=lambda: True):
        self.path, self.allowed, self.srv, self.count = path, allowed, None, 0
        self.room, self.open_now = threading.Semaphore(GATE_MOST), set()

    def open(self):
        self.close()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.unlink(missing_ok=True)        # a file left there by a gate that is gone
        s = socket.socket(socket.AF_UNIX)
        s.bind(str(self.path))
        os.chmod(self.path, 0o666)               # the container's users are other user ids as seen from outside
        self.mine = os.stat(self.path).st_ino    # (a later gate at the same place is not ours to take away)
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
        try:
            if os.stat(self.path).st_ino == getattr(self, "mine", None):
                self.path.unlink()
        except OSError:
            pass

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
            seen = [time.monotonic()]            # closed when nothing has moved in either direction for GATE_IDLE
            t = threading.Thread(target=_pipe, args=(c, up, seen), daemon=True)
            t.start()
            _pipe(up, c, seen)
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


def usage(folder: Path):
    """(bytes on disk, entries) of a person's folder, as the system counts them: every file and folder takes at
    least a block, and nothing they do to permissions hides it (the count runs with the rights of their container).
    None when it could not be counted: the caller then keeps what it knew, or assumes the worst."""
    try:
        a = podman("unshare", "du", "-s", "--block-size=1", str(folder), timeout=60)
        b = podman("unshare", "du", "-s", "--inodes", str(folder), timeout=60)
        return int(a.stdout.split()[0]), int(b.stdout.split()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def free_space(folder: Path) -> int:
    try:
        st = os.statvfs(folder)
        return st.f_bavail * st.f_frsize
    except OSError:
        return 1 << 62


def _pipe(a, b, seen=None):
    """Pass bytes from a to b until one side ends. `seen` is the pair's shared clock: a side that is silent is
    not closed while the other still sends (a long download is one-way for minutes)."""
    seen = seen if seen is not None else [time.monotonic()]
    try:
        a.settimeout(15)
        while True:
            try:
                data = a.recv(65536)
            except TimeoutError:
                if time.monotonic() - seen[0] > GATE_IDLE:
                    break
                continue
            if not data:
                break
            seen[0] = time.monotonic()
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
        self.wrote = 0.0                         # when a command last ended: a while after it, the folder is counted often
        self.retired = False                     # switched off or removed: this object starts nothing any more
        self.tools = threading.Semaphore(2)      # file requests of this person at the same moment
        self.still = threading.Lock()            # held from holding the container still until it is let go or ended
        self.one = Line()                        # one command at a time for a person, in the order asked
        self.thawed = False

    # -- life
    def _state(self) -> str:
        r = podman("container", "inspect", "-f", "{{.State.Status}}|{{.ImageName}}|{{.HostConfig.Memory}}|{{.HostConfig.CpuQuota}}/{{.HostConfig.CpuPeriod}}"
                   '|{{index .Config.Labels "deskhand-filter"}}', self.id, timeout=20)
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
        if self.retired:
            raise BoxError("This account's computer has been switched off by the owner of the machine.")
        self.files.mkdir(parents=True, exist_ok=True)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        if self.gate.srv is None:
            self.gate.open()
        mark = filter_mark()
        if not mark:
            # No filter, no container: without it a program inside can make namespaces and mounts of its own.
            raise BoxError("People's containers cannot be started on this machine: its list of system calls that containers "
                           f"may use ({SECCOMP}) is missing, and Deskhand builds its own stricter one from it.")
        want = f"{image()}|{int(self.limits['memory'] * 1024 ** 3)}|{int(self.limits['cpus'] * PERIOD)}/{PERIOD}|{mark}"
        status, _, have = self._state().partition("|")
        # another version of the tools, other limits, or stuck half-way after a crash: made again (the files stay)
        if status and (have != want or status not in ("running", "exited", "created", "configured", "stopped")):
            podman("rm", "-f", "-t", "0", self.id, timeout=60)
            status = ""
        if not status:
            r = podman(
                "run", "-d", "--name", self.id, "--hostname", self.name, "--network", "none",
                "--memory", f"{self.limits['memory']}g", "--memory-swap", f"{self.limits['memory']}g",
                # The processor share is dealt out in hundredths of a second, not tenths: many writers at once spend
                # a tenth's share in a few milliseconds, and wrote 200 to 350 MB in that burst before anything saw it.
                "--cpu-period", str(PERIOD), "--cpu-quota", str(int(self.limits["cpus"] * PERIOD)), "--pids-limit", "512",
                # An ordinary user inside, with no special rights at all: outside it is a user id that owns nothing
                # but this person's folder (not the owner's own id, which root in the container would be).
                "--user", "1000:1000", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                "--security-opt", "seccomp=" + filter_file(), "--label", "deskhand-filter=" + mark,
                # A range of user ids of its own for each container: the limits the kernel keeps per user (file
                # watches, for one) are then per person, and no two people's files share an owner on the machine.
                "--userns", "auto:size=2000",
                # Nothing a container prints is kept by the machine's log (it was, uncounted, in the owner's journal).
                "--log-driver", "none",
                # The system inside cannot be written to. What a person keeps is in their folder, where it is counted;
                # scratch space is memory, inside their memory limit.
                "--read-only", "--read-only-tmpfs=false", "--no-hosts",
                "--tmpfs", "/tmp:rw,nosuid,nodev,size=256m,mode=1777", "--tmpfs", "/var/tmp:rw,nosuid,nodev,size=64m,mode=1777",
                "--tmpfs", "/run:rw,nosuid,nodev,size=8m,mode=755",
                "--tmpfs", "/dev/shm:rw,nosuid,nodev,size=64m,mode=1777",    # (programs that share memory between their workers need it)
                "-v", f"{self.files}:{HOME}:rw,U,nosuid,nodev", "-v", f"{self.run_dir}:/run/dh:ro",
                "--label", "deskhand=box", image(), timeout=180)
            if r.returncode:
                if not image_ready():                # the image is gone (cleared away): it is made again
                    _building.update(state="", image="")
                    build()
                    raise BoxError("The computers for people are being set up again on this machine. Try again shortly.")
                raise BoxError("The container could not be started: " + r.stderr.decode("utf-8", "replace").strip()[-300:])
        elif status != "running":
            r = podman("start", self.id, timeout=60)
            if r.returncode:                         # (met while it was still being stopped: once more, a moment later)
                time.sleep(0.7)
                r = podman("start", self.id, timeout=60)
            if r.returncode:
                raise BoxError("The container could not be started: " + r.stderr.decode("utf-8", "replace").strip()[-300:])
        self.used = time.monotonic()
        if status != "running" or not getattr(self, "ice", ""):
            self.ice = self._ice()
        if not self.thawed:
            # Once, the first time this engine meets the container: an engine that ended in the middle of a count
            # may have left it held still. Never later: that let it go in the middle of somebody's count (any
            # file request did, and 2 GB went into a 1 GB folder).
            self.thawed = True
            self.freeze(False)

    def _ice(self) -> str:
        """The file through which the system stops and starts everything in this container at once, in a fraction
        of a millisecond and with no program to start for it. "" where this user may not write it."""
        try:
            r = podman("container", "inspect", "-f", "{{.State.CgroupPath}}", self.id, timeout=20)
            for d in ("/sys/fs/cgroup" + r.stdout.decode().strip(),):
                f = d + "/cgroup.freeze"
                if r.returncode == 0 and d.endswith(".scope") and os.access(f, os.W_OK):
                    return f
        except (OSError, subprocess.SubprocessError):
            pass
        return ""

    def end(self) -> bool:
        """Everything in the container is killed by the system itself, held still or not, with no program started
        for it and nothing of podman's waited for."""
        try:
            with open(os.path.dirname(self.ice) + "/cgroup.kill", "w") as f:
                f.write("1")
            return True
        except (OSError, AttributeError, TypeError):
            return False

    def pids(self):
        """The machine's numbers of everything running in the container, read from the system's own list (asking
        podman can hang for a quarter of a minute while the container is held still). None if it cannot be read."""
        try:
            found, top = [], os.path.dirname(self.ice)
            for d, _, names in os.walk(top):
                if "cgroup.procs" in names:
                    with open(d + "/cgroup.procs") as f:
                        found += f.read().split()
            return found
        except (OSError, AttributeError, TypeError):
            return None

    def at_rest(self) -> bool:
        """Has everything in the container really stopped, after being held still?"""
        try:
            with open(os.path.dirname(self.ice) + "/cgroup.events") as f:
                return "frozen 1" in f.read()
        except (OSError, AttributeError, TypeError):
            return True

    def freeze(self, on: bool) -> bool:
        try:
            with open(self.ice, "w") as f:
                f.write("1" if on else "0")
            return True
        except (OSError, AttributeError, TypeError):
            return False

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
        """Bytes on disk in the person's folder, counted at most twice a minute. A count that fails keeps the last
        one; with none to keep, the folder counts as full."""
        now = time.monotonic()
        if not self.files.is_dir():
            return 0                             # nothing made yet
        if now - self._size[0] > 30:
            got = usage(self.files)
            if got is not None:
                self._size = (now, *got)
            elif not self._size[0]:
                self._size = (now, 1 << 60, 0)
            else:
                self._size = (now, self._size[1], self._size[2])
        return self._size[1]

    def full(self) -> str:
        size = self.size()
        if size > self.limits["disk"] * 1024 ** 3:
            return (f"Your space here is full ({min(size, 1 << 50) / 1024 ** 3:.1f} of {self.limits['disk']:g} GB). "
                    "Delete something first.")
        if self._size[2] > FILES_MOST:
            return f"There are more than {FILES_MOST:,} files and folders in your space here. Delete some first."
        if free_space(self.dir) < RESERVE:
            return "This machine is nearly out of disk space, so nothing more can be written here for now."
        return ""

    def room(self) -> int:
        """Bytes this person may still write, as far as is known."""
        return max(0, int(self.limits["disk"] * 1024 ** 3) - self._size[1])

    # -- work
    def run(self, command: str, stopped, limit: float = 120) -> str:
        """One command inside, as shell.run does it outside: with a time limit and a Stop that works."""
        out, said = self._run(command, stopped, limit)
        for _ in range(4):
            if not (said and "paused" in said):
                break
            # it was being held still for a count at that moment (their own other command's): again, after it
            with self.still:
                pass
            time.sleep(0.03)
            out, said = self._run(command, stopped, limit)
        if said:
            # podman itself could not start it (its own words, which a command cannot fake: the command's output
            # is kept apart): the container is full of processes or has fallen over. Afresh, once; the files stay.
            if self.one.acquire(blocking=False):     # (not under another command of theirs that has started meanwhile)
                try:
                    self.down()
                finally:
                    self.one.release()
            else:
                time.sleep(0.5)
            out, said = self._run(command, stopped, limit)
            if said:
                return "Not run: the container could not take the command (" + said[:200] + ")."
        return out

    def _run(self, command: str, stopped, limit: float) -> tuple:
        # One command at a time for a person; a second one (from another chat of theirs) waits its turn. Two at once
        # ended each other (what a command leaves running is killed when it is done, and that was everything in
        # the container), and the second could start on the first one's room: 2 GB in a 1 GB folder.
        if not self.one.acquire(stopped=stopped, limit=300):
            if stopped():
                return "Stopped by the user.", ""
            return "Not run: other commands of yours have been running here for five minutes. Try again when they are done.", ""
        try:
            return self._run1(command, stopped, limit)
        finally:
            self.one.release()

    def _run1(self, command: str, stopped, limit: float) -> tuple:
        self.up()
        if why := self.full():
            # Nothing that can write runs while the space is full: a command got half a gigabyte further each time
            # it was tried. Deleting has a way of its own (the delete_file tool, "My files").
            return "Not run: " + why.replace("Delete something first.", "Delete something first, with delete_file."), ""
        waited = time.monotonic()
        while not _turn.acquire(timeout=0.2):
            if stopped():
                return "Stopped by the user.", ""
            if time.monotonic() - waited > 600:
                return "Not run: other people's commands kept this machine busy for ten minutes. Try again.", ""
        try:
            env = [x for k, v in PROXY.items() for x in ("-e", f"{k}={v}")]
            with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
                # what the command writes, errors included, goes to `out`; `err` gets only what podman itself says
                cold = bool(getattr(self, "ice", ""))    # can be held still at once: then it is watched 200 times a second
                slack = (100 if cold else 20) * 1024 ** 2   # (where it cannot be held still, less is given away up front)
                free0, room = free_space(self.dir), self.room() + slack
                # No file this command (or anything it leaves running) writes can be larger than the room that is
                # left: the system itself stops the write there, however fast the disk is.
                cap = f"ulimit -f {max(1, room // 1024)}\n"
                # (not a login shell: nothing in the person's folder runs before or after the command by itself)
                # (the system's own shell by its full name: one of that name in the person's folder would not set the limit)
                before = set(self.pids() or ()) if cold else None
                p = subprocess.Popen(["podman", "exec", "-w", HOME, *env, self.id, "/usr/bin/bash", "-c", "exec 2>&1\n" + cap + command],
                                     stdin=subprocess.DEVNULL, stdout=out, stderr=err)
                end, note, recount = time.monotonic() + limit, "", 0.0
                begun = time.monotonic() + 1 if cold else 0.0    # (at the latest: a second from now)
                had, ghost = self._size[1], 0        # their folder at the last count; space gone that no count explains
                seen, fast = free0, False
                while p.poll() is None:
                    flood = os.fstat(out.fileno()).st_size > 200_000_000
                    # The machine's free space is read on every pass (it costs nothing): a command that has taken
                    # more than this person's room, or the machine below its reserve, is stopped within moments.
                    free = free_space(self.dir)
                    over = free < RESERVE
                    if begun:
                        # Until the command is really inside, a fall in free space is not its doing, and a container
                        # held still at that moment cannot take it at all (beside a writing neighbour, half of all
                        # commands failed to start). The fall is measured from when it is in.
                        now = self.pids()
                        if now is None or set(now) - before or time.monotonic() > begun:
                            begun = 0.0
                        free0 = free
                    elif free0 - free > room and (cold or time.monotonic() > recount):
                        # The machine's free space fell by more than this person has left. Everything in the
                        # container is held still at once (a disk like this one takes five gigabytes a second), then
                        # their folder is counted: it may have been somebody else's writing.
                        # One count at a time for a container, and nothing lets it go in between.
                        with self.still:
                            held, clear = self.freeze(True), False
                            try:
                                # Holding still takes hold of a program when it comes back from what it asked of
                                # the system, and a single write of 400 MB is one such request: three of them at
                                # once ran on to 1.5 GB. So it is watched until all is at rest; if space goes on
                                # falling meanwhile, it is ended there and then (which does stop a write half-way).
                                f1, t1, runaway = free_space(self.dir), time.monotonic(), False
                                while held and not self.at_rest():
                                    if f1 - free_space(self.dir) > 48 * 1024 ** 2:
                                        runaway = fast = True
                                        break
                                    if time.monotonic() - t1 > 1:
                                        break
                                    time.sleep(0.001)
                                f1, t1 = free_space(self.dir), time.monotonic()
                                got, recount = None if runaway else usage(self.files), time.monotonic() + 1
                                unseen = 0 if got is None else self.hidden()   # files deleted while still open: room that no folder count shows
                                clear = not (got is None or got[0] + unseen > self.limits["disk"] * 1024 ** 3
                                             or got[1] > FILES_MOST)
                                if clear and held:
                                    # Space can be held where no count finds it (a deleted file whose only handle
                                    # waits in a socket's queue: 2.75 GB in a review, with the folder showing none).
                                    # So it is judged by what happens: if the machine's space was falling, the folder
                                    # does not account for it, and the fall stops dead while this container is held
                                    # still, that much is put down to it. Half the limit of that ends the command.
                                    # (measured between a moment after it was held and a tenth of a second later:
                                    # the last few megabytes land just after the holding)
                                    time.sleep(max(0.0, 0.06 - (time.monotonic() - t1)))
                                    f2 = free_space(self.dir)
                                    time.sleep(0.1)
                                    gone = (free0 - f1) - max(0, got[0] + unseen - had)
                                    if f2 - free_space(self.dir) < 1024 ** 2 and gone > 50 * 1024 ** 2:
                                        ghost += gone
                                    clear = ghost <= self.limits["disk"] * 1024 ** 3 // 2
                                if clear:            # it was somebody else's writing: this person's command goes on
                                    self._size, had = (time.monotonic(), *got), got[0] + unseen
                                    free0, room = free_space(self.dir), max(0, self.room() - unseen) + slack
                            finally:
                                if clear:
                                    if held:
                                        self.freeze(False)
                                else:
                                    over = True
                                    # ended while still held, by the system itself: nothing inside writes another
                                    # byte, and podman is not asked to stop what is held still (it can hang)
                                    if not self.end() and held:
                                        self.freeze(False)
                    if stopped() or time.monotonic() > end or flood or over:
                        note = ("Stopped by the user." if stopped() else "Stopped: it wrote more than 200 MB of output."
                                if flood else "Stopped: the machine's disk space was falling fast while this was writing "
                                "one very large piece at once, so it could not be checked in time. If you have room "
                                "left, run it again; write large files in smaller pieces." if over and fast
                                else "Stopped: it was filling more disk space than this account has."
                                if over else f"Stopped after {limit:g} seconds.")
                        p.kill()
                        # what it started inside goes too: the container is stopped and comes back with the next command
                        self.down()
                        try:
                            p.wait(10)
                        except subprocess.TimeoutExpired:
                            pass
                        break
                    # Many writers under a processor limit write in bursts: 200 MB in a few milliseconds, then nothing
                    # for the rest of a tenth of a second. So while space is falling, or little room is left, it is
                    # looked at every millisecond.
                    near = free < seen or free0 - free > room - 400 * 1024 ** 2
                    seen = free
                    time.sleep((0.001 if near else 0.005) if cold else 0.02)
                size = out.seek(0, os.SEEK_END)
                out.seek(max(0, size - 12000))
                text = out.read().decode("utf-8", "replace").strip()
                err.seek(0)
                said = err.read(2000).decode("utf-8", "replace").strip()
            # What the command left running is stopped, from out here, where nothing inside can prevent it: a
            # program in the background would write on after the count, or keep deleted files open. (Stopping it from
            # inside the person's own shell was got round five ways in a review.)
            if not note:
                self.clear()
            self.used = self.wrote = time.monotonic()
            self._size = (0.0, self._size[1], self._size[2])   # count again next time: the command may have written a lot
            if not note and self.full():
                # Over the limit when the command is done: whatever it left running inside is stopped with the
                # container (a writer in the background would go on). The next command starts it again.
                self.down()
                note = f"Exit code {p.returncode}. Your space here is now full: what was still running has been stopped."
            if not note and said and p.returncode in (125, 126, 127, 255) and not text:
                return "", said                  # podman could not run it at all
            return f"{note or f'Exit code {p.returncode}.'}\n{text or '(no output)'}", ""
        finally:
            _turn.release()

    def alone(self) -> bool:
        """Is the container's first process the only one running in it? Asked from outside."""
        try:
            r = podman("top", self.id, "pid", timeout=15)
            return r.returncode == 0 and r.stdout.decode().split()[1:] == ["1"]
        except (OSError, subprocess.SubprocessError):
            return False

    def clear(self):
        """Stop every program in the container except its first process. Checked afterwards, from outside: if
        anything is still there (a program can kill the very command that is sent to kill it), the whole container
        is stopped, which nothing inside can prevent. A file request that runs at this moment is waited for, briefly."""
        if self.alone():
            return
        held = [self.tools.acquire(timeout=3) for _ in range(2)]
        try:
            try:
                podman("exec", "-w", "/", self.id, "/usr/bin/kill", "-9", "-1", timeout=20)
            except (OSError, subprocess.SubprocessError):
                pass
            if not self.alone():
                self.down()
        finally:
            for got in held:
                if got:
                    self.tools.release()

    def hidden(self) -> int:
        """Bytes held by files that were deleted while a program inside still has them open. They take room on the
        disk and appear in no folder. Looked at with the rights of the container's own user ids, from outside."""
        code = ("import os,sys\nseen={}\ndev=os.stat(sys.argv[1]).st_dev\n"      # only what is on the disk their folder is on:
                "for pid in sys.argv[2:]:\n"
                "    d='/proc/'+pid+'/fd'\n"
                "    try: names=os.listdir(d)\n"
                "    except OSError: continue\n"
                "    for n in names:\n"
                "        try:\n"
                "            if os.readlink(d+'/'+n).endswith(' (deleted)'):\n"
                "                st=os.stat(d+'/'+n)\n"
                "                if st.st_dev==dev: seen[(st.st_dev,st.st_ino)]=st.st_blocks*512\n"
                "        except OSError: pass\n"
                "    m='/proc/'+pid+'/map_files'\n"          # ...and those still mapped into memory after their last handle was closed
                "    try: names=os.listdir(m)\n"
                "    except OSError: continue\n"
                "    for n in names:\n"
                "        try:\n"
                "            if os.readlink(m+'/'+n).endswith(' (deleted)'):\n"
                "                st=os.stat(m+'/'+n)\n"
                "                if st.st_dev==dev: seen[(st.st_dev,st.st_ino)]=st.st_blocks*512\n"
                "        except OSError: pass\n"
                "print(sum(seen.values()))")
        try:
            pids = self.pids()
            if pids is None:                         # (no list from the system here: podman is asked)
                for _ in range(3):                   # (it fails now and then while programs inside come and go)
                    top = podman("top", self.id, "hpid", timeout=15)
                    if top.returncode == 0:
                        break
                else:
                    return 1 << 60                   # it could not be looked at: assume the worst
                pids = top.stdout.decode().split()[1:]
            if not pids:
                return 0
            r = podman("unshare", "/usr/bin/python3", "-I", "-c", code, str(self.files), *pids[:2000], timeout=30)
            return int(r.stdout.decode().strip() or 0)
        except (OSError, subprocess.SubprocessError, ValueError):
            return 1 << 60                       # it could not be looked at: assume the worst

    def tool(self, op: str, args: dict, timeout=40, again=True, most=6_000_000, stopped=lambda: False) -> dict:
        """One request to the file tools inside. The answer is read up to `most` bytes and no further, the whole
        call has a deadline, and it runs the image's own python with nothing from the person's folder on its path:
        whatever they put there, it can neither answer in the tools' place nor hold the engine up."""
        self.up()
        if not self.tools.acquire(timeout=20):
            return {"error": "Two of your file requests are still running. Try again in a moment."}
        try:
            writes = op in ("put", "change", "apply", "mkdir")
            if writes and (why := self.full()):      # counted afresh for every write (see below), so this is the folder as it is
                return {"error": why}
            return self._tool(op, args, timeout, again, most, stopped)
        finally:
            if op in ("put", "change", "apply", "remove"):
                # The folder has changed: the next question about its size is answered by counting, not from
                # memory. (Uploads were checked against a count up to 30 s old: 1.9 GB went into a 1 GB folder.)
                self._size, self.wrote = (0.0, self._size[1], self._size[2]), time.monotonic()
            self.tools.release()

    def _tool(self, op, args, timeout, again, most, stopped, waits=4) -> dict:
        try:
            # `timeout` inside as well: when the wait out here is over, the helper in there ends too
            p = subprocess.Popen(["podman", "exec", "-i", "-w", "/", "-e", "PATH=/usr/bin:/bin", self.id,
                                  "/usr/bin/timeout", "-k", "2", str(int(timeout) + 2), *PY, "/usr/local/lib/dh/files.py"],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as e:
            return {"error": f"The container could not be reached ({type(e).__name__})."}
        got, err, end = [], [], time.monotonic() + timeout

        def read(pipe, into, cap):
            n = 0
            try:
                while chunk := pipe.read(65536):
                    n += len(chunk)
                    if n <= cap:
                        into.append(chunk)
                    else:
                        into.append(None)
                        break
            except (OSError, ValueError):
                pass

        def write():
            try:
                p.stdin.write(json.dumps({"op": op, "args": args}).encode())
                p.stdin.close()
            except (OSError, ValueError):
                pass
        for t in (threading.Thread(target=read, args=(p.stdout, got, most), daemon=True),
                  threading.Thread(target=read, args=(p.stderr, err, 20000), daemon=True),
                  threading.Thread(target=write, daemon=True)):
            t.start()
        while p.poll() is None and time.monotonic() < end and None not in got and not stopped():
            time.sleep(0.02)
        if p.poll() is None:
            p.kill()
            for pipe in (p.stdin, p.stdout, p.stderr):
                try:
                    pipe.close()
                except (OSError, ValueError):
                    pass
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                pass
            return {"error": "Stopped." if stopped() else "The answer was too large." if None in got
                    else "That took too long and was stopped."}
        time.sleep(0.05)                         # the readers take the last of it
        self.used = time.monotonic()
        if None in got:
            return {"error": "The answer was too large."}
        out, said = b"".join(x for x in got if x), b"".join(x for x in err if x)
        try:
            r = json.loads(out.decode("utf-8", "replace"))
            return r if isinstance(r, dict) else {"error": "The file tools in the container gave no proper answer."}
        except ValueError:
            if p.returncode == 137 and waits:        # ended with a command's leftovers at that moment: once more
                return self._tool(op, args, timeout, again, most, stopped, 0)
            if again and p.returncode in (125, 126, 127, 255) and said:   # full of processes: afresh, once
                if b"paused" in said and waits:      # held still for a count at that moment: after it, as it is
                    with self.still:
                        pass
                    time.sleep(0.03)
                    return self._tool(op, args, timeout, again, most, stopped, waits - 1)
                # Made afresh only when no command of theirs is running: stopping it here ended a command that had
                # just started (a file request that met the container while the command before it was being
                # stopped). Otherwise a moment's wait, and again.
                if self.one.acquire(blocking=False):
                    try:
                        self.down()
                    finally:
                        self.one.release()
                else:
                    time.sleep(0.5)
                self.up()
                return self._tool(op, args, timeout, False, most, stopped)
            return {"error": "The file tools in the container did not answer: "
                             + (said or out).decode("utf-8", "replace").strip()[-200:]}


def box(name: str, limits: dict | None = None, internet=lambda: False, tag: str = "") -> Box:
    """The one Box object of a person (so that its gate and its counters are shared by all their chats), with the
    limits and the internet switch as they are set now. To look only, use `peek`."""
    keep_sweeping()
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


def retire(name: str):
    """The owner switched this person's computer off, or their account: what runs is stopped, and the Box object
    their chats still hold starts nothing any more. Switched on again, they get a new one."""
    with _lock:
        b = _boxes.pop(name, None)
    if b is not None:
        b.retired = True
        b.down()


def forget(name: str, tag: str = "") -> bool:
    """The container goes, now. True when it is really gone. The person's files stay in their folder."""
    with _lock:
        b = _boxes.pop(name, None)
    b = b or Box(name, tag=tag)
    b.retired = True
    return bool(b.remove())


def sweep():
    """Stop the containers nobody has used for a while, any whose person has filled their space meanwhile (a
    program left running in the background can do that), and all of them when the machine runs low on disk."""
    low = any(free_space(b.dir) < RESERVE for b in list(_boxes.values())[:1])
    for b in list(_boxes.values()):
        if not b.used:
            continue
        if low or time.monotonic() - b.used > IDLE:
            b.used = 0.0
            b.down()
        elif time.monotonic() - b._size[0] > (5 if time.monotonic() - b.wrote < 600 else 30) \
                and (setattr(b, "_size", (0.0, b._size[1], b._size[2])) or b.full()
                     or b.size() + b.hidden() > b.limits["disk"] * 1024 ** 3):             # counted now, hidden files included
            b.used = 0.0                         # (counted every five seconds for ten minutes after a command: a program
            b.down()                             #  it left running may still be writing.) Their next command says why.


def keep_sweeping():
    """A thread of its own: every few seconds, whatever else the engine is doing and whoever is connecting."""
    def loop():
        while True:
            time.sleep(5)
            try:
                sweep()
            except Exception:
                pass
    if not _building.get("sweeping"):
        _building["sweeping"] = True
        threading.Thread(target=loop, daemon=True).start()


def stop_all():
    for b in list(_boxes.values()):
        b.down()


def stop_strays():
    """Containers left by an engine that is gone, running or stuck half-way: nobody is behind their internet gate any
    more. They are thrown away (people's files are not in them); each is made again with its person's next command."""
    try:
        names = podman("ps", "-a", "--format", "{{.Names}}", "--filter", "label=deskhand=box", timeout=30).stdout.decode().split()
        known = {b.id for b in _boxes.values() if b.used}      # (somebody may have come in already)
        ids = [n for n in names if n not in known]
        if ids:
            podman("rm", "-f", "-t", "0", *ids, timeout=300)
        return len(ids)
    except (OSError, subprocess.SubprocessError):
        return 0
