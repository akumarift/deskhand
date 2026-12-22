"""Reads the controls of the window in front through the desktop's accessibility service (AT-SPI), and works them.

Runs under the system's Python, which has the AT-SPI bindings, as a helper of the engine: one JSON request per
line on stdin, one JSON answer per line on stdout. It imports nothing from Deskhand."""
import json
import sys
import time

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi  # noqa: E402

R, S = Atspi.Role, Atspi.StateType


def _roles(pairs):
    out = {}
    for kind, names in pairs:
        for n in names.split():
            if hasattr(R, n):                    # older or newer AT-SPI: some names are missing
                out[getattr(R, n)] = kind
    return out


# what the model is told a control is
ACTIVE = _roles((
    ("button", "PUSH_BUTTON BUTTON PUSH_BUTTON_MENU"), ("toggle", "TOGGLE_BUTTON SWITCH"), ("checkbox", "CHECK_BOX"),
    ("radio", "RADIO_BUTTON"), ("menu", "MENU"), ("menu item", "MENU_ITEM CHECK_MENU_ITEM RADIO_MENU_ITEM TEAROFF_MENU_ITEM"),
    ("dropdown", "COMBO_BOX"), ("field", "ENTRY PASSWORD_TEXT SPIN_BUTTON AUTOCOMPLETE EDITBAR"), ("link", "LINK"),
    ("item", "LIST_ITEM TREE_ITEM TABLE_CELL TABLE_ROW ICON"), ("tab", "PAGE_TAB"), ("slider", "SLIDER SCROLL_BAR"),
    ("column", "TABLE_COLUMN_HEADER COLUMN_HEADER"),
))
WORDS = _roles((("text", "LABEL STATIC HEADING PARAGRAPH TEXT STATUS_BAR INFO_BAR NOTIFICATION ALERT CAPTION "
                         "TITLE_BAR TERMINAL DOCUMENT_TEXT SECTION BLOCK_QUOTE"),))
TOP = _roles((("w", "WINDOW MENU POPUP_MENU DIALOG ALERT FILE_CHOOSER COLOR_CHOOSER FONT_CHOOSER TOOL_TIP"),))
kept = {}                                        # number -> the control, from the last listing


def _text(n, limit):
    try:
        if n.get_text_iface() is None:
            return ""
        count = Atspi.Text.get_character_count(n)
        s = Atspi.Text.get_text(n, 0, min(count, limit)) or ""
        return s.replace("\ufffc", "").strip() + ("…" if count > limit else "")
    except Exception:
        return ""


def _origin(win, xwins):
    """Where the window's own (0, 0) is on the screen. GTK 4 only tells positions inside its window, so the
    engine passes what the window manager knows and they are matched by title."""
    try:
        name = win.get_name() or ""
        e = win.get_extents(Atspi.CoordType.WINDOW)
    except Exception:
        return None
    best = None
    for w in xwins:
        if w.get("title") == name and abs(w["w"] - e.width) <= 4 and abs(w["h"] - e.height) <= 4:
            if best is None or w.get("active"):
                best = w
    return (best["x"], best["y"]) if best else None


def _walk(n, origin, out, seen, end, depth=0, inside="", at=(0, 0)):
    if depth > 50 or len(out) >= 400 or time.monotonic() > end:
        return
    try:
        st = n.get_state_set()
        if not st.contains(S.SHOWING) and depth:
            return
        role = n.get_role()
        name = " ".join((n.get_name() or "").split())
        kind = ACTIVE.get(role)
        editable = st.contains(S.EDITABLE)
        if kind is None and role in WORDS:
            kind = "field" if editable else "text"
        if kind:
            value = ""
            if kind == "field" and role != getattr(R, "PASSWORD_TEXT", None):
                value = _text(n, 300)
            elif kind == "text":
                words = _text(n, 300)
                name = name or words
                if words and words != name:
                    value = words
            elif kind == "slider":
                try:
                    value = "%g" % Atspi.Value.get_current_value(n)
                except Exception:
                    pass
            if not name:
                try:
                    name = " ".join((n.get_description() or "").split())
                except Exception:
                    pass
            if not name and kind == "field":         # the grey words an empty field shows ("Replace")
                try:
                    name = " ".join(((n.get_attributes() or {}).get("placeholder-text") or "").split())
                except Exception:
                    pass
            box, soft = None, False
            try:
                e = n.get_extents(Atspi.CoordType.SCREEN)
                if e.width > 0 and e.height > 0 and (e.x or e.y):
                    box = [e.x, e.y, e.width, e.height]
                elif origin:
                    e = n.get_extents(Atspi.CoordType.WINDOW)
                    if e.width > 0 and e.height > 0:
                        # GTK 4 only says where a control is inside its window, and for a pop-up (a rename box,
                        # a menu) even that is off. Good enough to show, not to click: see "soft" in the agent.
                        box, soft = [origin[0] + e.x, origin[1] + e.y, e.width, e.height], True
            except Exception:
                pass
            flags = []
            if st.contains(S.CHECKED) or st.contains(S.PRESSED):
                flags.append("on")
            elif kind in ("checkbox", "toggle", "radio"):
                flags.append("off")
            if st.contains(S.SELECTED):
                flags.append("selected")
            if st.contains(S.FOCUSED):
                flags.append("focused")
            if st.contains(S.EXPANDED):
                flags.append("open")
            if not st.contains(S.SENSITIVE):       # GTK 4 sets only this one
                flags.append("disabled")
            if kind == "field" and st.contains(S.MULTI_LINE):
                flags.append("many lines")           # a document or a note, not a one-line box
            if role == getattr(R, "PASSWORD_TEXT", None):
                flags.append("hidden")               # what is typed there is never read back
            # a label that only repeats the button it sits in tells nothing new
            dull = (kind == "text" and not name) or (name == inside and kind in ("text", "toggle", "button", "item"))
            empty = not name and not value and kind not in ("field", "button", "toggle", "checkbox", "dropdown", "slider")
            key = (kind, name, value, tuple(box or ()))
            if not dull and not empty and key not in seen:
                seen.add(key)
                out.append({"n": n, "kind": kind, "name": name[:120], "value": " ⏎ ".join(value.split("\n")), "flags": flags, "box": box, "soft": soft})
            if kind != "text" and name:
                inside = name
        if role == getattr(R, "PASSWORD_TEXT", None):
            return
        for i in range(min(n.get_child_count(), 300)):
            c = n.get_child_at_index(i)
            if c is not None:
                _walk(c, origin, out, seen, end, depth + 1, inside, at)
    except Exception:
        return


