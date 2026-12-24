#!/usr/bin/env python3
"""
dxf2freecad - Stage 2: Native FreeCAD Draft + 1:50 TechDraw builder.
Compatible with FreeCAD 0.20, 0.21, 1.0, and 26.x (Fedora Flatpak & Debian APT).
Reads DXF2FC_JSON and DXF2FC_OUT from environment variables.
"""
import glob
import json
import os
import sys
import FreeCAD
import Draft

IN_JSON = os.environ.get("DXF2FC_JSON", "")
OUT_FCSTD = os.environ.get("DXF2FC_OUT", "")
FONT_NAME = os.environ.get("DXF2FC_FONT", "Arial Narrow")

if not IN_JSON or not OUT_FCSTD:
    print("Missing DXF2FC_JSON or DXF2FC_OUT environment variables.", file=sys.stderr)
    os._exit(2)


def set_prop(obj, name, value):
    if obj is not None and hasattr(obj, name):
        try:
            setattr(obj, name, value)
        except Exception:
            pass


def set_shape_color(vobj, rgb):
    if vobj is None:
        return
    if hasattr(vobj, "ShapeAppearance") and hasattr(FreeCAD, "Material"):
        try:
            mat = FreeCAD.Material()
            mat.DiffuseColor = (float(rgb[0]), float(rgb[1]), float(rgb[2]), 0.0)
            vobj.ShapeAppearance = (mat,)
            return
        except Exception:
            pass
    set_prop(vobj, "ShapeColor", (float(rgb[0]), float(rgb[1]), float(rgb[2])))


