"""Runs one terminal command, with a time limit, a working Stop, and the owner's protected places kept out."""
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

LIMIT = 120
_fence = None


def fenced() -> bool:
    """Can commands run in a box where the protected places do not exist? (Needs bubblewrap, and a system that lets it work.)"""
    global _fence
    if _fence is None:
        try:
            _fence = bool(shutil.which("bwrap")) and subprocess.run(
                ["bwrap", "--dev-bind", "/", "/", "true"], capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.SubprocessError):
            _fence = False
    return _fence


def refusal(command: str, locked, typed=False) -> str:
    """Without the box, the next best thing: refuse a command that names a protected place. "" = fine.
    `typed`: the text goes into a terminal window by keyboard, where no box applies."""
    # Ways round the box, or to the engine itself, are refused with or without it. The words are checked, no more:
    # a determined program finds another way, and the README says so.
    if re.search(r"engine\.sock|/proc/[^\s/]+/(root|cwd)\b|\bsystemd-run\b|\bdeskhand(\.exe)?\s+(bridge|bridge-guest|quit|engine)\b"
                 r"|-m\s+deskhand\b|DESKHAND_COMMAND", command):
        return ("Not run: this command reaches for Sparky's own engine or steps outside the place commands run in. "
                "Sparky does not do that. Say so if the task needs it.")
    if fenced() and not typed:
        return ""
    home = Path.home()
    for r in locked:
        names = {str(r)}
        if r.is_relative_to(home) and r != home:
            names.add(str(r.relative_to(home)))            # also ~/.ssh, $HOME/.ssh, "cd; cat .ssh/…"
        if any(n in command for n in names):
            return (f"Not run: this command names {r}, which the owner has protected. You may not read or change it. "
                    "Do not look for another way in. Say so if the task needs it.")
    return ""


def _argv(command, locked) -> list:
    box = []
    if locked and fenced():
        box = ["bwrap", "--dev-bind", "/", "/"]
        for r in locked:
            if r.is_dir():
                box += ["--tmpfs", str(r)]                  # an empty folder in its place
            elif r.exists():
                box += ["--ro-bind", "/dev/null", str(r)]   # an empty file in its place
    return box + ["bash", "-c", command]


def still_running(groups) -> dict:
    """Programs that commands left behind: {process group: [program names]}. A command ending in & may do that
    on purpose (a browser), or by accident (a recorder nobody stops)."""
    out = {}
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            stat = (proc / "stat").read_text()
            name, rest = stat[stat.index("(") + 1:stat.rindex(")")], stat[stat.rindex(")") + 2:].split()
            if int(rest[2]) in groups and rest[0] != "Z":
                out.setdefault(int(rest[2]), []).append(name)
        except (OSError, ValueError, IndexError):
            continue
    return out


# What programs say when they wanted something typed and there was nobody to type it.
_WANTED = re.compile(r"EOFError: EOF when reading a line|a terminal is required to (read|authenticate)|no tty present|"
                     r"(can.t|cannot) open /dev/tty|No such device or address: '/dev/tty'|could not read (Username|Password)|"
                     r"Inappropriate ioctl for device|Input is not a terminal|stdin is not a t(erminal|ty)", re.I)
HINT = ("\n(This command wanted something typed. If only the owner can know it, such as a login code or a password, run it again "
        "with asks set to true: a box opens in their window. If you can give it yourself, pass it as an argument or a file.)")
_SECRET = re.compile(r"pass(word|phrase|code)|\bpin\b|secret|token|api.?key|hash", re.I)


