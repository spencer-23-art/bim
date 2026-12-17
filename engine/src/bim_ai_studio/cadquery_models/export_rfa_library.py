"""Export all CadQuery chemical-equipment masters as reusable native Revit 2027 `.rfa` families.

Usage:
  python -m bim_ai_studio.cadquery_models.export_rfa_library [--dry-run] [--only key1,key2]
"""

from __future__ import annotations

import argparse
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

_ENV_RFA_LIB = os.environ.get("BIM_AI_RFA_LIB")
_ENV_OUT_DIR = os.environ.get("BIM_AI_OUTPUT_DIR")
_REPO_DEFAULT_RFA = Path(__file__).resolve().parents[4] / "rfa-library"
DEFAULT_LIBRARY_ROOT = Path(_ENV_RFA_LIB) if _ENV_RFA_LIB else (_REPO_DEFAULT_RFA if _REPO_DEFAULT_RFA.exists() else (Path.cwd() / "rfa-library"))
_BASE_OUT = Path(_ENV_OUT_DIR) if _ENV_OUT_DIR else (Path.cwd() / "output" / "master")
DEFAULT_STRUCTURAL_JSON = _BASE_OUT / "master_v1.structural.json"
DEFAULT_MASTER_DIR = _BASE_OUT / "cadquery_parts" / "_masters"
DEFAULT_C10101_MANIFEST = _BASE_OUT / "cadquery_parts" / "C10101" / "C10101_manifest.json"

EXTRA_STANDALONE_MASTERS: dict[str, dict[str, str]] = {
    "bridge_crane_30t_28m": {
        "rep_code": "CRANE_30T_28M",
        "cn_name": "电动单梁桥式起重机",
        "spec": "LD 30t 跨度28m 桥式起重机",
        "zone": "plant",
    },
}


def classify_master_category(master_key: str) -> str:
    if master_key == "C10101" or master_key.startswith("fan_"):
        return "01_风机设备"
    if master_key.startswith("dust_"):
        return "02_除尘设备"
    if master_key.startswith(("vessel_", "scrubber_", "reactor_", "dosing_")):
        return "03_容器反应洗涤"
    if master_key.startswith(("drum_", "trommel_", "screen_", "cooler_")):
        return "04_滚筒筛分冷却"
    if master_key.startswith(("crusher_", "emulsifier_", "separator_")):
        return "05_破碎除铁乳化"
    if master_key.startswith("elev_"):
        return "06_斗式提升机"
    if master_key.startswith(("conv_", "screw_", "feeder_")):
        return "07_刮板皮带螺旋输送机"
    if master_key.startswith(("weigh_", "liw_")):
        return "08_计量秤与失重秤"
    if master_key.startswith("hopper_"):
        return "09_料仓与料斗"
    if master_key.startswith(("pipe_shoe_", "gy10117_")):
        return "11_工艺特殊管件与管托"
    if master_key.startswith(("plant_", "tower_logo_")):
        return "12_厂房配套构件与标识"
    if master_key.startswith("chute_"):
        return "13_工艺自制溜槽与铁皮斗"
    return "10_泵起重包装及专用设备"


