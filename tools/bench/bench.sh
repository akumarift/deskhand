#!/bin/sh
# One command for both task sets: bench.sh <label> [rounds of the Linux set, default 3]
# The Linux set runs on this desktop; the Windows set runs on the PC if its Deskhand window allows it right now
# (see win.py for the rules it keeps), at most once an hour. Results: results/<label>.jsonl and results/<label>-win.jsonl
here=$(cd "$(dirname "$0")" && pwd); root=${ROOT:-$(cd "$here/../.." && pwd)}
py=${PY:-$HOME/.local/share/deskhand/app/venv/bin/python}
export DISPLAY=${DISPLAY:-:1} DBUS_SESSION_BUS_ADDRESS=${DBUS_SESSION_BUS_ADDRESS:-unix:path=/run/user/$(id -u)/bus}
cd "$here" || exit 1
[ "${LINUX:-1}" = 1 ] && "$py" run.py "$root" "$1" "${2:-3}"
[ "${WINDOWS:-1}" = 1 ] && "$py" win.py "$root" "$1-win"
[ "${CODING:-1}" = 1 ] && "$py" chat.py "$root" "chat-$1" 2
"$py" table.py | grep -F "$1"
