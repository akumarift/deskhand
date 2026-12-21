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


class BadAction(ValueError):
    """The model's answer could not be used. The message is sent back to it."""


@dataclass
class Action:
    name: str
    args: dict
    thought: str = ""

    def points(self):
        if self.name not in POINTED:
            return []
        pts = [(self.args["x"], self.args["y"])]
        if self.name == "drag":
            pts.append((self.args["x2"], self.args["y2"]))
        return pts

    def label(self) -> str:
        a, n = self.args, self.name
        if n == "type":
            return f"Type “{a['text']}”"
        if n == "key":
            return f"Press {a['keys']}"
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
        verb = {"click": "Click", "double_click": "Double-click", "right_click": "Right-click",
                "move": "Move the mouse here", "drag": "Drag"}[n]
        what = a.get("target", "")
        return (f"Move the mouse to {what}" if n == "move" else f"{verb} {what}") if what else verb


def allowed(commands: bool):
    return [n for n in SPEC if commands or n != "run_command"]


def schema(commands: bool) -> dict:
    variants = []
    for name in allowed(commands):
        props = SPEC[name][0]
        variants.append({
            "type": "object",
            "properties": {"thought": {"type": "string"}, "action": {"type": "string", "enum": [name]}, **props},
            "required": ["thought", "action", *props],
            "additionalProperties": False,
        })
    return {"anyOf": variants}


def describe(commands: bool) -> str:
    out = []
    for name in allowed(commands):
        props, help_ = SPEC[name]
        out.append(f'- {name} ({", ".join(props)}): {help_}')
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


def parse(raw: str, commands: bool = True) -> Action:
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.S)
    obj = next((o for o in _objects(text) if "action" in o), None)
    if obj is None:
        raise BadAction("Your answer was not a JSON object with an \"action\" field.")
    if isinstance(obj["action"], dict):           # {"action": {"action": "click", ...}}
        obj = {"thought": obj.get("thought", ""), **obj["action"]}
        obj["action"] = obj.get("action") or obj.get("name") or obj.get("type")
    name = str(obj["action"]).strip().lower()
    if name not in allowed(commands):
        raise BadAction(f'"{name}" is not an available action.')
    if "x" not in obj:                            # {"coordinate": [x, y]}
        c = obj.get("coordinate") or obj.get("coordinates") or obj.get("point")
        if isinstance(c, list) and len(c) >= 2:
            obj["x"], obj["y"] = c[0], c[1]
    args = {}
    for key, kind in SPEC[name][0].items():
        val = obj.get(key)
        if key == "target":                       # optional: older answers and some models leave it out
            if str(val or "").strip():
                args[key] = " ".join(str(val).split())[:120]
            continue
        if val is None and key == "amount":
            val = 5
        if val is None and key == "seconds":
            val = 2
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
            if not val.strip() and not (name == "type" and val):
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