def _tops(app, title=""):
    for i in range(app.get_child_count()):
        try:
            w = app.get_child_at_index(i)
            if w is None:
                continue
            st = w.get_state_set()
            act = st.contains(S.ACTIVE) or bool(title and (w.get_name() or "") == title)
            if act or (w.get_role() in TOP and st.contains(S.SHOWING)):
                yield w, act
        except Exception:
            continue


def listing(req):
    xwins = req.get("windows") or []
    front = next((w for w in xwins if w.get("active")), None)
    desk = Atspi.get_desktop(0)
    apps = []
    for i in range(desk.get_child_count()):
        try:
            a = desk.get_child_at_index(i)
            if a is None or (a.get_name() or "") in ("gnome-shell", "mutter-x11-frames"):
                continue
            pid = a.get_process_id()
        except Exception:
            continue
        apps.append((a, pid))
    mine = [a for a, pid in apps if front and pid == front.get("pid")]
    if not mine and req.get("windows") is None:  # no window manager to ask: whichever program says it is in front
        mine = [a for a, _ in apps if any(act for _, act in _tops(a))]
    out, seen, title = [], set(), ""
    end = time.monotonic() + float(req.get("budget") or 2.5)
    for a in mine:
        for w, act in _tops(a, (front or {}).get("title", "")):
            if act:
                title = title or (w.get_name() or "")
            _walk(w, _origin(w, xwins), out, seen, end)
    for i, it in enumerate(out):                 # a field without a name: say what it sits next to
        if it["kind"] == "field" and not it["name"]:
            near = next((o["name"] for o in out[i + 1:i + 3] + out[max(0, i - 2):i][::-1]
                         if o["name"] and o["kind"] not in ("field", "text")), "")
            if near:
                it["hint"] = f'next to "{near}"'
    kept.clear()
    items = []
    for i, it in enumerate(out, 1):
        kept[i] = it.pop("n")
        items.append({"id": i, **it})
    return {"title": title or (front or {}).get("title", ""), "items": items, "cut": time.monotonic() > end or len(out) >= 400}


def act(req):
    n = kept.get(int(req.get("id") or 0))
    if n is None:
        return {"ok": False, "error": "There is no control with that number in the last list."}
    try:
        st = n.get_state_set()
        if st.contains(S.DEFUNCT) or not st.contains(S.SHOWING):
            return {"ok": False, "error": "That control is no longer on the screen."}
        how = req.get("how")
        if how == "alive":
            return {"ok": True}
        if how == "press":
            if n.get_action_iface() is None or Atspi.Action.get_n_actions(n) < 1:
                return {"ok": False, "error": "That control cannot be pressed this way."}
            return {"ok": bool(Atspi.Action.do_action(n, 0))}
        if how == "focus":
            return {"ok": bool(n.grab_focus())}
        if how == "set":
            if n.get_editable_text_iface() is None or not st.contains(S.EDITABLE):
                return {"ok": False, "error": "That control does not take text this way."}
            return {"ok": bool(Atspi.EditableText.set_text_contents(n, str(req.get("text") or "")))}
        if how == "read":
            return {"ok": True, "text": _text(n, 4000)}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return {"ok": False, "error": "Unknown request."}


def switch(on=None):
    """Browsers and Qt programs only describe their controls while the desktop's accessibility switch is on
    (the same one a screen reader turns on). Returns how it was; with `on` given, sets it."""
    try:
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        args = ("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties")
        was = bus.call_sync(*args, "Get", GLib.Variant("(ss)", ("org.a11y.Status", "IsEnabled")), None,
                            Gio.DBusCallFlags.NONE, 2000, None).unpack()[0]
        if on is not None and on != was:
            bus.call_sync(*args, "Set", GLib.Variant("(ssv)", ("org.a11y.Status", "IsEnabled", GLib.Variant("b", on))),
                          None, Gio.DBusCallFlags.NONE, 2000, None)
        return bool(was)
    except Exception:
        return None


def main():
    was = switch(True)
    try:
        serve()
    finally:
        if was is False:                         # put the switch back as the owner had it
            switch(False)


def serve():
    Atspi.init()
    for line in sys.stdin:
        try:
            req = json.loads(line)
            ans = listing(req) if req.get("do") == "list" else act(req)
        except Exception as e:
            ans = {"ok": False, "error": f"{type(e).__name__}: {e}", "items": []}
        sys.stdout.write(json.dumps(ans) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
