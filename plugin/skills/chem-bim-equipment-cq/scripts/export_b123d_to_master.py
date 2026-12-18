#!/usr/bin/env python3
"""Adapter: export a build123d / text-to-cad multi-material assembly into the
bim-ai-studio `_masters/<master_key>/` protocol (`01_<MAT>.step` + `<master_key>.glb`
+ `<master_key>_manifest.json`), ready for Revit 2027 `/apply_batch`, 150mm clash audit,
and `export_rfa_batch.py`.

Usage as library inside a build123d script:
    from export_b123d_to_master import export_build123d_master
    manifest = export_build123d_master(
        master_key="fan_custom_01",
        material_shapes={"EQUIP_CS_VESSEL": volute, "EQUIP_MOTOR": motor, ...},
        out_dir=Path("output/cadquery_parts/_masters"),
    )
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

# Standard industrial PBR RGB (0..255) matching bim_ai_studio.cadquery_models.common
MATERIAL_RGBA: dict[str, tuple[int, int, int, int]] = {
    "C30": (176, 178, 174, 255),
    "EQUIP_CS_VESSEL": (184, 194, 202, 255),
    "EQUIP_SS304": (205, 212, 218, 255),
    "EQUIP_FLANGE": (112, 124, 136, 255),
    "EQUIP_BOLT": (68, 72, 78, 255),
    "EQUIP_FRAME": (94, 114, 134, 255),
    "EQUIP_MOTOR": (38, 108, 176, 255),
    "EQUIP_SAFETY": (235, 192, 34, 255),
    "EQUIP_VALVE": (196, 56, 48, 255),
    "EQUIP_FRP": (72, 152, 118, 255),
    "EQUIP_RUBBER": (48, 52, 56, 255),
}


def _tessellate_shape_to_trimesh(shape: Any, rgba: tuple[int, int, int, int], tolerance: float = 0.8):
    import numpy as np
    import trimesh

    verts, tris = shape.tessellate(tolerance=tolerance)
    if not verts or not tris:
        return None
    v_arr = np.array([(v.X, v.Y, v.Z) for v in verts], dtype=np.float64)
    f_arr = np.array(tris, dtype=np.int64)
    mesh = trimesh.Trimesh(vertices=v_arr, faces=f_arr, process=False)
    mesh.visual.face_colors = np.tile(np.array(rgba, dtype=np.uint8), (len(f_arr), 1))
    return mesh


def export_build123d_master(
    master_key: str,
    material_shapes: dict[str, Any],
    out_dir: Path | str,
    *,
    tess_tolerance: float = 0.8,
) -> dict[str, Any]:
    """Export build123d shapes grouped by material key to STEP + GLB + manifest JSON."""
    from build123d import Compound, export_step  # type: ignore
    import trimesh

    out_root = Path(out_dir).resolve()
    mdir = out_root / master_key
    mdir.mkdir(parents=True, exist_ok=True)

    parts_meta: list[dict[str, Any]] = []
    scene = trimesh.Scene()
    all_mins: list[list[float]] = []
    all_maxs: list[list[float]] = []

    idx = 0
    for mat_key in sorted(material_shapes.keys()):
        raw = material_shapes[mat_key]
        if raw is None:
            continue
        if isinstance(raw, (list, tuple)):
            items = [x for x in raw if x is not None]
            if not items:
                continue
            comp = Compound(children=items)
        else:
            comp = raw

        solids = list(comp.solids()) if hasattr(comp, "solids") else [comp]
        if not solids:
            continue
        idx += 1
        part_name = f"{idx:02d}_{mat_key}"
        step_path = mdir / f"{part_name}.step"
        export_step(comp, str(step_path))

        all_valid = all(bool(s.is_valid()) for s in solids if hasattr(s, "is_valid"))
        bb = comp.bounding_box()
        all_mins.append([float(bb.min.X), float(bb.min.Y), float(bb.min.Z)])
        all_maxs.append([float(bb.max.X), float(bb.max.Y), float(bb.max.Z)])

        rgba = MATERIAL_RGBA.get(mat_key, (180, 188, 196, 255))
        mesh = _tessellate_shape_to_trimesh(comp, rgba, tolerance=tess_tolerance)
        if mesh is not None:
            scene.add_geometry(mesh, node_name=part_name, geom_name=part_name)

        parts_meta.append({
            "name": part_name,
            "part_role": mat_key.lower(),
            "material": mat_key,
            "step_path": str(step_path),
            "solid_count": len(solids),
            "all_valid": all_valid,
        })

    if not parts_meta:
        raise ValueError(f"No valid build123d solids supplied for master_key={master_key}")

    glb_path = mdir / f"{master_key}.glb"
    scene.export(str(glb_path))

    bbox = [
        round(min(m[0] for m in all_mins), 2),
        round(min(m[1] for m in all_mins), 2),
        round(min(m[2] for m in all_mins), 2),
        round(max(m[0] for m in all_maxs), 2),
        round(max(m[1] for m in all_maxs), 2),
        round(max(m[2] for m in all_maxs), 2),
    ]
    manifest = {
        "master_key": master_key,
        "engine": "text-to-cad/build123d",
        "local_bbox_mm": bbox,
        "preview_glb_rel": f"_masters/{master_key}/{master_key}.glb",
        "parts": parts_meta,
    }
    manifest_path = mdir / f"{master_key}_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Check build123d & trimesh availability for exporting text-to-cad masters to Revit."
    )
    parser.add_argument("--check", action="store_true", help="Verify build123d + trimesh imports")
    args = parser.parse_args()
    if args.check:
        info = {}
        for mod in ("build123d", "trimesh", "numpy"):
            try:
                m = __import__(mod)
                info[mod] = getattr(m, "__version__", "ok")
            except Exception as exc:
                info[mod] = f"MISSING: {exc}"
        print(json.dumps(info, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
