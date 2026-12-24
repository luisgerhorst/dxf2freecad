#!/usr/bin/env python3
"""
dxf2freecad - Stage 1: General 2D AutoCAD DXF extractor & normalizer.
Auto-detects meter/cm/mm units, normalizes origin & Z=0, detects multi-sheet
frames (or treats single-plan DXFs as one sheet), merges touching LINE chains
into editable polylines, handles bulged polylines, splines, ellipses, hatches,
blocks, MTEXT/TEXT, and linear/aligned/other dimensions.
"""
import json
import math
import os
import sys
from collections import defaultdict
import ezdxf
from ezdxf import path as ezpath


def aci_to_rgb_float(aci):
    aci = abs(int(aci))
    if aci == 7 or aci == 0:
        return [0.0, 0.0, 0.0]
    if aci == 255:
        return [1.0, 1.0, 1.0]
    if aci == 250:
        return [0.12, 0.12, 0.12]
    if 1 <= aci <= 254:
        rgb = ezdxf.colors.aci2rgb(aci)
        return [round(rgb.r / 255.0, 3), round(rgb.g / 255.0, 3), round(rgb.b / 255.0, 3)]
    return [0.0, 0.0, 0.0]


def map_linetype(lt):
    s = (lt or "Continuous").lower()
    if "achse" in s or "center" in s or "dashdot" in s:
        return "Dashdot"
    if "jis" in s or "hidden" in s or "dash" in s:
        return "Dashed"
    if "dot" in s:
        return "Dotted"
    return "Solid"


def map_lineweight(lw):
    if lw is None or lw <= 0:
        return 1.0
    if lw <= 15:
        return 1.0
    if lw <= 20:
        return 1.3
    if lw <= 30:
        return 1.8
    return 2.4


