"""Runs INSIDE a person's container when one of their commands has ended (see box.py): whatever the command
left running is stopped. A program left behind could go on writing after the space was counted, or hold deleted
files open so that they still take room nobody can see. The container's own first process and Deskhand's own
helpers are left alone."""
import os
import signal


def main():
    keep, pid = {1, os.getpid()}, os.getpid()
    while pid > 1:                               # this script's own line of parents: the shell that called it
        try:
            with open(f"/proc/{pid}/stat") as f:
                data = f.read()
            pid = int(data[data.rindex(")") + 2:].split()[1])
            keep.add(pid)
        except (OSError, ValueError, IndexError):
            break
    for name in os.listdir("/proc"):
        if not name.isdigit() or int(name) in keep:
            continue
        try:
            with open(f"/proc/{name}/cmdline", "rb") as f:
                if b"/usr/local/lib/dh/" in f.read():
                    continue                     # a file request of the person's that is running at this moment
            os.kill(int(name), signal.SIGKILL)
        except (OSError, ValueError):
            pass


if __name__ == "__main__":
    main()
