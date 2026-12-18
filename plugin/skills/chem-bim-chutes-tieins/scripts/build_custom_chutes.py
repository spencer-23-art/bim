#!/usr/bin/env python3
"""Project-agnostic, JSON-driven text-to-cad (build123d / OCCT) BRep compiler for
non-standard sheet-metal chutes (铁皮斗/溜槽). Zero CadQuery dependency!

Every chemical plant project has completely unique custom chutes, hoppers,
diverters, and floor-penetration ducts. Never reuse old project chute geometry:
extract real world section coordinates from the new project's green (col=3)
process drawings into a declarative `chutes_spec.json`, then compile all custom
chutes into valid multi-material OpenCASCADE `.step` + standard Y-up PBR `.glb` masters.

Run directly with main `python` (auto-routes to cached text-to-cad build123d kernel / `cad run`):
  python build_custom_chutes.py --spec <project/chutes_spec.json> --out-dir <output/cadquery_parts/_masters>
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
PLUGIN_ROOT = SCRIPT_DIR.parents[2]
EQUIP_SCRIPTS = PLUGIN_ROOT / "skills" / "chem-bim-equipment-cq" / "scripts"

SCHEMA_EXAMPLE = {
    "project": "new_chemical_plant",
    "chutes": [
        {
            "code": "CHUTE_DR101_EL102",
            "master_key": "chute_dr101_el102",
            "name": "冷却机出料至成品斗提机非标溜槽",
            "spec": "620x620->580x340 穿EL0.000斜溜槽",
            "zone": "plant",
            "sheet_ref": "J-J剖视",
            "origin_mm": [10000.0, 20000.0, 0.0],
            "chains": [
                {
                    "stations": [
                        [10000.0, 20000.0, 1200.0, 620.0, 620.0],
                        [10000.0, 20000.0, 200.0, 580.0, 580.0],
                        [11200.0, 20000.0, -1400.0, 580.0, 340.0],
                    ],
                    "flange_ends": True,
                    "flange_bends": True,
                    "stiffener_segs": [0],
                    "slab_zs": [0.0],
                }
            ],
            "head_hoods": [
                {"wx": 10000.0, "wy": 20000.0, "wz0": 1200.0, "wz1": 1800.0, "sx": 700.0, "sy": 700.0}
            ],
            "slide_gates": [
                {"wx": 10000.0, "wy": 20000.0, "wz": 200.0, "sx": 580.0, "sy": 580.0, "act_dir": [1.0, 0.0]}
            ],
            "diverter_valves": [],
            "top_gratings": [
                {"wx": 10000.0, "wy": 20000.0, "wz": 1800.0, "sx": 700.0, "sy": 700.0, "bar_pitch": 90.0}
            ],
        }
    ],
}


def _loc(st: list[float], org: tuple[float, float, float]) -> tuple[float, float, float, float, float]:
    return (st[0] - org[0], st[1] - org[1], st[2] - org[2], st[3], st[4])


def build_chute_from_spec(chute_cfg: dict[str, Any], out_dir: Path, validate: bool = True) -> dict[str, Any]:
    from build123d import (  # type: ignore
        Align,
        Axis,
        Box,
        Cylinder,
        Face,
        Location,
        Plane,
        RegularPolygon,
        Vector,
        Wire,
        extrude,
        loft,
    )

    if str(EQUIP_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(EQUIP_SCRIPTS))
    from export_b123d_to_master import export_build123d_master  # type: ignore

    code = str(chute_cfg["code"])
    master_key = str(chute_cfg.get("master_key") or code.lower())
    org_list = chute_cfg["origin_mm"]
    org = (float(org_list[0]), float(org_list[1]), float(org_list[2]))

    mats: dict[str, list[Any]] = {
        "EQUIP_SS304": [],
        "EQUIP_FLANGE": [],
        "EQUIP_BOLT": [],
        "EQUIP_FRAME": [],
        "EQUIP_VALVE": [],
    }

    def box_at(cx: float, cy: float, cz: float, sx: float, sy: float, sz: float, yaw_deg: float = 0.0):
        b = Box(sx, sy, sz, align=(Align.CENTER, Align.CENTER, Align.CENTER))
        if abs(yaw_deg) > 1e-6:
            b = b.rotate(Axis.Z, yaw_deg)
        return b.translate((cx, cy, cz))

    def box_z(cx: float, cy: float, z0: float, z1: float, sx: float, sy: float):
        lo, hi = min(z0, z1), max(z0, z1)
        return Box(sx, sy, max(1.0, hi - lo), align=(Align.CENTER, Align.CENTER, Align.MIN)).translate((cx, cy, lo))

    def cyl_pts(p0: tuple[float, float, float], p1: tuple[float, float, float], radius: float):
        v0 = Vector(*p0)
        v1 = Vector(*p1)
        dv = v1 - v0
        h = dv.length
        if h < 1e-3:
            return Cylinder(radius, 1.0).translate(p0)
        z_dir = dv.normalized()
        plane = Plane(origin=v0, z_dir=z_dir)
        return plane.location * Cylinder(radius, h, align=(Align.CENTER, Align.CENTER, Align.MIN))

    def hex_bolt(cx: float, cy: float, z0: float, r: float = 7.0, h: float = 48.0):
        shank = Cylinder(r, h, align=(Align.CENTER, Align.CENTER, Align.MIN)).translate((cx, cy, z0))
        head = extrude(RegularPolygon(r * 1.75, 6), r * 1.2).translate((cx, cy, z0 + h - r * 0.6))
        return [shank, head]

    def rect_frustum(
        x0: float, y0: float, z0: float, sx0: float, sy0: float,
        x1: float, y1: float, z1: float, sx1: float, sy1: float,
    ):
        # Strictly consistent CCW vertex ordering on both end rectangles prevents any loft twist
        def rect_face(cx: float, cy: float, cz: float, sx: float, sy: float):
            hx, hy = 0.5 * sx, 0.5 * sy
            pts = [
                (cx - hx, cy - hy, cz),
                (cx + hx, cy - hy, cz),
                (cx + hx, cy + hy, cz),
                (cx - hx, cy + hy, cz),
                (cx - hx, cy - hy, cz),
            ]
            return Face(Wire.make_polygon(pts))

        if z1 < z0:
            f_lo = rect_face(x1, y1, z1, sx1, sy1)
            f_hi = rect_face(x0, y0, z0, sx0, sy0)
        else:
            f_lo = rect_face(x0, y0, z0, sx0, sy0)
            f_hi = rect_face(x1, y1, z1, sx1, sy1)
        return loft([f_lo, f_hi], ruled=True)

    def add_flange_collar(
        x: float, y: float, z: float, sx: float, sy: float, *, lip: float = 70.0, thick: float = 34.0, with_bolts: bool = True
    ) -> None:
        mats["EQUIP_FLANGE"].append(box_at(x, y, z, sx + lip, sy + lip, thick))
        if with_bolts:
            ox, oy = 0.5 * (sx + 0.5 * lip), 0.5 * (sy + 0.5 * lip)
            for bx in (-ox, ox):
                for by in (-oy, oy):
                    mats["EQUIP_BOLT"].extend(hex_bolt(x + bx, y + by, z - 0.5 * thick - 6.0, r=7.0, h=thick + 14.0))

    def add_stiffener_ring(x: float, y: float, z: float, sx: float, sy: float, rib: float = 75.0, thick: float = 38.0) -> None:
        mats["EQUIP_FRAME"].append(box_at(x, y, z, sx + rib, sy + rib, thick))

    def add_seg(a: tuple[float, float, float, float, float], c: tuple[float, float, float, float, float]) -> None:
        x0, y0, z0, sx0, sy0 = a
        x1, y1, z1, sx1, sy1 = c
        if abs(z1 - z0) >= 25.0:
            mats["EQUIP_SS304"].append(rect_frustum(x0, y0, z0, sx0, sy0, x1, y1, z1, sx1, sy1))
        else:
            mx, my, mz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
            dx, dy = x1 - x0, y1 - y0
            length = max(60.0, math.hypot(dx, dy))
            yaw = math.degrees(math.atan2(dy, dx))
            mats["EQUIP_SS304"].append(box_at(mx, my, mz, length, 0.5 * (sx0 + sx1), 0.5 * (sy0 + sy1), yaw_deg=yaw))

    # 1. Multi-segment / multi-branch chute chains
    for chain in chute_cfg.get("chains", []):
        lpts = [_loc(s, org) for s in chain["stations"]]
        flange_ends = bool(chain.get("flange_ends", True))
        flange_bends = bool(chain.get("flange_bends", True))
        stiffener_segs = set(int(i) for i in chain.get("stiffener_segs", []))
        slab_zs = [float(z) for z in chain.get("slab_zs", [])]

        for i in range(len(lpts) - 1):
            p0, p1 = lpts[i], lpts[i + 1]
            add_seg(p0, p1)
            if i in stiffener_segs:
                add_stiffener_ring(
                    0.5 * (p0[0] + p1[0]),
                    0.5 * (p0[1] + p1[1]),
                    0.5 * (p0[2] + p1[2]),
                    0.5 * (p0[3] + p1[3]),
                    0.5 * (p0[4] + p1[4]),
                )
        for idx, p in enumerate(lpts):
            is_end = idx == 0 or idx == len(lpts) - 1
            if (is_end and flange_ends) or ((not is_end) and flange_bends):
                add_flange_collar(p[0], p[1], p[2], p[3], p[4], with_bolts=is_end)
        for sz_world in slab_zs:
            sz = sz_world - org[2]
            for i in range(len(lpts) - 1):
                p0, p1 = lpts[i], lpts[i + 1]
                zmin, zmax = min(p0[2], p1[2]), max(p0[2], p1[2])
                if zmin < sz < zmax:
                    t = (sz - p0[2]) / (p1[2] - p0[2])
                    add_flange_collar(
                        p0[0] + t * (p1[0] - p0[0]),
                        p0[1] + t * (p1[1] - p0[1]),
                        sz,
                        p0[3] + t * (p1[3] - p0[3]),
                        p0[4] + t * (p1[4] - p0[4]),
                        lip=140.0,
                        thick=44.0,
                        with_bolts=False,
                    )

    # 2. Head / transition hoods
    for hood in chute_cfg.get("head_hoods", []):
        lx, ly = float(hood["wx"]) - org[0], float(hood["wy"]) - org[1]
        z0, z1 = float(hood["wz0"]) - org[2], float(hood["wz1"]) - org[2]
        sx, sy = float(hood["sx"]), float(hood["sy"])
        mats["EQUIP_SS304"].append(box_z(lx, ly, z0, z1, sx, sy))
        add_flange_collar(lx, ly, z0, sx, sy, lip=60.0, thick=32.0, with_bolts=True)
        add_flange_collar(lx, ly, z1, sx, sy, lip=60.0, thick=32.0, with_bolts=False)

    # 3. Manual / pneumatic slide gates (插板阀)
    for sg in chute_cfg.get("slide_gates", []):
        lx, ly, lz = float(sg["wx"]) - org[0], float(sg["wy"]) - org[1], float(sg["wz"]) - org[2]
        sx, sy = float(sg["sx"]), float(sg["sy"])
        dx, dy = (float(sg.get("act_dir", [1.0, 0.0])[0]), float(sg.get("act_dir", [1.0, 0.0])[1]))
        nrm = math.hypot(dx, dy) or 1.0
        ux, uy = dx / nrm, dy / nrm
        mats["EQUIP_FRAME"].append(box_at(lx, ly, lz, sx + 120.0, sy + 120.0, 82.0))
        mats["EQUIP_VALVE"].append(box_at(lx, ly, lz, sx + 150.0, sy + 60.0, 24.0))
        s0 = (lx + ux * (0.5 * sx + 45.0), ly + uy * (0.5 * sy + 45.0), lz)
        s1 = (s0[0] + ux * 360.0, s0[1] + uy * 360.0, lz)
        mats["EQUIP_VALVE"].append(cyl_pts(s0, s1, 34.0))
        mats["EQUIP_FLANGE"].append(box_at(s0[0] + ux * 95.0, s0[1] + uy * 95.0, lz, 85.0, 85.0, 95.0))

    # 4. Electric / pneumatic diverter valves (三通分料阀)
    for dv in chute_cfg.get("diverter_valves", []):
        lx, ly, lz = float(dv["wx"]) - org[0], float(dv["wy"]) - org[1], float(dv["wz"]) - org[2]
        sx, sy = float(dv["sx"]), float(dv["sy"])
        dir_x = float(dv.get("dir_x", 1.0))
        mats["EQUIP_FRAME"].append(box_at(lx, ly, lz, sx + 90.0, sy + 90.0, 48.0))
        mats["EQUIP_VALVE"].append(box_at(lx + dir_x * (0.5 * sx + 120.0), ly, lz, 220.0, 140.0, 140.0))
        mats["EQUIP_FLANGE"].append(cyl_pts((lx + dir_x * 0.48 * sx, ly, lz), (lx + dir_x * (0.5 * sx + 40.0), ly, lz), 38.0))

    # 5. Optional top steel-grating grids for feed hoppers (顶部钢格栅)
    for gr in chute_cfg.get("top_gratings", []):
        lx, ly, lz = float(gr["wx"]) - org[0], float(gr["wy"]) - org[1], float(gr["wz"]) - org[2]
        sx, sy = float(gr["sx"]), float(gr["sy"])
        pitch = max(40.0, float(gr.get("bar_pitch", 90.0)))
        bar_h = float(gr.get("bar_h", 35.0))
        bar_t = float(gr.get("bar_t", 8.0))
        nx = max(2, int(sx // pitch))
        for i in range(nx + 1):
            bx = lx - 0.5 * sx + i * (sx / nx)
            mats["EQUIP_FRAME"].append(box_at(bx, ly, lz + 0.5 * bar_h, bar_t, sy, bar_h))
        ny = max(2, int(sy // pitch))
        for j in range(ny + 1):
            by = ly - 0.5 * sy + j * (sy / ny)
            mats["EQUIP_FRAME"].append(box_at(lx, by, lz + 0.5 * bar_h, sx, bar_t, bar_h))

    manifest = export_build123d_master(master_key, mats, out_dir, tess_tolerance=1.0)
    parts = manifest.get("parts", [])
    all_valid = bool(parts) and all(bool(p.get("all_valid")) and int(p.get("solid_count", 0)) > 0 for p in parts)
    if validate and not all_valid:
        raise AssertionError(f"Invalid build123d BRep part in {code} ({master_key}): {parts}")
    return {
        "code": code,
        "master_key": master_key,
        "engine": "text-to-cad/build123d",
        "origin_mm": list(org),
        "zone": chute_cfg.get("zone", "plant"),
        "all_valid": all_valid,
        "parts_count": len(parts),
        "local_bbox_mm": manifest.get("local_bbox_mm"),
        "manifest_path": str(out_dir / master_key / f"{master_key}_manifest.json"),
    }


def _ensure_build123d_runtime() -> None:
    """If launched from system Python without build123d, seamlessly re-exec inside text-to-cad runtime."""
    try:
        import build123d  # noqa: F401
        return
    except ImportError:
        pass
    if str(EQUIP_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(EQUIP_SCRIPTS))
    from run_b123d import run_b123d_script  # type: ignore

    rc = run_b123d_script(Path(__file__).resolve(), sys.argv[1:])
    sys.exit(rc)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Project-agnostic JSON-driven text-to-cad (build123d) BRep compiler for custom sheet-metal chutes."
    )
    parser.add_argument("--print-schema", action="store_true", help="Print declarative chutes_spec.json example and exit")
    parser.add_argument("--spec", type=Path, default=None, help="Path to project chutes_spec.json")
    parser.add_argument("--out-dir", type=Path, default=None, help="Output directory for .step/.glb/_manifest.json")
    parser.add_argument("--only", default=None, help="Comma-separated subset of chute codes to build")
    parser.add_argument("--no-validate", action="store_true", help="Skip BRep validity check (not recommended)")
    args = parser.parse_args()

    if args.print_schema:
        print(json.dumps(SCHEMA_EXAMPLE, ensure_ascii=False, indent=2))
        return

    if not args.spec or not args.out_dir:
        parser.error("Require --spec <chutes_spec.json> and --out-dir <dir> (or use --print-schema)")

    _ensure_build123d_runtime()

    spec_data = json.loads(args.spec.resolve().read_text(encoding="utf-8-sig"))
    chutes = spec_data.get("chutes", spec_data) if isinstance(spec_data, dict) else spec_data
    only_set = {c.strip() for c in args.only.split(",") if c.strip()} if args.only else None

    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    built = []
    for item in chutes:
        if only_set and str(item.get("code")) not in only_set:
            continue
        built.append(build_chute_from_spec(item, out_dir, validate=not args.no_validate))

    summary = {
        "engine": "text-to-cad/build123d",
        "spec_file": str(args.spec.resolve()),
        "out_dir": str(out_dir),
        "built_count": len(built),
        "all_valid": all(x["all_valid"] for x in built),
        "chutes": built,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not summary["all_valid"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
