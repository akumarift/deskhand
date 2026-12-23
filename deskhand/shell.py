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
        return ("Not run: this command reaches for Deskhand's own engine or steps outside the place commands run in. "
                "Deskhand does not do that. Say so if the task needs it.")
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


def run(command: str, stopped, cwd=None, limit: float = LIMIT, locked=(), started=None) -> str:
    if why := refusal(command, locked):
        return why
    # Output goes to a file, not a pipe, so "firefox &" does not hold us until it closes.
    with tempfile.TemporaryFile() as out:
        p = subprocess.Popen(_argv(command, locked), stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                             cwd=cwd or Path.home(), start_new_session=True,
                             env={**os.environ, "DESKHAND_COMMAND": "1"})   # the engine turns such programs away
        end, note = time.monotonic() + limit, ""
        while p.poll() is None:
            flood = os.fstat(out.fileno()).st_size > 200_000_000     # "yes" and its kind would fill the disk
            if stopped() or time.monotonic() > end or flood:
                note = ("Stopped by the user." if stopped() else "Stopped: it wrote more than 200 MB of output."
                        if flood else f"Stopped after {limit:g} seconds.")
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                try:
                    p.wait(5)
                except subprocess.TimeoutExpired:
                    note += " It did not end when told to and may still be running."
                break
            time.sleep(0.05)
        if started is not None:
            started.append(p.pid)                    # its process group: whatever it left running is found by this
        size = out.seek(0, os.SEEK_END)
        out.seek(max(0, size - 12000))
        text = out.read().decode("utf-8", "replace").strip()
    return f"{note or f'Exit code {p.returncode}.'}\n{text or '(no output)'}"
