# dxf2freecad

Konvertiert 2D-AutoCAD-`.dxf`-Pläne (inkl. AutoCAD 2018/2024 `AC1032`) automatisch und ohne Dialog in native, editierbare FreeCAD-`.fcstd`-Dateien — inklusive Draft-Layern, zusammengeführten Polylinien, Architekten-Bemaßungen, `Arial Narrow`, automatischer Einheiten- & Blatterkennung sowie druckfertigen 1:50-TechDraw-Seiten.

Unterstützt **Fedora** sowie **Debian / Ubuntu** (GNOME, KDE, XFCE).

---

## Einfache Installation (kein Terminal nötig)

### Fedora (Workstation / KDE)
1. Öffnen Sie den Ordner **`dxf2freecad`** im Dateimanager (**Dateien** / **Dolphin**).
2. Rechtsklick auf **`Installieren.desktop`** → **„Starten erlauben“** (falls angeboten) → **Doppelklick** *(oder Rechtsklick auf **`install.sh`** → **„Als Programm ausführen“**)*.
3. Im Fenster auf **„Installieren“** klicken — fertig! Es wird **kein Passwort** benötigt (FreeCAD wird bei Bedarf automatisch über Flathub benutzerlokal installiert).

### Debian / Ubuntu
- **Falls FreeCAD oder Flatpak bereits installiert ist:** genau wie oben einfach **`Installieren.desktop`** starten (kein Passwort nötig).
- **Auf einem frischen Debian/Ubuntu ohne FreeCAD & Flatpak** einmalig im Terminal ausführen und danach `Installieren.desktop` (oder `./install.sh`) starten:
  ```bash
  sudo apt update && sudo apt install -y freecad python3-ezdxf
  ```
  *(Alternativ für die neueste FreeCAD-Version per Flatpak statt Debian-Paket: `sudo apt update && sudo apt install -y flatpak python3-venv` und dann `Installieren.desktop` starten.)*

*(Terminal-Installation auf allen Systemen: `~/Desktop/dxf2freecad/install.sh`)*

### Nutzung nach der Installation
- **Im Dateimanager:** Rechtsklick auf eine beliebige **`.dxf`**-Datei → **„Öffnen mit…“** → **„DXF zu FreeCAD konvertieren“**
- **Im Terminal:** `dxf2freecad /pfad/zu/meinplan.dxf`

Es erscheint **kein Dialog** — nach kurzer Zeit liegt **`meinplan.fcstd`** direkt neben der `.dxf`-Datei (Status per Desktop-Benachrichtigung, Protokoll unter `/tmp/dxf2freecad.log`).

### Deinstallation
Einfach **`Deinstallieren.desktop`** starten (oder `./uninstall.sh` ausführen). FreeCAD und Ihre Zeichnungen bleiben dabei unberührt.

---

## DWG → DXF Batch-Export unter macOS Sequoia (AutoCAD LT 2024 / AutoCAD 2024 für Mac)

Wenn Ihre Pläne zunächst als `.dwg` auf einem Mac mit **AutoCAD LT 2024 für Mac** (oder AutoCAD 2024 für Mac) unter `/Applications/Autodesk` (*Programme → Autodesk*) vorliegen, exportiert das mitgelieferte Skript **`dwg2dxf-macos.sh`** alle `.dwg`-Dateien eines Ordners **rekursiv** als hochpräzise ASCII-`.dxf`-Dateien (AutoCAD 2018 `AC1032`, 16 Dezimalstellen) **direkt neben die jeweilige `.dwg`-Datei** — rein über Standard-`.scr`-Befehle (ohne AutoLISP, daher voll kompatibel mit **AutoCAD LT für Mac**):

```zsh
# Ordner per macOS-Dialog wählen und AutoCAD automatisch starten:
./dwg2dxf-macos.sh

# Oder Ordner direkt angeben (beendet AutoCAD nach Abschluss automatisch mit --quit):
./dwg2dxf-macos.sh --quit "/Pfad/zu/DWG-Ordner"

# Nur prüfen, ob neben jeder .dwg eine nicht-leere .dxf liegt:
./dwg2dxf-macos.sh --verify "/Pfad/zu/DWG-Ordner"
```

