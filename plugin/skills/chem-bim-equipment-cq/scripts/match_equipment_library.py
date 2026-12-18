#!/usr/bin/env python3
"""Name- and type-driven matcher against the 91-RFA chemical equipment library.

Completely tag-agnostic: new projects use different equipment tag conventions
(e.g. M20301, DR-101, P-201A, EQ-05), while Chinese equipment names and process
types remain consistent. Matches incoming project equipment schedules by Chinese
equipment name + synonym taxonomy + optional dimensions, and outputs a Gate 2
classification report (reuse / parametric-scale / new-custom-need-confirm).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PLUGIN_ROOT = SCRIPT_DIR.parents[2]


# Canonical equipment families: (family_id, cq_module, key_params, keywords, rfa_name_hints)
TAXONOMY: list[dict] = [
    {
        "family": "离心风机",
        "cq_module": "centrifugal_fan.py",
        "key_params": ["impeller_dia_mm", "outlet_dir", "motor_kw", "base_h_mm"],
        "keywords": ["离心风机", "除尘风机", "尾气风机", "冷却风机", "粉体流风机", "引风机", "鼓风机", "高压风机"],
        "rfa_hints": ["离心风机", "除尘风机", "尾气风机", "冷却风机", "粉体流风机", "C10101", "fan_c"],
    },
    {
        "family": "轴流风机",
        "cq_module": "vessels_and_reactors.py",
        "key_params": ["casing_dia_mm", "length_mm"],
        "keywords": ["轴流风机", "防爆轴流风机", "排风机", "屋顶风机", "BT35", "T35"],
        "rfa_hints": ["轴流风机", "fan_axial"],
    },
    {
        "family": "布袋除尘器",
        "cq_module": "hoppers_and_dust.py",
        "key_params": ["bag_rooms", "length_mm", "width_mm", "height_mm", "ladder_side", "has_screw"],
        "keywords": ["布袋除尘器", "脉冲除尘器", "袋式除尘器", "除尘器", "收尘器", "KHHM", "LCPM", "DMC"],
        "rfa_hints": ["布袋除尘器", "dust_"],
    },
    {
        "family": "洗涤塔",
        "cq_module": "vessels_and_reactors.py",
        "key_params": ["dia_mm", "height_mm", "stack_h_mm", "platform_zs"],
        "keywords": ["洗涤塔", "尾气洗涤塔", "喷淋塔", "吸收塔", "玻璃钢洗涤塔", "FRP塔"],
        "rfa_hints": ["洗涤塔", "scrubber_"],
    },
    {
        "family": "熔融槽/混合槽/反应釜",
        "cq_module": "vessels_and_reactors.py",
        "key_params": ["dia_mm", "height_mm", "agitator_kw", "jacketed"],
        "keywords": ["熔融槽", "尿素熔融槽", "一混槽", "二混槽", "混合槽", "反应槽", "反应釜", "搅拌槽", "差压熔融槽"],
        "rfa_hints": ["熔融槽", "一混槽", "二混槽", "reactor_"],
    },
    {
        "family": "储罐/缓冲罐/分汽缸/分离器",
        "cq_module": "vessels_and_reactors.py",
        "key_params": ["dia_mm", "height_mm", "orientation", "leg_h_mm"],
        "keywords": ["蒸汽分汽缸", "分汽缸", "汽水分离器", "仪表空气储罐", "空气储罐", "缓冲罐", "冷凝液罐", "高位水箱", "水箱", "储罐", "贮槽"],
        "rfa_hints": ["分汽缸", "汽水分离器", "储罐", "冷凝液罐", "高位水箱", "vessel_"],
    },
    {
        "family": "加药/包裹油/添加剂装置",
        "cq_module": "vessels_and_reactors.py",
        "key_params": ["tank_dia_mm", "skid_w_mm", "skid_l_mm"],
        "keywords": ["包裹油装置", "防结块剂", "聚谷氨酸添加", "添加剂系统", "加药装置", "配药装置", "涂膜油罐"],
        "rfa_hints": ["包裹油", "聚谷氨酸", "dosing_"],
    },
    {
        "family": "冷却滚筒/转筒冷却机",
        "cq_module": "rotary_and_process.py",
        "key_params": ["dia_mm", "length_mm", "slope_deg", "tire_fracs", "gear_frac"],
        "keywords": ["冷却滚筒", "冷却机", "转筒冷却机", "滚筒冷却机", "烘干机", "转筒干燥机"],
        "rfa_hints": ["冷却滚筒", "drum_m10116_cooler"],
    },
    {
        "family": "包膜机/滚筒包膜机",
        "cq_module": "rotary_and_process.py",
        "key_params": ["dia_mm", "length_mm", "tire_fracs", "gear_frac"],
        "keywords": ["包膜机", "滚筒包膜机", "包裹滚筒", "扑粉包膜机", "涂膜机"],
        "rfa_hints": ["包膜机", "drum_m10120_coater"],
    },
    {
        "family": "滚筒筛",
        "cq_module": "rotary_and_process.py",
        "key_params": ["dia_mm", "length_mm", "outlet_count"],
        "keywords": ["滚筒筛", "回转筛", "转筒筛", "粗料筛", "中料筛"],
        "rfa_hints": ["滚筒筛", "trommel_"],
    },
    {
        "family": "高频振网筛/振动筛",
        "cq_module": "rotary_and_process.py",
        "key_params": ["width_mm", "length_mm", "high_end_yaw_deg"],
        "keywords": ["振网筛", "高频振网筛", "高频筛", "振动筛", "原料振网筛", "直线筛"],
        "rfa_hints": ["振网筛", "screen_vib"],
    },
    {
        "family": "成品筛/平面回转筛",
        "cq_module": "rotary_and_process.py",
        "key_params": ["width_mm", "length_mm", "decks"],
        "keywords": ["成品筛", "平面回转筛", "摇摆筛", "分级筛", "回转分级筛"],
        "rfa_hints": ["成品筛", "screen_gyratory"],
    },
    {
        "family": "粉体流冷却器/流化床冷却器",
        "cq_module": "rotary_and_process.py",
        "key_params": ["width_mm", "depth_mm", "height_mm"],
        "keywords": ["粉体流冷却器", "流化床冷却器", "板式冷却器", "立式冷却器"],
        "rfa_hints": ["粉体流冷却器", "cooler_bulk"],
    },
    {
        "family": "蒸发式冷凝器/冷却塔",
        "cq_module": "rotary_and_process.py",
        "key_params": ["width_mm", "depth_mm", "height_mm"],
        "keywords": ["蒸发冷", "蒸发式冷凝器", "闭式冷却塔", "冷却塔"],
        "rfa_hints": ["蒸发冷", "cooler_evap"],
    },
    {
        "family": "齿辊破碎机",
        "cq_module": "rotary_and_process.py",
        "key_params": ["width_mm", "depth_mm", "hopper_top_grating"],
        "keywords": ["齿辊破碎机", "双齿辊破碎机", "对辊破碎机", "对辊机", "块状破碎机"],
        "rfa_hints": ["齿辊破碎机", "crusher_twin_roll"],
    },
    {
        "family": "立式笼破/原料破碎机",
        "cq_module": "rotary_and_process.py",
        "key_params": ["dia_mm", "height_mm"],
        "keywords": ["立破", "立式笼破", "笼式破碎机", "原料破碎机", "链式破碎机", "立式破碎机", "反击破"],
        "rfa_hints": ["原料破碎机", "crusher_vertical_cage"],
    },
    {
        "family": "除铁器",
        "cq_module": "rotary_and_process.py",
        "key_params": ["width_mm", "height_mm"],
        "keywords": ["除铁器", "管道除铁器", "永磁除铁器", "电磁除铁器", "磁选机"],
        "rfa_hints": ["除铁器", "separator_inline"],
    },
    {
        "family": "乳化机",
        "cq_module": "rotary_and_process.py",
        "key_params": ["skid_l_mm", "skid_w_mm", "support_frame_h_mm"],
        "keywords": ["乳化机", "高剪切乳化机", "均质乳化机", "胶体磨"],
        "rfa_hints": ["乳化机", "emulsifier_skid"],
    },
    {
        "family": "斗式提升机",
        "cq_module": "handling_and_special.py",
        "key_params": ["center_height_mm", "casing_w_mm", "casing_d_mm", "yaw_deg", "same_side_io"],
        "keywords": ["斗式提升机", "斗提机", "高塔斗提", "原料提升机", "成品斗提", "返料斗提", "提升机", "TGD", "TH", "TD", "NE"],
        "rfa_hints": ["提升机", "斗提机", "elev_"],
    },
    {
        "family": "刮板输送机",
        "cq_module": "handling_and_special.py",
        "key_params": ["length_mm", "width_mm", "yaw_deg", "head_cantilever_mm"],
        "keywords": ["刮板输送机", "刮板机", "混合刮板", "塔上刮板", "返料刮板", "埋刮板", "FU输送机"],
        "rfa_hints": ["刮板", "conv_l10109", "conv_l10110", "conv_l10111", "conv_l10118", "conv_l10119", "conv_l10125", "conv_l10126", "conv_l10128"],
    },
    {
        "family": "皮带输送机",
        "cq_module": "handling_and_special.py",
        "key_params": ["length_mm", "belt_w_mm", "incline_deg", "yaw_deg"],
        "keywords": ["皮带输送机", "带式输送机", "出料皮带", "成品皮带", "大倾角皮带", "皮带机"],
        "rfa_hints": ["皮带", "conv_l10120", "conv_l10129"],
    },
    {
        "family": "螺旋输送机",
        "cq_module": "handling_and_special.py",
        "key_params": ["length_mm", "dia_mm", "yaw_deg"],
        "keywords": ["螺旋输送机", "螺旋给料机", "扑粉螺旋", "无轴螺旋", "绞龙", "螺旋", "WLS", "LS", "GX"],
        "rfa_hints": ["螺旋", "screw_"],
    },
    {
        "family": "喂料机",
        "cq_module": "handling_and_special.py",
        "key_params": ["length_mm", "width_mm"],
        "keywords": ["喂料机", "快速喂料机", "振动给料机", "星型卸料器", "叶轮给料机"],
        "rfa_hints": ["喂料机", "feeder_"],
    },
    {
        "family": "计量秤/皮带秤/失重秤",
        "cq_module": "handling_and_special.py",
        "key_params": ["length_mm", "width_mm", "mirror_x", "platform_mode"],
        "keywords": ["双带计量秤", "计量秤", "定量给料机", "计量皮带", "皮带秤", "失重秤", "微量元素失重秤", "扑粉失重秤", "失重式"],
        "rfa_hints": ["计量秤", "失重秤", "计量皮带", "weigh_", "liw_"],
    },
    {
        "family": "料仓/投料斗",
        "cq_module": "hoppers_and_dust.py",
        "key_params": ["top_w_mm", "top_d_mm", "height_mm", "top_grating"],
        "keywords": ["投料仓", "投料斗", "下料斗", "原料仓", "成品料仓", "成品仓", "返料料仓", "返料仓", "缓冲仓", "料仓"],
        "rfa_hints": ["投料仓", "成品料仓", "返料料仓", "hopper_"],
    },
    {
        "family": "离心泵/水泵",
        "cq_module": "handling_and_special.py",
        "key_params": ["motor_kw", "suction_dn", "discharge_dn"],
        "keywords": ["洗涤泵", "冷凝水泵", "离心泵", "化工泵", "循环泵", "清水泵", "料浆泵", "水泵"],
        "rfa_hints": ["洗涤泵", "冷凝水泵", "pump_"],
    },
    {
        "family": "起重/葫芦/卷扬/行车",
        "cq_module": "bridge_crane.py / handling_and_special.py",
        "key_params": ["tonnage", "span_mm", "lift_h_mm"],
        "keywords": ["电动葫芦", "单轨葫芦", "卷扬机", "桥式起重机", "单梁行车", "双梁行车", "航车", "行车"],
        "rfa_hints": ["电动葫芦", "卷扬机", "起重机", "hoist_", "winch_", "bridge_crane"],
    },
    {
        "family": "造粒机/双层刮料机/电梯/包装机",
        "cq_module": "rotary_and_process.py / handling_and_special.py",
        "key_params": ["dia_mm", "height_mm", "spec"],
        "keywords": ["造粒机", "造粒喷头", "双层刮料机", "刮料机", "电梯", "货梯", "自动包装机", "包装秤", "伺服秤"],
        "rfa_hints": ["造粒机", "双层刮料机", "电梯", "包装机", "granulator_", "scraper_", "passenger_elev", "packaging_"],
    },
]


def _load_platform_config() -> dict:
    cfg_file = PLUGIN_ROOT / "platform_root.json"
    if cfg_file.exists():
        try:
            return json.loads(cfg_file.read_text(encoding="utf-8"))
        except Exception:
            pass
    repo_root = Path(os.environ.get("BIM_AI_PLATFORM_ROOT") or PLUGIN_ROOT.parent)
    return {
        "repo_root": str(repo_root),
        "rfa_library": str(repo_root / "rfa-library"),
    }


def _scan_rfa_library(rfa_dir: Path) -> list[dict]:
    items = []
    if not rfa_dir.is_dir():
        return items
    for p in sorted(rfa_dir.rglob("*.rfa")):
        if re.search(r"\.\d{4}\.rfa$", p.name):
            continue
        rel = p.relative_to(rfa_dir).as_posix()
        items.append({"rel_path": rel, "name": p.stem, "category": p.parent.name})
    return items


def _normalize(s: str) -> str:
    return re.sub(r"[\s#＃\-_()（）\[\]【】/\\,，。:：]+", "", s).lower()


def _extract_dim_tokens(spec: str) -> list[str]:
    return re.findall(r"[øφΦ]?\d+(?:\.\d+)?(?:\s*[×xX*]\s*\d+(?:\.\d+)?)*(?:\s*(?:mm|m|kw|t|m3|m³))?", spec, re.I)


def match_single_equipment(
    tag: str,
    name: str,
    spec: str,
    rfa_items: list[dict],
) -> dict:
    query_raw = f"{name} {spec}".strip()
    query_norm = _normalize(query_raw)
    name_norm = _normalize(name)

    # 1. Score taxonomy families by longest/most specific keyword match
    best_fam = None
    best_fam_score = 0
    matched_kw = ""
    for fam in TAXONOMY:
        score = 0
        hit_kw = ""
        for kw in fam["keywords"]:
            kw_n = _normalize(kw)
            if kw_n and kw_n in query_norm:
                w = len(kw_n) * (3 if kw_n in name_norm else 1)
                if w > score:
                    score = w
                    hit_kw = kw
        if score > best_fam_score:
            best_fam_score = score
            best_fam = fam
            matched_kw = hit_kw

    # 2. Rank individual RFA candidates purely by Chinese name & family hints (ignoring tag number!)
    scored_rfas: list[tuple[int, dict]] = []
    for item in rfa_items:
        rname = item["name"]
        rn = _normalize(rname)
        s = 0
        # Direct Chinese substring overlap with equipment name (strip leading tag prefix from RFA filename)
        parts = rname.split("_")
        rfa_cn_parts = [pt for pt in parts[1:] if re.search(r"[\u4e00-\u9fff]", pt)]
        for cn in rfa_cn_parts:
            cn_clean = re.sub(r"^\d+#", "", cn)
            cn_n = _normalize(cn_clean)
            if cn_n and len(cn_n) >= 2:
                if cn_n in name_norm or name_norm in cn_n:
                    s += len(cn_n) * 6
                else:
                    # 2-gram Chinese overlap
                    overlap = sum(1 for i in range(len(cn_n) - 1) if cn_n[i : i + 2] in name_norm)
                    s += overlap * 2
        if best_fam:
            for hint in best_fam["rfa_hints"]:
                hn = _normalize(hint)
                if hn and hn in rn:
                    s += 12
        # Bonus if key dimension number appears in RFA name (e.g. 28m, 2900, 7450, 9450)
        for num in re.findall(r"\d{3,4}|\d+m", spec.lower()):
            if num in rname.lower():
                s += 5
        if s > 0:
            scored_rfas.append((s, item))

    scored_rfas.sort(key=lambda x: (-x[0], x[1]["rel_path"]))
    top_rfas = [x[1]["rel_path"] for x in scored_rfas[:3]]

    dims = _extract_dim_tokens(spec)
    if best_fam and top_rfas:
        bucket = "reuse_rfa_or_text_to_cad_resize"
        action = (
            f"命中族库类别【{best_fam['family']}】（关键词: {matched_kw}）。"
            f"核对新项目规格({spec or '见详图'})：尺寸一致直接加载复用 RFA；若尺寸不同，参照 `{best_fam['cq_module']}` 的参数清单 {best_fam['key_params']} 使用 text-to-cad (`build123d` + `export_b123d_to_master.py`) 现建新尺寸 BRep 并入库。"
        )
    elif best_fam:
        bucket = "text_to_cad_from_vendor_dwg"
        action = f"命中同类设备类型（参考蓝本 `{best_fam['cq_module']}`），使用 text-to-cad (`build123d` + `cad` CLI) 按新项目厂家详图新建并通过 export_b123d_to_master.py 导出。"
    else:
        bucket = "new_custom_text_to_cad"
        action = "91 族库暂无同类原型：向用户确认厂家详图或参考外观后，使用 text-to-cad (`build123d` + OCCT / `cad` CLI) 建模并经 export_b123d_to_master.py 接入 Revit 与 91 族库。"

    return {
        "new_tag": tag,
        "name": name,
        "spec": spec,
        "detected_dims": dims,
        "bucket": bucket,
        "matched_family": best_fam["family"] if best_fam else None,
        "matched_keyword": matched_kw or None,
        "cq_module": best_fam["cq_module"] if best_fam else None,
        "recommended_rfas": top_rfas,
        "action": action,
    }


def _load_schedule(path: Path) -> list[dict]:
    if path.suffix.lower() == ".json":
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        rows = raw.get("equipment", raw) if isinstance(raw, dict) else raw
        out = []
        for r in rows:
            out.append({
                "tag": str(r.get("tag") or r.get("code") or r.get("位号") or ""),
                "name": str(r.get("name") or r.get("设备名称") or ""),
                "spec": str(r.get("spec") or r.get("规格") or r.get("型号") or ""),
            })
        return out
    if path.suffix.lower() == ".csv":
        out = []
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                out.append({
                    "tag": str(r.get("tag") or r.get("code") or r.get("位号") or r.get("设备位号") or ""),
                    "name": str(r.get("name") or r.get("设备名称") or r.get("名称") or ""),
                    "spec": str(r.get("spec") or r.get("规格") or r.get("型号规格") or ""),
                })
        return out
    raise ValueError(f"Unsupported schedule format: {path.suffix} (use .json or .csv)")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Match ANY new project's equipment list against 91-RFA library by Chinese name/type (tag-agnostic)."
    )
    parser.add_argument("--schedule", type=Path, default=None, help="Project equipment schedule (.json or .csv)")
    parser.add_argument("--names", default=None, help="Quick comma-separated test list, e.g. 'DR-01:冷却机:Ø2.4x24m,P-201:洗涤泵'")
    parser.add_argument("--rfa-dir", type=Path, default=None, help="Override rfa-library directory")
    parser.add_argument("--out", type=Path, default=None, help="Optional JSON report output path")
    args = parser.parse_args()

    cfg = _load_platform_config()
    rfa_dir = (args.rfa_dir or Path(cfg.get("rfa_library") or (PLUGIN_ROOT.parent / "rfa-library"))).resolve()
    rfa_items = _scan_rfa_library(rfa_dir)

    entries: list[dict] = []
    if args.schedule:
        entries.extend(_load_schedule(args.schedule.resolve()))
    if args.names:
        for chunk in re.split(r"[,，;；]+", args.names):
            chunk = chunk.strip()
            if not chunk:
                continue
            parts = chunk.split(":")
            if len(parts) == 1:
                entries.append({"tag": "", "name": parts[0].strip(), "spec": ""})
            elif len(parts) == 2:
                entries.append({"tag": parts[0].strip(), "name": parts[1].strip(), "spec": ""})
            else:
                entries.append({"tag": parts[0].strip(), "name": parts[1].strip(), "spec": ":".join(parts[2:]).strip()})

    if not entries:
        parser.error("Provide --schedule <file.json|csv> or --names '<tag:name:spec,...>'")

    results = [match_single_equipment(e["tag"], e["name"], e["spec"], rfa_items) for e in entries]
    counts = {
        "reuse_rfa_or_text_to_cad_resize": sum(1 for r in results if r["bucket"] == "reuse_rfa_or_text_to_cad_resize"),
        "text_to_cad_from_vendor_dwg": sum(1 for r in results if r["bucket"] == "text_to_cad_from_vendor_dwg"),
        "new_custom_text_to_cad": sum(1 for r in results if r["bucket"] == "new_custom_text_to_cad"),
    }
    report = {
        "rfa_library_dir": str(rfa_dir),
        "rfa_library_total": len(rfa_items),
        "input_equipment_count": len(results),
        "gate2_summary": counts,
        "items": results,
    }
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
