#!/usr/bin/env bash
# dwg2dxf-macos.sh - Batch-export all DWG files recursively to DXF via AutoCAD / AutoCAD LT for Mac
# Designed for macOS Sequoia (macOS 15) with AutoCAD LT 2024 / AutoCAD 2024 for Mac (also 2023-2026).
# Uses pure .scr commands (no AutoLISP) so it works identically in AutoCAD LT for Mac and full AutoCAD.
# Each .dxf is written right next to its .dwg file so it can be converted directly with dxf2freecad.
#
# Usage: ./dwg2dxf-macos.sh [options] [folder]
set -euo pipefail

DXF_VER="2018"
FORCE=0
NO_LAUNCH=0
AUTO_QUIT=0
VERIFY_ONLY=0
SCR_FILE="/tmp/dxf2freecad_batch.scr"
AUTOCAD_BIN="${AUTOCAD_BIN:-}"
SRC_DIR=""

usage() {
    cat <<'EOF'
Verwendung: ./dwg2dxf-macos.sh [Optionen] [Ordner]

Exportiert alle .dwg-Dateien in einem Ordner (rekursiv) über AutoCAD für Mac
als hochpräzise ASCII-.dxf-Dateien direkt neben die jeweilige .dwg-Datei.

Optionen:
  -v, --version <VER>   DXF-Version: 2018 (Standard), 2013, 2010, 2007, 2004, 2000, R12
  -f, --force           Vorhandene .dxf-Dateien neu exportieren (sonst übersprungen)
  -o, --script <DATEI>  Ausgabepfad für die AutoCAD-.scr-Datei
                        (Standard: /tmp/dxf2freecad_batch.scr)
  -n, --no-launch       Nur .scr-Datei erzeugen, AutoCAD nicht automatisch starten
  -q, --quit            AutoCAD nach Abschluss automatisch beenden
  -a, --autocad <PFAD>  Pfad zur AutoCAD-.app oder Binärdatei
      --verify          Nur prüfen, ob neben jeder .dwg eine nicht-leere .dxf liegt
  -h, --help            Diese Hilfe anzeigen

Ohne Ordner-Angabe öffnet sich unter macOS ein Ordner-Auswahldialog.
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        -v|--version)
            [[ $# -ge 2 ]] || { echo "FEHLER: Option $1 benötigt einen Wert." >&2; exit 1; }
            DXF_VER="$2"
            shift 2
            ;;
        -f|--force)
            FORCE=1
            shift
            ;;
        -o|--script)
            [[ $# -ge 2 ]] || { echo "FEHLER: Option $1 benötigt einen Dateipfad." >&2; exit 1; }
            SCR_FILE="$2"
            shift 2
            ;;
        -n|--no-launch)
            NO_LAUNCH=1
            shift
            ;;
        -q|--quit)
            AUTO_QUIT=1
            shift
            ;;
        -a|--autocad)
            [[ $# -ge 2 ]] || { echo "FEHLER: Option $1 benötigt einen Pfad." >&2; exit 1; }
            AUTOCAD_BIN="$2"
            shift 2
            ;;
        --verify)
            VERIFY_ONLY=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        --)
            shift
            break
            ;;
        -*)
            echo "FEHLER: Unbekannte Option: $1" >&2
            usage >&2
            exit 1
            ;;
        *)
            if [[ -z "$SRC_DIR" ]]; then
                SRC_DIR="$1"
            else
                echo "FEHLER: Zu viele Positionsargumente: $1" >&2
                usage >&2
                exit 1
            fi
            shift
            ;;
    esac
done

if [[ $# -gt 0 && -z "$SRC_DIR" ]]; then
    SRC_DIR="$1"
    shift
fi

case "$DXF_VER" in
    2018|2013|2010|2007|2004|2000|R12) ;;
    r12) DXF_VER="R12" ;;
    *)
        echo "FEHLER: Ungültige DXF-Version '$DXF_VER'. Erlaubt: 2018, 2013, 2010, 2007, 2004, 2000, R12" >&2
        exit 1
        ;;
esac

if [[ -z "$SRC_DIR" ]]; then
    if [[ "$(uname -s)" == "Darwin" ]] && command -v osascript >/dev/null 2>&1; then
        SRC_DIR="$(osascript -e 'POSIX path of (choose folder with prompt "Ordner mit DWG-Dateien auswählen:")' 2>/dev/null || true)"
        if [[ -z "$SRC_DIR" ]]; then
            echo "Abgebrochen." >&2
            exit 1
        fi
    else
        usage >&2
        exit 1
    fi
fi

if [[ ! -d "$SRC_DIR" ]]; then
    echo "FEHLER: Ordner nicht gefunden: $SRC_DIR" >&2
    exit 1
fi

SRC_DIR="$(cd "$SRC_DIR" && pwd)"

