import sys

HELP = """deskhand                 open the window
deskhand engine          run only the part next to the models (starts by itself when needed)
deskhand allow-wayland   let Deskhand use mouse and keyboard on a Wayland desktop (asks for your password)
deskhand quit            stop the engine"""


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd in ("", "window"):
        from deskhand.ui import main as window
        return window()
    if sys.platform == "win32":
        print("On Windows, Deskhand is the window only.")
        return 2
    if cmd == "engine":
        from deskhand.engine import run_engine
        run_engine()
    elif cmd == "bridge":
        from deskhand.engine import bridge
        bridge()
    elif cmd == "bridge-guest":
        from deskhand.engine import bridge
        bridge(guest=sys.argv[2] if len(sys.argv) > 2 else "")
    elif cmd == "quit":
        from deskhand.engine import dial
        try:
            s = dial(start=False)
            s.sendall(b'{"op": "quit"}\n')
            s.recv(1)
        except OSError:
            pass
    elif cmd == "allow-wayland":
        import getpass
        import subprocess
        rule = ('KERNEL=="uinput", GROUP="deskhand", MODE="0660", OPTIONS+="static_node=uinput"\n')
        print("This lets programs started by your user act as a mouse and keyboard.")
        script = (f"groupadd -f deskhand && usermod -aG deskhand {getpass.getuser()} && "
                  f"printf '%s' '{rule}' > /etc/udev/rules.d/60-deskhand.rules && "
                  "echo uinput > /etc/modules-load.d/deskhand.conf && modprobe uinput && "
                  "udevadm control --reload-rules && udevadm trigger /dev/uinput")
        r = subprocess.run(["sudo", "sh", "-c", script]).returncode
        print("Done. Restart the computer once." if r == 0 else "That did not work.")
        return r
    else:
        print(HELP)
        return 0 if cmd in ("-h", "--help", "help") else 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
