"""What the model may do, the schema it must answer in, and parsing its answer."""
import json
import re
from dataclasses import dataclass

# "target" comes first: the model says what it aims at before it gives numbers, and the app can look again for it.
POINT = {"target": {"type": "string"}, "x": {"type": "integer"}, "y": {"type": "integer"}}
AIMED = {"click", "double_click", "right_click", "move"}      # one target, which a second look can pin down
SPEC = {
    "click": (POINT, "left-click at x,y; target names what you click in a few words, e.g. \"the Save button in the dialog\""),
    "double_click": (POINT, "double-click at x,y"),
    "right_click": (POINT, "right-click at x,y"),
    "move": (POINT, "move the mouse to x,y without clicking"),
    "drag": ({**POINT, "x2": {"type": "integer"}, "y2": {"type": "integer"}},
             "press at x,y and release at x2,y2"),
    "scroll": ({**POINT, "direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
                "amount": {"type": "integer"}}, "scroll the wheel at x,y; amount 1-20 notches"),
    "type": ({"text": {"type": "string"}}, "type text where the keyboard focus is"),
    "key": ({"keys": {"type": "string"}}, 'press a key or combination, e.g. "enter", "ctrl+s", "alt+tab", "win"'),
    "wait": ({"seconds": {"type": "number"}}, "wait for the screen to finish loading; at most 30"),
    "run_command": ({"command": {"type": "string"}}, "run a terminal command and read its output"),
    "ask_user": ({"text": {"type": "string"}}, "ask the user a question and wait for the answer"),
    "done": ({"text": {"type": "string"}}, "finish; text tells the user the result"),
}
POINTED = {"click", "double_click", "right_click", "move", "drag", "scroll"}
BY_NUMBER = {"click", "double_click", "right_click"}          # also take the number of a listed control instead of x,y
# Only where the desktop gives a list of controls (see elements.py).
LISTED = {
    "fill": ({"id": {"type": "integer"}, "text": {"type": "string"}},
             "put text into the listed field with this number, replacing what is in it; for a listed slider, the number to set it to"),
    "window": ({"title": {"type": "string"}}, "bring another open window to the front, by its title"),
    "look": ({}, "get a screenshot with your next turn, when the list of controls is not enough"),
    "read": ({"find": {"type": "string"}}, 'get the text of the page or document in the window in front, all of it, also what '
             'is scrolled out of sight; find: the words to look for, or "all" for the text from its beginning'),
}
MANY = 6                                                      # actions in one answer


class BadAction(ValueError):
    """The model's answer could not be used. The message is sent back to it."""


@dataclass
class Action:
    name: str
    args: dict
    thought: str = ""

    def points(self):
        if self.name not in POINTED or "x" not in self.args:
            return []
        pts = [(self.args["x"], self.args["y"])]
        if self.name == "drag":
            pts.append((self.args["x2"], self.args["y2"]))
        return pts

    def label(self) -> str:
        a, text = self.args, self._label()
        if a.get("risk"):
            text += f"\nThis may trade or move real money ({a['risk']}). Allow only if you know it will not."
        if a.get("over"):
            text += f"\nThis replaces or deletes what is there now: “{a['over']}”"
        elif a.get("into") or a.get("holds"):
            text += (f"\nGoes to the window “{a['into']}”" if a.get("into") else "\nNote")
            text += f", which already holds: “{a['holds']}”" if a.get("holds") else ""
        return text

    def _label(self) -> str:
        a, n = self.args, self.name
        if n == "type":
            return f"Type “{a['text']}”" + (" into the terminal" if a.get("terminal") else "")
        if n == "key":
            return f"Press {a['keys']}" + (" in the terminal" if a.get("terminal") else "")
        if n == "run_command":
            return f"Run: {a['command']}"
        if n == "wait":
            return f"Wait {a['seconds']:g} s"
        if n == "scroll":
            return f"Scroll {a['direction']} {a['amount']}"
        if n == "ask_user":
            return "Ask you a question"
        if n == "done":
            return "Finish"
        if n == "fill":
            return f"Put “{a['text']}” into {a.get('target') or 'the field'}"
        if n == "window":
            return f"Switch to the window {a['title']}"
        if n == "look":
            return "Look at the screen"
        if n == "read":
            return f"Read the page for “{a['find']}”" if a.get("find", "all") != "all" else "Read the page"
        verb = {"click": "Click", "double_click": "Double-click", "right_click": "Right-click",
                "move": "Move the mouse here", "drag": "Drag"}[n]
        what = a.get("target", "")
        return (f"Move the mouse to {what}" if n == "move" else f"{verb} {what}") if what else verb


