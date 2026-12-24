#!/usr/bin/env python3
"""
Synthetic test suite for dxf2freecad (zero personal data).
Tests unit detection, multi-sheet & single-sheet plans, bulged polylines,
splines, ellipses, blocks, hatches, umlauts, dimensions, and spaces/umlauts in filenames.
"""
import json
import os
import subprocess
import sys
import tempfile
import zipfile
import ezdxf

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTRACT = os.path.join(REPO_DIR, "extract_dxf.py")
WRAPPER = os.path.join(REPO_DIR, "dxf2freecad")
MACOS_BATCH = os.path.join(REPO_DIR, "dwg2dxf-macos.sh")


def make_synthetic_multisheet_dxf(path):
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4  # intentionally misleading mm header for meter plan
    doc.layers.add("Bemaßung", color=7)
    el = doc.layers.add("Elektro", color=5)
    el.off()  # OFF layer
    doc.layers.add("Möblierung", color=7)
    msp = doc.modelspace()

    # Sheet 1 (A2: 26m x 19m, missing left border + stray 500m guide line!)
    x0, y0 = 1000.0, 2000.0
    msp.add_line((x0, y0 - 200), (x0, y0 + 300))  # 500m stray guide line
    msp.add_line((x0, y0 + 19), (x0 + 26, y0 + 19))
    msp.add_line((x0 + 26, y0), (x0 + 26, y0 + 19))
    msp.add_line((x0, y0), (x0 + 26, y0))

    # Closed wall room from 4 separate lines (should merge into 1 closed wire!)
    msp.add_line((x0 + 2, y0 + 2), (x0 + 10, y0 + 2))
    msp.add_line((x0 + 10, y0 + 2), (x0 + 10, y0 + 8))
    msp.add_line((x0 + 10, y0 + 8), (x0 + 2, y0 + 8))
    msp.add_line((x0 + 2, y0 + 8), (x0 + 2, y0 + 2))

    # Bulged LWPOLYLINE (with arc), CIRCLE, ARC, SPLINE, ELLIPSE
    msp.add_lwpolyline([(x0 + 3, y0 + 3, 0, 0, 0.5), (x0 + 5, y0 + 3), (x0 + 5, y0 + 5)], close=False)
    msp.add_circle((x0 + 6, y0 + 5), 0.5, dxfattribs={"color": 1})
    msp.add_arc((x0 + 8, y0 + 5), 0.8, 0, 90)
    msp.add_spline([(x0 + 3, y0 + 6), (x0 + 4, y0 + 7), (x0 + 5, y0 + 6.5)])
    msp.add_ellipse((x0 + 7, y0 + 6.5), major_axis=(0.8, 0), ratio=0.5)

    # MTEXT with formatting + umlauts in different tiers (100mm, 150mm, 250mm, 500mm)
    msp.add_mtext("{\\W0.8;Küche\\P15,2 m2}", dxfattribs={"insert": (x0 + 4, y0 + 4), "char_height": 0.25})
    msp.add_mtext("Heizkörper 90/60", dxfattribs={"insert": (x0 + 4, y0 + 3), "char_height": 0.10, "layer": "Möblierung"})
    msp.add_mtext("A", dxfattribs={"insert": (x0 + 6, y0 + 10), "char_height": 0.50})
    msp.add_mtext("Grundriss EG", dxfattribs={"insert": (x0 + 21, y0 + 2), "char_height": 0.25})
    msp.add_text("Steckdose", dxfattribs={"insert": (x0 + 3, y0 + 2.5), "height": 0.15, "layer": "Elektro"})

    # Linear horizontal & vertical dimensions (including rotated angle=180 & shifted text)
    d1 = msp.add_linear_dim(base=(x0 + 6, y0 + 9.5), p1=(x0 + 2, y0 + 8), p2=(x0 + 10, y0 + 8), angle=0, dxfattribs={"layer": "Bemaßung"})
    d1.render()
    d2 = msp.add_linear_dim(base=(x0 + 1.2, y0 + 5), p1=(x0 + 2, y0 + 2), p2=(x0 + 2, y0 + 8), angle=90, dxfattribs={"layer": "Bemaßung"})
    d2.render()

    # SOLID hatch + ANSI31 hatch
    h1 = msp.add_hatch(color=8)
    h1.set_solid_fill()
    h1.paths.add_polyline_path([(x0 + 20, y0 + 1), (x0 + 25, y0 + 1), (x0 + 25, y0 + 1.5), (x0 + 20, y0 + 1.5)], is_closed=True)
    h2 = msp.add_hatch(color=7)
    h2.set_pattern_fill("ANSI31", scale=0.5)
    h2.paths.add_polyline_path([(x0 + 2, y0 + 2), (x0 + 2.3, y0 + 2), (x0 + 2.3, y0 + 8), (x0 + 2, y0 + 8)], is_closed=True)

    # Block INSERT
    blk = doc.blocks.new("DOOR_SYM")
    blk.add_line((0, 0), (0.9, 0))
    blk.add_arc((0, 0), 0.9, 0, 90)
    msp.add_blockref("DOOR_SYM", (x0 + 4, y0 + 2))

    # Sheet 2 (A0: 50m x 36m as closed LWPOLYLINE frame)
    y2 = 1950.0
    msp.add_lwpolyline([(x0, y2), (x0 + 50, y2), (x0 + 50, y2 + 36), (x0, y2 + 36)], close=True)
    msp.add_line((x0 + 5, y2 + 5), (x0 + 40, y2 + 5))
    msp.add_mtext("Ansicht Süd", dxfattribs={"insert": (x0 + 40, y2 + 3), "char_height": 0.25})

    doc.saveas(path)


