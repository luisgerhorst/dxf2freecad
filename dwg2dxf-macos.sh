#!/usr/bin/env bash
# dwg2dxf-macos.sh - Batch-export all DWG files recursively to DXF via AutoCAD / AutoCAD LT for Mac
# Designed for macOS Sequoia (macOS 15) with AutoCAD LT 2024 / AutoCAD 2024 for Mac (also 2023-2026).
# Uses pure .scr commands (no AutoLISP) and pure-ASCII temporary staging copies (APFS clonefile)
# so spaces, German umlauts (ä/ö/ü/ß), quotes, and special characters in paths never break AutoCAD.
# Each .dxf is placed right next to its .dwg file so it can be converted directly with dxf2freecad.
#
# Usage: ./dwg2dxf-macos.sh [options] [folder]
set -euo pipefail

DXF_VER="2018"
FORCE=0
NO_LAUNCH=0
AUTO_QUIT=0
VERIFY_ONLY=0
COLLECT_DIR=""
SCR_FILE=""
AUTOCAD_BIN="${AUTOCAD_BIN:-}"
SRC_DIR=""

usage() {
    cat <<'EOF'
Verwendung: ./dwg2dxf-macos.sh [Optionen] [Ordner]

Exportiert alle .dwg-Dateien in einem Ordner (rekursiv) über AutoCAD / AutoCAD LT
für Mac als hochpräzise ASCII-.dxf-Dateien direkt neben die jeweilige .dwg-Datei.
Ordner- und Dateinamen mit Leerzeichen, Umlauten (ä/ö/ü/ß) oder Sonderzeichen werden
über reine ASCII-Arbeitskopien (APFS-Klon) sicher verarbeitet.

Optionen:
  -v, --version <VER>   DXF-Version: 2018 (Standard), 2013, 2010, 2007, 2004, 2000, R12
  -f, --force           Vorhandene .dxf-Dateien neu exportieren (sonst übersprungen)
  -o, --script <DATEI>  Ausgabepfad für die AutoCAD-.scr-Datei
  -n, --no-launch       Nur Arbeitskopien + .scr erzeugen, AutoCAD nicht starten
  -q, --quit            AutoCAD nach Abschluss automatisch beenden
  -a, --autocad <PFAD>  Pfad zur AutoCAD-.app oder Binärdatei
      --collect <DIR>   Exportierte .dxf aus einem Staging-Ordner neben die .dwg legen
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
        --collect)
            [[ $# -ge 2 ]] || { echo "FEHLER: Option $1 benötigt einen Ordnerpfad." >&2; exit 1; }
            COLLECT_DIR="$2"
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

collect_outputs() {
    local work_dir="$1"
    local manifest="$work_dir/manifest.nul"
    if [[ ! -f "$manifest" ]]; then
        echo "FEHLER: Manifest nicht gefunden in $work_dir" >&2
        return 1
    fi

    local moved=0
    local missing=0
    local src_dxf dst_dxf
    while IFS= read -r -d '' src_dxf && IFS= read -r -d '' dst_dxf; do
        if [[ -s "$src_dxf" ]]; then
            mv -f "$src_dxf" "$dst_dxf"
            moved=$((moved + 1))
        else
            missing=$((missing + 1))
        fi
    done < "$manifest"

    echo "Eingesammelt: $moved .dxf-Datei(en) neben die Original-.dwg verschoben ($missing nicht exportiert)."
    if [[ "$missing" -eq 0 ]]; then
        rm -rf "$work_dir"
        return 0
    fi
    return 1
}

verify_all() {
    local root="$1"
    local total=0
    local missing=0
    local dwg base cand n ok

    while IFS= read -r -d '' dwg; do
        total=$((total + 1))
        base="${dwg%.*}"
        cand="${base}.dxf"
        if [[ ! -s "$cand" ]]; then
            echo "FEHLT/LEER: $dwg"
            missing=$((missing + 1))
            continue
        fi
        if [[ ! "$dwg" -nt "$cand" ]]; then
            continue
        fi
        # DWG is newer than base .dxf: check if a newer _2.dxf, _3.dxf, ... already exists
        ok=0
        n=2
        while [[ -e "${base}_${n}.dxf" ]]; do
            cand="${base}_${n}.dxf"
            if [[ -s "$cand" && ! "$dwg" -nt "$cand" ]]; then
                ok=1
                break
            fi
            n=$((n + 1))
        done
        if [[ "$ok" -eq 0 ]]; then
            echo "VERALTET (DWG neuer als DXF): $dwg"
            missing=$((missing + 1))
        fi
    done < <(find "$root" -type f -iname '*.dwg' ! -name '._*' -print0 | sort -z)

    echo "Prüfung abgeschlossen: $((total - missing))/$total DWG-Dateien haben eine aktuelle .dxf-Datei."
    if [[ "$missing" -gt 0 ]]; then
        return 1
    fi
    return 0
}

if [[ -n "$COLLECT_DIR" ]]; then
    if [[ -n "$SRC_DIR" && -d "$SRC_DIR" ]]; then
        SRC_DIR="$(cd "$SRC_DIR" && pwd)"
    elif [[ -f "$COLLECT_DIR/src_dir.txt" ]]; then
        SRC_DIR="$(cat "$COLLECT_DIR/src_dir.txt")"
    fi
    rc=0
    collect_outputs "$COLLECT_DIR" || rc=$?
    if [[ -n "$SRC_DIR" && -d "$SRC_DIR" ]]; then
        verify_all "$SRC_DIR"
        exit $?
    fi
    exit "$rc"
fi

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

resolve_target_dxf() {
    local dwg="$1"
    local base="${dwg%.*}"
    local cand="${base}.dxf"

    if [[ "$FORCE" -eq 1 || ! -s "$cand" ]]; then
        echo "$cand"
        return 0
    fi

    if [[ ! "$dwg" -nt "$cand" ]]; then
        return 1
    fi

    # Base .dxf exists, but .dwg was edited afterwards -> export to a second file (_2.dxf, _3.dxf, ...)
    local n=2
    while true; do
        cand="${base}_${n}.dxf"
        if [[ ! -s "$cand" ]]; then
            echo "$cand"
            return 0
        fi
        if [[ ! "$dwg" -nt "$cand" ]]; then
            return 1
        fi
        n=$((n + 1))
    done
}

if [[ "$VERIFY_ONLY" -eq 1 ]]; then
    verify_all "$SRC_DIR"
    exit $?
fi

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

# Create a canonical, pure-ASCII temporary staging directory (on macOS use /private/tmp
# directly so there is no /tmp symlink, no spaces, and no umlauts in any AutoCAD path).
TMP_BASE="/tmp"
if [[ -d /private/tmp && -w /private/tmp ]]; then
    TMP_BASE="/private/tmp"
fi
WORK_DIR="$(mktemp -d "$TMP_BASE/dxf2fc_XXXXXX")"
MANIFEST="$WORK_DIR/manifest.nul"
: > "$MANIFEST"
printf '%s\n' "$SRC_DIR" > "$WORK_DIR/src_dir.txt"

if [[ -z "$SCR_FILE" ]]; then
    SCR_FILE="$WORK_DIR/batch.scr"
else
    scr_parent="$(dirname "$SCR_FILE")"
    mkdir -p "$scr_parent"
    SCR_FILE="$(cd "$scr_parent" && pwd)/$(basename "$SCR_FILE")"
fi

KEEP_WORK_DIR=0
cleanup_on_exit() {
    if [[ "$KEEP_WORK_DIR" -eq 0 && -d "$WORK_DIR" ]]; then
        # Rescue any DXFs AutoCAD already finished exporting before removing WORK_DIR
        if [[ -s "$MANIFEST" ]]; then
            local src_dxf dst_dxf
            while IFS= read -r -d '' src_dxf && IFS= read -r -d '' dst_dxf; do
                if [[ -s "$src_dxf" ]]; then
                    mv -f "$src_dxf" "$dst_dxf" 2>/dev/null || true
                fi
            done < "$MANIFEST"
        fi
        rm -rf "$WORK_DIR"
    fi
}
trap cleanup_on_exit EXIT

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
updated=0
skipped=0

while IFS= read -r -d '' dwg; do
    total=$((total + 1))
    if ! out_dxf="$(resolve_target_dxf "$dwg")"; then
        skipped=$((skipped + 1))
        continue
    fi
    if [[ "$out_dxf" != "${dwg%.*}.dxf" ]]; then
        updated=$((updated + 1))
    fi

    queued=$((queued + 1))
    stem="$(printf 'f%05d' "$queued")"
    work_dwg="$WORK_DIR/${stem}.dwg"
    work_dxf="$WORK_DIR/${stem}.dxf"

    # Use APFS copy-on-write clone on macOS (instant, zero extra disk space, real file),
    # falling back to standard cp across filesystems or on Linux.
    cp -c "$dwg" "$work_dwg" 2>/dev/null || cp "$dwg" "$work_dwg"
    printf '%s\0%s\0' "$work_dxf" "$out_dxf" >> "$MANIFEST"

    # Pure 7-bit ASCII .scr (no spaces, no umlauts, no AutoLISP):
    # Export the untouched drawing via _.DXFOUT, then place a dummy point in memory
    # so DBMOD is guaranteed > 0 and _.CLOSE always prompts "Really want to discard..." -> _Y.
    cat <<EOF >> "$SCR_FILE"
_.OPEN
$work_dwg
_.DXFOUT
$work_dxf
_Version
$DXF_VER
16
_.POINT
0,0,0
_.CLOSE
_Y
EOF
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
if [[ "$updated" -gt 0 ]]; then
    echo "Gefunden:    $total DWG-Dateien ($queued zum Export vorgemerkt, davon $updated als _2/_3.dxf wegen neuerer DWG; $skipped aktuell)"
else
    echo "Gefunden:    $total DWG-Dateien ($queued zum Export vorgemerkt, $skipped bereits aktuell)"
fi

if [[ "$total" -eq 0 ]]; then
    echo "Keine .dwg-Dateien in $SRC_DIR gefunden."
    exit 0
fi

if [[ "$queued" -eq 0 ]]; then
    echo "Alle .dwg-Dateien haben bereits eine nicht-leere .dxf-Datei. (Mit --force neu exportieren.)"
    exit 0
fi

echo "Skript:      $SCR_FILE"
echo "Staging:     $WORK_DIR (reine ASCII-Pfade für umlaut-/leerzeichensicheren Export)"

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
    echo "WICHTIG — danach die exportierten .dxf neben die Original-.dwg verschieben:"
    echo "  $0 --collect \"$WORK_DIR\""
}

if [[ "$NO_LAUNCH" -eq 1 ]]; then
    KEEP_WORK_DIR=1
    print_manual_instructions
    exit 0
fi

if ! RESOLVED_AUTOCAD="$(resolve_autocad_bin "$AUTOCAD_BIN")"; then
    KEEP_WORK_DIR=1
    echo "" >&2
    echo "HINWEIS: AutoCAD für Mac wurde nicht automatisch gefunden." >&2
    echo "(Sie können den Pfad auch direkt angeben: --autocad \"/Pfad/zu/AutoCAD LT 2024.app\")" >&2
    print_manual_instructions
    exit 0
fi

if [[ "$(uname -s)" == "Darwin" ]]; then
    autocad_proc="$(basename "$RESOLVED_AUTOCAD")"
    if pgrep -x "$autocad_proc" >/dev/null 2>&1 || pgrep -x "AutoCAD LT" >/dev/null 2>&1 || pgrep -x "AutoCAD" >/dev/null 2>&1; then
        echo ""
        echo "AutoCAD läuft bereits."
        echo "Entweder AutoCAD komplett beenden (Cmd+Q) und dieses Skript für den Vollautomatik-Start"
        echo "erneut ausführen — oder jetzt im laufenden AutoCAD starten:"
        print_manual_instructions
        if [[ -t 0 ]]; then
            echo ""
            printf "Drücken Sie Enter, sobald AutoCAD fertig ist (oder Ctrl+C zum Abbrechen): "
            read -r _
            echo ""
            collect_outputs "$WORK_DIR" || true
            verify_all "$SRC_DIR"
            exit $?
        else
            KEEP_WORK_DIR=1
            exit 0
        fi
    fi
fi

echo ""
echo "Starte AutoCAD: $RESOLVED_AUTOCAD"
if [[ "$AUTO_QUIT" -eq 1 ]]; then
    echo "AutoCAD exportiert alle $queued Zeichnungen und beendet sich danach automatisch…"
else
    echo "AutoCAD exportiert alle $queued Zeichnungen. Bitte AutoCAD nach Abschluss beenden (Cmd+Q),"
    echo "damit anschließend alle .dxf-Dateien neben die .dwg-Dateien verschoben und geprüft werden."
fi
echo "(Hinweis: Falls Sie mit Esc abbrechen, in AutoCAD FILEDIA=1, CMDDIA=1, PROXYNOTICE=1, DWGCHECK=1, EXPERT=0 setzen.)"
echo ""

"$RESOLVED_AUTOCAD" -b "$SCR_FILE"

echo ""
collect_outputs "$WORK_DIR" || true
verify_all "$SRC_DIR"
