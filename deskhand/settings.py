"""Settings. The engine keeps one file on the machine with the models; the window keeps its own."""
import json
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

ASK_ALL, ASK_COMMANDS, ASK_NEVER = "ask_all", "ask_commands", "ask_never"
# Places no model may read or change, until the owner says otherwise in Settings.
PROTECTED = ["~/.ssh", "~/.gnupg", "~/.aws", "~/.password-store", "~/.local/share/keyrings"]
# Added in 0.10.8, also to lists made before it (once: what the owner takes out again stays out). Files that hold
# sign-ins, which a model working in the home folder could otherwise read without anyone being asked.
PROTECTED_2 = ["~/.git-credentials", "~/.netrc", "~/.config/gh", "~/.docker/config.json", "~/.kube", "~/.claude",
               "~/.claude.json", "~/.ollama/id_ed25519", "~/.npmrc", "~/.pypirc", "~/.azure", "~/.config/gcloud"]


def data_dir() -> Path:
    if env := os.environ.get("DESKHAND_HOME"):
        d = Path(env)
    elif sys.platform == "win32":
        d = Path(os.environ.get("APPDATA", Path.home())) / "deskhand"
    else:
        d = Path.home() / ".local/share/deskhand"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def write_private(path: Path, text: str) -> None:
    """Write so that a crash never leaves half a file, readable by the owner only."""
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


class _Stored:
    FILE = ""

    @classmethod
    def load(cls):
        s = cls()
        try:
            data = json.loads((data_dir() / cls.FILE).read_text("utf-8"))
            s.update(data)
        except (OSError, ValueError, AttributeError):
            pass
        return s

    def update(self, data: dict) -> None:
        known = {f.name for f in fields(self)}
        self.__dict__.setdefault("_other", {}).update({k: v for k, v in data.items() if k not in known})
        for f in fields(self):
            if f.name in data:
                kind, val = type(getattr(self, f.name)), data[f.name]
                if isinstance(val, kind) or (kind is float and isinstance(val, int)):
                    setattr(self, f.name, kind(val))

    def save(self) -> None:
        # Settings this version does not know (written by a newer one) are kept, not dropped.
        write_private(data_dir() / self.FILE, json.dumps({**self.__dict__.get("_other", {}), **asdict(self)}, indent=1))


@dataclass
class Settings(_Stored):
    """Lives next to the models."""
    FILE = "engine.json"
    mode: str = ASK_ALL
    commands: bool = True         # may the model propose terminal commands at all
    elements: bool = True         # give the model the numbered list of controls where the desktop has one
    timing: bool = False          # end each screen job's report with its seconds and steps
    show: bool = True             # glide the real pointer to each control before pressing it, so the owner can watch
    trading: list = field(default_factory=list)   # more window-title words that mark a trading program (see guard.py)
    eager: bool = True            # start on the first action while the model is still writing the next
    pictures: str = "auto"        # auto: a screenshot only when the list is not enough; always: with every step
    image_side: int = 1600        # longest side of the screenshot sent to the model (measured: see tools/aim)
    tuned: int = 0                # which measured defaults this file has already been moved to
    max_steps: int = 60           # per message
    talk_rounds: int = 3          # how often each model speaks at a round table, per message
    claude_cli: bool = False      # offer the Claude Code command line on this machine as a model
    settle: float = 1.5           # the longest wait after a screen action for the screen to stop changing
    second_look: bool = False     # before a click, ask the model once more where the thing is. Measured with
                                  # Qwen 4: it pointed well alone but made whole tasks worse, so it is off.
    model: str = ""               # last used, offered for new chats
    screen_model: str = ""        # "" = same as the chat model
    folder: str = ""
    servers: list = field(default_factory=list)   # [{"url", "key"}]
    protected: list = field(default_factory=lambda: list(PROTECTED))
    protected_set: int = 1        # which of the built-in lists above have been added already
    chat_temperature: float = 0.6 # how freely chat answers are worded; below 0 = whatever the model's server is set to.
                                  # Measured on 45 coding jobs: 1.0 (the server's) 8.4 s a job, 0.7 and 0.3 both 5.5 s, same passes.
    web_reading: bool = True      # may the chat model read public web pages as text (read_web)
    search_server: str = ""       # the owner's own search service (SearXNG-style), e.g. http://127.0.0.1:8888; "" = no web_search
    image_server: str = ""        # where an image model answers on this machine, e.g. http://127.0.0.1:1234; "" = no pictures
    guest_images: bool = False    # may guests have pictures made (it is the one tool a guest can get)
    guests: list = field(default_factory=list)    # [{"name", "added"}]: people invited to chat, nothing more
    models: dict = field(default_factory=dict)    # id -> {"nick", "context", "coords", "think", "vision", "hidden"}

    def grow(self) -> None:
        """Add the protected places that came with a later version to a list made before it, once."""
        if self.protected_set < 2:
            self.protected = list(self.protected) + [p for p in PROTECTED_2 if p not in self.protected]
            self.protected_set = 2
            self.save()

    def locked(self) -> list:
        """The protected places as real paths. Deskhand's own folder is always one: it holds the model keys."""
        out = [data_dir().resolve()]
        for p in self.protected:
            if isinstance(p, str) and p.strip():
                f = Path(p.strip()).expanduser()
                if f.is_absolute() and f.resolve() not in out and f.resolve() != Path("/"):
                    out.append(f.resolve())
        return out


@dataclass
class ViewerSettings(_Stored):
    """Lives next to the window."""
    FILE = "viewer.json"
    machines: list = field(default_factory=list)  # [{"name", "host", "user", "port", "key"}]
    last: str = ""
    hands: list = field(default_factory=list)     # machines whose models may work on THIS computer's screen
    hand_commands: list = field(default_factory=list)     # machines whose models may also run commands HERE
    hand_commands_no: list = field(default_factory=list)  # machines for which the owner said no to that
    panel_other_screen: bool = False              # put the small panels on a second monitor instead of the one in use


def menu_models(models: list, screen: bool = False) -> list:
    """The models a menu offers: not the hidden ones, and for the screen only those that may see."""
    return [m for m in models if not m.get("hidden") and not (screen and m["vision"] is False)]
