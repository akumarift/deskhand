"""Notes the models keep between chats: what the owner prefers, how things work on this machine, and facts about
projects. Each chat gets only the notes that fit it. The owner can read, change and delete every one in Settings."""
import json
import re
import time

from .settings import data_dir, write_private

MAX_NOTES, MAX_LENGTH, SHOWN = 80, 300, 10
KINDS = {"you": "About you", "machine": "About this machine", "project": "About projects"}
STALE = 30 * 24 * 3600
_SMALL = set("the and for with that this from have has are was were not you your its into than then when what which "
             "will would should could can use uses used using does done make made get got one two also only just very "
             "about there their them they she his her our out all any some more most over such via per".split())


def words(text: str) -> set:
    found = (w.strip("._/-") for w in re.findall(r"[a-z0-9_./-]+", text.lower()))
    return {w for w in found if (len(w) >= 3 or w.isdigit()) and w not in _SMALL}


def same(a: str, b: str) -> bool:
    """The same note in other words: equal but for case and punctuation, or nearly all words shared."""
    flat = lambda t: re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
    if flat(a) == flat(b):
        return True
    if re.findall(r"\d+", a) != re.findall(r"\d+", b):
        return False                             # "printer 3" and "printer 4" are two facts
    x, y = words(a), words(b)
    return len(x) >= 4 and len(y) >= 4 and len(x & y) / len(x | y) >= 0.8


class Memory:
    def __init__(self):
        self.file, self.notes = data_dir() / "memory.json", []
        try:
            raw = json.loads(self.file.read_text("utf-8"))
        except (OSError, ValueError):
            raw = []
        for n in raw if isinstance(raw, list) else []:
            if isinstance(n, dict) and isinstance(n.get("text"), str) and n["text"].strip():
                self.notes.append({"id": int(n.get("id") or 0), "text": n["text"], "when": int(n.get("when") or time.time()),
                                   "kind": n["kind"] if n.get("kind") in KINDS else "machine",
                                   "used": int(n.get("used") or 0), "last": int(n.get("last") or 0)})
        for n in self.notes:                                   # notes from before they had numbers of their own
            if not n["id"]:
                n["id"] = self._next()

    def _next(self) -> int:
        return max([n["id"] for n in self.notes], default=0) + 1

    def _save(self):
        write_private(self.file, json.dumps(self.notes, ensure_ascii=False, indent=1))

    def add(self, text: str, kind: str = "machine") -> str:
        text = " ".join(str(text).split())[:MAX_LENGTH]
        if not text:
            return "Nothing to save."
        if any(same(n["text"], text) for n in self.notes):
            return "You already have this note."
        if len(self.notes) >= MAX_NOTES:
            return f"Not saved: there are already {MAX_NOTES} notes. Forget one that is no longer needed first."
        n = {"id": self._next(), "text": text, "kind": kind if kind in KINDS else "machine", "when": int(time.time()),
             "used": 0, "last": 0}
        self.notes.append(n)
        self._save()
        return f"Saved as note {n['id']}."

    def forget(self, number: int) -> str:
        gone = next((n for n in self.notes if n["id"] == number), None)
        if gone is None:
            return f"There is no note {number}."
        self.notes.remove(gone)
        self._save()
        return f"Forgot: {gone['text']}"

    def replace(self, notes) -> None:
        """The owner's own edit of the whole list: [{"kind", "text"}] or plain texts. Known notes keep their history."""
        old, out = list(self.notes), []
        for item in notes:
            kind, text = (item.get("kind"), item.get("text")) if isinstance(item, dict) else (None, item)
            text = " ".join(str(text or "").split())[:MAX_LENGTH]
            if not text or any(same(n["text"], text) for n in out):
                continue
            was = next((n for n in old if n["text"].lower() == text.lower()), None)
            n = dict(was) if was else {"id": 0, "when": int(time.time()), "used": 0, "last": 0}
            n.update(text=text, kind=kind if kind in KINDS else (was or {}).get("kind", "machine"))
            out.append(n)
        self.notes = out[:MAX_NOTES]
        for n in self.notes:
            if not n["id"]:
                n["id"] = self._next()
        self._save()

    def texts(self) -> list:
        return [n["text"] for n in self.notes]

    def listed(self) -> list:
        """For the owner's window: every note, with whether it has gone unused for a long time."""
        now = time.time()
        return [{"id": n["id"], "kind": n["kind"], "text": n["text"], "used": n["used"],
                 "stale": now - max(n["last"], n["when"]) > STALE} for n in self.notes]

    def pick(self, about: str, mark: bool = True) -> list:
        """The notes that fit this chat: what the owner prefers, and what shares words with the talk so far."""
        topic = words(about)
        score = lambda n: (len(words(n["text"]) & topic), n["last"], n["when"])
        if len(self.notes) <= SHOWN:
            chosen = list(self.notes)
        else:
            mine = sorted((n for n in self.notes if n["kind"] == "you"), key=score, reverse=True)[:SHOWN // 2]
            rest = sorted((n for n in self.notes if n not in mine and words(n["text"]) & topic), key=score, reverse=True)
            chosen = mine + rest[:SHOWN - len(mine)]
        if mark and chosen:
            now = int(time.time())
            fresh = [n for n in chosen if now - n["last"] > 600]          # count a chat once, not every turn
            for n in fresh:
                n["used"], n["last"] = n["used"] + 1, now
            if fresh:
                self._save()
        return sorted(chosen, key=lambda n: n["id"])

    def in_words(self, about: str = "") -> str:
        chosen = self.pick(about)
        more = len(self.notes) - len(chosen)
        lines = [f"{n['id']}. ({KINDS[n['kind']].lower()}) {n['text']}" for n in chosen]
        if more > 0:
            lines.append(f"({more} more notes are about other things and are not shown.)")
        return "\n".join(lines) or "(none yet)"
