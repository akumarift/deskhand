"""Windows: the controls of the window in front, through UI Automation. The same shape as elements.Controls.

Runs in the Deskhand window on the Windows PC (see hands.py). UI Automation wants all its calls from one
thread, so there is one worker thread and everything is queued to it. Needs the `uiautomation` package; without
it, or if anything here fails, there simply is no list and the model works from the picture as before."""
import queue
import re
import threading
import time

KINDS = {"ButtonControl": "button", "SplitButtonControl": "button", "CheckBoxControl": "checkbox",
         "RadioButtonControl": "radio", "MenuItemControl": "menu item", "ComboBoxControl": "dropdown",
         "EditControl": "field", "SpinnerControl": "field", "HyperlinkControl": "link", "ListItemControl": "item",
         "TreeItemControl": "item", "DataItemControl": "item", "TabItemControl": "tab", "SliderControl": "slider",
         "HeaderItemControl": "column", "TextControl": "text", "DocumentControl": "field", "StatusBarControl": "text"}
LIMIT, DEEP = 400, 40
TERMINAL = re.compile(r"CASCADIA_HOSTING_WINDOW_CLASS|ConsoleWindowClass|mintty|PuTTY|VirtualConsoleClass", re.I)
TERMINAL_TITLE = re.compile(r"powershell|command prompt|cmd\.exe|windows terminal|\bwsl\b|git bash|\bpwsh\b", re.I)