- **Umlaut- & leerzeichensicher:** AutoCADs `.scr`-Parser verträgt auf macOS oft keine UTF-8-Umlaute (`ä/ö/ü/ß`) oder Leerzeichen in Dateipfaden. `dwg2dxf-macos.sh` arbeitet daher automatisch mit reinen ASCII-Arbeitskopien unter `/private/tmp` (per APFS-Zero-Copy-Klon) und verschiebt alle erzeugten `.dxf`-Dateien danach exakt neben die Original-`.dwg`-Dateien.
- **Wiederaufsetzbar & Änderungserkennung:** Bereits aktuelle `.dxf`-Dateien werden übersprungen. Wurde eine `.dwg` jedoch **nach** dem Erstellen der vorhandenen `.dxf` bearbeitet, bleibt die alte `.dxf` erhalten und das Skript exportiert automatisch eine zweite Datei (`Name_2.dxf`, bei weiteren Änderungen `Name_3.dxf`, …). Mit `--force` wird stattdessen direkt neu exportiert.
- **Popup-geschützt:** Setzt `FILEDIA 0`, `CMDDIA 0`, `PROXYNOTICE 0`, `DWGCHECK 0`, `EXPERT 5` sowie `FONTALT simplex.shx` und stellt am Ende alle Standardwerte wieder her.
- **Weitere Optionen:** `-v 2013` / `-v R12` (DXF-Version), `-n` / `--no-launch` (nur Staging + `.scr`-Skript erzeugen, danach mit `--collect <Staging-Ordner>` einsammeln), `-a <Pfad>` (abweichender AutoCAD-Pfad).

**Falls AutoCAD bereits läuft (oder bei `--no-launch`) — Skript manuell in AutoCAD für Mac starten:**
1. In AutoCAD eine **neue, leere Zeichnung** öffnen (**⌘ + N**). *(Oder einfacher: AutoCAD erst mit **⌘ + Q** schließen und `./dwg2dxf-macos.sh` erneut ausführen — dann startet es vollautomatisch.)*
2. Unten in das Textfeld der **Befehlszeile** klicken *(falls die Befehlszeile ausgeblendet ist: **⌘ + 3** drücken)*.
3. **`_SCRIPT`** eintippen und **Enter** drücken *(mit Unterstrich am Anfang — funktioniert in deutscher und englischer AutoCAD-Version)*.
4. Im sich öffnenden Datei-Fenster **⌘ + Shift + G** drücken (*„Gehe zum Ordner…“*), mit **⌘ + V** den automatisch kopierten Pfad (z. B. `/tmp/dxf2freecad_batch.scr`) einfügen, **Enter** drücken und auf **Öffnen** klicken.

---

## Vergleich mit bestehenden Alternativen

Ein fertiges Linux-Desktop-Tool, das AutoCAD-2018/2024-Architekturpläne per *„Öffnen mit…“* direkt in eine strukturierte, editierbare FreeCAD-Datei **mit 1:50-TechDraw-Seiten** umwandelt, gibt es so bisher nicht. Die wichtigsten bestehenden Optionen und ihre Grenzen:

| Lösung | Typ | Stärken | Grenzen im Vergleich zu `dxf2freecad` |
|---|---|---|---|
| **FreeCAD eingebauter C++-DXF-Importer** (`Datei → Importieren`) | Core-Funktion | Schnell, direkt integriert | Vertraut `$INSUNITS` blind (Meter-Pläne mit `mm`-Header werden 1000× zu klein); übernimmt Vermesser-Offsets/Ausreißer; zerstört oder verliert `AC1032`-`MTEXT`-Formatcodes, Schraffuren und Bemaßungen; erzeugt oft tausende lose Einzellinien ohne Blattstruktur; keine TechDraw-Seiten. |
| **FreeCAD Legacy Python Importer** (`importDXF.py` / `yorikvanhavre/Draft-dxf-importer`) | Legacy-Modul | Erzeugt Draft-Objekte | Veraltet für moderne `AC1032`-DXFs; Probleme mit `MTEXT`, `HATCH` und gedrehten/projizierten `DIMENSION`-Elementen; keine Mehrblatt-Erkennung, kein TechDraw. |
| **`easyw/ezDXF-FreeCAD-importer`** (GitHub) | FreeCAD-Makro | Schneller `ezdxf`-Import einfacher 2D-Konturen (Linien, Kreise, Bögen; v. a. PCB/Mechanik) | Nicht auf Architekturpläne ausgelegt: kein Layer-Sichtbarkeits-/Farbmanagement, keine `MTEXT`-Bereinigung, keine nativen Architekten-Bemaßungen, keine Mehrblatt-Erkennung, kein TechDraw, keine Desktop-Integration. |
| **LibreCAD / QCAD** | 2D-CAD | Gute native DXF-Bearbeitung | Bleiben im DXF-Ökosystem — erzeugen keine nativen FreeCAD-`.fcstd`-Dateien (Draft/BIM/TechDraw). |

