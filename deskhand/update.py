"""Finds a newer Deskhand in the project's GitHub releases and installs it.
Nothing is installed unless it carries a valid signature made with the project's release key,
so a tampered download, a fake server or a changed release file is refused."""
import base64
import io
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import requests

from . import __version__

REPO = "akumarift/deskhand"          # "owner/name" on GitHub. Empty: this copy does not look for updates.
PUBLIC_KEY = "WM3hjrZ6CHfJUlSExTLxQM+VGX9Pck8doEVH2MsXcag="    # the release key's public half (Ed25519, base64). Empty: nothing can be installed.
API = "https://api.github.com/repos/{repo}/releases/latest"
MAX_BYTES = 20_000_000


class UpdateError(RuntimeError):
    pass


def number(version: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", version)[:3])


def root() -> Path:
    return Path(__file__).resolve().parent.parent


def can_update() -> str:
    """"" when this copy can update itself, else the reason in words."""
    if not REPO or not PUBLIC_KEY:
        return "This copy of Deskhand is not connected to a release page."
    if (root() / ".git").exists():
        return "This copy is a git checkout. Update it with: git pull"
    return ""


def _get(url, limit=MAX_BYTES) -> bytes:
    if not url.startswith("https://"):
        raise UpdateError("The release page gave an address that is not https.")
    s = requests.Session()
    with s.get(url, stream=True, timeout=(10, 60), headers={"Accept": "application/octet-stream, application/json"}) as r:
        if r.status_code != 200:
            raise UpdateError(f"The release page answered with error {r.status_code}.")
        data = b""
        for chunk in r.iter_content(65536):
            data += chunk
            if len(data) > limit:
                raise UpdateError("The download is larger than a Deskhand release can be.")
        return data


def check():
    """The newest release if it is newer than this one: {"version", "notes", "zip", "sig"}. Else None."""
    if can_update():
        return None
    import json
    try:
        rel = json.loads(_get(API.format(repo=REPO), 2_000_000))
        version = str(rel["tag_name"]).lstrip("v")
        files = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
    except (requests.RequestException, UpdateError, ValueError, KeyError, TypeError):
        return None                                   # no network, no release yet: not worth a message
    name = f"Deskhand-{version}.zip"
    if number(version) <= number(__version__) or name not in files or name + ".sig" not in files:
        return None
    return {"version": version, "notes": str(rel.get("body") or "")[:1500], "zip": files[name], "sig": files[name + ".sig"]}


def verify(data: bytes, sig: bytes, key: str = "") -> None:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(key or PUBLIC_KEY)).verify(base64.b64decode(sig.strip()), data)
    except (InvalidSignature, ValueError, TypeError):
        raise UpdateError("The download is not signed with Deskhand's release key, so it was not installed. "
                          "It may be damaged or not genuine.") from None


def unpack(data: bytes, version: str, to: Path) -> Path:
    """Unpack a verified release into `to`. Returns the folder that holds install.sh and the deskhand package."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        total = 0
        for i in z.infolist():
            p = Path(i.filename)
            total += i.file_size
            if p.is_absolute() or ".." in p.parts or p.parts[:1] != ("deskhand",) or (i.external_attr >> 16) & 0o170000 == 0o120000:
                raise UpdateError("The release contains a file that does not belong in it.")
            if total > 5 * MAX_BYTES:
                raise UpdateError("The release unpacks to more than a Deskhand release can be.")
        z.extractall(to)
    src = to / "deskhand"
    found = re.search(r'__version__ = "([^"]+)"', (src / "deskhand" / "__init__.py").read_text("utf-8"))
    if not found or found[1] != version:
        raise UpdateError("The release does not contain the version it claims to be.")
    return src


def install(src: Path) -> None:
    """Put the unpacked release in place of the running copy."""
    here = root()
    if (here / "run").exists() and (here / "venv").exists():          # installed on Linux by install.sh
        r = subprocess.run(["sh", str(src / "install.sh")], capture_output=True, text=True, timeout=900)
        if r.returncode:
            raise UpdateError("The installation failed:\n" + (r.stdout + r.stderr).strip()[-600:])
        return
    new, old = here / "deskhand.new", here / "deskhand.old"            # the unpacked folder on Windows
    for d in (new, old):
        shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(src / "deskhand", new)
    (here / "deskhand").rename(old)
    try:
        new.rename(here / "deskhand")
    except OSError:
        old.rename(here / "deskhand")
        raise
    shutil.rmtree(old, ignore_errors=True)
    for f in src.iterdir():
        if f.is_file():
            shutil.copy2(f, here / f.name)


def fetch_and_install(info, progress=lambda text: None) -> None:
    import tempfile
    if why := can_update():
        raise UpdateError(why)
    try:
        progress(f"Downloading Deskhand {info['version']}…")
        data, sig = _get(info["zip"]), _get(info["sig"], 4096)
    except requests.RequestException as e:
        raise UpdateError(f"The download did not work ({type(e).__name__}). Try again later.") from None
    progress("Checking that it is genuine…")
    verify(data, sig)
    with tempfile.TemporaryDirectory() as d:
        progress("Installing…")
        install(unpack(data, info["version"], Path(d)))


def restart() -> None:
    kw = {"creationflags": 0x00000008} if sys.platform == "win32" else {"start_new_session": True}   # detached
    subprocess.Popen([sys.executable, "-m", "deskhand"], cwd=root(), stdin=subprocess.DEVNULL, **kw)