class Uia:
    def __init__(self, offset=(0, 0), size=None):
        self.offset, self.size = offset, size
        self._q, self._kept, self._auto, self._pages = queue.Queue(), {}, None, []
        self.windows, self.own_front = [], False
        threading.Thread(target=self._loop, daemon=True).start()

    # ---- the one thread that talks to UI Automation ----------------------------------
    def _loop(self):
        try:
            import uiautomation as auto
            init = auto.UIAutomationInitializerInThread(debug=False)
            init.__enter__()
            auto.SetGlobalSearchTimeout(1)
            self._auto = auto
        except Exception:
            self._auto = False
        while True:
            fn, box, late = self._q.get()
            if late.is_set():                        # the asker gave up waiting: a click must not happen minutes later
                continue
            try:
                box.append(fn() if self._auto else None)
            except Exception as e:
                box.append({"ok": False, "error": f"{type(e).__name__}: {e}"[:200], "failed": True})
            box.append(True)

    def _run(self, fn, limit=8.0):
        box, late = [], threading.Event()
        self._q.put((fn, box, late))
        end = time.monotonic() + limit
        while len(box) < 2 and time.monotonic() < end:
            time.sleep(0.01)
        if len(box) < 2:
            late.set()                               # not started yet: it never will be (one already running cannot be recalled)
            return None
        return box[0]

    # ---- reading ---------------------------------------------------------------------
    def _tops(self):
        auto, out = self._auto, []
        front = auto.GetForegroundControl()
        front = front.GetTopLevelControl() or front
        handle = front.NativeWindowHandle
        for w in auto.GetRootControl().GetChildren():
            try:
                title = w.Name or ""
                if not title or w.IsOffscreen or w.ClassName in ("Shell_TrayWnd", "Progman", "WorkerW"):
                    continue
                if getattr(self, "no_terminals", False) and (TERMINAL.search(w.ClassName or "") or TERMINAL_TITLE.search(title)):
                    continue                         # commands are off: a terminal is not something to switch to
                # A window on another monitor is the owner's business: never listed, switched to or typed into.
                # When such a window has the keyboard it counts like one of our own: keys are held back.
                away = not self._on_screen(w)
                out.append({"c": w, "title": title, "active": w.NativeWindowHandle == handle, "away": away,
                            "own": self._ours(w) or away})
            except Exception:
                continue
        return out

    @staticmethod
    def _ours(w):
        """One of Deskhand's own windows: by its process, not its title (a folder window called Deskhand is not)."""
        import os
        try:
            return w.ProcessId == os.getpid()
        except Exception:
            return False

    def _on_screen(self, w):
        """Is the middle of this window on the screen that is being worked on?"""
        if not self.size:
            return True
        try:
            r = w.BoundingRectangle
            cx, cy = (r.left + r.right) / 2 - self.offset[0], (r.top + r.bottom) / 2 - self.offset[1]
            return 0 <= cx < self.size[0] and 0 <= cy < self.size[1]
        except Exception:
            return True

    def _item(self, c, kind, inside):
        name = " ".join((c.Name or "").split())
        value, flags = "", []
        try:
            if kind == "field" and not getattr(c, "IsPassword", False):
                p = c.GetValuePattern()
                value = (p.Value or "")[:300] if p else ""
            elif kind == "slider":
                p = c.GetRangeValuePattern()
                value = "%g" % p.Value if p else ""
        except Exception:
            pass
        try:
            if kind in ("checkbox", "radio", "button"):
                p = c.GetTogglePattern() if kind != "radio" else None
                if p is not None:
                    flags.append("on" if p.ToggleState == 1 else "off")
                elif kind == "radio":
                    s = c.GetSelectionItemPattern()
                    flags.append("on" if s and s.IsSelected else "off")
            elif kind in ("item", "tab"):
                s = c.GetSelectionItemPattern()
                if s and s.IsSelected:
                    flags.append("selected")
        except Exception:
            pass
        try:
            if kind == "field" and getattr(c, "IsPassword", False):
                flags.append("hidden")               # what is typed there is never read back
            if c.HasKeyboardFocus:
                flags.append("focused")
            if not c.IsEnabled:
                flags.append("disabled")
        except Exception:
            pass
        if kind == "button" and "off" in flags and "on" not in flags and not name:
            flags.remove("off")
        box = None
        try:
            r = c.BoundingRectangle
            w, h = r.right - r.left, r.bottom - r.top
            if w > 0 and h > 0:
                box = [r.left - self.offset[0], r.top - self.offset[1], w, h]
                cx, cy = box[0] + w / 2, box[1] + h / 2
                if self.size and not (0 <= cx < self.size[0] and 0 <= cy < self.size[1]):
                    box = None
        except Exception:
            pass
        if kind == "field" and box and box[3] > 60:
            flags.append("many lines")               # a document or a note, not a one-line box
        if (kind == "text" and (not name or name == inside)) or (name == inside and kind in ("button", "item")):
            return None
        if not name and not value and kind not in ("field", "button", "checkbox", "dropdown", "slider"):
            return None
        return {"kind": kind, "name": name[:120], "value": " ⏎ ".join(value.split("\n")), "flags": flags, "box": box}

    def _walk(self, c, out, end, depth=0, inside=""):
        if depth > DEEP or len(out) >= LIMIT or time.monotonic() > end:
            return
        try:
            if depth and c.IsOffscreen:
                return
            kind = KINDS.get(c.ControlTypeName)
            if kind == "field" and c.ControlTypeName == "DocumentControl" and self._page(c):
                kind = None                          # a web page as a whole: its parts are what counts
                self._pages.append(c)
            if kind:
                it = self._item(c, kind, inside)
                if it:
                    out.append((c, it))
                if kind != "text" and c.Name:
                    inside = " ".join(c.Name.split())
            for child in c.GetChildren():
                self._walk(child, out, end, depth + 1, inside)
        except Exception:
            return

    @staticmethod
    def _page(c):
        """A browser's page (Chrome, Edge, Firefox, and programs built on them) rather than an editor's text."""
        try:
            return (c.FrameworkId or "") in ("Chrome", "Gecko") or "Chrome_RenderWidgetHostHWND" in (c.ClassName or "") \
                or "MozillaWindowClass" in (c.ClassName or "")
        except Exception:
            return False

    def _look(self):
        tops = self._tops()
        self.own_front = any(t["active"] and t["own"] for t in tops)
        elsewhere = any(t["active"] and t["away"] for t in tops)
        tops = [t for t in tops if not t["own"]]
        if tops and not any(t["active"] for t in tops):
            tops[0]["active"] = True                 # top-level windows come front to back
        self.windows = tops
        front = next((t for t in tops if t["active"]), None)
        out, self._pages = [], []
        if front:
            self._walk(front["c"], out, time.monotonic() + 2.5)
            try:
                # A browser only starts describing its page once somebody has asked: the first answer has the
                # toolbar and an empty page. Ask once more after a moment.
                if self._pages and not any(p.GetFirstChildControl() for p in self._pages):
                    time.sleep(0.7)
                    out, self._pages = [], []
                    self._walk(front["c"], out, time.monotonic() + 2.5)
            except Exception:
                pass
        self._kept = {i: c for i, (c, _) in enumerate(out, 1)}
        return {"title": front["title"] if front else "", "items": [{"id": i, **it} for i, (_, it) in enumerate(out, 1)],
                "others": [t["title"] for t in tops if not t["active"]], "elsewhere": elsewhere}

    def _read(self, find):
        """The text of the page or document in the window in front (as last looked at), or of the whole window."""
        front = next((t for t in self.windows if t["active"]), None)
        if front is None:
            return None
        texts = []
        for c in (self._pages or [front["c"]]):
            try:
                p = c.GetTextPattern()
                texts.append(p.DocumentRange.GetText(200000) if p else "")
            except Exception:
                pass
        lines = [" ".join(l.split()) for t in texts for l in t.replace("\ufffc", " ").splitlines()]
        lines = [l for i, l in enumerate(lines) if l and (i == 0 or l != lines[i - 1])]
        find, total = " ".join(str(find or "").lower().split()), sum(len(l) + 1 for l in lines)
        if find:
            hit = [i for i, l in enumerate(lines) if find in l.lower()]
            if not hit:
                words = find.split()
                hit = [i for i, l in enumerate(lines) if all(x in l.lower() for x in words)] or \
                      [i for i, l in enumerate(lines) if any(len(x) > 3 and x in l.lower() for x in words)]
            keep = sorted({j for i in hit[:12] for j in (i - 1, i, i + 1) if 0 <= j < len(lines)})
            return {"ok": True, "text": "\n".join(lines[j] for j in keep)[:3500], "found": len(hit), "chars": total}
        return {"ok": True, "text": "\n".join(lines)[:6000], "chars": total}

    def read(self, find=""):
        r = self._run(lambda: self._read(find))
        return r if isinstance(r, dict) and r.get("ok") else None

    def look(self):
        r = self._run(self._look)
        return r if isinstance(r, dict) and "items" in r else None

    # ---- acting ----------------------------------------------------------------------
    def _do(self, number, how, text):
        c = self._kept.get(int(number))
        if c is None:
            return {"ok": False, "error": "There is no control with that number in the last list."}
        try:
            if c.IsOffscreen or not c.Exists(0, 0):
                return {"ok": False, "error": "That control is no longer on the screen."}
        except Exception:
            return {"ok": False, "error": "That control is no longer on the screen."}
        if how == "alive":
            return {"ok": True}
        if how == "focus":
            c.SetFocus()
            return {"ok": True}
        if how == "press":
            for get, use in (("GetInvokePattern", "Invoke"), ("GetTogglePattern", "Toggle"),
                             ("GetSelectionItemPattern", "Select"), ("GetLegacyIAccessiblePattern", "DoDefaultAction")):
                p = getattr(c, get)()
                if p is not None:
                    getattr(p, use)()
                    return {"ok": True}
            return {"ok": False, "error": "That control cannot be pressed this way."}
        if how == "set":
            try:                                     # a slider: its value, kept within its range
                rv = c.GetRangeValuePattern() if c.ControlTypeName in ("SliderControl", "SpinnerControl") else None
                if rv is not None and not rv.IsReadOnly:
                    want = max(rv.Minimum, min(rv.Maximum, float(str(text).replace(",", ".").strip().rstrip("%"))))
                    rv.SetValue(want)
                    return {"ok": True}
            except ValueError:
                return {"ok": False, "error": "A slider takes a number."}
            except Exception:
                pass
            p = c.GetValuePattern()
            if p is None or p.IsReadOnly:
                return {"ok": False, "error": "That control does not take text this way."}
            p.SetValue(str(text))
            return {"ok": True}
        return {"ok": False, "error": "Unknown request."}

    def do(self, number, how, text=""):
        r = self._run(lambda: self._do(number, how, text))
        return r if isinstance(r, dict) else {"ok": False, "error": "UI Automation did not answer."}

    def _front(self, title):
        want = " ".join(str(title).lower().split())
        self.windows = [t for t in self._tops() if not t["own"]]      # as they are now, also before the first look
        hit = ([t for t in self.windows if t["title"].lower() == want]
               or [t for t in self.windows if want and want in t["title"].lower()])
        if not hit:
            return False
        hit[0]["c"].SetActive()
        time.sleep(0.4)
        return True

    def front(self, title) -> bool:
        return self._run(lambda: self._front(title)) is True

    def _refocus(self):
        self._tops_now = self._tops()
        if any(t["active"] and t["own"] for t in self._tops_now):
            rest = [t for t in self._tops_now if not t["own"]]
            if rest:
                rest[0]["c"].SetActive()
                time.sleep(0.3)

    def refocus(self):
        self._run(self._refocus)

    def keyboard(self):
        """The window that really has the keyboard: {"title", "terminal", "own"}."""
        def get():
            w = self._auto.GetForegroundControl()
            w = w.GetTopLevelControl() or w
            title, cls = w.Name or "", w.ClassName or ""
            return {"title": title, "terminal": bool(TERMINAL.search(cls) or TERMINAL_TITLE.search(title)),
                    "own": self._ours(w) or not self._on_screen(w)}
        r = self._run(get)
        return r if isinstance(r, dict) and "terminal" in r else None

    def front_title(self):
        def get():
            tops = [t for t in self._tops() if not t["own"]]
            return next((t["title"] for t in tops if t["active"]), tops[0]["title"] if tops else "")
        r = self._run(get)
        return r if isinstance(r, str) else ""