### Vorteile von `dxf2freecad`
- **Ein-Klick-Workflow ohne Dialog:** Rechtsklick auf beliebige `.dxf` → *„Öffnen mit…“* → legt sofort `name.fcstd` im selben Ordner ab.
- **Architektur- & AutoCAD-2024-tauglich (`ezdxf`):**
  - Automatische **Meter-/cm-/mm-Erkennung** (behebt den häufigen 1000×-Maßstabsfehler bei falschem `$INSUNITS`-Header).
  - Automatische **Ursprungs-Normalisierung (`0, 0, 0`)**, Z-Abflachung (`Z = 0`) und Bereinigung extrem langer Hilfslinien/Ausreißer.
  - Automatische **Mehrblatt-Erkennung** im Modellbereich inkl. passender DIN-A4–A0-Papierformate.
  - **Wirklich editierbare Draft-Objekte:** Verbindet berührende `LINE`-Segmente zu `Draft.Wire`-Polylinien, erhält alle AutoCAD-Layer inkl. Ein/Aus-Status und Objekt-Einzelfarben, bereinigt `MTEXT`-Steuercodes und erzeugt native `Draft.LinearDimension`-Maße (Schrägstriche, kurze Maßhilfslinien, Meter-Anzeige, originale verschobene Maßzahl-Positionen).
  - **Maßstabsgetreue 1:50-TechDraw-Seiten mit echten Textproportionen:** Umgeht FreeCADs Limitierung (*nur eine globale Textgröße pro `DrawViewDraft`*) durch deckungsgleiche Größenstufen (`100 / 150 / 250 / 450 mm`), sodass Schriftgrößen im 1:50-Layout exakt zur 3D-Ansicht passen.

---

## Warum Distro-Upgrades (Fedora & Debian) unberührt bleiben & es zukunftssicher ist
- **100 % benutzerlokal:** Keine eigenen System-RPMs/DEBs, keine Fremd-Repos/PPAs/COPRs. Alles liegt sauber unter `~/.local/bin/dxf2freecad`, `~/.local/share/dxf2freecad/` und `~/.local/share/applications/dxf2freecad.desktop` — `dnf system-upgrade` und `apt full-upgrade` werden niemals beeinträchtigt.
- **Selbstheilendes Python-`venv` (mit Debian-Fallback):** `ezdxf` liegt isoliert in `~/.local/share/dxf2freecad/venv` (oder nutzt auf Debian direkt das offizielle `python3-ezdxf`-Paket). Nach einem Distro-Upgrade auf eine neue Python-Version baut sich das `venv` beim nächsten Aufruf automatisch neu.
- **Flexibles FreeCAD-Backend:** Erkennt automatisch Flatpak (`org.freecad.FreeCAD`), natives `freecad`/`FreeCAD` (Debian `apt` / Fedora `dnf`) und Snap (`/snap/bin/freecad`), und ermittelt alle TechDraw-ISO-Vorlagen dynamisch zur Laufzeit.

---

## Lizenz & KI-Training-Vorbehalt

- **Lizenz:** [GNU General Public License v3.0 (GPL-3.0-only)](LICENSE) — echte, OSI-anerkannte Open-Source-Lizenz mit starkem Copyleft (kompatibel mit FreeCAD LGPL-2.1+ und `ezdxf` MIT).
- **Text- und Data-Mining- / KI-Training-Vorbehalt (EU DSM-Richtlinie Art. 4 Abs. 3 / § 44b Abs. 3 UrhG):** Der Urheber behält sich die Nutzung der Inhalte dieses Repositories für kommerzielles Text- und Data-Mining sowie das Training von KI-/Machine-Learning-Modellen ausdrücklich vor. Dieser Vorbehalt ist maschinenlesbar über [tdmrep.json](tdmrep.json) (W3C TDM Reservation Protocol) und [robots.txt](robots.txt) hinterlegt.

## Rechtlicher Hinweis & Markenrechte

`dxf2freecad` ist ein unabhängiges Open-Source-Projekt und steht in keiner Verbindung zu Autodesk, Inc. und wird von Autodesk weder unterstützt noch gesponsert.

- **AutoCAD®** und **DXF™** sind eingetragene Marken bzw. Marken der Autodesk, Inc.
- **FreeCAD** ist eine Marke des FreeCAD-Projekts.
- Dieses Programm enthält **keinen proprietären Code**, keine Autodesk-Bibliotheken, kein DWG-Reverse-Engineering und keine urheberrechtlich geschützten Schriftdateien. Es liest ausschließlich das öffentlich dokumentierte ASCII-DXF-Austauschformat mittels der Open-Source-Bibliothek `ezdxf` (MIT) und erzeugt native `.fcstd`-Dateien über FreeCAD (LGPL-2.1+). Der Schriftname `"Arial Narrow"` wird lediglich als Konfigurationsname referenziert und unter Linux über Fontconfig automatisch auf freie Schriften (z. B. *TeX Gyre Heros Cn* / *Nimbus Sans Narrow*) abgebildet.

