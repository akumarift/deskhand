"""Runs INSIDE a person's container as its first process (see box.py). The container has no network of its own.
Programs in it are pointed at a proxy on 127.0.0.1:3128; this passes each connection through a socket file that
Deskhand's engine listens on outside, where every destination is checked. No socket file: no internet."""
import os
import socket
import threading

SOCK = "/run/dh/proxy.sock"


def pipe(a, b):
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


def serve(c):
    try:
        out = socket.socket(socket.AF_UNIX)
        out.connect(SOCK)
    except OSError:
        try:
            c.sendall(b"HTTP/1.1 503 No internet\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        except OSError:
            pass
        c.close()
        return
    threading.Thread(target=pipe, args=(c, out), daemon=True).start()
    pipe(out, c)
    c.close()
    out.close()


def main():
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 3128))
    srv.listen(64)
    while True:
        c, _ = srv.accept()
        threading.Thread(target=serve, args=(c,), daemon=True).start()


if __name__ == "__main__":
    import signal
    # As the container's first process it inherits every program that outlives its command. Those are stopped by
    # reap.py; this line lets the system clear them away, so that dead ones do not pile up against the process limit.
    signal.signal(signal.SIGCHLD, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)     # (the one signal a program inside could end this with)
    try:
        os.makedirs("/home/me", exist_ok=True)
    except OSError:
        pass
    main()
