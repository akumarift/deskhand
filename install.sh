#!/bin/sh
# Installs Deskhand for your user. "sh install.sh" = window and engine, "sh install.sh engine" = engine only.
set -e
cd "$(dirname "$0")"
home="$HOME/.local/share/deskhand"
app="$home/app"
command -v python3 >/dev/null || { echo "Python 3 is missing. Install it, for example: sudo apt install python3 python3-venv"; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "Deskhand needs Python 3.10 or newer."; exit 1; }
mkdir -p "$home" && chmod 700 "$home"
# Never put an older Deskhand over a newer one (an old window "updating" this machine would do that).
ver() { sed -n 's/^__version__ = "\(.*\)"/\1/p' "$1" 2>/dev/null | awk -F. '{ printf "%d%04d%04d", $1, $2, $3 }'; }
if [ -f "$app/deskhand/__init__.py" ] && [ "${DESKHAND_DOWNGRADE:-}" != 1 ] && [ "$(ver deskhand/__init__.py)" -lt "$(ver "$app/deskhand/__init__.py")" ]; then
  echo "Not installed: this machine already runs a newer Deskhand than this copy. Update the window you are using instead."
  exit 1
fi
if [ -x "$app/run" ]; then "$app/run" quit || true; fi
mkdir -p "$app"
rm -rf "$app/deskhand"
cp -r deskhand install.sh "$app/"
if [ ! -x "$app/venv/bin/pip" ]; then
  rm -rf "$app/venv"
  python3 -m venv "$app/venv" || { rm -rf "$app/venv"; echo "Python cannot make a private environment yet. Run: sudo apt install python3-venv"; exit 1; }
fi
pip="$app/venv/bin/pip install --quiet --disable-pip-version-check"
$pip mss pillow requests jeepney six python-xlib paramiko
$pip --no-deps pynput
$pip --only-binary :all: evdev-binary 2>/dev/null || $pip evdev 2>/dev/null || echo "Note: the part for Wayland desktops did not install (evdev). X11 desktops are not affected. If you need Wayland: sudo apt install python3-dev gcc, then run this again."
# The start script. It runs Deskhand from its own folder, never from a "deskhand" folder that happens to be where
# you are. And when an install script asks it to step aside for an OLDER Deskhand (an old window "updating" this
# machine), it refuses and ends that script: old install scripts would not listen to anything else.
cat > "$app/run" <<RUN
#!/bin/sh
app="$app"
if [ "\$1" = quit ] && [ -f ./install.sh ] && [ -f ./deskhand/__init__.py ] && [ "\${DESKHAND_DOWNGRADE:-}" != 1 ]; then
  ver() { sed -n 's/^__version__ = "\\(.*\\)"/\\1/p' "\$1" 2>/dev/null | awk -F. '{ printf "%d%04d%04d", \$1, \$2, \$3 }'; }
  if [ "\$(ver ./deskhand/__init__.py)" -lt "\$(ver "\$app/deskhand/__init__.py")" ] && grep -q install.sh "/proc/\$PPID/cmdline" 2>/dev/null; then
    echo "Not installed: this machine already runs a newer Deskhand than the copy being installed. Update the window you are using instead: use its Update button, or get the latest release."
    kill "\$PPID" 2>/dev/null
    exit 3
  fi
fi
cd "\$app" && PYTHONPATH="\$app" exec "\$app/venv/bin/python" -m deskhand "\$@"
RUN
chmod +x "$app/run"
mkdir -p "$HOME/.local/bin"
ln -sf "$app/run" "$HOME/.local/bin/deskhand"
if [ "$1" != engine ]; then
  $pip PySide6-Essentials
  mkdir -p "$HOME/.local/share/applications"
  # Deskhand's own icon for the launcher and the dock (drawn by the app; no display is needed for that)
  QT_QPA_PLATFORM=offscreen PYTHONPATH="$app" "$app/venv/bin/python" -c 'import sys; from PySide6.QtWidgets import QApplication; a = QApplication([]); from deskhand.widgets import app_icon; app_icon().pixmap(256, 256).save(sys.argv[1])' "$home/icon.png" 2>/dev/null || true
  printf '[Desktop Entry]\nType=Application\nName=Deskhand\nComment=Chat with your local models and let them work\nExec="%s/run"\nIcon=%s/icon.png\nStartupWMClass=deskhand\nCategories=Utility;Development;\n' "$app" "$home" > "$HOME/.local/share/applications/deskhand.desktop"
fi
echo "Deskhand is installed. Open it from your programs, or run: ~/.local/bin/deskhand"