def make_synthetic_mm_single_dxf(path):
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4  # true mm!
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (8000, 0), (8000, 6000), (0, 6000)], close=True)
    msp.add_mtext("Wohnzimmer", dxfattribs={"insert": (3000, 3000), "char_height": 250.0})
    doc.saveas(path)


def main():
    with tempfile.TemporaryDirectory() as td:
        # Test 1: Multi-sheet meter DXF extraction
        p1 = os.path.join(td, "Mein Grundriss Ölheizung.dxf")
        j1 = os.path.join(td, "out1.json")
        make_synthetic_multisheet_dxf(p1)
        subprocess.run([sys.executable, EXTRACT, p1, j1], check=True)
        d1 = json.load(open(j1, encoding="utf-8"))
        assert d1["scale_to_mm"] == 1000.0, f"Expected 1000.0, got {d1['scale_to_mm']}"
        assert len(d1["sheets"]) == 2, f"Expected 2 sheets, got {len(d1['sheets'])}"
        papers = sorted(s["paper"] for s in d1["sheets"])
        assert papers == ["A0", "A2"], f"Expected ['A0','A2'], got {papers}"
        s_eg = [s for s in d1["sheets"] if s["paper"] == "A2"][0]
        assert len(s_eg["arcs"]) >= 3, f"Expected bulged polyline + explicit + block arcs, got {len(s_eg['arcs'])}"
        assert len(s_eg["solid_hatches"]) == 1 and len(s_eg["pattern_hatches"]) == 1
        assert len(s_eg["dimensions"]) == 2
        assert any("Küche" in ln for t in s_eg["texts"] for ln in t["lines"])
        print("PASS: Multi-sheet meter extraction (bulges, splines, ellipses, blocks, hatches, dims, umlauts)")

        # Test 2: Single-sheet true mm DXF extraction
        p2 = os.path.join(td, "single_mm.dxf")
        j2 = os.path.join(td, "out2.json")
        make_synthetic_mm_single_dxf(p2)
        subprocess.run([sys.executable, EXTRACT, p2, j2], check=True)
        d2 = json.load(open(j2, encoding="utf-8"))
        assert d2["scale_to_mm"] == 1.0, f"Expected 1.0, got {d2['scale_to_mm']}"
        assert len(d2["sheets"]) == 1
        print("PASS: Single-sheet mm extraction")

        # Test 3: Full end-to-end dxf2freecad run (with spaces & umlaut in filename!)
        if "--e2e" in sys.argv:
            env = os.environ.copy()
            env["DXF2FC_DATA_DIR"] = REPO_DIR
            subprocess.run([WRAPPER, p1], check=True, env=env)
            fcstd = os.path.join(td, "Mein Grundriss Ölheizung.fcstd")
            assert os.path.isfile(fcstd), f"Missing {fcstd}"
            with zipfile.ZipFile(fcstd) as z:
                names = z.namelist()
                assert "Document.xml" in names, "Missing Document.xml"
                assert "GuiDocument.xml" in names, "Missing GuiDocument.xml"
                svgs = [n for n in names if n.endswith(".svg")]
                assert len(svgs) == 2, f"Expected 2 TechDraw templates, got {svgs}"
            print(f"PASS: End-to-end conversion -> {os.path.basename(fcstd)} ({os.path.getsize(fcstd):,} bytes)")


        # Test 4: macOS AutoCAD batch script generator & verifier
        test_dwg2dxf_macos_script()


