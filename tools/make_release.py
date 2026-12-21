"""Builds dist/Deskhand-<version>.zip and signs it. The signing key (Ed25519 private key, base64) comes from the
environment variable DESKHAND_SIGNING_KEY, so it is never written into the project."""
import base64
import os
import re
import sys
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from deskhand import update  # noqa: E402

version = re.search(r'__version__ = "([^"]+)"', (ROOT / "deskhand/__init__.py").read_text())[1]
if len(sys.argv) > 1 and sys.argv[1].lstrip("v") != version:
    sys.exit(f"The tag {sys.argv[1]} does not match the version in the code, {version}.")
files = [ROOT / n for n in ("README.md", "LICENSE", "install.sh", "start-windows.bat")]
files += sorted((ROOT / "deskhand").glob("*.py")) + sorted((ROOT / "tests").glob("*.py"))
out = ROOT / "dist" / f"Deskhand-{version}.zip"
out.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in files:
        if f.exists():
            z.write(f, Path("deskhand") / f.relative_to(ROOT))
key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(os.environ["DESKHAND_SIGNING_KEY"]))
public = base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
if public != update.PUBLIC_KEY:
    sys.exit("This signing key is not the one the app trusts (update.PUBLIC_KEY). Nothing was signed.")
sig = base64.b64encode(key.sign(out.read_bytes()))
Path(str(out) + ".sig").write_bytes(sig)
update.verify(out.read_bytes(), sig)
print(f"{out.name} and its signature are in dist/")
