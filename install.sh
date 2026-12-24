#!/usr/bin/env bash
# Benutzerfreundlicher Installer für Fedora & Debian/Ubuntu (GUI + Terminal)
# - Standardmäßig 100 % benutzerlokal (~/.local/), kein sudo, stört keine Distro-Upgrades
# - Selbstheilende Python-Umgebung (venv) oder System-python3-ezdxf
# - Registriert „Öffnen mit…“ für .dxf-Dateien (image/vnd.dxf)
set -euo pipefail

SRC_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
BIN_DIR="$HOME/.local/bin"
DATA_DIR="$HOME/.local/share/dxf2freecad"
VENV_DIR="$DATA_DIR/venv"
APP_DIR="$HOME/.local/share/applications"
LOG_FILE="/tmp/dxf2freecad-install.log"
ERR_HINT=""

# Detect distro family (fedora vs debian/ubuntu)
DISTRO_FAMILY="linux"
if [[ -r /etc/os-release ]]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    case "${ID:-} ${ID_LIKE:-}" in
        *debian*|*ubuntu*) DISTRO_FAMILY="debian" ;;
        *fedora*|*rhel*|*centos*) DISTRO_FAMILY="fedora" ;;
    esac
fi

USE_GUI=0
if [[ "${1:-}" == "--gui" ]] || { [[ ! -t 1 ]] && [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; }; then
    if command -v zenity >/dev/null 2>&1; then
        USE_GUI=1
    fi
fi

has_freecad() {
    (command -v flatpak >/dev/null 2>&1 && flatpak info org.freecad.FreeCAD >/dev/null 2>&1) \
    || command -v freecad >/dev/null 2>&1 \
    || command -v FreeCAD >/dev/null 2>&1 \
    || [[ -x /snap/bin/freecad ]]
}

do_install_steps() {
    local progress_cb="$1"
    : > "$LOG_FILE"

    "$progress_cb" 10 "Prüfe FreeCAD…"
    if has_freecad; then
        echo "FreeCAD bereits installiert." >>"$LOG_FILE"
    elif command -v flatpak >/dev/null 2>&1; then
        "$progress_cb" 20 "Installiere FreeCAD über Flathub (einmaliger Download)…"
        flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo </dev/null >>"$LOG_FILE" 2>&1
        flatpak install --user -y --noninteractive flathub org.freecad.FreeCAD </dev/null >>"$LOG_FILE" 2>&1
    else
        echo "FEHLER: Weder FreeCAD noch Flatpak ist installiert." >>"$LOG_FILE"
        if [[ "$DISTRO_FAMILY" == "debian" ]]; then
            echo "HINWEIS: Bitte einmalig im Terminal ausführen: sudo apt update && sudo apt install -y freecad python3-ezdxf" >>"$LOG_FILE"
        else
            echo "HINWEIS: Bitte einmalig Flatpak installieren (sudo dnf install -y flatpak) und Installation wiederholen." >>"$LOG_FILE"
        fi
        return 1
    fi

    "$progress_cb" 55 "Kopiere Programmdateien…"
    mkdir -p "$BIN_DIR" "$DATA_DIR" "$APP_DIR"
    install -m 755 "$SRC_DIR/dxf2freecad" "$BIN_DIR/dxf2freecad"
    install -m 644 "$SRC_DIR/extract_dxf.py" "$DATA_DIR/extract_dxf.py"
    install -m 644 "$SRC_DIR/build_freecad.py" "$DATA_DIR/build_freecad.py"

    "$progress_cb" 70 "Erstelle isolierte Python-Umgebung…"
    if [[ -x "$VENV_DIR/bin/python3" ]] && "$VENV_DIR/bin/python3" -c "import ezdxf" >/dev/null 2>&1; then
        echo "Python-venv mit ezdxf bereits vorhanden." >>"$LOG_FILE"
    else
        rm -rf "$VENV_DIR"
        if python3 -m venv "$VENV_DIR" </dev/null >>"$LOG_FILE" 2>&1; then
            "$progress_cb" 75 "Installiere ezdxf (~30 MB, bitte kurz warten)…"
            if PIP_KEYRING_PROVIDER=disabled PIP_NO_INPUT=1 \
                "$VENV_DIR/bin/pip" install \
                --no-input --prefer-binary --disable-pip-version-check \
                --timeout 20 --retries 2 --progress-bar off \
                --upgrade ezdxf </dev/null >>"$LOG_FILE" 2>&1; then
                echo "Isoliertes Python-venv mit ezdxf eingerichtet." >>"$LOG_FILE"
            elif python3 -c "import ezdxf" >/dev/null 2>&1; then
                rm -rf "$VENV_DIR"
                echo "pip fehlgeschlagen/offline; nutze vorhandenes System-/Benutzer-ezdxf." >>"$LOG_FILE"
            else
                rm -rf "$VENV_DIR"
                echo "FEHLER: ezdxf konnte nicht heruntergeladen/installiert werden." >>"$LOG_FILE"
                if [[ "$DISTRO_FAMILY" == "debian" ]]; then
                    echo "HINWEIS: Bitte Internetverbindung prüfen oder ausführen: sudo apt update && sudo apt install -y python3-ezdxf" >>"$LOG_FILE"
                else
                    echo "HINWEIS: Bitte Internetverbindung prüfen (Log: $LOG_FILE)." >>"$LOG_FILE"
                fi
                return 1
            fi
        elif python3 -c "import ezdxf" >/dev/null 2>&1; then
            rm -rf "$VENV_DIR"
            echo "Nutze bereits installiertes System-/Benutzer-ezdxf." >>"$LOG_FILE"
        else
            rm -rf "$VENV_DIR"
            echo "FEHLER: Python-venv / ezdxf konnte nicht eingerichtet werden." >>"$LOG_FILE"
            if [[ "$DISTRO_FAMILY" == "debian" ]]; then
                echo "HINWEIS: Bitte einmalig im Terminal ausführen: sudo apt update && sudo apt install -y python3-ezdxf python3-venv" >>"$LOG_FILE"
            fi
            return 1
        fi
    fi

    "$progress_cb" 90 "Registriere ‚Öffnen mit…‘ für .dxf-Dateien…"
    sed "s|^Exec=dxf2freecad |Exec=$BIN_DIR/dxf2freecad |" \
        "$SRC_DIR/dxf2freecad.desktop" > "$APP_DIR/dxf2freecad.desktop"
    chmod 644 "$APP_DIR/dxf2freecad.desktop"

    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database "$APP_DIR" >>"$LOG_FILE" 2>&1 || true
    fi

    python3 - << 'PYEOF' >>"$LOG_FILE" 2>&1
import pathlib
p = pathlib.Path.home() / ".config" / "mimeapps.list"
p.parent.mkdir(parents=True, exist_ok=True)
lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
mime = "image/vnd.dxf"
entry = "dxf2freecad.desktop"

sec_idx = None
for i, ln in enumerate(lines):
    if ln.strip() == "[Added Associations]":
        sec_idx = i
        break
if sec_idx is None:
    if lines and lines[-1].strip():
        lines.append("")
    lines.append("[Added Associations]")
    lines.append(f"{mime}={entry};")
else:
    end_idx = len(lines)
    for i in range(sec_idx + 1, len(lines)):
        if lines[i].strip().startswith("["):
            end_idx = i
            break
    found = False
    for i in range(sec_idx + 1, end_idx):
        if lines[i].startswith(f"{mime}="):
            found = True
            vals = [v for v in lines[i].split("=", 1)[1].split(";") if v]
            if entry not in vals:
                vals.insert(0, entry)
                lines[i] = f"{mime}=" + ";".join(vals) + ";"
            break
    if not found:
        lines.insert(end_idx, f"{mime}={entry};")

p.write_text("\n".join(lines) + "\n", encoding="utf-8")
PYEOF

    "$progress_cb" 100 "Installation abgeschlossen!"
}

if [[ "$USE_GUI" -eq 1 ]]; then
    if ! zenity --question \
        --title="DXF zu FreeCAD installieren" \
        --ok-label="Installieren" \
        --cancel-label="Abbrechen" \
        --width=470 \
        --text="Möchten Sie <b>DXF zu FreeCAD</b> für Ihren Benutzer installieren?\n\n• Kein Passwort erforderlich (keine Systemänderungen)\n• Fedora- &amp; Debian/Ubuntu-Updates bleiben unberührt\n• Danach per Rechtsklick auf jede .dxf-Datei → <b>Öffnen mit…</b> nutzbar"; then
        exit 0
    fi

    gui_cb() {
        echo "$1"
        echo "# $2"
    }

    if ( do_install_steps gui_cb ) | zenity --progress \
        --title="DXF zu FreeCAD installieren" \
        --text="Starte Installation…" \
        --percentage=0 \
        --auto-close \
        --no-cancel \
        --width=450; then
        zenity --info \
            --title="Installation erfolgreich" \
            --width=470 \
            --text="<b>DXF zu FreeCAD</b> wurde erfolgreich installiert!\n\n<b>So nutzen Sie es:</b>\n1. Rechtsklick auf eine beliebige <b>.dxf</b>-Datei im Dateimanager\n2. <b>Öffnen mit…</b> → <b>DXF zu FreeCAD konvertieren</b>\n3. Ohne Dialog wird im selben Ordner automatisch die passende <b>.fcstd</b>-Datei erstellt."
    else
        ERR_HINT="$(grep '^HINWEIS:' "$LOG_FILE" | tail -n 1 | sed 's/^HINWEIS: //')"
        zenity --error \
            --title="Installation unvollständig" \
            --width=500 \
            --text="Die Installation konnte nicht abgeschlossen werden.\n\n${ERR_HINT:-Bitte prüfen Sie die Internetverbindung.}\n\nProtokoll: <tt>$LOG_FILE</tt>"
        exit 1
    fi
else
    cli_cb() {
        echo "==> [$1%] $2"
    }
    if ! do_install_steps cli_cb; then
        echo "" >&2
        grep -E '^(FEHLER|HINWEIS):' "$LOG_FILE" >&2 || true
        echo "Vollständiges Protokoll: $LOG_FILE" >&2
        exit 1
    fi
    echo ""
    echo "Fertig! Nutzung:"
    echo "  • Dateimanager: Rechtsklick auf beliebige .dxf-Datei → 'Öffnen mit…' → 'DXF zu FreeCAD konvertieren'"
    echo "  • Terminal:     dxf2freecad /pfad/zu/plan.dxf"
fi
