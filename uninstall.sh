#!/usr/bin/env bash
# Sauberer Deinstaller für dxf2freecad (GUI + Terminal)
set -euo pipefail

BIN_FILE="$HOME/.local/bin/dxf2freecad"
DATA_DIR="$HOME/.local/share/dxf2freecad"
APP_DIR="$HOME/.local/share/applications"
DESKTOP_FILE="$APP_DIR/dxf2freecad.desktop"

USE_GUI=0
if [[ "${1:-}" == "--gui" ]] || { [[ ! -t 1 ]] && [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; }; then
    if command -v zenity >/dev/null 2>&1; then
        USE_GUI=1
    fi
fi

if [[ "$USE_GUI" -eq 1 ]]; then
    if ! zenity --question \
        --title="DXF zu FreeCAD deinstallieren" \
        --ok-label="Deinstallieren" \
        --cancel-label="Abbrechen" \
        --width=420 \
        --text="Möchten Sie <b>DXF zu FreeCAD</b> rückstandslos entfernen?\n\n(FreeCAD selbst und Ihre .dxf/.fcstd-Dateien bleiben erhalten.)"; then
        exit 0
    fi
fi

rm -rf "$BIN_FILE" "$DATA_DIR" "$DESKTOP_FILE"

python3 - << 'PYEOF'
import pathlib
p = pathlib.Path.home() / ".config" / "mimeapps.list"
if p.exists():
    out = []
    for ln in p.read_text(encoding="utf-8").splitlines():
        if "dxf2freecad.desktop" in ln and "=" in ln:
            k, v = ln.split("=", 1)
            vals = [x for x in v.split(";") if x and x != "dxf2freecad.desktop"]
            if vals:
                out.append(f"{k}=" + ";".join(vals) + ";")
        else:
            out.append(ln)
    p.write_text("\n".join(out) + "\n", encoding="utf-8")
PYEOF

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APP_DIR" >/dev/null 2>&1 || true
fi

if [[ "$USE_GUI" -eq 1 ]]; then
    zenity --info \
        --title="Deinstallation abgeschlossen" \
        --width=400 \
        --text="<b>DXF zu FreeCAD</b> wurde vollständig entfernt."
else
    echo "DXF zu FreeCAD wurde vollständig entfernt."
fi
