"""Raise or close a window by its title, the way a task bar does (X11)."""
import sys, time
from Xlib import X, display, protocol
def _wins(d):
    root = d.screen().root
    ids = root.get_full_property(d.intern_atom("_NET_CLIENT_LIST"), X.AnyPropertyType).value
    out = []
    for i in ids:
        w = d.create_resource_object("window", i)
        try:
            name = w.get_full_property(d.intern_atom("_NET_WM_NAME"), 0)
            out.append((w, name.value.decode("utf-8", "replace") if name else (w.get_wm_name() or "")))
        except Exception: pass
    return out
def _send(d, w, atom, data):
    ev = protocol.event.ClientMessage(window=w, client_type=d.intern_atom(atom), data=(32, data))
    d.screen().root.send_event(ev, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask); d.flush()
def titles():
    d = display.Display(); return [n for _, n in _wins(d)]
def activate(title):
    d = display.Display()
    for w, n in _wins(d):
        if n == title: _send(d, w, "_NET_ACTIVE_WINDOW", [2, X.CurrentTime, 0, 0, 0]); time.sleep(0.4); return True
    return False
def close(title):
    d = display.Display(); n = 0
    for w, name in _wins(d):
        if name == title: _send(d, w, "_NET_CLOSE_WINDOW", [X.CurrentTime, 2, 0, 0, 0]); n += 1
    time.sleep(0.4); return n
if __name__ == "__main__":
    print(titles()) if len(sys.argv) < 3 else print(globals()[sys.argv[1]](sys.argv[2]))
