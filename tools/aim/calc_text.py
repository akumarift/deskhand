import gi
gi.require_version("Atspi", "2.0")
from gi.repository import Atspi
found = []
def walk(n, depth=0):
    if depth > 30: return
    try:
        role = n.get_role_name()
        if role in ("text", "entry", "label", "editbar", "static"):
            try: t = Atspi.Text.get_text(n, 0, -1)
            except Exception: t = None
            found.append((role, n.get_name() or "", t))
        for i in range(n.get_child_count()):
            c = n.get_child_at_index(i)
            if c is not None: walk(c, depth + 1)
    except Exception: pass
d = Atspi.get_desktop(0)
for i in range(d.get_child_count()):
    a = d.get_child_at_index(i)
    if a is not None and "calculator" in (a.get_name() or "").lower(): walk(a)
import json; print(json.dumps(found))
