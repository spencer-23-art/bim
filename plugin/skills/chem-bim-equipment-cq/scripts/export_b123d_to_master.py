#!/usr/bin/env python3
"""Adapter: export a build123d / text-to-cad multi-material assembly into the
bim-ai-studio `_masters/<master_key>/` protocol (`01_<MAT>.step` + `<master_key>.glb`
+ `<master_key>_manifest.json`), ready for Revit 2027 `/apply_batch`, 150mm clash audit,
and `export_rfa_batch.py`.

Zero external dependencies beyond build123d itself (uses native OCCT export_step & colored export_gltf).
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


def export_build123d_master(
    master_key: str,
    material_shapes: dict[str, Any],
    out_dir: Path | str,
    *,
    tess_tolerance: float = 0.8,
) -> dict[str, Any]:
    """Export build123d shapes grouped by material key to STEP + colored GLB + manifest JSON."""
    from build123d import Color, Compound, export_gltf, export_step  # type: ignore

    out_root = Path(out_dir).resolve()
    mdir = out_root / master_key
    mdir.mkdir(parents=True, exist_ok=True)

    parts_meta: list[dict[str, Any]] = []
    colored_groups: list[Any] = []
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

        rgba = MATERIAL_RGBA.get(mat_key, (180, 188, 196, 255))
        comp.label = part_name
        comp.color = Color(rgba[0] / 255.0, rgba[1] / 255.0, rgba[2] / 255.0, rgba[3] / 255.0)
        export_step(comp, str(step_path))
        colored_groups.append(comp)

        def _is_valid(solid: Any) -> bool:
            v = getattr(solid, "is_valid", True)
            return bool(v() if callable(v) else v)

        all_valid = all(_is_valid(s) for s in solids)
        bb = comp.bounding_box()
        all_mins.append([float(bb.min.X), float(bb.min.Y), float(bb.min.Z)])
        all_maxs.append([float(bb.max.X), float(bb.max.Y), float(bb.max.Z)])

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

    assembly = Compound(label=master_key, children=colored_groups)
    glb_path = mdir / f"{master_key}.glb"
    export_gltf(assembly, str(glb_path), binary=True, linear_deflection=tess_tolerance, angular_deflection=0.15)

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
        description="Check build123d availability for exporting text-to-cad masters to Revit."
    )
    parser.add_argument("--check", action="store_true", help="Verify build123d import")
    args = parser.parse_args()
    if args.check:
        info = {}
        for mod in ("build123d",):
            try:
                m = __import__(mod)
                info[mod] = getattr(m, "__version__", "ok")
            except Exception as exc:
                info[mod] = f"MISSING: {exc}"
        print(json.dumps(info, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