verify_all() {
    local root="$1"
    local total=0
    local missing=0
    local dwg out_dxf

    while IFS= read -r -d '' dwg; do
        total=$((total + 1))
        out_dxf="${dwg%.*}.dxf"
        if [[ ! -s "$out_dxf" ]]; then
            echo "FEHLT/LEER: $dwg"
            missing=$((missing + 1))
        fi
    done < <(find "$root" -type f -iname '*.dwg' ! -name '._*' -print0 | sort -z)

    echo "Prüfung abgeschlossen: $((total - missing))/$total DWG-Dateien haben eine gültige .dxf-Datei."
    if [[ "$missing" -gt 0 ]]; then
        return 1
    fi
    return 0
}

if [[ "$VERIFY_ONLY" -eq 1 ]]; then
    verify_all "$SRC_DIR"
    exit $?
fi

# Resolve absolute path for the generated .scr file (AutoCAD for Mac requires full POSIX paths)
scr_parent="$(dirname "$SCR_FILE")"
mkdir -p "$scr_parent"
SCR_FILE="$(cd "$scr_parent" && pwd)/$(basename "$SCR_FILE")"

resolve_app_executable() {
    local app="$1"
    [[ -d "$app" ]] || return 1

    local exe=""
    if [[ -f "$app/Contents/Info.plist" ]] && [[ -x /usr/libexec/PlistBuddy ]]; then
        exe="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleExecutable' "$app/Contents/Info.plist" 2>/dev/null || true)"
        if [[ -n "$exe" && -x "$app/Contents/MacOS/$exe" ]]; then
            echo "$app/Contents/MacOS/$exe"
            return 0
        fi
    fi

    local cand
    for cand in "AutoCAD LT" "AutoCAD LT 2024" "AutoCAD" "AutoCAD 2024"; do
        if [[ -x "$app/Contents/MacOS/$cand" ]]; then
            echo "$app/Contents/MacOS/$cand"
            return 0
        fi
    done

    # Fallback: first executable directly inside Contents/MacOS
    if [[ -d "$app/Contents/MacOS" ]]; then
        for cand in "$app/Contents/MacOS"/*; do
            if [[ -f "$cand" && -x "$cand" ]]; then
                echo "$cand"
                return 0
            fi
        done
    fi
    return 1
}

resolve_autocad_bin() {
    local candidate="$1"
    if [[ -n "$candidate" ]]; then
        if [[ -x "$candidate" && ! -d "$candidate" ]]; then
            echo "$candidate"
            return 0
        fi
        resolve_app_executable "$candidate" && return 0
        return 1
    fi

    local app
    local preferred_apps=(
        "/Applications/Autodesk/AutoCAD LT 2024/AutoCAD LT 2024.app"
        "/Applications/Autodesk/AutoCAD LT 2024.app"
        "/Applications/Autodesk/AutoCAD 2024/AutoCAD 2024.app"
        "/Applications/Autodesk/AutoCAD 2024.app"
        "/Applications/Autodesk/AutoCAD LT 2026/AutoCAD LT 2026.app"
        "/Applications/Autodesk/AutoCAD LT 2025/AutoCAD LT 2025.app"
        "/Applications/Autodesk/AutoCAD 2026/AutoCAD 2026.app"
        "/Applications/Autodesk/AutoCAD 2025/AutoCAD 2025.app"
        "/Applications/Autodesk/AutoCAD LT 2023/AutoCAD LT 2023.app"
        "/Applications/Autodesk/AutoCAD 2023/AutoCAD 2023.app"
    )
    for app in "${preferred_apps[@]}"; do
        if resolve_app_executable "$app"; then
            return 0
        fi
    done

    # Dynamic fallback: scan /Applications/Autodesk (and /Applications) for any AutoCAD*.app bundle
    local search_root
    for search_root in "/Applications/Autodesk" "/Applications"; do
        [[ -d "$search_root" ]] || continue
        while IFS= read -r -d '' app; do
            if resolve_app_executable "$app"; then
                return 0
            fi
        done < <(find "$search_root" -maxdepth 2 -type d -iname 'AutoCAD*.app' -print0 2>/dev/null | sort -z)
    done
    return 1
}

cat <<'EOF' > "$SCR_FILE"
FILEDIA
0
CMDDIA
0
PROXYNOTICE
0
DWGCHECK
0
EXPERT
5
FONTALT
simplex.shx
EOF

total=0
queued=0
skipped=0
invalid=0

while IFS= read -r -d '' dwg; do
    total=$((total + 1))
    case "$dwg" in
        *\"*)
            echo "WARNUNG: Überspringe Pfad mit Anführungszeichen (nicht .scr-kompatibel): $dwg" >&2
            invalid=$((invalid + 1))
            continue
            ;;
    esac

    out_dxf="${dwg%.*}.dxf"
    if [[ "$FORCE" -eq 0 && -s "$out_dxf" ]]; then
        skipped=$((skipped + 1))
        continue
    fi

    # Pure .scr (no AutoLISP, so AutoCAD LT for Mac works identically):
    # After exporting the untouched drawing via _.DXFOUT, place a dummy point in memory
    # so DBMOD is guaranteed > 0 and _.CLOSE always prompts "Really want to discard..." -> _Y.
    # The original .dwg on disk is never modified.
    cat <<EOF >> "$SCR_FILE"
_.OPEN
"$dwg"
_.DXFOUT
"$out_dxf"
_Version
$DXF_VER
16
_.POINT
0,0,0
_.CLOSE
_Y
EOF
    queued=$((queued + 1))
done < <(find "$SRC_DIR" -type f -iname '*.dwg' ! -name '._*' -print0 | sort -z)

cat <<'EOF' >> "$SCR_FILE"
EXPERT
0
DWGCHECK
1
PROXYNOTICE
1
CMDDIA
1
FILEDIA
1
EOF

if [[ "$AUTO_QUIT" -eq 1 ]]; then
    cat <<'EOF' >> "$SCR_FILE"
_.POINT
0,0,0
_.QUIT
_Y
EOF
fi

echo "Ordner:      $SRC_DIR"
echo "DXF-Version: $DXF_VER (ASCII, 16 Dezimalstellen)"
echo "Gefunden:    $total DWG-Dateien ($queued zum Export vorgemerkt, $skipped bereits vorhanden)"

if [[ "$total" -eq 0 ]]; then
    echo "Keine .dwg-Dateien in $SRC_DIR gefunden."
    rm -f "$SCR_FILE"
    exit 0
fi

if [[ "$queued" -eq 0 ]]; then
    echo "Alle .dwg-Dateien haben bereits eine nicht-leere .dxf-Datei. (Mit --force neu exportieren.)"
    rm -f "$SCR_FILE"
    exit 0
fi

echo "Skript:      $SCR_FILE"

print_manual_instructions() {
    local copied=0
    if command -v pbcopy >/dev/null 2>&1; then
        printf '%s' "$SCR_FILE" | pbcopy
        copied=1
    fi
    echo ""
    echo "So starten Sie das Skript in AutoCAD für Mac:"
    echo "  1. In AutoCAD eine neue, leere Zeichnung öffnen (Cmd+N)."
    echo "  2. Unten in die Befehlszeile klicken (falls ausgeblendet: Cmd+3 drücken)."
    echo "  3. _SCRIPT eintippen und Enter drücken."
    echo "     (Der Unterstrich am Anfang sorgt dafür, dass es auf Deutsch & Englisch klappt.)"
    echo "  4. Im sich öffnenden Datei-Fenster:"
    if [[ "$copied" -eq 1 ]]; then
        echo '     - Cmd+Shift+G drücken („Gehe zum Ordner…“)'
        echo "     - Cmd+V drücken (Pfad $SCR_FILE liegt bereits in der Zwischenablage)"
    else
        echo '     - Cmd+Shift+G drücken („Gehe zum Ordner…“)'
        echo "     - Diesen Pfad eingeben: $SCR_FILE"
    fi
    echo '     - Enter drücken und auf „Öffnen“ klicken — der Export startet sofort.'
    echo ""
    echo "Nach Abschluss prüfen mit:"
    echo "  $0 --verify \"$SRC_DIR\""
}

if [[ "$NO_LAUNCH" -eq 1 ]]; then
    print_manual_instructions
    exit 0
fi

if ! RESOLVED_AUTOCAD="$(resolve_autocad_bin "$AUTOCAD_BIN")"; then
    echo "" >&2
    echo "HINWEIS: AutoCAD für Mac wurde nicht automatisch gefunden." >&2
    echo "(Sie können den Pfad auch direkt angeben: --autocad \"/Pfad/zu/AutoCAD 2024.app\")" >&2
    print_manual_instructions
    exit 0
fi

if [[ "$(uname -s)" == "Darwin" ]]; then
    autocad_proc="$(basename "$RESOLVED_AUTOCAD")"
    if pgrep -x "$autocad_proc" >/dev/null 2>&1 || pgrep -x "AutoCAD LT" >/dev/null 2>&1 || pgrep -x "AutoCAD" >/dev/null 2>&1; then
        echo ""
        echo "AutoCAD läuft bereits."
        echo "Entweder AutoCAD komplett beenden (Cmd+Q) und dieses Skript für den Vollautomatik-Start"
        echo "erneut ausführen — oder direkt im laufenden AutoCAD starten:"
        print_manual_instructions
        exit 0
    fi
fi

echo ""
echo "Starte AutoCAD: $RESOLVED_AUTOCAD"
if [[ "$AUTO_QUIT" -eq 1 ]]; then
    echo "AutoCAD exportiert alle $queued Zeichnungen und beendet sich danach automatisch…"
else
    echo "AutoCAD exportiert alle $queued Zeichnungen. Bitte AutoCAD nach Abschluss beenden (Cmd+Q),"
    echo "damit anschließend automatisch alle .dxf-Dateien geprüft werden."
fi
echo "(Hinweis: Falls Sie mit Esc abbrechen, in AutoCAD FILEDIA=1, CMDDIA=1, PROXYNOTICE=1, DWGCHECK=1, EXPERT=0 setzen.)"
echo ""

"$RESOLVED_AUTOCAD" -b "$SCR_FILE"

echo ""
verify_all "$SRC_DIR"