def test_dwg2dxf_macos_script():
    with tempfile.TemporaryDirectory() as td:
        root = os.path.join(td, "Projekt Büro")
        sub = os.path.join(root, "Unterordner Öl")
        os.makedirs(sub)

        dwg1 = os.path.join(root, "Erdgeschoss Plan.dwg")
        dwg2 = os.path.join(sub, "Küche_Schnitt.DWG")
        dwg_done = os.path.join(sub, "Bereits_Fertig.dwg")
        dxf_done = os.path.join(sub, "Bereits_Fertig.dxf")
        dwg_empty_dxf = os.path.join(sub, "Leer_DXF.dwg")
        dxf_empty = os.path.join(sub, "Leer_DXF.dxf")
        apple_double = os.path.join(sub, "._Küche_Schnitt.DWG")

        for p in (dwg1, dwg2, dwg_done, dwg_empty_dxf, apple_double):
            with open(p, "wb") as f:
                f.write(b"AC1032")
        with open(dxf_done, "w", encoding="utf-8") as f:
            f.write("0\nEOF\n")
        open(dxf_empty, "wb").close()  # 0-byte DXF should NOT be skipped

        scr_path = os.path.join(td, "out.scr")
        res = subprocess.run(
            [MACOS_BATCH, "--no-launch", "--version", "2013", "--quit", "-o", scr_path, root],
            check=True,
            capture_output=True,
            text=True,
        )
        scr = open(scr_path, encoding="utf-8").read()
        # Script itself must be 100% pure ASCII (no umlauts, no spaces in paths, no AutoLISP!)
        assert scr.isascii(), "Generated .scr must be pure 7-bit ASCII!"
        assert "f00001.dwg" in scr and "f00001.dxf" in scr
        assert "f00002.dwg" in scr and "f00002.dxf" in scr
        assert "f00003.dwg" in scr and "f00003.dxf" in scr
        assert "f00004.dwg" not in scr  # 3 queued (dwg1, dwg2, dwg_empty_dxf); dwg_done & ._ skipped
        assert "PROXYNOTICE\n0\n" in scr and "DWGCHECK\n0\n" in scr
        assert "_Version\n2013\n16\n" in scr
        assert "_.POINT\n0,0,0\n_.CLOSE\n_Y\n" in scr
        assert "_.POINT\n0,0,0\n_.QUIT\n_Y\n" in scr
        assert "(if " not in scr  # Must be pure .scr (no AutoLISP) for AutoCAD LT for Mac

        # Extract staging dir from output and clean it up after verifying manifest
        staging_line = [ln for ln in res.stdout.splitlines() if ln.startswith("Staging:")][0]
        staging_dir = staging_line.split()[1]
        assert os.path.isdir(staging_dir)
        manifest_raw = open(os.path.join(staging_dir, "manifest.nul"), "rb").read().decode("utf-8")
        assert dwg1[:-4] + ".dxf" in manifest_raw
        assert dwg2[:-4] + ".dxf" in manifest_raw
        assert dwg_empty_dxf[:-4] + ".dxf" in manifest_raw
        assert dwg_done[:-4] + ".dxf" not in manifest_raw
        assert "._Küche_Schnitt" not in manifest_raw
        subprocess.run(["rm", "-rf", staging_dir], check=True)

        # --verify should fail while DXFs are missing/empty
        v_fail = subprocess.run([MACOS_BATCH, "--verify", root], capture_output=True, text=True)
        assert v_fail.returncode == 1, f"Expected --verify to fail, got {v_fail.returncode}"

        # --force must include already-converted DWG too (4 files total)
        scr_force = os.path.join(td, "force.scr")
        res_force = subprocess.run(
            [MACOS_BATCH, "--no-launch", "--force", "-o", scr_force, root],
            check=True,
            capture_output=True,
            text=True,
        )
        assert "f00004.dwg" in open(scr_force, encoding="utf-8").read()
        staging_force = [ln for ln in res_force.stdout.splitlines() if ln.startswith("Staging:")][0].split()[1]
        subprocess.run(["rm", "-rf", staging_force], check=True)

        # Stub AutoCAD LT .app bundle that creates the requested DXF files when invoked with -b <scr>
        stub_app = os.path.join(td, "AutoCAD LT 2024.app")
        stub_macos = os.path.join(stub_app, "Contents", "MacOS")
        os.makedirs(stub_macos)
        stub = os.path.join(stub_macos, "AutoCAD LT")
        with open(stub, "w", encoding="utf-8") as f:
            f.write(
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                "[[ \"$1\" == \"-b\" ]] || exit 2\n"
                "scr=\"$2\"\n"
                "awk '/^_\\.DXFOUT$/{getline; gsub(/^\"|\"$/, \"\"); print}' \"$scr\" | while IFS= read -r dxf; do\n"
                "  printf '0\\nEOF\\n' > \"$dxf\"\n"
                "done\n"
            )
        os.chmod(stub, 0o755)
        subprocess.run(
            [MACOS_BATCH, "-a", stub_app, root],
            check=True,
            capture_output=True,
            text=True,
        )
        # Now --verify must pass and all DXFs must sit right next to original umlaut/space DWGs!
        for p in (dwg1, dwg2, dwg_done, dwg_empty_dxf):
            assert os.path.getsize(p[:-4] + ".dxf") > 0, f"Missing DXF next to {p}"
        v_ok = subprocess.run([MACOS_BATCH, "--verify", root], check=True, capture_output=True, text=True)
        assert "4/4" in v_ok.stdout, f"Unexpected verify output: {v_ok.stdout}"

        # Edit dwg1 AFTER its .dxf was created -> must export a second file (_2.dxf) without overwriting original!
        orig_dxf1 = dwg1[:-4] + ".dxf"
        second_dxf1 = dwg1[:-4] + "_2.dxf"
        with open(orig_dxf1, "w", encoding="utf-8") as f:
            f.write("OLD_DXF_CONTENT\n")
        os.utime(orig_dxf1, (1700000000, 1700000000))
        os.utime(dwg1, (1700001000, 1700001000))  # dwg1 is newer than orig_dxf1

        # --verify must flag dwg1 as stale before re-export
        v_stale = subprocess.run([MACOS_BATCH, "--verify", root], capture_output=True, text=True)
        assert v_stale.returncode == 1 and "VERALTET" in v_stale.stdout

        # Re-run export -> must create _2.dxf and keep original .dxf untouched
        subprocess.run([MACOS_BATCH, "-a", stub_app, root], check=True, capture_output=True, text=True)
        assert open(orig_dxf1, encoding="utf-8").read() == "OLD_DXF_CONTENT\n", "Original DXF was overwritten!"
        assert os.path.getsize(second_dxf1) > 0, f"Missing second DXF: {second_dxf1}"
        v_ok2 = subprocess.run([MACOS_BATCH, "--verify", root], check=True, capture_output=True, text=True)
        assert "4/4" in v_ok2.stdout

        # Running again without editing dwg1 must NOT create _3.dxf
        subprocess.run([MACOS_BATCH, "-a", stub_app, root], check=True, capture_output=True, text=True)
        assert not os.path.exists(dwg1[:-4] + "_3.dxf"), "Should not create _3.dxf when _2.dxf is already up to date"

        # Editing dwg1 again -> creates _3.dxf
        os.utime(second_dxf1, (1700001500, 1700001500))
        os.utime(dwg1, (1700002000, 1700002000))
        subprocess.run([MACOS_BATCH, "-a", stub_app, root], check=True, capture_output=True, text=True)
        assert os.path.getsize(dwg1[:-4] + "_3.dxf") > 0, "Expected _3.dxf after second edit"

        print("PASS: macOS AutoCAD batch DXF script (pure-ASCII staging, umlauts/spaces, _2/_3.dxf on newer DWG, verify, stub launch)")


if __name__ == "__main__":
    main()