def spec(listed: bool = False) -> dict:
    return {**SPEC, **LISTED} if listed else SPEC


def allowed(commands: bool, listed: bool = False):
    return [n for n in spec(listed) if commands or n != "run_command"]


def schema(commands: bool, listed: bool = False, many: bool = False) -> dict:
    """The shape an answer must have. `listed`: controls can be picked by number. `many`: a short list of actions
    with one thought, instead of a single action."""
    variants = []
    for name in allowed(commands, listed):
        shapes = [spec(listed)[name][0]]
        if listed and name in BY_NUMBER:
            shapes.insert(0, {"target": {"type": "string"}, "id": {"type": "integer"}})
        for props in shapes:
            own = {} if many else {"thought": {"type": "string"}}
            variants.append({
                "type": "object",
                "properties": {**own, "action": {"type": "string", "enum": [name]}, **props},
                "required": [*own, "action", *props],
                "additionalProperties": False,
            })
    if not many:
        return {"anyOf": variants}
    return {"type": "object",
            "properties": {"thought": {"type": "string"},
                           "actions": {"type": "array", "items": {"anyOf": variants}, "minItems": 1, "maxItems": MANY}},
            "required": ["thought", "actions"], "additionalProperties": False}


def describe(commands: bool, listed: bool = False) -> str:
    out = []
    for name in allowed(commands, listed):
        props, help_ = spec(listed)[name]
        if listed and name in BY_NUMBER:
            out.append(f'- {name} (target, id): {help_.split(";")[0].replace("at x,y", "the listed control with this number")}; '
                       'target is the NAME of that control exactly as the list has it ("Save", "5", "÷"), not its kind')
            out.append(f'- {name} ({", ".join(props)}): the same at a position in the screenshot, for things that are not in the list')
            continue
        out.append(f'- {name}{" (" + ", ".join(props) + ")" if props else ""}: {help_}')
    return "\n".join(out)


def _objects(text: str):
    """Yield every JSON object found in text, whatever surrounds it."""
    dec, i = json.JSONDecoder(strict=False), 0
    while (i := text.find("{", i)) >= 0:
        try:
            obj, i = dec.raw_decode(text, i)
            if isinstance(obj, dict):
                yield obj
        except ValueError:
            i += 1


def raw_actions(raw: str, final: bool = True):
    """The action objects of an answer as far as they are complete, and its thought: (objects, thought).
    While the answer is still being written (`final` False) this gives the ones that are already whole, so the first
    can be carried out before the last is written. None if the answer is not of the {"thought", "actions"} shape."""
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.S)
    m = re.search(r'\{\s*"thought"\s*:\s*"((?:[^"\\]|\\.)*)"\s*,\s*"actions"\s*:\s*\[', text)
    if not m:
        if final:
            whole = next((o for o in _objects(text) if isinstance(o.get("actions"), list) and o["actions"]), None)
            if whole:
                return whole["actions"][:MANY], str(whole.get("thought") or "").strip()
        return None
    try:
        thought = json.loads(f'"{m[1]}"', strict=False).strip()
    except ValueError:
        thought = m[1]
    dec, i, out = json.JSONDecoder(strict=False), m.end(), []
    while len(out) < MANY:
        while i < len(text) and text[i] in " \t\r\n,":
            i += 1
        if i >= len(text) or text[i] != "{":
            break
        try:
            obj, i = dec.raw_decode(text, i)
        except ValueError:
            break                                  # this one is not finished yet
        out.append(obj)
    return out, thought


def one(obj, thought: str, commands: bool = True, listed: bool = False) -> Action:
    if not isinstance(obj, dict) or "action" not in obj:
        raise BadAction('Every entry of "actions" must be an object with an "action" field.')
    return _one({"thought": thought, **obj}, commands, listed)


def parse_many(raw: str, commands: bool = True, listed: bool = False) -> list:
    """The actions of one answer, in order. Takes {"thought", "actions": [...]} and a single action object alike."""
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.S)
    whole = next((o for o in _objects(text) if isinstance(o.get("actions"), list) and o["actions"]), None)
    if whole is None:
        return [parse(raw, commands, listed)]
    thought = str(whole.get("thought") or "").strip()
    out = []
    for o in whole["actions"][:MANY]:
        if not isinstance(o, dict) or "action" not in o:
            raise BadAction('Every entry of "actions" must be an object with an "action" field.')
        out.append(_one({"thought": thought, **o}, commands, listed))
    return out