try:
    with open(IN_JSON, "r", encoding="utf-8") as f:
        data = json.load(f)

    doc_label = data.get("doc_name") or os.path.splitext(os.path.basename(OUT_FCSTD))[0]
    safe_doc_name = "".join(c if (c.isascii() and (c.isalnum() or c == "_")) else "_" for c in doc_label) or "Plan"
    if safe_doc_name[0].isdigit():
        safe_doc_name = "P_" + safe_doc_name

    doc = FreeCAD.newDocument(safe_doc_name)
    doc.Label = doc_label

    res_dir = FreeCAD.getResourceDir()
    pat_file = os.path.join(res_dir, "Mod/TechDraw/PAT/FCPAT.pat")
    if not os.path.exists(pat_file):
        pats = sorted(glob.glob(os.path.join(res_dir, "**/FCPAT.pat"), recursive=True))
        pat_file = pats[0] if pats else ""

    def find_iso_template(paper):
        for rel in (
            f"Mod/TechDraw/Templates/ISO/{paper}_Landscape_blank.svg",
            f"Mod/TechDraw/Templates/{paper}_Landscape_blank.svg",
        ):
            cand = os.path.join(res_dir, rel)
            if os.path.exists(cand):
                return cand
        matches = sorted(glob.glob(os.path.join(res_dir, f"Mod/TechDraw/Templates/**/*{paper}*blank*.svg"), recursive=True))
        if matches:
            return matches[0]
        matches = sorted(glob.glob(os.path.join(res_dir, f"Mod/TechDraw/Templates/**/*{paper}*Landscape*.svg"), recursive=True))
        if matches:
            return matches[0]
        return os.path.join(res_dir, "Mod/TechDraw/Templates/Default_Template_A4_Landscape.svg")

    PAPER_DIMS = {
        "A4": (297.0, 210.0, find_iso_template("A4")),
        "A3": (420.0, 297.0, find_iso_template("A3")),
        "A2": (594.0, 420.0, find_iso_template("A2")),
        "A1": (841.0, 594.0, find_iso_template("A1")),
        "A0": (1189.0, 841.0, find_iso_template("A0")),
    }

    TEXT_TIERS = [
        ("Small",  0.0,   125.0, 4.0,  2.8),
        ("Std",    125.0, 190.0, 6.0,  4.2),
        ("Medium", 190.0, 340.0, 10.0, 7.0),
        ("Large",  340.0, 9999., 18.0, 12.6),
    ]

    def text_tier_name(h_mm):
        for name, lo, hi, _, _ in TEXT_TIERS:
            if lo <= h_mm < hi:
                return name
        return "Std"

    def add_frame_anchors(x0, x1, y0, y1):
        a1 = Draft.make_line(FreeCAD.Vector(x0, y0, 0.0), FreeCAD.Vector(x0 + 1.0, y0, 0.0))
        a2 = Draft.make_line(FreeCAD.Vector(x1 - 1.0, y1, 0.0), FreeCAD.Vector(x1, y1, 0.0))
        for a in (a1, a2):
            if FreeCAD.GuiUp and a.ViewObject:
                set_prop(a.ViewObject, "LineColor", (1.0, 1.0, 1.0))
                set_prop(a.ViewObject, "LineWidth", 0.1)
        return [a1, a2]

    # 1. Draft Layers
    layer_objs = {}
    layer_members = {}
    for lm in data["layers"]:
        name = lm["name"]
        rgb = tuple(lm["rgb"])
        lay = Draft.make_layer(name, line_color=rgb, line_width=float(lm["lineweight"]))
        lay.Label = name
        if FreeCAD.GuiUp and lay.ViewObject:
            set_prop(lay.ViewObject, "OverrideLineColorChildren", False)
            set_prop(lay.ViewObject, "OverrideShapeAppearanceChildren", False)
            set_prop(lay.ViewObject, "OverrideChildren", False)
            set_prop(lay.ViewObject, "Visibility", bool(lm["visible"]))
        layer_objs[name] = lay
        layer_members[name] = []

    # 2. Sheets
    sheet_td_sources = []
    for sd in data["sheets"]:
        sid = sd["id"]
        stitle = sd["title"]
        fx0, fx1, fy0, fy1 = sd["frame_mm"]

        sheet_grp = doc.addObject("App::DocumentObjectGroup", sid)
        sheet_grp.Label = stitle

        plan_grp = doc.addObject("App::DocumentObjectGroup", f"{sid}_Plan")
        plan_grp.Label = f"{stitle} - Plan"
        sheet_grp.addObject(plan_grp)

        hidden_grp = doc.addObject("App::DocumentObjectGroup", f"{sid}_Hidden")
        hidden_grp.Label = f"{stitle} - Ausgeblendete Layer"

        hatch_bounds_grp = doc.addObject("App::DocumentObjectGroup", f"{sid}_HatchBounds")
        hatch_bounds_grp.Label = f"{stitle} - Schraffur-Grenzen"

        plan_list = []
        hidden_list = []
        hbound_list = []
        extra_text_tiers = {"Small": [], "Medium": [], "Large": []}

        def register(obj, layer_name, visible, target_list=None):
            if visible:
                (target_list if target_list is not None else plan_list).append(obj)
            else:
                hidden_list.append(obj)
                if FreeCAD.GuiUp and obj.ViewObject:
                    set_prop(obj.ViewObject, "Visibility", False)
            if layer_name in layer_members:
                layer_members[layer_name].append(obj)

        for sh in sd["solid_hatches"]:
            if len(sh["pts"]) < 3:
                continue
            pts = [FreeCAD.Vector(p[0], p[1], 0.0) for p in sh["pts"]]
            try:
                obj = Draft.make_wire(pts, closed=True, face=True)
            except Exception:
                continue
            rgb = tuple(sh["rgb"])
            if FreeCAD.GuiUp and obj.ViewObject:
                set_shape_color(obj.ViewObject, rgb)
                set_prop(obj.ViewObject, "LineColor", rgb)
                set_prop(obj.ViewObject, "LineWidth", 0.5)
            register(obj, sh["layer"], sh["visible"])

        for ph in sd["pattern_hatches"]:
            if not pat_file or len(ph["pts"]) < 3 or not hasattr(Draft, "make_hatch"):
                continue
            pts = [FreeCAD.Vector(p[0], p[1], 0.0) for p in ph["pts"]]
            try:
                bnd = Draft.make_wire(pts, closed=True, face=True)
                if FreeCAD.GuiUp and bnd.ViewObject:
                    set_prop(bnd.ViewObject, "Visibility", False)
                hbound_list.append(bnd)
                hobj = Draft.make_hatch(bnd, pat_file, ph["pattern"], float(ph["scale"]), float(ph["angle"]))
                rgb = tuple(ph["rgb"])
                if FreeCAD.GuiUp and hobj.ViewObject:
                    set_prop(hobj.ViewObject, "LineColor", rgb)
                    set_prop(hobj.ViewObject, "LineWidth", 0.8)
                register(hobj, ph["layer"], ph["visible"])
            except Exception:
                continue

        for w in sd["wires"]:
            if len(w["pts"]) < 2:
                continue
            closed = bool(w["closed"]) and len(w["pts"]) >= 3
            pts = [FreeCAD.Vector(p[0], p[1], 0.0) for p in w["pts"]]
            try:
                obj = Draft.make_wire(pts, closed=closed, face=False)
            except Exception:
                continue
            rgb = tuple(w["rgb"])
            if FreeCAD.GuiUp and obj.ViewObject:
                set_prop(obj.ViewObject, "LineColor", rgb)
                set_prop(obj.ViewObject, "LineWidth", float(w["lw"]))
                if w["lt"] in ("Solid", "Dashed", "Dotted", "Dashdot"):
                    set_prop(obj.ViewObject, "DrawStyle", w["lt"])
            register(obj, w["layer"], w["visible"])

        for c in sd["circles"]:
            pl = FreeCAD.Placement(FreeCAD.Vector(c["cx"], c["cy"], 0.0), FreeCAD.Rotation())
            try:
                obj = Draft.make_circle(float(c["r"]), placement=pl, face=False)
            except Exception:
                continue
            rgb = tuple(c["rgb"])
            if FreeCAD.GuiUp and obj.ViewObject:
                set_prop(obj.ViewObject, "LineColor", rgb)
                set_prop(obj.ViewObject, "LineWidth", float(c["lw"]))
                if c["lt"] in ("Solid", "Dashed", "Dotted", "Dashdot"):
                    set_prop(obj.ViewObject, "DrawStyle", c["lt"])
            register(obj, c["layer"], c["visible"])

        for a in sd["arcs"]:
            pl = FreeCAD.Placement(FreeCAD.Vector(a["cx"], a["cy"], 0.0), FreeCAD.Rotation())
            try:
                obj = Draft.make_circle(
                    float(a["r"]), placement=pl, face=False,
                    startangle=float(a["start_angle"]), endangle=float(a["end_angle"]),
                )
            except Exception:
                continue
            rgb = tuple(a["rgb"])
            if FreeCAD.GuiUp and obj.ViewObject:
                set_prop(obj.ViewObject, "LineColor", rgb)
                set_prop(obj.ViewObject, "LineWidth", float(a["lw"]))
                if a["lt"] in ("Solid", "Dashed", "Dotted", "Dashdot"):
                    set_prop(obj.ViewObject, "DrawStyle", a["lt"])
            register(obj, a["layer"], a["visible"])

        for dm in sd["dimensions"]:
            p1 = FreeCAD.Vector(dm["p1"][0], dm["p1"][1], 0.0)
            p2 = FreeCAD.Vector(dm["p2"][0], dm["p2"][1], 0.0)
            p3 = FreeCAD.Vector(dm["dimline"][0], dm["dimline"][1], 0.0)
            try:
                obj = Draft.make_linear_dimension(p1, p2, p3)
            except Exception:
                continue
            set_prop(obj, "Normal", FreeCAD.Vector(0.0, 0.0, 1.0))
            if dm["direction"] is not None:
                set_prop(obj, "Direction", FreeCAD.Vector(dm["direction"][0], dm["direction"][1], 0.0))
            rgb = tuple(dm["rgb"])
            if FreeCAD.GuiUp and obj.ViewObject:
                vobj = obj.ViewObject
                set_prop(vobj, "LineColor", rgb)
                set_prop(vobj, "TextColor", rgb)
                set_prop(vobj, "LineWidth", 1.0)
                set_prop(vobj, "FontName", FONT_NAME)
                set_prop(vobj, "FontSize", float(dm["font_size"]))
                # FreeCAD 26.x uses ArrowTypeStart/End; FreeCAD 0.20–1.0 uses ArrowType/ArrowSize
                if hasattr(vobj, "ArrowTypeStart"):
                    set_prop(vobj, "ArrowTypeStart", "Tick-2")
                    set_prop(vobj, "ArrowTypeEnd", "Tick-2")
                    set_prop(vobj, "ArrowSizeStart", float(dm["arrow_size"]))
                    set_prop(vobj, "ArrowSizeEnd", float(dm["arrow_size"]))
                else:
                    set_prop(vobj, "ArrowType", "Tick-2")
                    set_prop(vobj, "ArrowSize", float(dm["arrow_size"]))
                set_prop(vobj, "Decimals", int(dm["decimals"]))
                set_prop(vobj, "UnitOverride", "m")
                set_prop(vobj, "ShowUnit", False)
                set_prop(vobj, "ExtLines", 280.0)
                set_prop(vobj, "ExtOvershoot", 80.0)
                set_prop(vobj, "DimOvershoot", 80.0)
                set_prop(vobj, "TextSpacing", 60.0)
                if dm["direction"] is not None and abs(dm["direction"][1]) > 0.9 and p3.x > max(p1.x, p2.x) and p2.x < p1.x:
                    set_prop(vobj, "FlipText", True)
                if dm.get("text_pos") is not None:
                    tp = dm["text_pos"]
                    set_prop(vobj, "TextPosition", FreeCAD.Vector(tp[0], tp[1], 0.0))
            register(obj, dm["layer"], dm["visible"])

        for t in sd["texts"]:
            base = FreeCAD.Vector(t["x"], t["y"], 0.0)
            rot = FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), float(t["rotation"]))
            try:
                obj = Draft.make_text(t["lines"], placement=FreeCAD.Placement(base, rot))
            except Exception:
                continue
            rgb = tuple(t["rgb"])
            h_mm = float(t["height"])
            if FreeCAD.GuiUp and obj.ViewObject:
                set_prop(obj.ViewObject, "TextColor", rgb)
                set_prop(obj.ViewObject, "FontName", FONT_NAME)
                set_prop(obj.ViewObject, "FontSize", h_mm)
                set_prop(obj.ViewObject, "LineSpacing", 1.4)
                set_prop(obj.ViewObject, "Justification", t["just"])
            tier = text_tier_name(h_mm)
            if t["visible"] and tier in extra_text_tiers:
                register(obj, t["layer"], True, target_list=extra_text_tiers[tier])
            else:
                register(obj, t["layer"], t["visible"])

        plan_grp.Group = plan_list

        tier_groups = []
        for tname, lo, hi, td_fs, td_ls in TEXT_TIERS:
            if tname == "Std":
                continue
            objs = extra_text_tiers[tname]
            if objs:
                tgrp = doc.addObject("App::DocumentObjectGroup", f"{sid}_Text_{tname}")
                tgrp.Label = f"{stitle} - Text ({tname})"
                tgrp.Group = add_frame_anchors(fx0, fx1, fy0, fy1) + objs
                sheet_grp.addObject(tgrp)
                tier_groups.append((tname, tgrp, td_fs, td_ls))

        if hidden_list:
            hidden_grp.Group = hidden_list
            sheet_grp.addObject(hidden_grp)
        else:
            doc.removeObject(hidden_grp.Name)

        if hbound_list:
            hatch_bounds_grp.Group = hbound_list
            sheet_grp.addObject(hatch_bounds_grp)
            if FreeCAD.GuiUp and hatch_bounds_grp.ViewObject:
                set_prop(hatch_bounds_grp.ViewObject, "Visibility", False)
        else:
            doc.removeObject(hatch_bounds_grp.Name)

        sheet_td_sources.append((sd, plan_grp, tier_groups))

    for lname, members in layer_members.items():
        if members:
            layer_objs[lname].Group = members
            if FreeCAD.GuiUp and layer_objs[lname].ViewObject and not layer_objs[lname].ViewObject.Visibility:
                for m in members:
                    if m.ViewObject:
                        set_prop(m.ViewObject, "Visibility", False)

    doc.recompute()

    # 3. TechDraw 1:50 pages
    for sd, plan_grp, tier_groups in sheet_td_sources:
        sid = sd["id"]
        stitle = sd["title"]
        pw, ph, tpl_path = PAPER_DIMS.get(sd["paper"], PAPER_DIMS["A2"])

        page = doc.addObject("TechDraw::DrawPage", f"Page_{sid}")
        page.Label = f"Plan 1:50 - {stitle} ({sd['paper']})"
        tpl = doc.addObject("TechDraw::DrawSVGTemplate", f"Template_{sid}")
        if os.path.exists(tpl_path):
            tpl.Template = tpl_path
        page.Template = tpl

        view = doc.addObject("TechDraw::DrawViewDraft", f"View_{sid}")
        view.Label = f"Ansicht 1:50 - {stitle}"
        view.Source = plan_grp
        set_prop(view, "ScaleType", "Custom")
        set_prop(view, "Scale", 0.02)
        set_prop(view, "OverrideStyle", False)
        set_prop(view, "LineWidth", 0.14)
        set_prop(view, "FontSize", 6.0)
        set_prop(view, "LineSpacing", 4.2)
        set_prop(view, "X", pw / 2.0)
        set_prop(view, "Y", ph / 2.0)
        page.addView(view)

        for tname, tgrp, td_fs, td_ls in tier_groups:
            tv = doc.addObject("TechDraw::DrawViewDraft", f"View_{sid}_Text_{tname}")
            tv.Label = f"Text {tname} - {stitle}"
            tv.Source = tgrp
            set_prop(tv, "ScaleType", "Custom")
            set_prop(tv, "Scale", 0.02)
            set_prop(tv, "OverrideStyle", False)
            set_prop(tv, "LineWidth", 0.05)
            set_prop(tv, "FontSize", td_fs)
            set_prop(tv, "LineSpacing", td_ls)
            set_prop(tv, "X", pw / 2.0)
            set_prop(tv, "Y", ph / 2.0)
            page.addView(tv)

    doc.recompute()
    doc.saveAs(OUT_FCSTD)
    print(f"OK: {OUT_FCSTD}")
    os._exit(0)
except Exception:
    import traceback
    traceback.print_exc()
    os._exit(1)