def sanitize_filename(raw: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", raw.strip())
    return cleaned.strip("_") or "Equip"


def build_export_items(
    out_dir: Path,
    master_dir: Path = DEFAULT_MASTER_DIR,
    structural_path: Path = DEFAULT_STRUCTURAL_JSON,
    c10101_manifest_path: Path = DEFAULT_C10101_MANIFEST,
    only_keys: set[str] | None = None,
) -> list[dict[str, Any]]:
    manifest = json.loads((master_dir / "catalog_manifest.json").read_text(encoding="utf-8"))
    masters: dict[str, Any] = manifest["masters"]
    placements: list[dict[str, Any]] = manifest["placements"]

    eq_meta: dict[str, dict[str, Any]] = {}
    extra_eq_masters: dict[str, list[str]] = defaultdict(list)
    if structural_path.exists():
        raw_struct = json.loads(structural_path.read_text(encoding="utf-8"))
        for eq in raw_struct.get("equipments", []):
            eq_meta[eq["code"]] = eq
            for bp in eq.get("brep_parts") or []:
                sp = Path(str(bp.get("step_path") or ""))
                if "_masters" in sp.parts:
                    idx = sp.parts.index("_masters")
                    if idx + 1 < len(sp.parts):
                        mkey_part = sp.parts[idx + 1]
                        if eq["code"] not in extra_eq_masters[mkey_part]:
                            extra_eq_masters[mkey_part].append(eq["code"])

    codes_by_master: dict[str, list[str]] = defaultdict(list)
    for pl in placements:
        codes_by_master[pl["master_key"]].append(pl["code"])

    for mkey_part, eq_codes in extra_eq_masters.items():
        if mkey_part not in masters:
            mf_path = master_dir / mkey_part / f"{mkey_part}_manifest.json"
            if mf_path.exists():
                masters[mkey_part] = json.loads(mf_path.read_text(encoding="utf-8"))
                for c in eq_codes:
                    if c not in codes_by_master[mkey_part]:
                        codes_by_master[mkey_part].append(c)

    for mkey_extra in EXTRA_STANDALONE_MASTERS:
        if mkey_extra not in masters:
            mf_path = master_dir / mkey_extra / f"{mkey_extra}_manifest.json"
            if mf_path.exists():
                masters[mkey_extra] = json.loads(mf_path.read_text(encoding="utf-8"))

    items: list[dict[str, Any]] = []
    seen_paths: set[Path] = set()

    # 1. Pilot C10101 Centrifugal Fan (translated to local (0, 0, 0) center)
    if c10101_manifest_path.exists() and (not only_keys or "C10101" in only_keys):
        c101 = json.loads(c10101_manifest_path.read_text(encoding="utf-8"))
        cat = classify_master_category("C10101")
        fname = sanitize_filename(f"C10101_{c101.get('name', '投料除尘风机')}_C10101") + ".rfa"
        out_path = (out_dir / cat / fname).resolve()
        seen_paths.add(out_path)
        brep_parts = [
            {"step_path": str(Path(p["step_path"]).resolve()), "material": p["material"], "part_role": p.get("part_role", "body")}
            for p in c101.get("parts", [])
        ]
        c101_conn_manifest = c10101_manifest_path.parent / "C10101_connectors" / "C10101_connectors_manifest.json"
        if c101_conn_manifest.exists():
            conn_data = json.loads(c101_conn_manifest.read_text(encoding="utf-8"))
            for p in conn_data.get("parts", []):
                brep_parts.append({"step_path": str(Path(p["step_path"]).resolve()), "material": p["material"], "part_role": "gy10117_connector"})
        missing = [bp["step_path"] for bp in brep_parts if not Path(bp["step_path"]).exists()]
        if missing:
            raise FileNotFoundError(f"C10101 missing STEP files: {missing}")
        items.append({
            "master_key": "C10101",
            "family_name": out_path.stem,
            "type_name": c101.get("model_no") or "7-41-11D",
            "output_rfa_path": str(out_path),
            "category_group": cat,
            "model_no": c101.get("model_no") or "7-41-11D",
            "description": c101.get("spec_text") or c101.get("name", ""),
            "manufacturer": "BIM AI Studio CadQuery化工设备库",
            "translate_mm": {"x_mm": -44700.0, "y_mm": -27875.0, "z_mm": 0.0},
            "brep_parts": brep_parts,
            "instance_codes": ["C10101"],
        })

    # 2. All reusable archetypes from catalog_manifest.json
    for mkey in sorted(masters.keys()):
        if only_keys and mkey not in only_keys:
            continue
        m = masters[mkey]
        codes = sorted(set(codes_by_master.get(mkey, [])))
        extra_meta = EXTRA_STANDALONE_MASTERS.get(mkey, {})
        rep_code = codes[0] if codes else extra_meta.get("rep_code") or mkey.upper()
        meta = eq_meta.get(rep_code, {})
        cn_name = meta.get("name") or extra_meta.get("cn_name") or mkey
        spec = meta.get("spec") or meta.get("equipment_type") or extra_meta.get("spec") or ""
        zones = sorted({eq_meta[c].get("zone", "") for c in codes if c in eq_meta and eq_meta[c].get("zone")})
        if not zones and extra_meta.get("zone"):
            zones = [extra_meta["zone"]]

        cat = classify_master_category(mkey)
        fname = sanitize_filename(f"{rep_code}_{cn_name}_{mkey}") + ".rfa"
        out_path = (out_dir / cat / fname).resolve()
        if out_path in seen_paths:
            raise ValueError(f"Duplicate output .rfa path: {out_path}")
        seen_paths.add(out_path)

        brep_parts = [
            {"step_path": str(Path(p["step_path"]).resolve()), "material": p["material"], "part_role": p.get("part_role", "body")}
            for p in m.get("parts", [])
        ]
        missing = [bp["step_path"] for bp in brep_parts if not Path(bp["step_path"]).exists()]
        if missing:
            raise FileNotFoundError(f"{mkey} missing STEP files: {missing}")

        desc_parts = [p for p in (cn_name, spec, f"适用位号: {','.join(codes)}" if codes else "", f"区域: {','.join(zones)}" if zones else "") if p]
        items.append({
            "master_key": mkey,
            "family_name": out_path.stem,
            "type_name": sanitize_filename(rep_code) if len(codes) == 1 else "标准型",
            "output_rfa_path": str(out_path),
            "category_group": cat,
            "model_no": spec[:80] if spec else mkey,
            "description": " | ".join(desc_parts),
            "manufacturer": "BIM AI Studio CadQuery化工设备库",
            "translate_mm": None,
            "brep_parts": brep_parts,
            "instance_codes": codes,
        })

    return items


def write_library_index(out_dir: Path, items: list[dict[str, Any]], responses: list[dict[str, Any]] | None = None) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    res_map: dict[str, dict[str, Any]] = {}
    for resp in (responses or []):
        for r in resp.get("results", []):
            res_map[r["master_key"]] = r

    index_payload = []
    md_lines = [
        "# 云天化化工设备 Revit 2027 标准族库（`.rfa`）",
        "",
        f"- **族总数**：{len(items)} 套可复用机械设备主族（Mechanical Equipment）",
        "- **几何来源**：CadQuery OpenCASCADE BRep 实体分色导入（`FreeFormElement` + `BimAI_Mat_*` 标准工业材质）",
        "- **原点约定**：每套设备局部原点 `(0, 0, 0)` 对齐安装地坪/支座基准面，可在任何 Revit 项目中直接载入摆放",
        "",
        "| 分类 | 族文件名 | 代表位号 | 包含位号数 | 规格描述 | 实体数 | 文件大小 | 状态 |",
        "| :--- | :--- | :--- | :---: | :--- | :---: | :---: | :---: |",
    ]
    for it in items:
        mk = it["master_key"]
        r = res_map.get(mk, {})
        solids = r.get("solid_count", "-")
        sz_kb = f"{r['file_size_bytes'] / 1024:.0f} KB" if r.get("file_size_bytes") else "-"
        status = r.get("status", "planned")
        fname = Path(it["output_rfa_path"]).name
        codes = it.get("instance_codes", [])
        md_lines.append(
            f"| {it['category_group']} | `{fname}` | {codes[0] if codes else mk} | {len(codes)} | {it.get('model_no', '')} | {solids} | {sz_kb} | {status} |"
        )
        index_payload.append({
            "master_key": mk,
            "category_group": it["category_group"],
            "output_rfa_path": it["output_rfa_path"],
            "instance_codes": codes,
            "model_no": it["model_no"],
            "description": it["description"],
            "export_result": r,
        })

    (out_dir / "族库清单.json").write_text(json.dumps(index_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "族库清单_INDEX.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")


def export_via_revit(
    items: list[dict[str, Any]],
    *,
    base_url: str = "http://127.0.0.1:48890",
    seed_rfa_path: str | None = None,
    overwrite: bool = True,
    batch_size: int = 8,
) -> list[dict[str, Any]]:
    import httpx

    all_resps: list[dict[str, Any]] = []
    with httpx.Client(trust_env=False, timeout=600.0) as client:
        for i in range(0, len(items), batch_size):
            chunk = [
                {k: v for k, v in it.items() if k != "instance_codes"}
                for it in items[i : i + batch_size]
            ]
            payload = {
                "seed_rfa_path": seed_rfa_path,
                "overwrite": overwrite,
                "items": chunk,
            }
            r = client.post(f"{base_url.rstrip('/')}/export_families", json=payload)
            r.raise_for_status()
            resp = r.json()
            all_resps.append(resp)
            print(
                json.dumps(
                    {
                        "batch": i // batch_size + 1,
                        "exported": resp.get("exported_count"),
                        "failed": resp.get("failed_count"),
                    },
                    ensure_ascii=False,
                )
            )
    return all_resps


def cleanup_backup_rfas(out_dir: Path) -> list[Path]:
    removed: list[Path] = []
    if not out_dir.exists():
        return removed
    for p in sorted(out_dir.rglob("*.rfa")):
        if re.search(r"\.\d{4}\.rfa$", p.name, re.IGNORECASE):
            p.unlink(missing_ok=True)
            removed.append(p)
    return removed


def main() -> None:
    parser = argparse.ArgumentParser(description="Batch-export CadQuery equipment masters to Revit 2027 .rfa library")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_LIBRARY_ROOT)
    parser.add_argument("--seed-rfa", type=str, default=None)
    parser.add_argument("--base-url", type=str, default="http://127.0.0.1:48890")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--only", type=str, default="", help="Comma-separated master_keys filter")
    parser.add_argument("--no-overwrite", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    only = {k.strip() for k in args.only.split(",") if k.strip()} or None
    items = build_export_items(args.out_dir, only_keys=only)
    if args.dry_run:
        cat_counts: dict[str, int] = defaultdict(int)
        for it in items:
            cat_counts[it["category_group"]] += 1
        print(json.dumps({"total_families": len(items), "categories": dict(sorted(cat_counts.items()))}, ensure_ascii=False, indent=2))
        return

    resps = export_via_revit(
        items,
        base_url=args.base_url,
        seed_rfa_path=args.seed_rfa,
        overwrite=not args.no_overwrite,
        batch_size=args.batch_size,
    )
    write_library_index(args.out_dir, items, resps)
    removed = cleanup_backup_rfas(args.out_dir)
    total_exp = sum(r.get("exported_count", 0) for r in resps)
    total_fail = sum(r.get("failed_count", 0) for r in resps)
    print(
        json.dumps(
            {
                "total_exported": total_exp,
                "total_failed": total_fail,
                "cleaned_backups": len(removed),
                "library_root": str(args.out_dir),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