def parse(raw: str, commands: bool = True, listed: bool = False) -> Action:
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.S)
    obj = next((o for o in _objects(text) if "action" in o), None)
    if obj is None:
        raise BadAction("Your answer was not a JSON object with an \"action\" field.")
    return _one(obj, commands, listed)


def _one(obj: dict, commands: bool, listed: bool) -> Action:
    if isinstance(obj["action"], dict):           # {"action": {"action": "click", ...}}
        obj = {"thought": obj.get("thought", ""), **obj["action"]}
        obj["action"] = obj.get("action") or obj.get("name") or obj.get("type")
    name = str(obj["action"]).strip().lower()
    if name not in allowed(commands, listed):
        raise BadAction(f'"{name}" is not an available action.')
    if listed and name in BY_NUMBER and obj.get("id") not in (None, "", 0) and "x" not in obj:
        try:
            number = int(obj["id"])
        except (TypeError, ValueError):
            raise BadAction('"id" must be the number of a listed control.') from None
        args = {"id": number}
        if str(obj.get("target") or "").strip():
            args["target"] = " ".join(str(obj["target"]).split())[:120]
        return Action(name, args, str(obj.get("thought") or "").strip())
    if "x" not in obj:                            # {"coordinate": [x, y]}
        c = obj.get("coordinate") or obj.get("coordinates") or obj.get("point")
        if isinstance(c, list) and len(c) >= 2:
            obj["x"], obj["y"] = c[0], c[1]
    args = {}
    for key, kind in spec(listed)[name][0].items():
        val = obj.get(key)
        if key == "target":                       # optional: older answers and some models leave it out
            if str(val or "").strip():
                args[key] = " ".join(str(val).split())[:120]
            continue
        if val is None and key == "amount":
            val = 5
        if val is None and key == "seconds":
            val = 2
        if val is None and name == "fill" and key == "text":
            val = ""
        if val is None:
            raise BadAction(f'"{name}" needs "{key}".')
        if kind["type"] in ("integer", "number"):
            try:
                val = float(val)
            except (TypeError, ValueError):
                raise BadAction(f'"{key}" must be a number.') from None
            if val != val or abs(val) > 1e6:
                raise BadAction(f'"{key}" is out of range.')
            if kind["type"] == "integer":
                val = round(val)
        else:
            val = str(val)
            if not val.strip() and not (name == "type" and val) and name != "fill":
                raise BadAction(f'"{key}" must not be empty.')
        if "enum" in kind and val not in kind["enum"]:
            raise BadAction(f'"{key}" must be one of {", ".join(kind["enum"])}.')
        args[key] = val
    if "amount" in args:
        args["amount"] = max(1, min(20, args["amount"]))
    if "seconds" in args:
        args["seconds"] = max(0.2, min(30.0, args["seconds"]))
    return Action(name, args, str(obj.get("thought") or "").strip())


def to_pixels(action: Action, mode: str, sent: tuple, screen: tuple) -> Action:
    """Turn model coordinates into pixels inside the captured screen."""
    if not action.points():
        return action
    span = (1000, 1000) if mode == "grid" else sent
    args = dict(action.args)
    for kx, ky in (("x", "y"), ("x2", "y2")):
        if kx not in args:
            continue
        x, y = args[kx], args[ky]
        if not (0 <= x <= span[0] and 0 <= y <= span[1]):
            raise BadAction(f"Position {x},{y} is off the screen. x goes from 0 to {span[0]} and y from 0 to {span[1]}.")
        args[kx] = min(screen[0] - 1, round(x * screen[0] / span[0]))
        args[ky] = min(screen[1] - 1, round(y * screen[1] / span[1]))
    return Action(action.name, args, action.thought)


def coord_mode(setting: str, model: str) -> str:
    if setting != "auto":
        return setting
    m = re.sub(r"[^a-z0-9]", "", model.lower())
    # Qwen2.5-VL and models tuned from it answer in pixels; newer ones use a 0-1000 grid.
    return "pixels" if any(k in m for k in ("qwen25vl", "holo15", "uitars15", "guiowl7b", "guiowl32b")) else "grid"
