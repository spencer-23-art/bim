"""CadQuery BRep builder for workshop overhead single-girder bridge crane (`1#行车`).

Matches `8.14生产车间厂房结构施工图` & user CAD section:
- Model: `1#行车 Gn=30t, S=28.2m, A7重级, 地面操纵`
- Span center-to-center: `S = 28200mm` (`Y = 0` South rail center .. `Y = 28200` North rail center)
- Datum: rail top surface at `Z = 0` (`Z_world = +6220mm`); bridge centerline `X = 0` (`X_world = 25000mm`).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import cadquery as cq

from .common import (
    PartBucket,
    box_at,
    box_z,
    cone_pts,
    cyl_pts,
    export_master_archetype,
    ring_pts,
)


def _swept_arc_tube(pts: list[tuple[float, float, float]], r: float) -> list[cq.Solid]:
    """Build a smooth continuous tubular arc/spline or segmented cylinder fallback."""
    vpts = [cq.Vector(*p) for p in pts]
    try:
        wire = cq.Workplane("XY").polyline(pts).val() if False else cq.Wire.makePolygon(vpts, close=False)
        # Smooth spline wire through points
        sp_edge = cq.Edge.makeSpline(vpts)
        sp_wire = cq.Wire.assembleEdges([sp_edge])
        d0 = (vpts[1] - vpts[0]).normalized()
        prof = cq.Workplane(cq.Plane(origin=vpts[0], normal=d0)).circle(r).val()
        sw = cq.Solid.sweep(prof, [], sp_wire, makeSolid=True, isFrenet=False)
        sols = sw.Solids() if hasattr(sw, "Solids") else [sw]
        valid = [s for s in sols if s.isValid() and s.Volume() > 10.0]
        if valid:
            return valid
    except Exception:
        pass
    out: list[cq.Solid] = []
    for i in range(len(pts) - 1):
        out.append(cyl_pts(pts[i], pts[i + 1], r))
        if 0 < i < len(pts) - 1:
            out.append(cq.Solid.makeSphere(r, vpts[i]))
    return out


def build_bridge_crane_30t_28m(span_mm: float = 28200.0, trolley_y: float = 22600.0) -> PartBucket:
    """Build a full LOD400/500 CadQuery BRep 30t / 28.2m bridge crane with hoist, hook & ground pendant."""
    b = PartBucket()

    # 1. Two End-Trucks (端梁) riding on Y=0 and Y=span_mm (wheelbase 3800mm, wheels R=200 touching Z=0)
    for ey, m_dir in ((0.0, -1.0), (span_mm, 1.0)):
        # Main welded end-truck box
        b.add("EQUIP_SAFETY", box_z(0.0, ey, 110.0, 560.0, 3800.0, 380.0))
        # Top cap & end-truck wheel axle pockets
        b.add("EQUIP_FRAME", box_z(0.0, ey, 560.0, 586.0, 3840.0, 410.0))
        for wx in (-1450.0, 1450.0):
            # Forged steel wheel tread R=200 (bottom tangent at Z=0!) + inner/outer guide flanges R=225
            b.add("EQUIP_SS304", cyl_pts((wx, ey - 55.0, 200.0), (wx, ey + 55.0, 200.0), 200.0))
            b.add("EQUIP_FLANGE", cyl_pts((wx, ey - 75.0, 200.0), (wx, ey - 55.0, 200.0), 225.0))
            b.add("EQUIP_FLANGE", cyl_pts((wx, ey + 55.0, 200.0), (wx, ey + 75.0, 200.0), 225.0))
            # Wheel bearing cheek plates & axle pin
            b.add("EQUIP_FRAME", box_at(wx, ey, 220.0, 480.0, 240.0, 220.0))
            b.add("EQUIP_BOLT", cyl_pts((wx, ey - 135.0, 200.0), (wx, ey + 135.0, 200.0), 42.0))
        # End-truck travel geared drive motor & gearbox
        b.add("EQUIP_FLANGE", box_at(1050.0, ey + m_dir * 235.0, 320.0, 260.0, 120.0, 220.0))
        b.add("EQUIP_MOTOR", cyl_pts((1050.0, ey + m_dir * 290.0, 320.0), (740.0, ey + m_dir * 290.0, 320.0), 105.0))
        # End rubber buffers
        for bx in (-1900.0, 1900.0):
            sgn_x = -1.0 if bx < 0 else 1.0
            b.add("EQUIP_FRAME", box_at(bx + sgn_x * 15.0, ey, 335.0, 30.0, 220.0, 220.0))
            b.add("EQUIP_RUBBER", cyl_pts((bx + sgn_x * 30.0, ey, 335.0), (bx + sgn_x * 165.0, ey, 335.0), 75.0))

    # 2. Main Single Box Girder (主梁) with tapered ends extruded in YZ along X=[-280..280]
    girder_pts = [
        (-120.0, 220.0),
        (1800.0, 120.0),
        (span_mm - 1800.0, 120.0),
        (span_mm + 120.0, 220.0),
        (span_mm + 120.0, 620.0),
        (span_mm - 1800.0, 1040.0),
        (1800.0, 1040.0),
        (-120.0, 620.0),
    ]
    girder_core = cq.Workplane("YZ").workplane(offset=-280.0).polyline(girder_pts).close().extrude(560.0).val()
    b.add("EQUIP_SAFETY", girder_core)

    # Top & bottom wide flange plates along flat span [1800..span-1800]
    b.add("EQUIP_SAFETY", box_z(0.0, 0.5 * span_mm, 1040.0, 1068.0, 620.0, span_mm - 3600.0))
    b.add("EQUIP_SAFETY", box_z(0.0, 0.5 * span_mm, 96.0, 120.0, 620.0, span_mm - 3600.0))

    # End-truck splice saddle plates + high-strength bolts
    for ey in (0.0, span_mm):
        b.add("EQUIP_FRAME", box_z(0.0, ey, 586.0, 620.0, 640.0, 420.0))
        for bxp in (-270.0, 270.0):
            for byp in (-140.0, 0.0, 140.0):
                b.add("EQUIP_BOLT", cyl_pts((bxp, ey + byp, 550.0), (bxp, ey + byp, 645.0), 14.0))

    # Underslung monorail I-beam track for electric hoist trolley (Z=20..120)
    b.add("EQUIP_FRAME", box_z(0.0, 0.5 * span_mm, 20.0, 52.0, 320.0, span_mm - 1200.0))
    b.add("EQUIP_FRAME", box_z(0.0, 0.5 * span_mm, 52.0, 120.0, 26.0, span_mm - 1200.0))

    # External vertical web stiffeners every 2000mm along span
    sy = 2000.0
    while sy <= span_mm - 2000.0:
        for sx_rib in (-302.0, 302.0):
            b.add("EQUIP_SAFETY", box_z(sx_rib, sy, 120.0, 1040.0, 45.0, 18.0))
        sy += 2000.0

    # 3. C-Track Festoon Rail & Scalloped Power Cable Loops along girder (+X side)
    b.add("EQUIP_FLANGE", box_at(355.0, 0.5 * span_mm, 340.0, 40.0, span_mm - 1800.0, 46.0))
    for fy_br in range(1500, int(span_mm) - 1000, 2500):
        b.add("EQUIP_FRAME", box_at(320.0, float(fy_br), 340.0, 75.0, 20.0, 24.0))
    # Festoon draped loops from trolley (Y=trolley_y) toward North end-truck
    y_f0 = trolley_y + 300.0
    y_f1 = span_mm - 1200.0
    n_loops = 6
    dy_loop = (y_f1 - y_f0) / n_loops
    for li in range(n_loops):
        ya = y_f0 + li * dy_loop
        yb = ya + dy_loop
        ym = 0.5 * (ya + yb)
        b.add("EQUIP_FLANGE", box_at(355.0, ya, 285.0, 34.0, 28.0, 60.0))
        pts_loop = [(355.0, ya, 255.0), (355.0, ya + 0.25 * dy_loop, -40.0), (355.0, ym, -170.0), (355.0, yb - 0.25 * dy_loop, -40.0), (355.0, yb, 255.0)]
        for cs in _swept_arc_tube(pts_loop, 14.0):
            b.add("EQUIP_RUBBER", cs)

    # 4. Electric Wire-Rope Hoist Trolley + 4-Fall Hook Block + Ground Pendant at Y=trolley_y
    # Trolley cheek plates & 4 rollers riding on Z=52 flange
    for tx in (-205.0, 205.0):
        b.add("EQUIP_FRAME", box_at(tx, trolley_y, -20.0, 24.0, 720.0, 310.0))
    for tx in (-125.0, 125.0):
        for ty_w in (trolley_y - 240.0, trolley_y + 240.0):
            b.add("EQUIP_SS304", cyl_pts((tx - 45.0, ty_w, 88.0), (tx + 45.0, ty_w, 88.0), 36.0))
    # Trolley traverse drive motor
    b.add("EQUIP_MOTOR", cyl_pts((-220.0, trolley_y - 180.0, -70.0), (-480.0, trolley_y - 180.0, -70.0), 88.0))

    # Main 30t wire-rope hoist drum housing (axial along Y)
    b.add("EQUIP_CS_VESSEL", cyl_pts((0.0, trolley_y - 540.0, -470.0), (0.0, trolley_y + 540.0, -470.0), 275.0))
    b.add("EQUIP_FLANGE", cyl_pts((0.0, trolley_y + 540.0, -470.0), (0.0, trolley_y + 720.0, -470.0), 295.0))
    b.add("EQUIP_MOTOR", cyl_pts((0.0, trolley_y - 540.0, -470.0), (0.0, trolley_y - 980.0, -470.0), 215.0))
    b.add("EQUIP_CABINET", box_at(-310.0, trolley_y + 120.0, -410.0, 160.0, 420.0, 340.0))
    for rx, ry_off in ((-130.0, -340.0), (130.0, -340.0), (-130.0, 340.0), (130.0, 340.0)):
        b.add("EQUIP_FRAME", box_z(rx, trolley_y + ry_off, -280.0, -140.0, 44.0, 44.0))

    # 4 wire ropes descending to sheave block
    for rx in (-110.0, 110.0):
        for ry_off in (-55.0, 55.0):
            b.add("EQUIP_SS304", cyl_pts((rx, trolley_y + ry_off, -640.0), (rx, trolley_y + ry_off, -1440.0), 10.0))

    # 30t Hook Sheave Block & Curved Forged Hook
    b.add("EQUIP_SAFETY", box_z(0.0, trolley_y, -1900.0, -1420.0, 460.0, 260.0))
    b.add("EQUIP_RUBBER", box_z(-240.0, trolley_y, -1870.0, -1450.0, 24.0, 260.0))
    b.add("EQUIP_RUBBER", box_z(240.0, trolley_y, -1870.0, -1450.0, 24.0, 260.0))
    b.add("EQUIP_BOLT", cyl_pts((0.0, trolley_y - 145.0, -1660.0), (0.0, trolley_y + 145.0, -1660.0), 42.0))
    # Hook shank + C-hook curve down to Z=-2320
    b.add("EQUIP_FRAME", cyl_pts((0.0, trolley_y, -1890.0), (0.0, trolley_y, -2030.0), 44.0))
    hook_pts = [
        (0.0, trolley_y, -2020.0),
        (0.0, trolley_y + 75.0, -2110.0),
        (0.0, trolley_y + 95.0, -2240.0),
        (0.0, trolley_y, -2330.0),
        (0.0, trolley_y - 105.0, -2240.0),
        (0.0, trolley_y - 95.0, -2100.0),
    ]
    for hs in _swept_arc_tube(hook_pts, 36.0):
        b.add("EQUIP_FRAME", hs)

    # Ground-operated pendant control station (地面操纵手电门 down to Z=-4420 -> +1.800m above floor)
    pend_y = trolley_y - 720.0
    b.add("EQUIP_RUBBER", cyl_pts((-260.0, pend_y, -480.0), (-260.0, pend_y, -4040.0), 10.0))
    b.add("EQUIP_SAFETY", box_z(-260.0, pend_y, -4420.0, -4020.0, 110.0, 90.0))
    b.add("EQUIP_VALVE", cyl_pts((-260.0, pend_y - 45.0, -4090.0), (-260.0, pend_y - 68.0, -4090.0), 18.0))
    for bz_p in (-4160.0, -4220.0, -4280.0, -4340.0):
        b.add("EQUIP_BOLT", cyl_pts((-260.0, pend_y - 45.0, bz_p), (-260.0, pend_y - 58.0, bz_p), 12.0))

    return b


def export_bridge_crane_master(masters_dir: Path | str) -> dict[str, Any]:
    """Export `bridge_crane_30t_28m` CadQuery BRep master (.step + .glb)."""
    out_dir = Path(masters_dir)
    bucket = build_bridge_crane_30t_28m()
    manifest = export_master_archetype("bridge_crane_30t_28m", bucket, out_dir)
    for p in manifest["parts"]:
        assert p["all_valid"] and p["solid_count"] > 0, f"Invalid crane part: {p}"
    print(f"Exported bridge_crane_30t_28m: parts={len(manifest['parts'])}, bbox={manifest['local_bbox_mm']}")
    return manifest


if __name__ == "__main__":
    import os

    default_masters = Path(os.environ.get("BIM_AI_MASTERS_DIR") or (Path.cwd() / "output" / "cadquery_parts" / "_masters"))
    export_bridge_crane_master(default_masters)