class Terminal:
    """A small terminal for a command that asks its owner something. Only what is typed goes through it (and what a
    program writes straight to the terminal, which is how passwords are asked for); ordinary output goes to the file."""

    def __init__(self, out):
        import pty
        self.out = out
        self.master, self.slave = pty.openpty()
        self.name = os.ttyname(self.slave)
        self.device = os.fstat(self.slave).st_rdev
        os.set_blocking(self.master, False)
        self.open, self.changed, self.size, self.typed = False, time.monotonic(), 0, []

    def close(self):
        os.close(self.master)
        os.close(self.slave)

    def argv(self, argv) -> list:
        # The first program of a new session that opens a terminal gets it as its own: bash does, then makes way.
        return ["bash", "-c", 'exec < "$0"; exec "$@"', self.name, *argv]

    def drain(self):
        """Take over what programs wrote straight to the terminal."""
        while True:
            try:
                b = os.read(self.master, 4096)
            except OSError:                          # nothing there right now
                break
            if not b:
                break
            os.write(self.out.fileno(), b.replace(b"\r\n", b"\n"))
            self.open, self.changed = not b.endswith(b"\n"), time.monotonic()
        size = os.fstat(self.out.fileno()).st_size
        if size != self.size:
            self.size, self.changed = size, time.monotonic()

    def _reads(self, session) -> bool:
        """Is a program of this command waiting, at this moment, for a line from the terminal?"""
        nr = {"x86_64": "0", "aarch64": "63"}.get(os.uname().machine)
        for proc in Path("/proc").glob("[0-9]*"):
            try:
                stat = (proc / "stat").read_text()
                if int(stat[stat.rindex(")") + 2:].split()[3]) != session:
                    continue
                call = (proc / "syscall").read_text().split()
                if call[0] == nr and os.stat(proc / "fd" / str(int(call[1], 16))).st_rdev in (self.device, os.makedev(5, 0)):
                    return True
            except (OSError, ValueError, IndexError):
                continue
        return False

    def waits(self, session) -> bool:
        import array
        import fcntl
        import termios
        left = array.array("i", [0])
        fcntl.ioctl(self.slave, termios.FIONREAD, left)
        if left[0]:                                  # it has not even read the last line yet
            return False
        quiet = time.monotonic() - self.changed
        # A program that runs as another user (sudo) does not let us see what it waits for: there a question on the
        # terminal itself, with no end of line and nothing after it, is the sign.
        return quiet > 0.2 and self._reads(session) or (self.open and quiet > 1)

    def question(self) -> str:
        self.out.seek(max(0, self.size - 1500))
        text = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]", "", self.out.read().decode("utf-8", "replace"))
        self.out.seek(0, os.SEEK_END)
        lines = [s.strip() for s in text.replace("\r", "\n").splitlines() if s.strip()]
        return "\n".join(lines[-3:])[-600:]

    def secret(self) -> bool:
        """Does it hide what is typed, or ask for something that should not be read over a shoulder?"""
        import termios
        last = self.question().rsplit("\n", 1)[-1]
        return not termios.tcgetattr(self.slave)[3] & termios.ECHO or bool(_SECRET.search(last))

    def type(self, text):
        import termios
        was = termios.tcgetattr(self.slave)
        still = [*was[:3], was[3] & ~(termios.ECHO | termios.ECHONL), *was[4:]]
        termios.tcsetattr(self.slave, termios.TCSANOW, still)       # not echoed: it would land in the output the model reads
        if text:
            self.typed.append(text)
        os.write(self.out.fileno(), b"\n")                          # as a terminal shows it: the next question gets a line of its own
        os.write(self.master, text.encode() + b"\n")
        time.sleep(0.15)
        if termios.tcgetattr(self.slave) == still:                  # (a program may have set its own meanwhile)
            termios.tcsetattr(self.slave, termios.TCSANOW, was)
        self.open, self.changed = False, time.monotonic()

    def clean(self, text) -> str:
        """The output as the model may see it: a program that repeats what was typed does not give it away."""
        for t in sorted({s for t in self.typed for s in (t, t.strip()) if len(s) > 3}, key=len, reverse=True):
            text = text.replace(t, "•••")
        return text


def run(command: str, stopped, cwd=None, limit: float = LIMIT, locked=(), started=None, ask=None) -> str:
    """`ask(question, secret)` gets what the owner types when the command waits for it; None = they closed the box."""
    if why := refusal(command, locked):
        return why
    # Output goes to a file, not a pipe, so "firefox &" does not hold us until it closes.
    with tempfile.TemporaryFile() as out:
        tty = Terminal(out) if ask else None
        argv = _argv(command, locked)
        p = subprocess.Popen(tty.argv(argv) if tty else argv, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                             cwd=cwd or Path.home(), start_new_session=True,
                             env={**os.environ, "DESKHAND_COMMAND": "1",    # the engine turns such programs away
                                  **({"TERM": "dumb"} if tty else {})})
        end, note = time.monotonic() + limit, ""
        while p.poll() is None:
            if tty:
                tty.drain()
                if tty.waits(p.pid) and not stopped():
                    asked = time.monotonic()
                    words = ask(tty.question(), tty.secret())
                    end += time.monotonic() - asked                  # the owner's time does not count
                    if words is not None:
                        tty.type(words)
                    elif not stopped():
                        note = "Stopped: the owner closed the box, or did not answer it, so nothing was typed. Do not ask again unless they say so."
                        _end(p)
                        break
            flood = os.fstat(out.fileno()).st_size > 200_000_000     # "yes" and its kind would fill the disk
            if stopped() or time.monotonic() > end or flood:
                note = ("Stopped by the user." if stopped() else "Stopped: it wrote more than 200 MB of output."
                        if flood else f"Stopped after {limit:g} seconds.")
                if not _end(p):
                    note += " It did not end when told to and may still be running."
                break
            time.sleep(0.05)
        if started is not None:
            started.append(p.pid)                    # its process group: whatever it left running is found by this
        if tty:
            tty.drain()
        size = out.seek(0, os.SEEK_END)
        out.seek(max(0, size - 12000))
        text = out.read().decode("utf-8", "replace").strip()
        if tty:
            text = tty.clean(text)
            tty.close()
    hint = HINT if not ask and not note and p.returncode and _WANTED.search(text[-3000:]) else ""
    return f"{note or f'Exit code {p.returncode}.'}\n{text or '(no output)'}{hint}"


def _end(p) -> bool:
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    try:
        p.wait(5)
        return True
    except subprocess.TimeoutExpired:
        return False
