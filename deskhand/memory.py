"""Notes the models keep between chats: what the owner prefers and how things work on this machine.
The owner can read, change and delete every one of them in Settings."""
import json
import time

from .settings import data_dir, write_private

MAX_NOTES, MAX_LENGTH = 80, 300


class Memory:
    def __init__(self):
        self.file, self.notes = data_dir() / "memory.json", []
        try:
            self.notes = [n for n in json.loads(self.file.read_text("utf-8")) if isinstance(n.get("text"), str)]
        except (OSError, ValueError, AttributeError, TypeError):
            pass

    def _save(self):
        write_private(self.file, json.dumps(self.notes, ensure_ascii=False, indent=1))

    def add(self, text: str) -> str:
        text = " ".join(str(text).split())[:MAX_LENGTH]
        if not text:
            return "Nothing to save."
        if any(n["text"].lower() == text.lower() for n in self.notes):
            return "You already have this note."
        if len(self.notes) >= MAX_NOTES:
            return f"Not saved: there are already {MAX_NOTES} notes. Forget one that is no longer needed first."
        self.notes.append({"text": text, "when": int(time.time())})
        self._save()
        return f"Saved as note {len(self.notes)}."

    def forget(self, number: int) -> str:
        if not 1 <= number <= len(self.notes):
            return f"There is no note {number}."
        gone = self.notes.pop(number - 1)
        self._save()
        return f"Forgot: {gone['text']}"

    def replace(self, texts) -> None:
        """The owner's own edit of the whole list."""
        old = {n["text"]: n["when"] for n in self.notes}
        clean = [" ".join(str(t).split())[:MAX_LENGTH] for t in texts]
        self.notes = [{"text": t, "when": old.get(t, int(time.time()))} for t in dict.fromkeys(clean) if t][:MAX_NOTES]
        self._save()

    def texts(self) -> list:
        return [n["text"] for n in self.notes]

    def in_words(self) -> str:
        return "\n".join(f"{i}. {t}" for i, t in enumerate(self.texts(), 1)) or "(none yet)"