def detect_scale_to_mm(doc, msp):
    """Return multiplier to convert DXF drawing units into FreeCAD mm."""
    insunits = int(doc.header.get("$INSUNITS", 0))
    if insunits == 6:
        return 1000.0  # meters
    if insunits == 5:
        return 10.0    # centimeters

    # Heuristic: architectural plans are frequently drawn in meters
    # even when $INSUNITS is left at 4 (mm) or 0 (unitless).
    heights = []
    for e in msp.query("MTEXT"):
        h = float(e.dxf.get("char_height", 0.0))
        if h > 0:
            heights.append(h)
    for e in msp.query("TEXT"):
        h = float(e.dxf.get("height", 0.0))
        if h > 0:
            heights.append(h)
    if heights:
        heights.sort()
        med_h = heights[len(heights) // 2]
        if 0.02 <= med_h <= 1.5:
            return 1000.0
        if 2.0 <= med_h <= 30.0:
            lens = [
                math.hypot(e.dxf.end.x - e.dxf.start.x, e.dxf.end.y - e.dxf.start.y)
                for e in msp.query("LINE")
            ]
            lens = [L for L in lens if L > 0]
            if lens:
                lens.sort()
                if lens[int(len(lens) * 0.95)] < 5000.0:
                    return 10.0
        return 1.0

    # No texts: check dimension measurements if present
    dim_vals = []
    for d in msp.query("DIMENSION"):
        try:
            m = float(d.get_measurement())
            if m > 0:
                dim_vals.append(m)
        except Exception:
            pass
    if dim_vals:
        dim_vals.sort()
        if 0.05 <= dim_vals[len(dim_vals) // 2] <= 30.0:
            return 1000.0
    return 1.0


def choose_iso_paper(width_mm_1_50, height_mm_1_50):
    """Choose smallest ISO landscape sheet fitting the 1:50 drawing with margin."""
    sizes = [
        ("A4", 297.0, 210.0),
        ("A3", 420.0, 297.0),
        ("A2", 594.0, 420.0),
        ("A1", 841.0, 594.0),
        ("A0", 1189.0, 841.0),
    ]
    for name, w, h in sizes:
        if width_mm_1_50 <= w - 12.0 and height_mm_1_50 <= h - 12.0:
            return name
    return "A0"


def detect_sheets(msp, scale_to_mm):
    """
    Detect rectangular sheet frames in Model Space (from LINEs or closed LWPOLYLINEs).
    Falls back to a single sheet covering the main drawing cluster.
    """
    min_frame_w = 15000.0 / scale_to_mm
    min_frame_h = 10000.0 / scale_to_mm
    max_frame_dim = 100000.0 / scale_to_mm
    tol = 0.05 * (1000.0 / scale_to_mm)
    ortho_tol = 1e-2 * (1000.0 / scale_to_mm)

    h_lines = []
    v_lines = []
    for e in msp.query("LINE"):
        s, en = e.dxf.start, e.dxf.end
        dx, dy = abs(en.x - s.x), abs(en.y - s.y)
        L = math.hypot(dx, dy)
        if L > max_frame_dim:
            continue
        if dy < ortho_tol and dx >= min_frame_w:
            h_lines.append((min(s.x, en.x), max(s.x, en.x), (s.y + en.y) / 2.0))
        elif dx < ortho_tol and dy >= min_frame_h:
            v_lines.append(((s.x + en.x) / 2.0, min(s.y, en.y), max(s.y, en.y)))

    frames = []
    # Also detect rectangular closed LWPOLYLINE frames directly
    for e in msp.query("LWPOLYLINE"):
        if not e.closed or e.has_arc:
            continue
        pts = list(e.get_points("xy"))
        if len(pts) not in (4, 5):
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        if min_frame_w <= w <= max_frame_dim and min_frame_h <= h <= 60000.0 / scale_to_mm:
            # Verify all vertices lie on bounding box corners
            if all((abs(x - min(xs)) < ortho_tol or abs(x - max(xs)) < ortho_tol) and
                   (abs(y - min(ys)) < ortho_tol or abs(y - max(ys)) < ortho_tol) for x, y in pts):
                frames.append((min(xs), max(xs), min(ys), max(ys), False))

    by_xspan = defaultdict(list)
    for x0, x1, y in h_lines:
        matched_key = None
        for kx0, kx1 in by_xspan:
            if abs(kx0 - x0) <= tol and abs(kx1 - x1) <= tol:
                matched_key = (kx0, kx1)
                break
        if matched_key is None:
            matched_key = (x0, x1)
        by_xspan[matched_key].append(y)

    for (x0, x1), ys in by_xspan.items():
        ys = sorted(set(round(y, 3) for y in ys))
        used_y = set()
        for i in range(len(ys)):
            if i in used_y:
                continue
            for j in range(i + 1, len(ys)):
                if j in used_y:
                    continue
                h = ys[j] - ys[i]
                if min_frame_h <= h <= 60000.0 / scale_to_mm:
                    has_right = any(
                        abs(vx - x1) <= tol and abs(vy0 - ys[i]) <= tol and abs(vy1 - ys[j]) <= tol
                        for vx, vy0, vy1 in v_lines
                    )
                    has_left = any(
                        abs(vx - x0) <= tol and abs(vy0 - ys[i]) <= tol and abs(vy1 - ys[j]) <= tol
                        for vx, vy0, vy1 in v_lines
                    )
                    if has_right or has_left:
                        frames.append((x0, x1, ys[i], ys[j], not has_left))
                        used_y.add(i)
                        used_y.add(j)
                        break

    frames.sort(key=lambda f: (-f[2], f[0]))
    clean_frames = []
    for f in frames:
        if any(abs(f[0] - c[0]) < tol and abs(f[2] - c[2]) < tol for c in clean_frames):
            continue
        clean_frames.append(f)

    if len(clean_frames) >= 1:
        sheets = []
        margin = 1.0 * (1000.0 / scale_to_mm)
        for idx, (x0, x1, y0, y1, add_left) in enumerate(clean_frames, 1):
            w_50 = (x1 - x0) * scale_to_mm * 0.02
            h_50 = (y1 - y0) * scale_to_mm * 0.02
            paper = choose_iso_paper(w_50, h_50)
            title = f"Plan_{idx:02d}"
            tb_x0 = x0 + (x1 - x0) * 0.72
            tb_y1 = y0 + (y1 - y0) * 0.25
            candidates = []
            for e in msp.query("MTEXT TEXT"):
                ins = e.dxf.insert
                if tb_x0 <= ins.x <= x1 and y0 <= ins.y <= tb_y1:
                    txt = e.plain_text().strip() if e.dxftype() == "MTEXT" else (e.dxf.text or "").strip()
                    for kw in ("Grundriss", "Schnitt", "Ansicht", "Lageplan", "Detail", "Dach", "Floor", "Section", "Elevation"):
                        if kw.lower() in txt.lower() and len(txt) < 40:
                            candidates.append(txt.replace("\n", " ").strip())
            if candidates:
                title = candidates[0]
            sid = f"S{idx:02d}_" + "".join(c if (c.isascii() and c.isalnum()) else "_" for c in title).strip("_")[:28]
            sheets.append({
                "id": sid,
                "title": f"{idx:02d} {title}",
                "paper": paper,
                "frame": (x0, x1, y0, y1),
                "bbox": (x0 - margin, x1 + margin, y0 - margin, y1 + margin),
                "add_left_border": add_left,
            })
        return sheets

    # Fallback: single sheet covering main cluster
    xs, ys = [], []
    for e in msp.query("LINE LWPOLYLINE CIRCLE ARC MTEXT TEXT"):
        t = e.dxftype()
        if t == "LINE":
            xs.extend([e.dxf.start.x, e.dxf.end.x])
            ys.extend([e.dxf.start.y, e.dxf.end.y])
        elif t == "LWPOLYLINE":
            for p in e.get_points("xy"):
                xs.append(p[0]); ys.append(p[1])
        elif t in ("CIRCLE", "ARC"):
            xs.append(e.dxf.center.x); ys.append(e.dxf.center.y)
        else:
            xs.append(e.dxf.insert.x); ys.append(e.dxf.insert.y)
    if not xs:
        x0, x1, y0, y1 = 0.0, 20000.0 / scale_to_mm, 0.0, 15000.0 / scale_to_mm
    else:
        xs.sort(); ys.sort()
        n = len(xs)
        q01, q99 = int(n * 0.01), max(0, int(n * 0.99) - 1)
        x0, x1 = xs[q01], xs[q99]
        y0, y1 = ys[q01], ys[q99]
        pad = max((x1 - x0), (y1 - y0)) * 0.05 + (500.0 / scale_to_mm)
        x0 -= pad; x1 += pad; y0 -= pad; y1 += pad
    w_50 = (x1 - x0) * scale_to_mm * 0.02
    h_50 = (y1 - y0) * scale_to_mm * 0.02
    return [{
        "id": "S01_Plan",
        "title": "Plan",
        "paper": choose_iso_paper(w_50, h_50),
        "frame": (x0, x1, y0, y1),
        "bbox": (x0 - 1e9, x1 + 1e9, y0 - 1e9, y1 + 1e9),
        "add_left_border": False,
    }]


def merge_line_segments(segments, tol=0.5):
    def qpt(p):
        return (round(p[0] / tol), round(p[1] / tol))

    clean = [(p1, p2) for p1, p2 in segments if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) > 0.2]
    if not clean:
        return []

    adj = defaultdict(list)
    for idx, (p1, p2) in enumerate(clean):
        adj[qpt(p1)].append((idx, 0))
        adj[qpt(p2)].append((idx, 1))

    used = [False] * len(clean)
    chains = []

    def next_edge(curr_key, prev_idx):
        inc = adj[curr_key]
        if len(inc) != 2:
            return None
        for idx, end_i in inc:
            if idx != prev_idx and not used[idx]:
                return (idx, end_i)
        return None

    for key, inc in list(adj.items()):
        if len(inc) == 2:
            continue
        for start_idx, start_end in inc:
            if used[start_idx]:
                continue
            used[start_idx] = True
            p1, p2 = clean[start_idx]
            pts = [p1, p2] if start_end == 0 else [p2, p1]
            cur_idx = start_idx
            cur_key = qpt(pts[-1])
            while True:
                nxt = next_edge(cur_key, cur_idx)
                if nxt is None:
                    break
                n_idx, n_end = nxt
                used[n_idx] = True
                np1, np2 = clean[n_idx]
                pts.append(np2 if n_end == 0 else np1)
                cur_idx = n_idx
                cur_key = qpt(pts[-1])
            closed = (len(pts) >= 4 and qpt(pts[0]) == qpt(pts[-1]))
            if closed:
                pts.pop()
            chains.append((pts, closed))

    for start_idx in range(len(clean)):
        if used[start_idx]:
            continue
        used[start_idx] = True
        p1, p2 = clean[start_idx]
        pts = [p1, p2]
        cur_idx = start_idx
        cur_key = qpt(pts[-1])
        while True:
            nxt = next_edge(cur_key, cur_idx)
            if nxt is None:
                break
            n_idx, n_end = nxt
            used[n_idx] = True
            np1, np2 = clean[n_idx]
            pts.append(np2 if n_end == 0 else np1)
            cur_idx = n_idx
            cur_key = qpt(pts[-1])
        closed = (len(pts) >= 4 and qpt(pts[0]) == qpt(pts[-1]))
        if closed:
            pts.pop()
        chains.append((pts, closed))

    out = []
    for pts, closed in chains:
        if len(pts) <= 2:
            out.append((pts, closed))
            continue
        simp = [pts[0]]
        for i in range(1, len(pts) - 1):
            a, b, c = simp[-1], pts[i], pts[i + 1]
            v1 = (b[0] - a[0], b[1] - a[1])
            v2 = (c[0] - b[0], c[1] - b[1])
            l1, l2 = math.hypot(*v1), math.hypot(*v2)
            if l1 < 0.2 or l2 < 0.2:
                continue
            cross = abs(v1[0] * v2[1] - v1[1] * v2[0]) / (l1 * l2)
            dot = (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)
            if cross < 1e-3 and dot > 0:
                continue
            simp.append(b)
        simp.append(pts[-1])
        if closed and len(simp) < 3:
            closed = False
        if len(simp) >= 2:
            out.append((simp, closed))
    return out


def extract(dxf_path, out_json):
    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()
    scale = detect_scale_to_mm(doc, msp)
    sheets = detect_sheets(msp, scale)

    origin_x = sheets[0]["frame"][0]
    origin_y = sheets[0]["frame"][2]

    def tx(x):
        return round((x - origin_x) * scale, 3)

    def ty(y):
        return round((y - origin_y) * scale, 3)

    def find_sheet(x, y):
        for s in sheets:
            x0, x1, y0, y1 = s["bbox"]
            if x0 <= x <= x1 and y0 <= y <= y1:
                return s["id"]
        return None

    layers_meta = {}
    for layer in doc.layers:
        d = layer.dxf
        vis = bool(layer.is_on() and not layer.is_frozen())
        layers_meta[d.name] = {
            "name": d.name,
            "visible": vis,
            "aci": abs(int(d.color)),
            "rgb": aci_to_rgb_float(d.color),
            "lineweight": map_lineweight(d.lineweight),
            "linetype": map_linetype(d.linetype),
        }
    if "0" not in layers_meta:
        layers_meta["0"] = {
            "name": "0", "visible": True, "aci": 7,
            "rgb": [0.0, 0.0, 0.0], "lineweight": 1.0, "linetype": "Solid",
        }

    dimstyles = {}
    for ds in doc.dimstyles:
        dimstyles[ds.dxf.name] = {
            "text_height": float(ds.dxf.get("dimtxt", 150.0 / scale)),
            "arrow_size": float(ds.dxf.get("dimasz", 190.0 / scale)),
            "decimals": int(ds.dxf.get("dimdec", 3)),
        }

    def resolve_style(e, parent_layer=None, parent_aci=None):
        lname = e.dxf.get("layer", "0")
        if lname == "0" and parent_layer:
            lname = parent_layer
        lm = layers_meta.get(lname, layers_meta["0"])
        aci = e.dxf.get("color", 256)
        if aci == 0 and parent_aci is not None:
            aci = parent_aci
        rgb = lm["rgb"] if aci == 256 else aci_to_rgb_float(aci)
        lw_raw = e.dxf.get("lineweight", -1)
        lw = lm["lineweight"] if lw_raw in (-1, -2, -3) else map_lineweight(lw_raw)
        lt_raw = e.dxf.get("linetype", "ByLayer")
        lt = lm["linetype"] if lt_raw.lower() in ("bylayer", "byblock") else map_linetype(lt_raw)
        return lname, lm["visible"], rgb, lw, lt

    sheet_data = {}
    for s in sheets:
        fx0, fx1, fy0, fy1 = s["frame"]
        sheet_data[s["id"]] = {
            "id": s["id"],
            "title": s["title"],
            "paper": s["paper"],
            "frame_mm": [tx(fx0), tx(fx1), ty(fy0), ty(fy1)],
            "line_buckets": defaultdict(list),
            "wires": [],
            "circles": [],
            "arcs": [],
            "texts": [],
            "dimensions": [],
            "solid_hatches": [],
            "pattern_hatches": [],
        }
        if s["add_left_border"]:
            key = ("0", True, (0.0, 0.0, 0.0), 1.3, "Solid")
            sheet_data[s["id"]]["line_buckets"][key].append(
                ([tx(fx0), ty(fy0)], [tx(fx0), ty(fy1)])
            )

    max_line_len = 100000.0 / scale
    flat_dist = 5.0 / scale  # 5mm chord accuracy for splines/ellipses/arc-hatches

    def add_polyline_pts(pts_raw, closed, lname, lvis, rgb, lw, lt):
        if len(pts_raw) < 2:
            return
        cx = sum(p[0] for p in pts_raw) / len(pts_raw)
        cy = sum(p[1] for p in pts_raw) / len(pts_raw)
        sid = find_sheet(cx, cy)
        if not sid:
            return
        pts_mm = [[tx(p[0]), ty(p[1])] for p in pts_raw]
        dedup = [pts_mm[0]]
        for p in pts_mm[1:]:
            if math.hypot(p[0] - dedup[-1][0], p[1] - dedup[-1][1]) > 0.2:
                dedup.append(p)
        if closed and len(dedup) >= 2 and math.hypot(dedup[0][0] - dedup[-1][0], dedup[0][1] - dedup[-1][1]) <= 0.2:
            dedup.pop()
        if closed and len(dedup) < 3:
            closed = False
        if len(dedup) < 2:
            return
        sheet_data[sid]["wires"].append({
            "layer": lname, "visible": lvis, "rgb": rgb, "lw": lw, "lt": lt,
            "pts": dedup, "closed": closed,
        })

    def process_entity(e, parent_layer=None, parent_aci=None, depth=0):
        if depth > 8:
            return
        et = e.dxftype()
        lname, lvis, rgb, lw, lt = resolve_style(e, parent_layer, parent_aci)

        if et == "LINE":
            s_pt, e_pt = e.dxf.start, e.dxf.end
            if math.hypot(e_pt.x - s_pt.x, e_pt.y - s_pt.y) > max_line_len:
                return
            sid = find_sheet((s_pt.x + e_pt.x) / 2, (s_pt.y + e_pt.y) / 2)
            if not sid:
                return
            key = (lname, lvis, tuple(rgb), lw, lt)
            sheet_data[sid]["line_buckets"][key].append(
                ([tx(s_pt.x), ty(s_pt.y)], [tx(e_pt.x), ty(e_pt.y)])
            )

        elif et == "LWPOLYLINE":
            if e.has_arc:
                # Decompose bulged polylines into exact LINE + ARC primitives
                try:
                    for ve in e.virtual_entities():
                        process_entity(ve, lname, e.dxf.get("color", 256), depth + 1)
                except Exception:
                    pass
                return
            add_polyline_pts(list(e.get_points("xy")), bool(e.closed), lname, lvis, rgb, lw, lt)

        elif et == "POLYLINE":
            try:
                for ve in e.virtual_entities():
                    process_entity(ve, lname, e.dxf.get("color", 256), depth + 1)
            except Exception:
                pass

        elif et in ("SPLINE", "ELLIPSE"):
            try:
                pts = [(v.x, v.y) for v in e.flattening(flat_dist)]
                closed = bool(getattr(e, "closed", False)) if et == "SPLINE" else (
                    abs((e.dxf.end_param - e.dxf.start_param) - 2 * math.pi) < 1e-3
                )
                add_polyline_pts(pts, closed, lname, lvis, rgb, lw, lt)
            except Exception:
                pass

        elif et == "CIRCLE":
            c = e.dxf.center
            r = float(e.dxf.radius)
            sid = find_sheet(c.x, c.y)
            if not sid or r * scale < 0.2:
                return
            sheet_data[sid]["circles"].append({
                "layer": lname, "visible": lvis, "rgb": rgb, "lw": lw, "lt": lt,
                "cx": tx(c.x), "cy": ty(c.y), "r": round(r * scale, 3),
            })

        elif et == "ARC":
            c = e.dxf.center
            r = float(e.dxf.radius)
            sid = find_sheet(c.x, c.y)
            if not sid or r * scale < 0.2:
                return
            sheet_data[sid]["arcs"].append({
                "layer": lname, "visible": lvis, "rgb": rgb, "lw": lw, "lt": lt,
                "cx": tx(c.x), "cy": ty(c.y), "r": round(r * scale, 3),
                "start_angle": round(float(e.dxf.start_angle), 3),
                "end_angle": round(float(e.dxf.end_angle), 3),
            })

        elif et == "MTEXT":
            ins = e.dxf.insert
            sid = find_sheet(ins.x, ins.y)
            if not sid:
                return
            plain = e.plain_text()
            lines = [ln.rstrip() for ln in plain.split("\n")]
            while lines and not lines[-1].strip():
                lines.pop()
            while lines and not lines[0].strip():
                lines.pop(0)
            if not lines:
                return
            h_mm = max(round(float(e.dxf.char_height) * scale, 2), 10.0)
            rot = round(float(e.get_rotation()), 2)
            att = int(e.dxf.get("attachment_point", 1))
            just = "Left" if att in (1, 4, 7) else ("Center" if att in (2, 5, 8) else "Right")
            line_step = h_mm * 1.4
            n_lines = len(lines)
            if att in (1, 2, 3):
                dy_local = -0.85 * h_mm
            elif att in (4, 5, 6):
                dy_local = ((n_lines - 1) * line_step) / 2.0 - 0.35 * h_mm
            else:
                dy_local = (n_lines - 1) * line_step
            rad = math.radians(rot)
            px = tx(ins.x) - math.sin(rad) * dy_local
            py = ty(ins.y) + math.cos(rad) * dy_local
            sheet_data[sid]["texts"].append({
                "layer": lname, "visible": lvis, "rgb": rgb,
                "lines": lines, "x": round(px, 2), "y": round(py, 2),
                "height": h_mm, "rotation": rot, "just": just,
            })

        elif et == "TEXT":
            halign = int(e.dxf.get("halign", 0))
            valign = int(e.dxf.get("valign", 0))
            ins = e.dxf.align_point if ((halign != 0 or valign != 0) and e.dxf.hasattr("align_point")) else e.dxf.insert
            sid = find_sheet(ins.x, ins.y)
            if not sid:
                return
            txt = (e.dxf.text or "").strip()
            if not txt:
                return
            txt = txt.replace("%%c", "Ø").replace("%%C", "Ø").replace("%%d", "°").replace("%%D", "°").replace("%%p", "±")
            h_mm = max(round(float(e.dxf.height) * scale, 2), 10.0)
            rot = round(float(e.dxf.get("rotation", 0.0)), 2)
            just = "Center" if halign == 1 else ("Right" if halign == 2 else "Left")
            sheet_data[sid]["texts"].append({
                "layer": lname, "visible": lvis, "rgb": rgb,
                "lines": [txt], "x": tx(ins.x), "y": ty(ins.y),
                "height": h_mm, "rotation": rot, "just": just,
            })

        elif et == "DIMENSION":
            dt = int(e.dimtype) & 0x0F
            if dt not in (0, 1):
                # Angular / radial / diameter dimensions -> explode cleanly
                try:
                    for ve in e.virtual_entities():
                        process_entity(ve, lname, e.dxf.get("color", 256), depth + 1)
                except Exception:
                    pass
                return
            p1 = e.dxf.get("defpoint2", None)
            p2 = e.dxf.get("defpoint3", None)
            p3 = e.dxf.get("defpoint", None)
            if p1 is None or p2 is None or p3 is None:
                return
            tmid = e.dxf.get("text_midpoint", p3)
            sid = find_sheet(tmid.x, tmid.y) or find_sheet(p3.x, p3.y)
            if not sid:
                return
            angle = float(e.dxf.get("angle", 0.0))
            ds_name = e.dxf.get("dimstyle", "")
            ds = dimstyles.get(ds_name, {"text_height": 150.0 / scale, "arrow_size": 190.0 / scale, "decimals": 3})
            if dt == 0:
                rad = math.radians(angle)
                ux, uy = math.cos(rad), math.sin(rad)
            else:
                dx, dy = p2.x - p1.x, p2.y - p1.y
                L = math.hypot(dx, dy) or 1.0
                ux, uy = dx / L, dy / L
            if ux < -1e-3 or (abs(ux) <= 1e-3 and uy < 0):
                ux, uy = -ux, -uy
            direction = [round(ux, 6), round(uy, 6), 0.0] if dt == 0 else None
            if (p2.x - p1.x) * ux + (p2.y - p1.y) * uy < 0:
                p1, p2 = p2, p1
            t1 = (p1.x - p3.x) * ux + (p1.y - p3.y) * uy
            t2 = (p2.x - p3.x) * ux + (p2.y - p3.y) * uy
            mx = p3.x + 0.5 * (t1 + t2) * ux
            my = p3.y + 0.5 * (t1 + t2) * uy
            text_pos = None
            if math.hypot(tmid.x - mx, tmid.y - my) * scale > 120.0:
                text_pos = [tx(tmid.x), ty(tmid.y)]
            sheet_data[sid]["dimensions"].append({
                "layer": lname, "visible": lvis, "rgb": rgb, "lw": lw,
                "p1": [tx(p1.x), ty(p1.y)],
                "p2": [tx(p2.x), ty(p2.y)],
                "dimline": [tx(p3.x), ty(p3.y)],
                "direction": direction,
                "text_pos": text_pos,
                "decimals": ds["decimals"],
                "font_size": max(round(ds["text_height"] * scale, 2), 20.0),
                "arrow_size": max(round(min(ds["arrow_size"] * scale * 0.45, 90.0), 2), 15.0),
            })

        elif et == "HATCH":
            loops = []
            try:
                for p in ezpath.from_hatch(e):
                    pts = [(v.x, v.y) for v in p.flattening(flat_dist)]
                    if len(pts) >= 3:
                        loops.append(pts)
            except Exception:
                for path in e.paths:
                    pts = []
                    if hasattr(path, "vertices"):
                        pts = [(v[0], v[1]) for v in path.vertices]
                    elif hasattr(path, "edges"):
                        for ed in path.edges:
                            if hasattr(ed, "start"):
                                pts.append((ed.start[0], ed.start[1]))
                    if len(pts) >= 3:
                        loops.append(pts)
            if not loops:
                return
            all_x = [p[0] for lp in loops for p in lp]
            all_y = [p[1] for lp in loops for p in lp]
            sid = find_sheet(sum(all_x) / len(all_x), sum(all_y) / len(all_y))
            if not sid:
                return
            pat_name = (e.dxf.pattern_name or "SOLID").upper()
            solid = bool(e.dxf.solid_fill)
            for lp in loops:
                pts_mm = [[tx(p[0]), ty(p[1])] for p in lp]
                dedup = [pts_mm[0]]
                for p in pts_mm[1:]:
                    if math.hypot(p[0] - dedup[-1][0], p[1] - dedup[-1][1]) > 0.2:
                        dedup.append(p)
                if len(dedup) >= 2 and math.hypot(dedup[0][0] - dedup[-1][0], dedup[0][1] - dedup[-1][1]) <= 0.2:
                    dedup.pop()
                if len(dedup) < 3:
                    continue
                if solid:
                    sheet_data[sid]["solid_hatches"].append({
                        "layer": lname, "visible": lvis, "rgb": rgb, "pts": dedup,
                    })
                else:
                    fc_pat = "Diagonal4" if pat_name == "ANSI31" else "Diagonal5"
                    pat_scale = round(float(e.dxf.get("pattern_scale", 1.0)) * 220.0, 2)
                    pat_angle = round(float(e.dxf.get("pattern_angle", 0.0)), 2)
                    sheet_data[sid]["pattern_hatches"].append({
                        "layer": lname, "visible": lvis, "rgb": rgb, "pts": dedup,
                        "pattern": fc_pat, "scale": max(pat_scale, 80.0), "angle": pat_angle,
                    })

        elif et == "INSERT":
            try:
                blk_layer = lname
                blk_aci = e.dxf.get("color", 256)
                for ve in e.virtual_entities():
                    if ve.dxftype() != "POINT":
                        process_entity(ve, blk_layer, blk_aci, depth + 1)
            except Exception:
                pass

    for e in msp:
        process_entity(e)

    sheets_out = []
    for s in sheets:
        sd = sheet_data[s["id"]]
        merged = []
        for (lname, lvis, rgb_t, lw, lt), segs in sd["line_buckets"].items():
            for pts, closed in merge_line_segments(segs):
                merged.append({
                    "layer": lname, "visible": lvis, "rgb": list(rgb_t), "lw": lw, "lt": lt,
                    "pts": pts, "closed": closed,
                })
        sd["wires"] = merged + sd["wires"]
        del sd["line_buckets"]
        sheets_out.append(sd)

    doc_name = os.path.splitext(os.path.basename(dxf_path))[0]
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(
            {"doc_name": doc_name, "scale_to_mm": scale, "layers": list(layers_meta.values()), "sheets": sheets_out},
            f,
        )


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: extract_dxf.py <input.dxf> <output.json>", file=sys.stderr)
        sys.exit(2)
    extract(sys.argv[1], sys.argv[2])
