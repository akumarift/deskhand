#!/bin/sh
# Installs Deskhand for your user. "sh install.sh" = window and engine, "sh install.sh engine" = engine only.
set -e
cd "$(dirname "$0")"
home="$HOME/.local/share/deskhand"
app="$home/app"
command -v python3 >/dev/null || { echo "Python 3 is missing. Install it, for example: sudo apt install python3 python3-venv"; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "Deskhand needs Python 3.10 or newer."; exit 1; }
mkdir -p "$home" && chmod 700 "$home"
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
printf '#!/bin/sh\nPYTHONPATH="%s" exec "%s/venv/bin/python" -m deskhand "$@"\n' "$app" "$app" > "$app/run"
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
