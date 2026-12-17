from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from bim_ai_studio.cad.converter import convert_dwg_to_dxf
from bim_ai_studio.cad.dxf_parser import parse_dxf
from bim_ai_studio.cad.sheet_splitter import split_sheets
from bim_ai_studio.config import StudioConfig
from bim_ai_studio.geometry.detail_extractor import extract_footing_schedule_from_dxf
from bim_ai_studio.geometry.foundation_detector import detect_foundations
from bim_ai_studio.geometry.grid_detector import detect_grids
from bim_ai_studio.geometry.level_extractor import load_levels_file
from bim_ai_studio.geometry.model_builder import extract_structural_project_model
from bim_ai_studio.pipeline.nwd_tiein import add_solid_transfer_chutes, attach_zero_gap_nwd_tieins
from bim_ai_studio.pipeline.process_equipment import build_yuntianhua_process_equipment
from bim_ai_studio.schema.models import (
    BeamElement,
    ColumnElement,
    EquipmentBrepPart,
    EquipmentElement,
    EquipmentPrimitive,
    FoundationElement,
    LevelElement,
    Point2D,
    Point3D,
    RailingElement,
    SectionSpec,
    SlabElement,
    SourceRef,
    StairFlightElement,
    StructuralProjectModel,
    WallElement,
    WallOpening,
    make_business_id,
)
from bim_ai_studio.verification.cross_sheet import cross_check_structural_models


PLANT_DWG_NAME = (
    "8.14青海云天化国际化肥有限公司年产30万吨高塔复合肥项目-生产车间厂房结构施工图（调整厂房局部高度）(1).dwg"
)
PIT_DWG_NAME = (
    "塔下厂房-投料地坑-线上二次图审 -20260821--改无面层-地坑埋件及钢平台-补筛子及管洞-增加失重称-及V10116钢平台.dwg"
)
EQUIP_DWG_NAME = "云天化-地坑顶增加除尘基础、厂房内部增加设备基础9.10(1).dwg"

TOWER_CENTER = (49695.0, 48500.0)
TOWER_STAIR_BOX = (43820.0, 29575.0, 55570.0, 38500.0)
DEDUSTING_SILOS = [
    {"code": "CC1", "cx_mm": 87375.4, "cy_mm": 62843.4, "r_outer_mm": 4620.0, "r_inner_mm": 4220.0},
    {"code": "CC2", "cx_mm": 105394.5, "cy_mm": 62843.4, "r_outer_mm": 4600.0, "r_inner_mm": 4200.0},
]

# 9 louver & ground-door openings per tier verified from TA S06/S08/S09 (2x 2400 + 7x 3400)
TOWER_LOUVER_OPENINGS: list[tuple[float, float, str]] = [
    (-154.0, 3400.0, "BYC3445"),
    (-112.1, 2400.0, "BYC2445"),
    (-76.1, 2400.0, "BYC2445"),
    (-33.5, 3400.0, "BYC3445"),
    (13.9, 3400.0, "BYC3445"),
    (53.9, 3400.0, "BYC3445"),
    (94.0, 3400.0, "BYC3445"),
    (133.9, 3400.0, "BYC3445"),
    (173.7, 3400.0, "BYC3445"),
]

MASTER_ELEVATIONS_MM: list[tuple[str, float]] = [
    ("-8.500", -8500.0),
    ("-6.100", -6100.0),
    ("-5.500", -5500.0),
    ("-4.000", -4000.0),
    ("-3.500", -3500.0),
    ("-2.900", -2900.0),
    ("-2.800", -2800.0),
    ("-2.600", -2600.0),
    ("-2.000", -2000.0),
    ("-1.500", -1500.0),
    ("-1.200", -1200.0),
    ("-0.300", -300.0),
    ("±0.000", 0.0),
    ("+1.200", 1200.0),
    ("+3.000", 3000.0),
    ("+3.400", 3400.0),
    ("+3.500", 3500.0),
    ("+5.100", 5100.0),
    ("+7.000", 7000.0),
    ("+7.260", 7260.0),
    ("+7.500", 7500.0),
    ("+8.650", 8650.0),
    ("+9.000", 9000.0),
    ("+10.000", 10000.0),
    ("+10.100", 10100.0),
    ("+11.520", 11520.0),
    ("+12.450", 12450.0),
    ("+12.500", 12500.0),
    ("+12.800", 12800.0),
    ("+13.950", 13950.0),
    ("+14.400", 14400.0),
    ("+15.350", 15350.0),
    ("+15.500", 15500.0),
    ("+18.300", 18300.0),
    ("+19.750", 19750.0),
    ("+20.300", 20300.0),
    ("+20.400", 20400.0),
    ("+21.100", 21100.0),
    ("+21.600", 21600.0),
    ("+22.500", 22500.0),
    ("+22.900", 22900.0),
    ("+24.250", 24250.0),
    ("+24.600", 24600.0),
    ("+26.000", 26000.0),
    ("+28.000", 28000.0),
    ("+30.000", 30000.0),
    ("+32.400", 32400.0),
    ("+35.000", 35000.0),
    ("+43.200", 43200.0),
    ("+54.000", 54000.0),
    ("+64.800", 64800.0),
    ("+75.600", 75600.0),
    ("+86.400", 86400.0),
    ("+92.400", 92400.0),
    ("+98.000", 98000.0),
    ("+102.500", 102500.0),
    ("+107.000", 107000.0),
    ("+111.500", 111500.0),
    ("+116.000", 116000.0),
    ("+118.500", 118500.0),
    ("+121.900", 121900.0),
    ("+125.000", 125000.0),
]


def _plant_low_roof_z_mm(y_mm: float) -> float:
    return round(11520.0 - ((11520.0 - 8650.0) / 30000.0) * abs(y_mm - 30000.0), 2)


def _plant_high_roof_z_mm(y_mm: float) -> float:
    return round(13950.0 - 0.05 * max(0.0, y_mm - 30000.0), 2)


def _plant_col_top_z_mm(x_mm: float, y_mm: float) -> float:
    if x_mm >= 38500.0 and y_mm >= 30000.0:
        return _plant_high_roof_z_mm(y_mm)
    return _plant_low_roof_z_mm(y_mm)


def _inside_tower_or_core(x: float, y: float, *, margin: float = 400.0) -> bool:
    if math.hypot(x - TOWER_CENTER[0], y - TOWER_CENTER[1]) <= 10450.0 + margin:
        return True
    x0, y0, x1, y1 = TOWER_STAIR_BOX
    return (x0 - margin) <= x <= (x1 + margin) and (y0 - margin) <= y <= (y1 + margin)


def _segment_hits_tower_or_core(x1: float, y1: float, x2: float, y2: float, *, margin: float = 250.0) -> bool:
    for i in range(9):
        t = i / 8.0
        px = x1 + (x2 - x1) * t
        py = y1 + (y2 - y1) * t
        if _inside_tower_or_core(px, py, margin=margin):
            return True
    return False


def _rect_pts(x0: float, y0: float, x1: float, y1: float) -> list[Point2D]:
    return [
        Point2D(x_mm=round(x0, 2), y_mm=round(y0, 2)),
        Point2D(x_mm=round(x1, 2), y_mm=round(y0, 2)),
        Point2D(x_mm=round(x1, 2), y_mm=round(y1, 2)),
        Point2D(x_mm=round(x0, 2), y_mm=round(y1, 2)),
    ]


def _circle_polygon(cx: float, cy: float, radius: float, segments: int = 24) -> list[Point2D]:
    return [
        Point2D(
            x_mm=round(cx + radius * math.cos(2.0 * math.pi * i / segments), 2),
            y_mm=round(cy + radius * math.sin(2.0 * math.pi * i / segments), 2),
        )
        for i in range(segments)
    ]


def _annular_arc_polygon(
    cx: float,
    cy: float,
    r_in: float,
    r_out: float,
    start_deg: float,
    end_deg: float,
    n_arc: int = 48,
) -> list[Point2D]:
    """Build closed CCW polygon sweeping CCW from start_deg to end_deg along r_out, then CW back along r_in."""
    sweep = (end_deg - start_deg) % 360.0
    pts: list[Point2D] = []
    for i in range(n_arc + 1):
        ang = math.radians(start_deg + sweep * (i / n_arc))
        pts.append(Point2D(x_mm=round(cx + r_out * math.cos(ang), 2), y_mm=round(cy + r_out * math.sin(ang), 2)))
    for i in range(n_arc, -1, -1):
        ang = math.radians(start_deg + sweep * (i / n_arc))
        pts.append(Point2D(x_mm=round(cx + r_in * math.cos(ang), 2), y_mm=round(cy + r_in * math.sin(ang), 2)))
    return pts


def _horseshoe_walkway_polygon(
    cx: float,
    cy: float,
    r_in: float,
    r_out: float,
    x_core_w: float,
    x_core_e: float,
    y_south: float,
    n_arc: int = 48,
) -> list[Point2D]:
    """Build closed CCW horseshoe slab wrapping circular barrel (r_in..r_out) + E/W square-core flanks down to y_south."""
    w_cant = r_out - r_in
    x_out_e = x_core_e + w_cant
    x_out_w = x_core_w - w_cant
    dx_out_e = x_out_e - cx
    dx_out_w = x_out_w - cx
    dy_out_e = -math.sqrt(max(0.0, r_out * r_out - dx_out_e * dx_out_e))
    dy_out_w = -math.sqrt(max(0.0, r_out * r_out - dx_out_w * dx_out_w))
    a_out_e = math.degrees(math.atan2(dy_out_e, dx_out_e)) % 360.0
    a_out_w = math.degrees(math.atan2(dy_out_w, dx_out_w)) % 360.0
    sweep_out = (a_out_w - a_out_e) % 360.0

    dx_in_e = x_core_e - cx
    dx_in_w = x_core_w - cx
    dy_in_e = -math.sqrt(max(0.0, r_in * r_in - dx_in_e * dx_in_e))
    dy_in_w = -math.sqrt(max(0.0, r_in * r_in - dx_in_w * dx_in_w))
    a_in_e = math.degrees(math.atan2(dy_in_e, dx_in_e)) % 360.0
    a_in_w = math.degrees(math.atan2(dy_in_w, dx_in_w)) % 360.0
    sweep_in = (a_in_w - a_in_e) % 360.0

    pts: list[Point2D] = [
        Point2D(x_mm=round(x_core_e, 2), y_mm=round(y_south, 2)),
        Point2D(x_mm=round(x_out_e, 2), y_mm=round(y_south, 2)),
    ]
    for i in range(n_arc + 1):
        ang = math.radians(a_out_e + sweep_out * (i / n_arc))
        pts.append(Point2D(x_mm=round(cx + r_out * math.cos(ang), 2), y_mm=round(cy + r_out * math.sin(ang), 2)))
    pts.append(Point2D(x_mm=round(x_out_w, 2), y_mm=round(y_south, 2)))
    pts.append(Point2D(x_mm=round(x_core_w, 2), y_mm=round(y_south, 2)))
    for i in range(n_arc, -1, -1):
        ang = math.radians(a_in_e + sweep_in * (i / n_arc))
        pts.append(Point2D(x_mm=round(cx + r_in * math.cos(ang), 2), y_mm=round(cy + r_in * math.sin(ang), 2)))
    return pts


def _arc_wall_pair(
    *,
    project_id: str,
    code_prefix: str,
    cx: float,
    cy: float,
    radius: float,
    thickness_mm: float,
    base_level: str,
    top_level: str,
    material: str,
    source_file: str,
    sheet_id: str,
    sheet_title: str,
    base_offset_mm: float = 0.0,
    top_offset_mm: float = 0.0,
) -> list[WallElement]:
    specs = [
        (
            "W",
            Point2D(x_mm=round(cx, 2), y_mm=round(cy + radius, 2)),
            Point2D(x_mm=round(cx, 2), y_mm=round(cy - radius, 2)),
            Point2D(x_mm=round(cx - radius, 2), y_mm=round(cy, 2)),
        ),
        (
            "E",
            Point2D(x_mm=round(cx, 2), y_mm=round(cy - radius, 2)),
            Point2D(x_mm=round(cx, 2), y_mm=round(cy + radius, 2)),
            Point2D(x_mm=round(cx + radius, 2), y_mm=round(cy, 2)),
        ),
    ]
    out: list[WallElement] = []
    for side, p_start, p_end, p_mid in specs:
        code = f"{code_prefix}_{side}"
        bid = make_business_id(
            project_id,
            "wall",
            f"{sheet_id}:{code}:{base_level}:{base_offset_mm}:{top_level}:{top_offset_mm}:{round(radius)}",
        )
        out.append(
            WallElement(
                business_id=bid,
                code=code,
                start_mm=p_start,
                end_mm=p_end,
                arc_mid_mm=p_mid,
                thickness_mm=thickness_mm,
                base_level=base_level,
                top_level=top_level,
                base_offset_mm=base_offset_mm,
                top_offset_mm=top_offset_mm,
                material=material,
                source=SourceRef(
                    file=source_file,
                    sheet_id=sheet_id,
                    sheet_title=sheet_title,
                    method="deterministic",
                    raw_text=f"ARC R={int(radius)} t={int(thickness_mm)}",
                    confirmation_status="confirmed",
                ),
            )
        )
    return out


def _segmented_arc_ring(
    *,
    project_id: str,
    code_prefix: str,
    cx: float,
    cy: float,
    radius: float,
    thickness_mm: float,
    base_level: str,
    top_level: str,
    material: str,
    openings_deg_width: list[tuple[float, float, str]],
    source_file: str,
    sheet_id: str,
    sheet_title: str,
    base_offset_mm: float = 0.0,
    top_offset_mm: float = 0.0,
) -> list[WallElement]:
    gap_intervals: list[tuple[float, float]] = []
    for center_deg, width_mm, _tag in openings_deg_width:
        half_deg = math.degrees(math.asin(min(0.92, width_mm / (2.0 * radius))))
        a0 = (center_deg - half_deg) % 360.0
        a1 = (center_deg + half_deg) % 360.0
        if a0 < a1:
            gap_intervals.append((a0, a1))
        else:
            gap_intervals.append((a0, 360.0))
            gap_intervals.append((0.0, a1))

    gap_intervals.sort()
    merged_gaps: list[list[float]] = []
    for g0, g1 in gap_intervals:
        if not merged_gaps or g0 > merged_gaps[-1][1]:
            merged_gaps.append([g0, g1])
        else:
            merged_gaps[-1][1] = max(merged_gaps[-1][1], g1)

    piers: list[tuple[float, float]] = []
    if not merged_gaps:
        piers = [(0.0, 180.0), (180.0, 360.0)]
    else:
        for i in range(len(merged_gaps)):
            p0 = merged_gaps[i][1]
            p1 = merged_gaps[i + 1][0] if i + 1 < len(merged_gaps) else merged_gaps[0][0] + 360.0
            span = p1 - p0
            if span < 3.0:
                continue
            n_sub = max(1, int(math.ceil(span / 170.0)))
            for k in range(n_sub):
                s0 = p0 + span * (k / n_sub)
                s1 = p0 + span * ((k + 1) / n_sub)
                piers.append((s0, s1))

    out: list[WallElement] = []
    for idx, (d0, d1) in enumerate(piers, 1):
        r0 = math.radians(d0)
        r1 = math.radians(d1)
        rm = math.radians((d0 + d1) / 2.0)
        code = f"{code_prefix}_P{idx}"
        bid = make_business_id(
            project_id,
            "wall",
            f"{sheet_id}:{code}:{base_level}:{base_offset_mm}:{top_level}:{top_offset_mm}:{round(d0,1)}_{round(d1,1)}",
        )
        out.append(
            WallElement(
                business_id=bid,
                code=code,
                start_mm=Point2D(x_mm=round(cx + radius * math.cos(r0), 2), y_mm=round(cy + radius * math.sin(r0), 2)),
                end_mm=Point2D(x_mm=round(cx + radius * math.cos(r1), 2), y_mm=round(cy + radius * math.sin(r1), 2)),
                arc_mid_mm=Point2D(x_mm=round(cx + radius * math.cos(rm), 2), y_mm=round(cy + radius * math.sin(rm), 2)),
                thickness_mm=thickness_mm,
                base_level=base_level,
                top_level=top_level,
                base_offset_mm=base_offset_mm,
                top_offset_mm=top_offset_mm,
                material=material,
                source=SourceRef(
                    file=source_file,
                    sheet_id=sheet_id,
                    sheet_title=sheet_title,
                    method="deterministic",
                    raw_text=f"ARC PIER R={int(radius)} t={int(thickness_mm)} [{d0:.1f}..{d1:.1f}]",
                    confirmation_status="confirmed",
                ),
            )
        )
    return out


def build_site_origin_manifest() -> dict[str, Any]:
    """Return fixed project world coordinate anchors for incremental future piping/equipment integration."""
    return {
        "project_name": "青海云天化国际化肥有限公司年产30万吨高塔复合肥项目",
        "master_project_id": "yuntianhua_master",
        "world_origin_mm": {"x_mm": 0.0, "y_mm": 0.0, "z_mm": 0.0},
        "origin_reference": "Plant Grid 1 x Grid A, ±0.000",
        "plant_bounds_mm": {"min_x_mm": 0.0, "max_x_mm": 69100.0, "min_y_mm": 0.0, "max_y_mm": 60000.0},
        "plant_roof_zones_mm": {
            "low_zone_eave": 8650.0,
            "low_zone_ridge": 11520.0,
            "high_zone_eave": 12450.0,
            "high_zone_ridge": 13950.0,
            "step_x_mm": 38600.0,
            "step_y_mm": 30000.0,
        },
        "granulating_tower": {
            "center_mm": {"x_mm": TOWER_CENTER[0], "y_mm": TOWER_CENTER[1]},
            "inner_radius_mm": 10000.0,
            "lower_centerline_radius_mm": 10225.0,
            "lower_wall_thickness_mm": 450.0,
            "upper_20m_centerline_radius_mm": 10150.0,
            "upper_20m_wall_thickness_mm": 300.0,
            "roof_elevation_mm": 125000.0,
            "scraper_tray_levels_mm": [5100.0, 7000.0],
            "louver_tiers_mm": [7700.0, 14400.0],
            "exterior_walkway_7_5m_radius_mm": 11650.0,
            "exterior_steel_walkway_14_4m_radius_mm": 12950.0,
            "exterior_canopy_19_75m_radius_mm": 11650.0,
            "stair_core_bounds_mm": {
                "min_x_mm": TOWER_STAIR_BOX[0],
                "min_y_mm": TOWER_STAIR_BOX[1],
                "max_x_mm": TOWER_STAIR_BOX[2],
                "max_y_mm": TOWER_STAIR_BOX[3],
                "lower_wall_thickness_mm": 400.0,
                "upper_20m_wall_thickness_mm": 250.0,
            },
        },
        "feeding_pit_transform": {
            "scale": 0.5,
            "dx_mm": 0.0,
            "dy_mm": 22500.0,
            "anchor_note": "Pit Grid 1 -> Plant Grid 1 (X=0); Pit Grid D -> Plant Grid D (Y=22500.0), verified across DK-02..DK-11",
            "pit_elevations_mm": {
                "shallow_raft_top": -2900.0,
                "deep_raft_top": -5500.0,
                "raft_thickness": 600.0,
                "roof_slab_top": 0.0,
                "roof_slab_thickness": 250.0,
            },
        },
        "dedusting_silos_mm": DEDUSTING_SILOS,
    }


def _nearest_base_level(z_mm: float) -> tuple[str, float]:
    best = MASTER_ELEVATIONS_MM[0]
    for name, elev in MASTER_ELEVATIONS_MM:
        if elev <= z_mm + 1e-6:
            best = (name, elev)
    return best


FRAME_STRUCT_DWG = "云天化利旧框架结构图修改版.dwg(1).dwg"
FRAME_ARCH_DWG = "装置框架（第二版建筑）_t3(1).dwg"


def _build_reused_frame_elements(
    project_id: str,
) -> tuple[
    list[ColumnElement],
    list[BeamElement],
    list[WallElement],
    list[SlabElement],
    list[FoundationElement],
    list[StairFlightElement],
    list[RailingElement],
]:
    """Build complete Reused Process Frame (利旧框架: C30/C35 concrete + Q355B steel + NWD-clearance voids)."""
    elev_map = dict(MASTER_ELEVATIONS_MM)
    cols: list[ColumnElement] = []
    beams: list[BeamElement] = []
    walls: list[WallElement] = []
    slabs: list[SlabElement] = []
    fdns: list[FoundationElement] = []
    stairs: list[StairFlightElement] = []
    railings: list[RailingElement] = []

    def _sref(sheet_id: str, title: str, raw: str, *, arch: bool = False) -> SourceRef:
        return SourceRef(
            file=FRAME_ARCH_DWG if arch else FRAME_STRUCT_DWG,
            sheet_id=sheet_id,
            sheet_title=title,
            method="deterministic",
            raw_text=raw,
            confirmation_status="confirmed",
        )

    def _lj_outer(y0: float, y1: float, *, notch_wg: bool = False) -> list[Point2D]:
        """Outer perimeter X=[71150,82050] with a 200mm west notch around NWD riser WG-10104 when active."""
        pts: list[tuple[float, float]] = [(71150.0, y0), (82050.0, y0), (82050.0, y1), (71150.0, y1)]
        if notch_wg and y0 < 19600.0 and y1 > 21400.0:
            pts.extend([(71150.0, 21400.0), (71350.0, 21400.0), (71350.0, 19600.0), (71150.0, 19600.0)])
        return [Point2D(x_mm=round(px, 2), y_mm=round(py, 2)) for px, py in pts]

    def _add_rc_beam(
        code: str,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        w: float,
        d: float,
        lvl: str,
        sheet_id: str,
        title: str,
        *,
        z_off: float = 0.0,
        mat: str = "C30",
    ) -> None:
        sec = SectionSpec(shape="rectangular", width_mm=w, depth_mm=d, raw_text=f"{code} {int(w)}x{int(d)}")
        beams.append(
            BeamElement(
                business_id=make_business_id(project_id, "beam", f"LJ:{code}:{lvl}:{round(x1)}_{round(y1)}_{round(x2)}_{round(y2)}_{round(z_off)}"),
                code=code,
                start_mm=Point2D(x_mm=round(x1, 2), y_mm=round(y1, 2)),
                end_mm=Point2D(x_mm=round(x2, 2), y_mm=round(y2, 2)),
                section=sec,
                reference_level=lvl,
                z_offset_mm=round(z_off, 2),
                end_z_offset_mm=round(z_off, 2),
                material=mat,
                source=_sref(sheet_id, title, sec.raw_text),
            )
        )

    def _add_st_beam(
        code: str,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        sec: SectionSpec,
        lvl: str,
        sheet_id: str,
        title: str,
        *,
        z_off: float = 0.0,
        end_z_off: float | None = None,
        mat: str = "Q355B",
    ) -> None:
        ez = z_off if end_z_off is None else end_z_off
        beams.append(
            BeamElement(
                business_id=make_business_id(project_id, "beam", f"LJ_ST:{code}:{lvl}:{round(x1)}_{round(y1)}_{round(x2)}_{round(y2)}_{round(z_off)}_{round(ez)}"),
                code=code,
                start_mm=Point2D(x_mm=round(x1, 2), y_mm=round(y1, 2)),
                end_mm=Point2D(x_mm=round(x2, 2), y_mm=round(y2, 2)),
                section=sec,
                reference_level=lvl,
                z_offset_mm=round(z_off, 2),
                end_z_offset_mm=round(ez, 2),
                material=mat,
                source=_sref(sheet_id, title, sec.raw_text),
            )
        )

    def _add_poly_slab(
        code: str,
        boundary: list[Point2D],
        hole_loops: list[list[Point2D]],
        thick: float,
        lvl: str,
        sheet_id: str,
        title: str,
        *,
        z_off: float = 0.0,
        mat: str = "C30",
        arch: bool = False,
    ) -> None:
        slabs.append(
            SlabElement(
                business_id=make_business_id(project_id, "slab", f"LJ:{code}"),
                code=code,
                boundary_mm=boundary,
                opening_loops_mm=hole_loops,
                thickness_mm=thick,
                reference_level=lvl,
                z_offset_mm=round(z_off, 2),
                material=mat,
                source=_sref(sheet_id, title, f"{code} t={int(thick)}", arch=arch),
            )
        )

    def _add_rc_slab(
        code: str,
        boundary: list[Point2D],
        holes_xy: list[tuple[float, float, float, float]],
        thick: float,
        lvl: str,
        sheet_id: str,
        title: str,
        *,
        z_off: float = 0.0,
        mat: str = "C30",
        arch: bool = False,
    ) -> None:
        _add_poly_slab(
            code,
            boundary,
            [_rect_pts(hx0, hy0, hx1, hy1) for hx0, hy0, hx1, hy1 in holes_xy],
            thick,
            lvl,
            sheet_id,
            title,
            z_off=z_off,
            mat=mat,
            arch=arch,
        )

    def _add_stair(
        code: str,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        w: float,
        z0_mm: float,
        z1_mm: float,
        title: str,
    ) -> None:
        b_lvl, b_el = _nearest_base_level(z0_mm)
        rise = z1_mm - z0_mm
        steps = max(4, round(rise / 180.0))
        stairs.append(
            StairFlightElement(
                business_id=make_business_id(project_id, "stair", f"LJ:{code}"),
                code=code,
                start_mm=Point2D(x_mm=round(x1, 2), y_mm=round(y1, 2)),
                end_mm=Point2D(x_mm=round(x2, 2), y_mm=round(y2, 2)),
                width_mm=w,
                base_level=b_lvl,
                base_offset_mm=round(z0_mm - b_el, 2),
                rise_mm=round(rise, 2),
                step_count=steps,
                waist_thickness_mm=100.0,
                material="Q235B",
                source=_sref("JG", title, f"15J401 钢梯 {z0_mm/1000:.2f}->{z1_mm/1000:.2f}", arch=True),
            )
        )

    def _add_rail(
        code: str,
        pts_3d: list[tuple[float, float, float]],
        title: str,
        *,
        h: float = 1200.0,
    ) -> None:
        railings.append(
            RailingElement(
                business_id=make_business_id(project_id, "railing", f"LJ:{code}"),
                code=code,
                points_3d_mm=[Point3D(x_mm=round(px, 2), y_mm=round(py, 2), z_mm=round(pz, 2)) for px, py, pz in pts_3d],
                height_mm=h,
                material="RAILING_STEEL",
                source=_sref("LG", title, f"LG11-{int(h)}", arch=True),
            )
        )

    # Sections from 利旧框架 截面表
    gz1_sec = SectionSpec(shape="h_steel", width_mm=350.0, depth_mm=350.0, web_thickness_mm=12.0, flange_thickness_mm=19.0, raw_text="GZ1 HW350x350x12x19")
    gl1_sec = SectionSpec(shape="h_steel", width_mm=300.0, depth_mm=390.0, web_thickness_mm=10.0, flange_thickness_mm=16.0, raw_text="GL1 HM390x300x10x16")
    gl2_sec = SectionSpec(shape="h_steel", width_mm=175.0, depth_mm=350.0, web_thickness_mm=7.0, flange_thickness_mm=11.0, raw_text="GL2 HN350x175x7x11")
    gl3_sec = SectionSpec(shape="h_steel", width_mm=200.0, depth_mm=500.0, web_thickness_mm=10.0, flange_thickness_mm=16.0, raw_text="GL3 HN500x200x10x16")
    gl4_sec = SectionSpec(shape="h_steel", width_mm=200.0, depth_mm=400.0, web_thickness_mm=8.0, flange_thickness_mm=13.0, raw_text="GL4 HN400x200x8x13")
    gcl1_sec = SectionSpec(shape="h_steel", width_mm=300.0, depth_mm=390.0, web_thickness_mm=10.0, flange_thickness_mm=16.0, raw_text="GCL1 HM390x300x10x16")
    gcl2_sec = SectionSpec(shape="h_steel", width_mm=175.0, depth_mm=350.0, web_thickness_mm=7.0, flange_thickness_mm=11.0, raw_text="GCL2 HN350x175x7x11")
    gcl3_sec = SectionSpec(shape="h_steel", width_mm=125.0, depth_mm=250.0, web_thickness_mm=6.0, flange_thickness_mm=9.0, raw_text="GCL3 HN250x125x6x9")
    lt1_sec = SectionSpec(shape="h_steel", width_mm=150.0, depth_mm=250.0, web_thickness_mm=5.0, flange_thickness_mm=6.0, raw_text="LT1 2C250x75x20x2.2")
    lt3_sec = SectionSpec(shape="h_steel", width_mm=100.0, depth_mm=250.0, web_thickness_mm=5.0, flange_thickness_mm=6.0, raw_text="LT3 C250x75x20x2.2")
    brace_d24 = SectionSpec(shape="circular", diameter_mm=24.0, width_mm=24.0, depth_mm=24.0, raw_text="SC 圆钢Φ24")
    st_col_sec = SectionSpec(shape="h_steel", width_mm=150.0, depth_mm=150.0, web_thickness_mm=7.0, flange_thickness_mm=10.0, raw_text="TZ HW150x150x7x10")

    # 1. 14 Concrete Footings (LJ_DJ_*) & 14 Concrete Columns (LJ_KZ_*)
    axis_rows = [
        (7, 6000.0, 900.0, "+30.000", 2800.0),
        (6, 16000.0, 900.0, "+30.000", 2800.0),
        (5, 26000.0, 900.0, "+30.000", 2800.0),
        (4, 36000.0, 900.0, "+30.000", 2800.0),
        (3, 46000.0, 900.0, "+26.000", 2800.0),
        (2, 56000.0, 900.0, "+18.300", 2800.0),
        (1, 60000.0, 500.0, "+18.300", 2200.0),
    ]
    for ax_x, ax_lbl in ((71600.0, "A"), (81600.0, "B")):
        for row_num, row_y, c_sz, top_lvl, f_sz in axis_rows:
            fdns.append(
                FoundationElement(
                    business_id=make_business_id(project_id, "foundation", f"LJ_DJ:{ax_lbl}{row_num}"),
                    code=f"LJ_DJ_{ax_lbl}{row_num}",
                    center_mm=Point2D(x_mm=ax_x, y_mm=row_y),
                    width_mm=f_sz,
                    length_mm=f_sz,
                    thickness_mm=800.0,
                    level_name="-1.500",
                    elevation_offset_mm=0.0,
                    material="C30",
                    source=_sref("JC", "利旧框架独立基础", f"LJ_DJ {int(f_sz)}x{int(f_sz)}x800"),
                )
            )
            cols.append(
                ColumnElement(
                    business_id=make_business_id(project_id, "column", f"LJ_KZ:{ax_lbl}{row_num}"),
                    code=f"LJ_KZ_{ax_lbl}{row_num}",
                    center_mm=Point2D(x_mm=ax_x, y_mm=row_y),
                    section=SectionSpec(shape="rectangular", width_mm=c_sz, depth_mm=c_sz, raw_text=f"KZ {int(c_sz)}x{int(c_sz)}"),
                    base_level="-1.500",
                    top_level=top_lvl,
                    material="C30",
                    source=_sref("KZ", "利旧框架柱", f"KZ {int(c_sz)}x{int(c_sz)} -> {top_lvl}"),
                )
            )

    # 2. 10 Steel Columns GZ1 (HW350x350x12x19, Q355B)
    gz1_specs = [
        ("N50", 50000.0, "+18.300", "+30.000", -700.0, "北接高钢屋盖"),
        ("N43", 43000.0, "+26.000", "+30.000", -350.0, "北接高钢屋盖"),
        ("R207", 20700.0, "+30.000", "+35.000", 0.0, "顶部35m双坡钢雨棚"),
        ("R260", 26000.0, "+30.000", "+35.000", 0.0, "顶部35m双坡钢雨棚"),
        ("R300", 30000.0, "+30.000", "+35.000", 0.0, "顶部35m双坡钢雨棚"),
    ]
    for gtag, gy, blvl, tlvl, toff, desc in gz1_specs:
        for ax_x, ax_lbl in ((71600.0, "A"), (81600.0, "B")):
            cols.append(
                ColumnElement(
                    business_id=make_business_id(project_id, "column", f"LJ_GZ1:{gtag}_{ax_lbl}"),
                    code=f"LJ_GZ1_{gtag}_{ax_lbl}",
                    center_mm=Point2D(x_mm=ax_x, y_mm=gy),
                    section=gz1_sec,
                    base_level=blvl,
                    top_level=tlvl,
                    top_offset_mm=toff,
                    material="Q355B",
                    source=_sref("GZ", desc, gz1_sec.raw_text),
                )
            )

    # 3. ±0.000m Concrete Pad + South (-4.0m) & North (-2.6m) Ground Pits
    _add_rc_slab(
        "LJ_SLAB_0.0",
        _lj_outer(5550.0, 60250.0, notch_wg=False),
        [(74550.0, 5900.0, 78650.0, 11500.0), (74800.0, 42250.0, 78400.0, 49450.0)],
        200.0,
        "±0.000",
        "J00",
        "±0.000m地面板(含南北两座地下泵池洞口)",
        arch=True,
    )
    pit_defs = [
        ("PIT_S", 74550.0, 5900.0, 78650.0, 11500.0, 300.0, "-4.000", "南侧-4.0m泵池"),
        ("PIT_N", 74800.0, 42250.0, 78400.0, 49450.0, 250.0, "-2.600", "北侧-2.6m泵池"),
    ]
    for ptag, px0, py0, px1, py1, pt, plvl, pdesc in pit_defs:
        _add_rc_slab(
            f"LJ_{ptag}_BOT",
            _rect_pts(px0 - pt, py0 - pt, px1 + pt, py1 + pt),
            [],
            pt,
            plvl,
            "J00",
            f"{pdesc}底板",
            arch=True,
        )
        ht = pt * 0.5
        for side, wx0, wy0, wx1, wy1 in (
            ("S", px0 - ht, py0 - ht, px1 + ht, py0 - ht),
            ("N", px0 - ht, py1 + ht, px1 + ht, py1 + ht),
            ("W", px0 - ht, py0, px0 - ht, py1),
            ("E", px1 + ht, py0, px1 + ht, py1),
        ):
            walls.append(
                WallElement(
                    business_id=make_business_id(project_id, "wall", f"LJ:{ptag}_{side}"),
                    code=f"LJ_{ptag}_{side}",
                    start_mm=Point2D(x_mm=wx0, y_mm=wy0),
                    end_mm=Point2D(x_mm=wx1, y_mm=wy1),
                    thickness_mm=pt,
                    base_level=plvl,
                    top_level="±0.000",
                    material="C30",
                    source=_sref("J00", f"{pdesc}挡壁{side}", f"C30 t={int(pt)}", arch=True),
                )
            )
    # South pit (-4.0m): L-shaped 2-flight stair (East wall up to -2.8m corner landing -> North wall West up to ±0.000m)
    _add_rc_slab("LJ_PITS_LAND", _rect_pts(77600.0, 10450.0, 78650.0, 11500.0), [], 12.0, "-2.800", "J00", "南泵池L形转角花纹钢板平台(-2.8m)", mat="STEEL_PLATE", arch=True)
    cols.append(
        ColumnElement(
            business_id=make_business_id(project_id, "column", "LJ:PITS_GZ"),
            code="LJ_PITS_GZ",
            center_mm=Point2D(x_mm=77680.0, y_mm=10530.0),
            section=st_col_sec,
            base_level="-4.000",
            top_level="-2.800",
            material="Q235B",
            source=_sref("J00", "南泵池转角平台钢立柱", st_col_sec.raw_text, arch=True),
        )
    )
    _add_stair("LJ_ST_PITS_1", 78100.0, 9450.0, 78100.0, 10450.0, 800.0, -4000.0, -2800.0, "南泵池下坑第一跑(-4.0->-2.8)")
    _add_stair("LJ_ST_PITS_2", 77600.0, 10950.0, 74550.0, 10950.0, 800.0, -2800.0, 0.0, "南泵池下坑第二跑(-2.8->±0.0)")
    _add_rail("LJ_RL_PITS_HR", [(77740.0, 9450.0, -4000.0), (77740.0, 10450.0, -2800.0), (77600.0, 10590.0, -2800.0), (74550.0, 10590.0, 0.0)], "南泵池下坑内侧扶手", h=1100.0)
    # North pit (-2.6m): single straight flight North wall East->West up to ±0.000m west edge (X=74800)
    _add_stair("LJ_ST_PITN", 77450.0, 48900.0, 74800.0, 48900.0, 800.0, -2600.0, 0.0, "北泵池下坑钢梯(-2.6->±0.0)")
    _add_rail("LJ_RL_PITN_HR", [(77450.0, 48540.0, -2600.0), (74800.0, 48540.0, 0.0)], "北泵池下坑内侧扶手", h=1100.0)
    # Pit top perimeter guardrails (leaving west stair landing access X=74480..75100 open, clearing EQUIP X<=75028 at Y>=11520)
    _add_rail("LJ_RL_PITS", [(74480.0, 10450.0, 0.0), (74480.0, 5830.0, 0.0), (78720.0, 5830.0, 0.0), (78720.0, 11570.0, 0.0), (75120.0, 11570.0, 0.0)], "南泵池洞口护栏")
    _add_rail("LJ_RL_PITN", [(74730.0, 48400.0, 0.0), (74730.0, 42180.0, 0.0), (78470.0, 42180.0, 0.0), (78470.0, 49520.0, 0.0), (74730.0, 49520.0, 0.0), (74730.0, 49380.0, 0.0)], "北泵池洞口护栏")

    # 4. Concrete Floor Slabs (7.0m / 12.5m / 18.3m / 22.5m unified / 26.0m / 30.0m) with exact CAD & NWD voids
    holes_7m = [
        (74400.0, 6400.0, 76200.0, 7800.0),
        (74300.0, 13220.0, 76500.0, 15775.0),
        (77700.0, 13220.0, 79900.0, 15775.0),
        (74300.0, 16225.0, 76500.0, 22920.0),
        (77700.0, 16225.0, 79900.0, 22920.0),
        (72200.0, 24200.0, 73400.0, 25400.0),
        (76550.0, 23930.0, 77650.0, 25700.0),
        (76690.0, 30800.0, 77550.0, 32250.0),
        (76050.0, 43900.0, 77150.0, 45775.0),
    ]
    _add_rc_slab("LJ_SLAB_7.0", _lj_outer(5550.0, 60250.0, notch_wg=False), holes_7m, 120.0, "+7.000", "S07", "+7.000m楼板(含9个设备/管井洞口)")

    holes_125m = [
        (74400.0, 6400.0, 76200.0, 7800.0),
        (75890.0, 9925.0, 78490.0, 14000.0),
        (71750.0, 16450.0, 79600.0, 25850.0),
        (71750.0, 26450.0, 79600.0, 35850.0),
        (71750.0, 36450.0, 79300.0, 45850.0),
        (79600.0, 41930.0, 80400.0, 43330.0),
        (76200.0, 47300.0, 77000.0, 48700.0),
        (71900.0, 50450.0, 72200.0, 50750.0),
    ]
    _add_rc_slab("LJ_SLAB_12.5", _lj_outer(5550.0, 60250.0, notch_wg=True), holes_125m, 120.0, "+12.500", "S125", "+12.500m楼板(避让WG-10104及SW-10101)")

    # 18.300m: L-shaped central equipment/stair void leaves solid landing under X<77200, Y=[30200,31150] (clear of EQUIP X<=77100)
    holes_183m_rect = [
        (74200.0, 6200.0, 81150.0, 15750.0),
        (72200.0, 24200.0, 73400.0, 25400.0),
        (76550.0, 23900.0, 77650.0, 25700.0),
        (71900.0, 41290.0, 74705.0, 44090.0),
        (78650.0, 41290.0, 81450.0, 44090.0),
        (76050.0, 43900.0, 77150.0, 45700.0),
        (75200.0, 46585.0, 78000.0, 49385.0),
        (71900.0, 50450.0, 72200.0, 50750.0),
        (73600.0, 51800.0, 74300.0, 52200.0),
        (73600.0, 53600.0, 74300.0, 54000.0),
    ]
    hole_183_L = [Point2D(x_mm=px, y_mm=py) for px, py in ((74600.0, 26200.0), (80200.0, 26200.0), (80200.0, 31150.0), (77200.0, 31150.0), (77200.0, 30200.0), (74600.0, 30200.0))]
    _add_poly_slab("LJ_SLAB_18.3", _lj_outer(5550.0, 60250.0, notch_wg=True), [_rect_pts(*h) for h in holes_183m_rect] + [hole_183_L], 120.0, "+18.300", "S183", "+18.300m楼板(含L形楼梯洞/3罐孔/管洞)")

    # +22.500m unified slab across Bays 3~7: South U-notch removes Y=[5550,6450] strip over cut beam LJ_KL_225_Y6 to clear L10121
    outer_225m = [
        Point2D(x_mm=px, y_mm=py)
        for px, py in (
            (71150.0, 5550.0),
            (71750.0, 5550.0),
            (71750.0, 15750.0),
            (81150.0, 15750.0),
            (81150.0, 5550.0),
            (82050.0, 5550.0),
            (82050.0, 46450.0),
            (71150.0, 46450.0),
            (71150.0, 21400.0),
            (71350.0, 21400.0),
            (71350.0, 19600.0),
            (71150.0, 19600.0),
        )
    ]
    holes_225m = [
        (74100.0, 17400.0, 79400.0, 22600.0),
        (72200.0, 24200.0, 73400.0, 25400.0),
        (76550.0, 23900.0, 77650.0, 25650.0),
        (72750.0, 26300.0, 80000.0, 35700.0),
        (76050.0, 43900.0, 77150.0, 45700.0),
    ]
    _add_rc_slab("LJ_SLAB_22.5", outer_225m, holes_225m, 120.0, "+22.500", "S225", "+22.500m统一楼板")

    holes_26m = [
        (77450.0, 8400.0, 81400.0, 12600.0),
        (71700.0, 16200.0, 79100.0, 25550.0),
        (72800.0, 26150.0, 80425.0, 34250.0),
        (73695.0, 40090.0, 79405.0, 45700.0),
    ]
    _add_rc_slab("LJ_SLAB_26.0", _lj_outer(5550.0, 46450.0, notch_wg=True), holes_26m, 120.0, "+26.000", "S260", "+26.000m楼板")

    holes_30m = [
        (78050.0, 8800.0, 81350.0, 12100.0),
        (72725.0, 16150.0, 80375.0, 20450.0),
        (76500.0, 23850.0, 77600.0, 25600.0),
        (76650.0, 26160.0, 77450.0, 27360.0),
    ]
    _add_rc_slab("LJ_SLAB_30.0", _lj_outer(5550.0, 36450.0, notch_wg=True), holes_30m, 120.0, "+30.000", "S300", "+30.000m主结构屋面板")

    # 5. Concrete Primary & Secondary Beams (verified NWD clearances)
    long_edge_lvls: list[tuple[str, list[float], float, float, str]] = [
        ("+7.000", [6000, 16000, 26000, 36000, 46000, 56000, 60000], 300.0, 850.0, "S07"),
        ("+12.500", [6000, 16000, 26000, 36000, 46000, 56000, 60000], 300.0, 850.0, "S125"),
        ("+18.300", [6000, 16000, 26000, 36000, 46000, 56000, 60000], 300.0, 900.0, "S183"),
        ("+22.500", [6000, 16000, 26000, 36000, 46000], 300.0, 850.0, "S225"),
        ("+26.000", [6000, 16000, 26000, 36000, 46000], 400.0, 1000.0, "S260"),
        ("+30.000", [6000, 16000, 26000, 36000], 300.0, 900.0, "S300"),
    ]
    for blvl, bys, bw, bd, bsh in long_edge_lvls:
        for i in range(len(bys) - 1):
            ya, yb = bys[i], bys[i + 1]
            use_lvl = blvl
            # +18.3m Bay 3~4 edge beams offset flush outside columns to clear east 2800 tank (X_max=81400)
            if blvl == "+18.300" and ya == 36000.0 and yb == 46000.0:
                _add_rc_beam("LJ_KL_A34", 71350.0, ya, 71350.0, yb, 400.0, 900.0, use_lvl, bsh, "18.3m偏置边梁")
                _add_rc_beam("LJ_KL_B34", 81850.0, ya, 81850.0, yb, 400.0, 900.0, use_lvl, bsh, "18.3m偏置边梁")
            else:
                # Avoid +26.0m east 4~5 beam? West & East edge beams always run at X=71600/81600
                cur_bw = bw
                if blvl == "+26.000" and ya == 36000.0:
                    _add_rc_beam("LJ_KL_A34_26", 71600.0, ya, 71600.0, yb, 400.0, 1200.0, use_lvl, bsh, "26m纵边梁")
                    _add_rc_beam("LJ_KL_B34_26", 81600.0, ya, 81600.0, yb, 400.0, 1200.0, use_lvl, bsh, "26m纵边梁")
                elif blvl == "+12.500" and ya == 56000.0:
                    _add_rc_beam("LJ_KL_A12_125", 71600.0, ya, 71600.0, yb, 300.0, 600.0, use_lvl, bsh, "12.5m 1~2边梁")
                    _add_rc_beam("LJ_KL_B12_125", 81600.0, ya, 81600.0, yb, 300.0, 500.0, use_lvl, bsh, "12.5m 1~2边梁")
                else:
                    _add_rc_beam(f"LJ_KL_A_{blvl}_{i+1}", 71600.0, ya, 71600.0, yb, cur_bw, bd, use_lvl, bsh, f"{blvl} A轴纵梁")
                    _add_rc_beam(f"LJ_KL_B_{blvl}_{i+1}", 81600.0, ya, 81600.0, yb, cur_bw, bd, use_lvl, bsh, f"{blvl} B轴纵梁")

    transverse_beams = [
        # +7.000m (Y=26k/36k capped at d=850 so soffit=6150 > 6033 NWD pipes)
        ("LJ_KL1_7", 71600.0, 6000.0, 81600.0, 6000.0, 450.0, 1000.0, "+7.000", "C30", "S07"),
        ("LJ_KL2_7", 71600.0, 16000.0, 81600.0, 16000.0, 450.0, 1200.0, "+7.000", "C30", "S07"),
        ("LJ_KL_7_Y26", 71600.0, 26000.0, 81600.0, 26000.0, 400.0, 850.0, "+7.000", "C30", "S07"),
        ("LJ_KL_7_Y36", 71600.0, 36000.0, 81600.0, 36000.0, 400.0, 850.0, "+7.000", "C30", "S07"),
        ("LJ_KL_7_Y46", 71600.0, 46000.0, 81600.0, 46000.0, 400.0, 900.0, "+7.000", "C30", "S07"),
        ("LJ_KL_7_Y56", 71600.0, 56000.0, 81600.0, 56000.0, 400.0, 900.0, "+7.000", "C30", "S07"),
        ("LJ_KL_7_Y60", 71600.0, 60000.0, 81600.0, 60000.0, 300.0, 600.0, "+7.000", "C30", "S07"),
        # +12.500m (Y=26k capped at 300x600 so soffit=11900 > 11825 TG-10128)
        ("LJ_KL_125_Y6", 71600.0, 6000.0, 81600.0, 6000.0, 400.0, 1400.0, "+12.500", "C30", "S125"),
        ("LJ_KL_125_Y16", 71600.0, 16000.0, 81600.0, 16000.0, 400.0, 1400.0, "+12.500", "C30", "S125"),
        ("LJ_KL_125_Y26", 71600.0, 26000.0, 81600.0, 26000.0, 300.0, 600.0, "+12.500", "C30", "S125"),
        ("LJ_KL_125_Y36", 71600.0, 36000.0, 81600.0, 36000.0, 300.0, 900.0, "+12.500", "C30", "S125"),
        ("LJ_KL_125_Y46", 71600.0, 46000.0, 81600.0, 46000.0, 300.0, 900.0, "+12.500", "C30", "S125"),
        ("LJ_KL_125_Y56", 71600.0, 56000.0, 81600.0, 56000.0, 300.0, 900.0, "+12.500", "C30", "S125"),
        ("LJ_KL_125_Y60", 71600.0, 60000.0, 81600.0, 60000.0, 300.0, 600.0, "+12.500", "C30", "S125"),
        # +18.300m (+ reinforced C35 新L2/新L3)
        ("LJ_KL_183_Y6", 71600.0, 6000.0, 81600.0, 6000.0, 400.0, 1400.0, "+18.300", "C30", "S183"),
        ("LJ_KL_183_Y16", 71600.0, 16000.0, 81600.0, 16000.0, 400.0, 1200.0, "+18.300", "C30", "S183"),
        ("LJ_KL_183_Y26", 71600.0, 26000.0, 81600.0, 26000.0, 500.0, 1400.0, "+18.300", "C30", "S183"),
        ("LJ_KL_183_Y36", 71600.0, 36000.0, 81600.0, 36000.0, 400.0, 900.0, "+18.300", "C30", "S183"),
        ("LJ_KL_183_Y46", 71600.0, 46000.0, 81600.0, 46000.0, 500.0, 1400.0, "+18.300", "C30", "S183"),
        ("LJ_KL_183_Y56", 71600.0, 56000.0, 81600.0, 56000.0, 500.0, 1400.0, "+18.300", "C30", "S183"),
        ("LJ_KL_183_Y60", 71600.0, 60000.0, 81600.0, 60000.0, 300.0, 800.0, "+18.300", "C30", "S183"),
        # 新L2(1) / 新L3(1) around Bay 3~4 openings on +18.3m (placed between tanks & clear of 2800 holes)
        ("LJ_NEW_L3_W", 71600.0, 40750.0, 81600.0, 40750.0, 300.0, 600.0, "+18.300", "C35", "S183"),
        ("LJ_NEW_L2_W", 75050.0, 36000.0, 75050.0, 46000.0, 400.0, 800.0, "+18.300", "C35", "S183"),
        ("LJ_NEW_L2_E", 78300.0, 36000.0, 78300.0, 46000.0, 400.0, 800.0, "+18.300", "C35", "S183"),
        # +22.500m unified frame beams (LJ_KL_225_Y6 cut per site/user decision to clear L10121 top platform; Y=26k/36k capped at 400x700)
        ("LJ_KL_225_Y16", 71600.0, 16000.0, 81600.0, 16000.0, 500.0, 1400.0, "+22.500", "C30", "S225"),
        ("LJ_KL_225_Y26", 71600.0, 26000.0, 81600.0, 26000.0, 400.0, 700.0, "+22.500", "C30", "S225"),
        ("LJ_KL_225_Y36", 71600.0, 36000.0, 81600.0, 36000.0, 400.0, 700.0, "+22.500", "C30", "S225"),
        ("LJ_KL_225_Y46", 71600.0, 46000.0, 81600.0, 46000.0, 300.0, 750.0, "+22.500", "C30", "S225"),
        # +26.000m (3~5混凝土梁按图去除, 保留主轴框架梁)
        ("LJ_KL_260_Y6", 71600.0, 6000.0, 81600.0, 6000.0, 400.0, 1100.0, "+26.000", "C30", "S260"),
        ("LJ_KL_260_Y16", 71600.0, 16000.0, 81600.0, 16000.0, 400.0, 1100.0, "+26.000", "C30", "S260"),
        ("LJ_KL_260_Y26", 71600.0, 26000.0, 81600.0, 26000.0, 400.0, 1000.0, "+26.000", "C30", "S260"),
        ("LJ_KL_260_Y36", 71600.0, 36000.0, 81600.0, 36000.0, 500.0, 1400.0, "+26.000", "C30", "S260"),
        ("LJ_KL_260_Y46", 71600.0, 46000.0, 81600.0, 46000.0, 600.0, 1400.0, "+26.000", "C30", "S260"),
        # +30.000m
        ("LJ_KL_300_Y6", 71600.0, 6000.0, 81600.0, 6000.0, 400.0, 1400.0, "+30.000", "C30", "S300"),
        ("LJ_KL_300_Y16", 71600.0, 16000.0, 81600.0, 16000.0, 400.0, 1400.0, "+30.000", "C30", "S300"),
        ("LJ_KL_300_Y26", 71600.0, 26000.0, 81600.0, 26000.0, 400.0, 900.0, "+30.000", "C30", "S300"),
        ("LJ_KL_300_Y36", 71600.0, 36000.0, 81600.0, 36000.0, 300.0, 900.0, "+30.000", "C30", "S300"),
    ]
    for bcode, x1, y1, x2, y2, w, d, lvl, mat, sh in transverse_beams:
        _add_rc_beam(bcode, x1, y1, x2, y2, w, d, lvl, sh, f"{lvl} 主框架梁", mat=mat)

    # Secondary concrete framing beams in solid regions (clear of all openings & NWD pipes)
    secondary_rc = [
        ("LJ_L7_S1", 73800.0, 6000.0, 73800.0, 23200.0, 300.0, 700.0, "+7.000", "S07"),
        ("LJ_L7_S2", 80200.0, 6000.0, 80200.0, 23200.0, 300.0, 700.0, "+7.000", "S07"),
        ("LJ_L7_N1", 73800.0, 36000.0, 73800.0, 56000.0, 300.0, 700.0, "+7.000", "S07"),
        ("LJ_L7_N2", 79400.0, 36000.0, 79400.0, 56000.0, 300.0, 700.0, "+7.000", "S07"),
        ("LJ_L125_S1", 74000.0, 6000.0, 74000.0, 16000.0, 300.0, 700.0, "+12.500", "S125"),
        ("LJ_L125_S2", 78900.0, 6000.0, 78900.0, 16000.0, 300.0, 700.0, "+12.500", "S125"),
        ("LJ_L183_S1", 71600.0, 21500.0, 81600.0, 21500.0, 300.0, 700.0, "+18.300", "S183"),
        ("LJ_L183_N1", 75100.0, 46000.0, 75100.0, 56000.0, 300.0, 700.0, "+18.300", "S183"),
        ("LJ_L183_N2", 78200.0, 46000.0, 78200.0, 56000.0, 300.0, 700.0, "+18.300", "S183"),
        ("LJ_L225_N1", 74200.0, 36000.0, 74200.0, 46000.0, 300.0, 700.0, "+22.500", "S225"),
        ("LJ_L225_N2", 79000.0, 36000.0, 79000.0, 46000.0, 300.0, 700.0, "+22.500", "S225"),
        ("LJ_L260_S1", 75600.0, 6000.0, 75600.0, 16000.0, 300.0, 600.0, "+26.000", "S260"),
        ("LJ_L300_S1", 75000.0, 6000.0, 75000.0, 16000.0, 300.0, 600.0, "+30.000", "S300"),
        ("LJ_L300_M1", 71600.0, 21200.0, 81600.0, 21200.0, 400.0, 500.0, "+30.000", "S300"),
    ]
    for bcode, x1, y1, x2, y2, w, d, lvl, sh in secondary_rc:
        _add_rc_beam(bcode, x1, y1, x2, y2, w, d, lvl, sh, f"{lvl} 次梁")

    # +30.000m Steel infill beams (GCL1/GCL2/GCL3 clear of 4 roof openings)
    for gi, (gx1, gy1, gx2, gy2, gsec) in enumerate(
        [
            (74500.0, 26000.0, 74500.0, 36000.0, gcl2_sec),
            (78800.0, 26000.0, 78800.0, 36000.0, gcl2_sec),
            (71600.0, 28500.0, 81600.0, 28500.0, gcl3_sec),
            (71600.0, 31500.0, 81600.0, 31500.0, gcl3_sec),
            (71600.0, 33800.0, 81600.0, 33800.0, gcl3_sec),
        ],
        1,
    ):
        _add_st_beam(f"LJ_300_GCL{gi}", gx1, gy1, gx2, gy2, gsec, "+30.000", "S300", "+30.000m钢补空次梁")

    # 6. Five Steel Mezzanines (+10.100 / +15.350 / +20.300 / +21.100 / +24.600m) - 5mm Checkered Plate + Q355B Beams
    mezz_specs: list[
        tuple[
            str,
            float,
            float,
            float,
            float,
            list[Any],
            list[tuple[str, float, float, float, float, SectionSpec]],
        ]
    ] = [
        (
            "+10.100",
            71150.0,
            39950.0,
            82050.0,
            49700.0,
            [
                (72950.0, 41830.0, 73690.0, 43370.0),
                (76050.0, 43900.0, 77150.0, 45700.0),
                (76245.0, 47230.0, 76985.0, 48770.0),
                (79680.0, 41834.0, 80420.0, 43374.0),
            ],
            [
                ("GL1_S", 71600.0, 40100.0, 81600.0, 40100.0, gl1_sec),
                ("GL1_N", 71600.0, 49550.0, 81600.0, 49550.0, gl1_sec),
                ("GL1_M", 71600.0, 46000.0, 81600.0, 46000.0, gl1_sec),
                ("GL1_W", 71600.0, 40100.0, 71600.0, 49550.0, gl1_sec),
                ("GL1_E", 81600.0, 40100.0, 81600.0, 49550.0, gl1_sec),
                ("GCL3_1", 71600.0, 41650.0, 81600.0, 41650.0, gcl3_sec),
                ("GCL3_2", 71600.0, 43600.0, 81600.0, 43600.0, gcl3_sec),
                ("GCL3_3", 71600.0, 47000.0, 81600.0, 47000.0, gcl3_sec),
                ("GCL3_4", 74000.0, 40100.0, 74000.0, 49550.0, gcl3_sec),
                ("GCL3_5", 79200.0, 40100.0, 79200.0, 49550.0, gcl3_sec),
            ],
        ),
        (
            "+15.350",
            72350.0,
            26000.0,
            80850.0,
            36000.0,
            [
                [(74600.0, 26200.0), (79650.0, 26200.0), (79650.0, 31100.0), (76800.0, 31100.0), (76800.0, 30200.0), (74600.0, 30200.0)],
                (76850.0, 34080.0, 77350.0, 34580.0),
            ],
            [
                ("GCL1_S", 72500.0, 26100.0, 80700.0, 26100.0, gcl1_sec),
                ("GCL1_N", 72500.0, 35900.0, 80700.0, 35900.0, gcl1_sec),
                ("GCL1_W", 72500.0, 26100.0, 72500.0, 35900.0, gcl1_sec),
                ("GCL1_E", 80700.0, 26100.0, 80700.0, 35900.0, gcl1_sec),
                ("GCL2_1", 72500.0, 31350.0, 80700.0, 31350.0, gcl2_sec),
                ("GCL2_2", 72500.0, 33000.0, 80700.0, 33000.0, gcl2_sec),
                ("GCL2_3", 74400.0, 26100.0, 74400.0, 35900.0, gcl2_sec),
                ("GCL2_4", 79850.0, 26100.0, 79850.0, 35900.0, gcl2_sec),
            ],
        ),
        (
            "+20.300",
            71150.0,
            5550.0,
            82050.0,
            16450.0,
            [(74400.0, 6400.0, 76200.0, 7800.0)],
            [
                ("GCL1_S", 71600.0, 6000.0, 81600.0, 6000.0, gcl1_sec),
                ("GCL1_N", 71600.0, 16000.0, 81600.0, 16000.0, gcl1_sec),
                ("GCL1_1", 71600.0, 8100.0, 81600.0, 8100.0, gcl1_sec),
                ("GCL1_2", 71600.0, 11360.0, 81600.0, 11360.0, gcl1_sec),
                ("GCL1_3", 71600.0, 14560.0, 81600.0, 14560.0, gcl1_sec),
                ("GCL3_W", 74150.0, 6000.0, 74150.0, 16000.0, gcl3_sec),
                ("GCL3_E", 76450.0, 6000.0, 76450.0, 16000.0, gcl3_sec),
                ("GCL3_E2", 79600.0, 6000.0, 79600.0, 16000.0, gcl3_sec),
            ],
        ),
        (
            "+21.100",
            71150.0,
            25550.0,
            82050.0,
            36450.0,
            [[(74600.0, 26200.0), (79600.0, 26200.0), (79600.0, 31200.0), (77350.0, 31200.0), (77350.0, 30200.0), (74600.0, 30200.0)]],
            [
                ("GCL1_S", 71600.0, 26000.0, 81600.0, 26000.0, gcl1_sec),
                ("GCL1_N", 71600.0, 36000.0, 81600.0, 36000.0, gcl1_sec),
                ("GCL1_M", 71600.0, 31360.0, 81600.0, 31360.0, gcl1_sec),
                ("GCL1_M2", 71600.0, 34535.0, 81600.0, 34535.0, gcl1_sec),
                ("GCL2_W", 74300.0, 26000.0, 74300.0, 36000.0, gcl2_sec),
                ("GCL1_E", 79850.0, 26000.0, 79850.0, 36000.0, gcl1_sec),
            ],
        ),
        (
            "+24.600",
            72350.0,
            26000.0,
            79750.0,
            34200.0,
            [(74650.0, 26250.0, 79550.0, 31150.0)],
            [
                ("GCL1_S", 72500.0, 26100.0, 79650.0, 26100.0, gcl1_sec),
                ("GCL1_N", 72500.0, 34100.0, 79650.0, 34100.0, gcl1_sec),
                ("GCL1_W", 72500.0, 26100.0, 72500.0, 34100.0, gcl1_sec),
                ("GCL1_E", 79650.0, 26100.0, 79650.0, 34100.0, gcl1_sec),
                ("GCL2_1", 72500.0, 31360.0, 79650.0, 31360.0, gcl2_sec),
                ("GCL2_2", 72500.0, 32960.0, 79650.0, 32960.0, gcl2_sec),
                ("GCL2_W", 74400.0, 26100.0, 74400.0, 34100.0, gcl2_sec),
            ],
        ),
    ]
    for mlvl, x0, y0, x1, y1, mholes, mbeams in mezz_specs:
        mtag = mlvl.replace("+", "").replace(".", "")
        hole_loops = [
            _rect_pts(*h) if isinstance(h, tuple) else [Point2D(x_mm=px, y_mm=py) for px, py in h]
            for h in mholes
        ]
        _add_poly_slab(
            f"LJ_MEZZ_{mtag}",
            _rect_pts(x0, y0, x1, y1),
            hole_loops,
            12.0,
            mlvl,
            f"GL{mtag}",
            f"{mlvl}m花纹钢板钢结构夹层",
            mat="STEEL_PLATE",
        )
        for mbc, bx1, by1, bx2, by2, bsec in mbeams:
            _add_st_beam(f"LJ_MZ{mtag}_{mbc}", bx1, by1, bx2, by2, bsec, mlvl, f"GL{mtag}", f"{mlvl}m夹层钢梁")

    # 7. North Steel Frame Extension (+22.3/+25.5 tie beams + +30.0~+29.3m 5% Single-Slope Canopy)
    for t_z, tlvl, t_off, ttag in ((22300.0, "+22.500", -200.0, "223"), (25500.0, "+26.000", -500.0, "255")):
        _add_st_beam(f"LJ_GL3_N{ttag}", 71600.0, 50000.0, 81600.0, 50000.0, gl3_sec, tlvl, "S225/260", f"+{t_z/1000:.1f}m钢连梁", z_off=t_off)
        _add_st_beam(f"LJ_GL4_W{ttag}", 71600.0, 46000.0, 71600.0, 50000.0, gl4_sec, tlvl, "S225/260", f"+{t_z/1000:.1f}m纵向钢梁", z_off=t_off)
        _add_st_beam(f"LJ_GL4_E{ttag}", 81600.0, 46000.0, 81600.0, 50000.0, gl4_sec, tlvl, "S225/260", f"+{t_z/1000:.1f}m纵向钢梁", z_off=t_off)

    def _north_roof_z(y_mm: float) -> float:
        return 30000.0 - 0.05 * max(0.0, y_mm - 36000.0)

    for ax_x, ax_lbl in ((71600.0, "A"), (81600.0, "B")):
        _add_st_beam(
            f"LJ_NR_GL3_{ax_lbl}",
            ax_x,
            36000.0,
            ax_x,
            50000.0,
            gl3_sec,
            "+30.000",
            "S300_RF",
            "北侧接高斜钢屋面梁",
            z_off=0.0,
            end_z_off=-700.0,
        )
    for ry, rtag in ((43000.0, "Y43"), (50000.0, "Y50")):
        z_ry = _north_roof_z(ry)
        _add_st_beam(f"LJ_NR_GL3_{rtag}", 71600.0, ry, 81600.0, ry, gl3_sec, "+30.000", "S300_RF", "北屋面横向钢梁", z_off=z_ry - 30000.0)
    # Purlins LT1 (9 rows Y=36000..50000 @ 1750mm) + Horizontal X-bracing Φ24
    for pi in range(9):
        py = 36000.0 + 1750.0 * pi
        pz = _north_roof_z(py) + 250.0  # purlin underside rests flush on GL3 top
        _add_st_beam(f"LJ_NR_LT1_{pi+1}", 71400.0, py, 81700.0, py, lt1_sec, "+30.000", "S300_RF", "30m屋面檩条LT1", z_off=pz - 30000.0, mat="PURLIN_GALV")
    for bi, (ya, yb) in enumerate(((36000.0, 43000.0), (43000.0, 50000.0)), 1):
        za = _north_roof_z(ya) - 100.0 - 30000.0
        zb = _north_roof_z(yb) - 100.0 - 30000.0
        _add_st_beam(f"LJ_NR_SC{bi}_D1", 71600.0, ya, 81600.0, yb, brace_d24, "+30.000", "S300_RF", "30m屋面水平支撑Φ24", z_off=za, end_z_off=zb, mat="BRACING_STEEL")
        _add_st_beam(f"LJ_NR_SC{bi}_D2", 71600.0, yb, 81600.0, ya, brace_d24, "+30.000", "S300_RF", "30m屋面水平支撑Φ24", z_off=zb, end_z_off=za, mat="BRACING_STEEL")
    slabs.append(
        SlabElement(
            business_id=make_business_id(project_id, "slab", "LJ_ROOF_N30"),
            code="LJ_ROOF_N30",
            boundary_mm=_rect_pts(71400.0, 36400.0, 81700.0, 50100.0),
            thickness_mm=80.0,
            reference_level="+30.000",
            z_offset_mm=-370.0,
            slope_start_mm=Point2D(x_mm=76550.0, y_mm=50000.0),
            slope_end_mm=Point2D(x_mm=76550.0, y_mm=36000.0),
            slope_ratio=0.05,
            material="CLADDING_ROOF",
            source=_sref("S300_RF", "北侧接高5%单坡压型钢板屋面", "0.75厚压型钢板"),
        )
    )

    # 8. Top +35.000m Steel Gable Canopy (Bays 4~6: Y=20700, 26000, 30000)
    for ry, rtag in ((20700.0, "207"), (26000.0, "260"), (30000.0, "300")):
        _add_st_beam(f"LJ_35_GL4_W{rtag}", 71600.0, ry, 76600.0, ry, gl4_sec, "+35.000", "S350", "35m双坡屋架西坡", z_off=0.0, end_z_off=250.0)
        _add_st_beam(f"LJ_35_GL4_E{rtag}", 76600.0, ry, 81600.0, ry, gl4_sec, "+35.000", "S350", "35m双坡屋架东坡", z_off=250.0, end_z_off=0.0)
    _add_st_beam("LJ_35_GL4_A", 71600.0, 20700.0, 71600.0, 30000.0, gl4_sec, "+35.000", "S350", "35m檐口系梁A")
    _add_st_beam("LJ_35_GL4_B", 81600.0, 20700.0, 81600.0, 30000.0, gl4_sec, "+35.000", "S350", "35m檐口系梁B")
    _add_st_beam("LJ_35_GCL3_R", 76600.0, 20700.0, 76600.0, 30000.0, gcl3_sec, "+35.000", "S350", "35m屋脊钢梁", z_off=250.0)
    for pi in range(5):
        off_x = 1250.0 * pi
        for side, px in (("W", 71600.0 + off_x), ("E", 81600.0 - off_x)):
            pz_off = 0.05 * off_x + 250.0
            _add_st_beam(f"LJ_35_LT3_{side}{pi+1}", px, 20200.0, px, 30500.0, lt3_sec, "+35.000", "S350", "35m屋面檩条LT3", z_off=pz_off, mat="PURLIN_GALV")
    for bi, (ya, yb) in enumerate(((20700.0, 26000.0), (26000.0, 30000.0)), 1):
        _add_st_beam(f"LJ_35_SC{bi}_D1", 71600.0, ya, 76600.0, yb, brace_d24, "+35.000", "S350", "35m水平支撑Φ24", z_off=-100.0, end_z_off=150.0, mat="BRACING_STEEL")
        _add_st_beam(f"LJ_35_SC{bi}_D2", 71600.0, yb, 76600.0, ya, brace_d24, "+35.000", "S350", "35m水平支撑Φ24", z_off=-100.0, end_z_off=150.0, mat="BRACING_STEEL")
        _add_st_beam(f"LJ_35_SC{bi}_E1", 76600.0, ya, 81600.0, yb, brace_d24, "+35.000", "S350", "35m水平支撑Φ24", z_off=150.0, end_z_off=-100.0, mat="BRACING_STEEL")
        _add_st_beam(f"LJ_35_SC{bi}_E2", 76600.0, yb, 81600.0, ya, brace_d24, "+35.000", "S350", "35m水平支撑Φ24", z_off=150.0, end_z_off=-100.0, mat="BRACING_STEEL")
    for s_tag, sx0, sx1, s_start_x in (("W", 70950.0, 76600.0, 71600.0), ("E", 76600.0, 82250.0, 81600.0)):
        slabs.append(
            SlabElement(
                business_id=make_business_id(project_id, "slab", f"LJ_ROOF_35_{s_tag}"),
                code=f"LJ_ROOF_35_{s_tag}",
                boundary_mm=_rect_pts(sx0, 20200.0, sx1, 30500.0),
                thickness_mm=80.0,
                reference_level="+35.000",
                z_offset_mm=330.0,
                slope_start_mm=Point2D(x_mm=s_start_x, y_mm=25350.0),
                slope_end_mm=Point2D(x_mm=76600.0, y_mm=25350.0),
                slope_ratio=0.05,
                material="CLADDING_ROOF",
                source=_sref("S350", "顶部+35.0m双坡彩钢雨棚", "5%双坡压型钢板屋面"),
            )
        )

    # 9. Exterior & Interior 15J401 Steel Staircases, Intermediate/Cantilever Landings & Zero-Floating Guardrails
    # 9A. East Exterior Inline Stairway (X=[82050,83050], w=1000mm, 45° Southward relay, 6 stories 0->30.0m)
    for ci, cy in enumerate((35395.0, 36845.0), 1):
        cols.append(
            ColumnElement(
                business_id=make_business_id(project_id, "column", f"LJ_STE_COL:{ci}"),
                code=f"LJ_STE_COL{ci}",
                center_mm=Point2D(x_mm=82975.0, y_mm=cy),
                section=st_col_sec,
                base_level="-1.500",
                top_level="+28.000",
                material="Q355B",
                source=_sref("JG_E", "东侧室外钢梯中转平台支撑立柱", st_col_sec.raw_text, arch=True),
            )
        )
    # Ground arrival pad at east stair foot + north exterior stair foot
    _add_rc_slab("LJ_STE_PAD0", _rect_pts(82050.0, 39920.0, 83050.0, 41200.0), [], 40.0, "±0.000", "JG_E", "东室外钢梯地面起步垫台", mat="C30", arch=True)
    _add_rc_slab("LJ_STN_PAD0", _rect_pts(79865.0, 60250.0, 81300.0, 61250.0), [], 40.0, "±0.000", "JG_N", "北室外钢梯地面起步垫台", mat="C30", arch=True)

    east_story_specs = [
        # (idx, blvl, z0, mlvl, zm, tlvl, z1, y_dep1, y_mid1, y_mid0, y_arr1, y_arr0)
        (1, "±0.000", 0.0, "+3.000", 3000.0, "+7.000", 7000.0, 41200.0, 39920.0, 31320.0, 31320.0, 30200.0),
        (2, "+7.000", 7000.0, "+10.000", 10000.0, "+12.500", 12500.0, 41200.0, 39920.0, 32820.0, 32820.0, 31600.0),
        (3, "+12.500", 12500.0, "+15.500", 15500.0, "+18.300", 18300.0, 41200.0, 39920.0, 32520.0, 32520.0, 31300.0),
        (4, "+18.300", 18300.0, "+20.400", 20400.0, "+22.500", 22500.0, 40300.0, 39020.0, 33220.0, 33220.0, 32000.0),
        (5, "+22.500", 22500.0, "+24.250", 24250.0, "+26.000", 26000.0, 39950.0, 38670.0, 33570.0, 33570.0, 32350.0),
        (6, "+26.000", 26000.0, "+28.000", 28000.0, "+30.000", 30000.0, 40200.0, 38920.0, 33320.0, 33320.0, 32100.0),
    ]
    east_rail_gaps_by_z: dict[float, list[tuple[float, float]]] = {}
    for idx_e, blvl, z0, mlvl, zm, tlvl, z1, yd1, ym1, ym0, ya1, ya0 in east_story_specs:
        if z0 > 0.0:
            _add_rc_slab(f"LJ_STE_DEP_{idx_e}", _rect_pts(82050.0, ym1, 83050.0, yd1), [], 12.0, blvl, "JG_E", f"东室外钢梯{blvl}起步花纹钢板挑台", mat="STEEL_PLATE", arch=True)
            _add_st_beam(f"LJ_STE_DEP_BM{idx_e}", 81600.0, yd1 - 150.0, 83050.0, yd1 - 150.0, gcl3_sec, blvl, "JG_E", f"东室外挑台悬臂梁{blvl}")
            east_rail_gaps_by_z.setdefault(z0, []).append((ym1 - 60.0, yd1 + 60.0))
        _add_rc_slab(f"LJ_STE_MID_{idx_e}", _rect_pts(82050.0, 35320.0, 83050.0, 36920.0), [], 12.0, mlvl, "JG_E", f"东室外钢梯{mlvl}中转花纹钢板平台", mat="STEEL_PLATE", arch=True)
        _add_rc_slab(f"LJ_STE_ARR_{idx_e}", _rect_pts(82050.0, ya0, 83050.0, ya1), [], 12.0, tlvl, "JG_E", f"东室外钢梯{tlvl}到达花纹钢板挑台", mat="STEEL_PLATE", arch=True)
        _add_st_beam(f"LJ_STE_ARR_BM{idx_e}", 81600.0, ya0 + 150.0, 83050.0, ya0 + 150.0, gcl3_sec, tlvl, "JG_E", f"东室外挑台悬臂梁{tlvl}")
        east_rail_gaps_by_z.setdefault(z1, []).append((ya0 - 60.0, ya1 + 60.0))

        _add_stair(f"LJ_STE_{idx_e}A", 82550.0, ym1, 82550.0, 36920.0, 1000.0, z0, zm, f"东室外钢梯{blvl}->{mlvl}上半跑")
        _add_stair(f"LJ_STE_{idx_e}B", 82550.0, 35320.0, 82550.0, ya1, 1000.0, zm, z1, f"东室外钢梯{mlvl}->{tlvl}下半跑")
        # Outer east handrail (follows start landing -> flight A -> mid landing -> flight B -> arrival landing + return)
        _add_rail(
            f"LJ_STE_RL_OUT_{idx_e}",
            [
                (82050.0, yd1 - 40.0, z0),
                (83010.0, yd1 - 40.0, z0),
                (83010.0, ym1, z0),
                (83010.0, 36920.0, zm),
                (83010.0, 35320.0, zm),
                (83010.0, ya1, z1),
                (83010.0, ya0 + 40.0, z1),
                (82050.0, ya0 + 40.0, z1),
            ],
            f"东室外钢梯外侧护栏{idx_e}",
            h=1100.0,
        )
        # Inner west handrail (only along sloped flights + mid landing so departures/arrivals at X=82050 stay wide open!)
        _add_rail(
            f"LJ_STE_RL_IN_{idx_e}",
            [
                (82090.0, ym1, z0),
                (82090.0, 36920.0, zm),
                (82090.0, 35320.0, zm),
                (82090.0, ya1, z1),
            ],
            f"东室外钢梯内侧扶手{idx_e}",
            h=1100.0,
        )

    # 9B. North Exterior Inline Stairway (Y=[60250,61250], w=1000mm, 59° Westward relay, 0->18.3m)
    for ci, cx in enumerate((75380.0, 77630.0), 1):
        cols.append(
            ColumnElement(
                business_id=make_business_id(project_id, "column", f"LJ_STN_COL:{ci}"),
                code=f"LJ_STN_COL{ci}",
                center_mm=Point2D(x_mm=cx, y_mm=61175.0),
                section=st_col_sec,
                base_level="-1.500",
                top_level="+3.500",
                material="Q355B",
                source=_sref("JG_N", "北侧室外钢梯3.5m中转平台立柱", st_col_sec.raw_text, arch=True),
            )
        )
    _add_rc_slab("LJ_STN_MID_35", _rect_pts(75305.0, 60250.0, 77705.0, 61250.0), [], 12.0, "+3.500", "JG_N", "北室外钢梯+3.500m花纹钢板中转平台", mat="STEEL_PLATE", arch=True)
    for nlvl, x0_p, x1_p, ltag in (
        ("+7.000", 71650.0, 73205.0, "ARR_70"),
        ("+7.000", 76505.0, 78150.0, "DEP_70"),
        ("+12.500", 71650.0, 73205.0, "ARR_125"),
        ("+12.500", 76685.0, 78300.0, "DEP_125"),
        ("+18.300", 71650.0, 73205.0, "ARR_183"),
    ):
        _add_rc_slab(f"LJ_STN_{ltag}", _rect_pts(x0_p, 60250.0, x1_p, 61250.0), [], 12.0, nlvl, "JG_N", f"北室外钢梯花纹钢板挑台{nlvl}", mat="STEEL_PLATE", arch=True)
        _add_st_beam(f"LJ_STN_BM_{ltag}", 0.5 * (x0_p + x1_p), 60000.0, 0.5 * (x0_p + x1_p), 61250.0, gcl3_sec, nlvl, "JG_N", f"北室外挑台悬臂梁{nlvl}")

    north_rail_gaps_by_z: dict[float, list[tuple[float, float]]] = {
        7000.0: [(71600.0, 73260.0), (76450.0, 78200.0)],
        12500.0: [(71600.0, 73260.0), (76630.0, 78350.0)],
        18300.0: [(71600.0, 73260.0)],
    }
    _add_stair("LJ_STN_1A", 79865.0, 60750.0, 77705.0, 60750.0, 1000.0, 0.0, 3500.0, "北室外钢梯±0.0->+3.5")
    _add_stair("LJ_STN_1B", 75305.0, 60750.0, 73205.0, 60750.0, 1000.0, 3500.0, 7000.0, "北室外钢梯+3.5->+7.0")
    _add_stair("LJ_STN_2", 76505.0, 60750.0, 73205.0, 60750.0, 1000.0, 7000.0, 12500.0, "北室外钢梯+7.0->+12.5")
    _add_stair("LJ_STN_3", 76685.0, 60750.0, 73205.0, 60750.0, 1000.0, 12500.0, 18300.0, "北室外钢梯+12.5->+18.3")

    _add_rail("LJ_STN_RL_OUT_1", [(81250.0, 60250.0, 0.0), (81250.0, 61210.0, 0.0), (79865.0, 61210.0, 0.0), (77705.0, 61210.0, 3500.0), (75305.0, 61210.0, 3500.0), (73205.0, 61210.0, 7000.0), (71690.0, 61210.0, 7000.0), (71690.0, 60250.0, 7000.0)], "北室外钢梯1层外护栏", h=1100.0)
    _add_rail("LJ_STN_RL_IN_1", [(79865.0, 60290.0, 0.0), (77705.0, 60290.0, 3500.0), (75305.0, 60290.0, 3500.0), (73205.0, 60290.0, 7000.0)], "北室外钢梯1层内扶手", h=1100.0)
    _add_rail("LJ_STN_RL_OUT_2", [(78110.0, 60250.0, 7000.0), (78110.0, 61210.0, 7000.0), (76505.0, 61210.0, 7000.0), (73205.0, 61210.0, 12500.0), (71690.0, 61210.0, 12500.0), (71690.0, 60250.0, 12500.0)], "北室外钢梯2层外护栏", h=1100.0)
    _add_rail("LJ_STN_RL_IN_2", [(76505.0, 60290.0, 7000.0), (73205.0, 60290.0, 12500.0)], "北室外钢梯2层内扶手", h=1100.0)
    _add_rail("LJ_STN_RL_OUT_3", [(78260.0, 60250.0, 12500.0), (78260.0, 61210.0, 12500.0), (76685.0, 61210.0, 12500.0), (73205.0, 61210.0, 18300.0), (71690.0, 61210.0, 18300.0), (71690.0, 60250.0, 18300.0)], "北室外钢梯3层外护栏", h=1100.0)
    _add_rail("LJ_STN_RL_IN_3", [(76685.0, 60290.0, 12500.0), (73205.0, 60290.0, 18300.0)], "北室外钢梯3层内扶手", h=1100.0)

    # 9C. West Upper Exterior Inline Stairway (X=[70150,71150], w=1000mm, staggered North->South relay 18.3->30.0m)
    west_plats = [
        (0, "+18.300", 18300.0, 38900.0, 40100.0),
        (1, "+22.500", 22500.0, 34180.0, 36380.0),
        (2, "+26.000", 26000.0, 30880.0, 32080.0),
        (3, "+30.000", 30000.0, 25500.0, 26880.0),
    ]
    west_rail_gaps_by_z: dict[float, list[tuple[float, float]]] = {}
    for w_idx, wlvl, wz, wy0, wy1 in west_plats:
        _add_rc_slab(f"LJ_STW_LAND_{w_idx}", _rect_pts(70150.0, wy0, 71150.0, wy1), [], 12.0, wlvl, "JG_W", f"西侧室外钢梯花纹钢板挑台{wlvl}", mat="STEEL_PLATE", arch=True)
        _add_st_beam(f"LJ_STW_BM_{w_idx}", 70150.0, 0.5 * (wy0 + wy1), 71600.0, 0.5 * (wy0 + wy1), gcl3_sec, wlvl, "JG_W", f"西侧挑台悬臂梁{wlvl}")
        west_rail_gaps_by_z.setdefault(wz, []).append((wy0 - 60.0, wy1 + 60.0))

    _add_stair("LJ_STW_1", 70650.0, 38900.0, 70650.0, 36380.0, 1000.0, 18300.0, 22500.0, "西室外钢梯18.3->22.5(59°)")
    _add_stair("LJ_STW_2", 70650.0, 34180.0, 70650.0, 32080.0, 1000.0, 22500.0, 26000.0, "西室外钢梯22.5->26.0(59°)")
    _add_stair("LJ_STW_3", 70650.0, 30880.0, 70650.0, 26880.0, 1000.0, 26000.0, 30000.0, "西室外钢梯26.0->30.0(45°)")
    _add_rail(
        "LJ_STW_RL_OUT",
        [
            (71150.0, 40060.0, 18300.0),
            (70190.0, 40060.0, 18300.0),
            (70190.0, 38900.0, 18300.0),
            (70190.0, 36380.0, 22500.0),
            (70190.0, 34180.0, 22500.0),
            (70190.0, 32080.0, 26000.0),
            (70190.0, 30880.0, 26000.0),
            (70190.0, 26880.0, 30000.0),
            (70190.0, 25540.0, 30000.0),
            (71150.0, 25540.0, 30000.0),
        ],
        "西室外钢梯连续外护栏",
        h=1100.0,
    )
    for wi, (wy_a, z_a, wy_b, z_b) in enumerate(((38900.0, 18300.0, 36380.0, 22500.0), (34180.0, 22500.0, 32080.0, 26000.0), (30880.0, 26000.0, 26880.0, 30000.0)), 1):
        _add_rail(f"LJ_STW_RL_IN_{wi}", [(71110.0, wy_a, z_a), (71110.0, wy_b, z_b)], f"西室外钢梯内侧扶手{wi}", h=1100.0)

    # 9D. All 7 Interior Steel Stairs (15J401) + +10.100m SW Corner Landing + Dual Handrails
    _add_rc_slab("LJ_LAND_101", _rect_pts(71575.0, 38950.0, 72800.0, 39950.0), [], 12.0, "+10.100", "GL101", "+10.100m西南转角花纹钢板休息平台", mat="STEEL_PLATE", arch=True)
    _add_st_beam("LJ_LAND_101_BM", 71600.0, 39020.0, 72800.0, 39020.0, gcl3_sec, "+10.100", "GL101", "+10.100m转角平台边梁")
    _add_rail("LJ_LAND_101_RL", [(71625.0, 39950.0, 10100.0), (71625.0, 39000.0, 10100.0), (72800.0, 39000.0, 10100.0)], "+10.100m转角平台护栏", h=1100.0)

    interior_stairs = [
        # code, x1, y1, x2, y2, w, z0, z1, title
        ("LJ_ST_I1", 75900.0, 39450.0, 72800.0, 39450.0, 800.0, 7000.0, 10100.0, "7.0->10.1夹层钢梯(T2B08a-3.1)"),
        ("LJ_ST_I2", 79650.0, 30625.0, 76800.0, 30625.0, 800.0, 12500.0, 15350.0, "12.5->15.35夹层钢梯(T2B08a-2.85)"),
        ("LJ_ST_I3", 80150.0, 30650.0, 77200.0, 30650.0, 800.0, 15350.0, 18300.0, "15.35->18.3夹层钢梯(T2B08a-2.95)"),
        ("LJ_ST_I4", 73500.0, 18450.0, 73500.0, 16450.0, 800.0, 18300.0, 20300.0, "18.3->20.3夹层钢梯(T2B08a-2.0)"),
        ("LJ_ST_I5", 80250.0, 30650.0, 77350.0, 30650.0, 800.0, 18300.0, 21100.0, "18.3->21.1夹层钢梯(T2B08a-2.80)"),
        ("LJ_ST_I6", 73550.0, 27750.0, 73550.0, 26300.0, 800.0, 21100.0, 22500.0, "21.1->22.5夹层钢梯(T2B08a-1.4)"),
        ("LJ_ST_I7", 73400.0, 32800.0, 73400.0, 34250.0, 800.0, 24600.0, 26000.0, "24.6->26.0夹层钢梯(T2B08a-1.4)"),
    ]
    for stc, sx1, sy1, sx2, sy2, sw, sz0, sz1, stitle in interior_stairs:
        _add_stair(stc, sx1, sy1, sx2, sy2, sw, sz0, sz1, stitle)
        half = sw * 0.5 - 30.0
        if abs(sy1 - sy2) < 1.0:
            _add_rail(f"{stc}_HR_S", [(sx1, sy1 - half, sz0), (sx2, sy2 - half, sz1)], f"{stitle}南扶手", h=1100.0)
            _add_rail(f"{stc}_HR_N", [(sx1, sy1 + half, sz0), (sx2, sy2 + half, sz1)], f"{stitle}北扶手", h=1100.0)
        else:
            _add_rail(f"{stc}_HR_W", [(sx1 - half, sy1, sz0), (sx2 - half, sy2, sz1)], f"{stitle}西扶手", h=1100.0)
            _add_rail(f"{stc}_HR_E", [(sx1 + half, sy1, sz0), (sx2 + half, sy2, sz1)], f"{stitle}东扶手", h=1100.0)

    # 10. Zero-Floating Perimeter & Void Guardrails LG11-1200 (interval-clipped cleanly around all stair entries & pipes)
    def _subtract_gaps(a0: float, a1: float, gaps: list[tuple[float, float]]) -> list[tuple[float, float]]:
        segs = [(a0, a1)]
        for g0, g1 in sorted(gaps):
            nxt: list[tuple[float, float]] = []
            for s0, s1 in segs:
                if g1 <= s0 or g0 >= s1:
                    nxt.append((s0, s1))
                else:
                    if g0 - s0 >= 250.0:
                        nxt.append((s0, g0))
                    if s1 - g1 >= 250.0:
                        nxt.append((g1, s1))
            segs = nxt
        return segs

    def _add_clipped_edge_rail(prefix: str, axis: str, fix_c: float, c0: float, c1: float, rz: float, gaps: list[tuple[float, float]], title: str) -> None:
        for gi, (sa, sb) in enumerate(_subtract_gaps(c0, c1, gaps), 1):
            p0 = (sa, fix_c, rz) if axis == "X" else (fix_c, sa, rz)
            p1 = (sb, fix_c, rz) if axis == "X" else (fix_c, sb, rz)
            _add_rail(f"{prefix}_{gi}", [p0, p1], title)

    # Concrete floor perimeters (7.0..30.0m) + Steel mezzanine perimeters (10.1..24.6m)
    perim_specs = [
        ("7.0", 7000.0, 71150.0, 82050.0, 5550.0, 60250.0, False, []),
        ("10.1", 10100.0, 71150.0, 82050.0, 39950.0, 49700.0, False, [("S", 71575.0, 72850.0)]),
        ("12.5", 12500.0, 71150.0, 82050.0, 5550.0, 60250.0, True, []),
        ("15.35", 15350.0, 72350.0, 80850.0, 26000.0, 36000.0, False, [("S", 72660.0, 72940.0)]),
        ("18.3", 18300.0, 71150.0, 82050.0, 5550.0, 60250.0, True, []),
        ("20.3", 20300.0, 71150.0, 82050.0, 5550.0, 16450.0, True, [("N", 73050.0, 73950.0)]),
        ("21.1", 21100.0, 71150.0, 82050.0, 25550.0, 36450.0, True, [("S", 72480.0, 73120.0), ("N", 72480.0, 73120.0)]),
        ("22.5", 22500.0, 71150.0, 82050.0, 5550.0, 46450.0, True, [("S", 71150.0, 82050.0)]),
        ("24.6", 24600.0, 72350.0, 79750.0, 26000.0, 34200.0, False, []),
        ("26.0", 26000.0, 71150.0, 82050.0, 5550.0, 46450.0, True, []),
        ("30.0", 30000.0, 71150.0, 82050.0, 5550.0, 36450.0, True, []),
    ]
    for fl_tag, fl_z, x0, x1, y0, y1, notch_wg, extra_gaps in perim_specs:
        m = 70.0
        s_gaps = [(a, b) for sd, a, b in extra_gaps if sd == "S"]
        n_gaps = list(north_rail_gaps_by_z.get(fl_z, [])) + [(a, b) for sd, a, b in extra_gaps if sd == "N"]
        e_gaps = list(east_rail_gaps_by_z.get(fl_z, []))
        w_gaps = list(west_rail_gaps_by_z.get(fl_z, []))
        if notch_wg and x0 < 71350.0 and y0 < 19600.0 and y1 > 21400.0:
            w_gaps.append((19550.0, 21450.0))
        _add_clipped_edge_rail(f"LJ_RL_P{fl_tag}_S", "X", y0 + m, x0 + m, x1 - m, fl_z, s_gaps, f"{fl_tag}m南缘护栏")
        _add_clipped_edge_rail(f"LJ_RL_P{fl_tag}_N", "X", y1 - m, x0 + m, x1 - m, fl_z, n_gaps, f"{fl_tag}m北缘护栏")
        _add_clipped_edge_rail(f"LJ_RL_P{fl_tag}_E", "Y", x1 - m, y0 + m, y1 - m, fl_z, e_gaps, f"{fl_tag}m东缘护栏")
        _add_clipped_edge_rail(f"LJ_RL_P{fl_tag}_W", "Y", x0 + m, y0 + m, y1 - m, fl_z, w_gaps, f"{fl_tag}m西缘护栏")

    # Void guardrails around interior openings (each edge stays >=70mm inside real slab & clears stairs/NWD items)
    def _rect_rail(rc: str, rx0: float, ry0: float, rx1: float, ry1: float, rz: float, title: str) -> None:
        m = 70.0
        _add_rail(rc, [(rx0 - m, ry0 - m, rz), (rx1 + m, ry0 - m, rz), (rx1 + m, ry1 + m, rz), (rx0 - m, ry1 + m, rz), (rx0 - m, ry0 - m, rz)], title)

    _rect_rail("LJ_RL_V125_A", 71750.0, 16450.0, 79600.0, 25850.0, 12500.0, "12.5m 5~6轴洞口护栏")
    _add_rail("LJ_RL_V125_B", [(79670.0, 30150.0, 12500.0), (79670.0, 26380.0, 12500.0), (71680.0, 26380.0, 12500.0), (71680.0, 35920.0, 12500.0), (79670.0, 35920.0, 12500.0), (79670.0, 31100.0, 12500.0)], "12.5m 4~5轴洞口护栏(避让上楼口)")
    _rect_rail("LJ_RL_V125_C", 71750.0, 36450.0, 79300.0, 45850.0, 12500.0, "12.5m 3~4轴洞口护栏")

    # L-shaped void guardrails on +15.350m, +18.300m, +21.100m leaving stair arrival/departure opening clear
    _add_rail("LJ_RL_V153", [(76730.0, 31170.0, 15350.0), (79720.0, 31170.0, 15350.0), (79720.0, 26130.0, 15350.0), (74530.0, 26130.0, 15350.0), (74530.0, 30270.0, 15350.0), (76730.0, 30270.0, 15350.0)], "15.35m L形洞口护栏")
    _add_rail("LJ_RL_V183_S", [(74130.0, 11800.0, 18300.0), (74130.0, 6130.0, 18300.0), (81220.0, 6130.0, 18300.0), (81220.0, 15820.0, 18300.0), (74130.0, 15820.0, 18300.0), (74130.0, 12320.0, 18300.0)], "18.3m 6~7轴洞口护栏")
    _add_rail("LJ_RL_V183_M_1", [(76200.0, 31220.0, 18300.0), (74530.0, 31220.0, 18300.0), (74530.0, 30270.0, 18300.0), (77130.0, 30270.0, 18300.0)], "18.3m L形楼梯平台围护栏")
    _add_rail("LJ_RL_V183_M_2", [(77200.0, 31220.0, 18300.0), (80270.0, 31220.0, 18300.0), (80270.0, 26130.0, 18300.0), (74530.0, 26130.0, 18300.0), (74530.0, 30150.0, 18300.0)], "18.3m 4~5轴主洞口护栏")
    _add_rail("LJ_RL_V211", [(77280.0, 31270.0, 21100.0), (79670.0, 31270.0, 21100.0), (79670.0, 26130.0, 21100.0), (74530.0, 26130.0, 21100.0), (74530.0, 30270.0, 21100.0), (77280.0, 30270.0, 21100.0)], "21.1m L形洞口护栏")

    _rect_rail("LJ_RL_V225_S", 74100.0, 17400.0, 79400.0, 22600.0, 22500.0, "22.5m 5~6轴洞口护栏")
    # 22.5m 4~5 void: break at CWR-10103-F (Y=[28446,28554]) AND stair LJ_ST_I6 arrival on south edge (X=[73100,74000])
    _add_rail("LJ_RL_V225_M_1", [(73050.0, 26230.0, 22500.0), (72680.0, 26230.0, 22500.0), (72680.0, 28360.0, 22500.0)], "22.5m 4~5轴洞口南西段护栏")
    _add_rail("LJ_RL_V225_M_2", [(72680.0, 28640.0, 22500.0), (72680.0, 35770.0, 22500.0), (80070.0, 35770.0, 22500.0), (80070.0, 26230.0, 22500.0), (74050.0, 26230.0, 22500.0)], "22.5m 4~5轴洞口北东段护栏")
    _rect_rail("LJ_RL_V246", 74650.0, 26250.0, 79550.0, 31150.0, 24600.0, "24.6m夹层洞口护栏")
    _rect_rail("LJ_RL_V260_A", 71700.0, 16200.0, 79100.0, 25550.0, 26000.0, "26.0m 5~6轴洞口护栏")
    # 26.0m 4~5 void: break on north edge at stair LJ_ST_I7 arrival (X=[72950,73850])
    _add_rail("LJ_RL_V260_B", [(72900.0, 34320.0, 26000.0), (72730.0, 34320.0, 26000.0), (72730.0, 26080.0, 26000.0), (80495.0, 26080.0, 26000.0), (80495.0, 34320.0, 26000.0), (73900.0, 34320.0, 26000.0)], "26.0m 4~5轴洞口护栏")
    _rect_rail("LJ_RL_V260_C", 73695.0, 40090.0, 79405.0, 45700.0, 26000.0, "26.0m 3~4轴洞口护栏")
    _rect_rail("LJ_RL_V300_A", 72725.0, 16150.0, 80375.0, 20450.0, 30000.0, "30.0m 5~6轴洞口护栏")

    return cols, beams, walls, slabs, fdns, stairs, railings


def _build_plant_gutters_and_downspouts(
    project_id: str,
    plant_arch_dwg: str,
    masters_dir: Path | None = None,
) -> list[EquipmentElement]:
    """Build 3 CadQuery BRep interior 500x500 parapet gutters & 14 interior DN150 downspouts."""
    base_masters = masters_dir or (Path(__file__).resolve().parents[3] / "output" / project_id / "cadquery_parts" / "_masters")
    south_xs = [2580.0, 12500.0, 20500.0, 29500.0, 37750.0, 47700.0, 54900.0, 63100.0]
    north_l_xs = [2580.0, 12500.0, 20500.0, 29500.0, 37600.0]
    north_h_xs = [63100.0]
    items: list[EquipmentElement] = []

    def _wire_master(
        code: str,
        name: str,
        spec: str,
        sheet_title: str,
        raw_text: str,
        master_key: str,
        origin_xyz: tuple[float, float, float],
        yaw_deg: float,
        fallback_prims: list[EquipmentPrimitive],
    ) -> None:
        ox, oy, oz = origin_xyz
        origin_pt = Point3D(x_mm=round(ox, 2), y_mm=round(oy, 2), z_mm=round(oz, 2))
        m_path = base_masters / master_key / f"{master_key}_manifest.json"
        brep_parts: list[EquipmentBrepPart] = []
        preview_glb = ""
        preview_transform: dict[str, Any] | None = None
        if m_path.exists():
            mf = json.loads(m_path.read_text(encoding="utf-8"))
            brep_parts = [
                EquipmentBrepPart(
                    step_path=p["step_path"],
                    material=p.get("material", "PURLIN_GALV"),
                    part_role=p.get("part_role", "body"),
                    origin_mm=origin_pt,
                    yaw_deg=yaw_deg,
                    mirror_x=False,
                )
                for p in mf.get("parts", [])
            ]
            preview_glb = mf.get("preview_glb_rel", "")
            preview_transform = {"origin_mm": origin_pt.model_dump(), "yaw_deg": yaw_deg, "mirror_x": False}

        items.append(
            EquipmentElement(
                business_id=make_business_id(project_id, "equipment", code),
                code=code,
                name=name,
                equipment_type="architectural_signage",
                zone="plant",
                spec=spec,
                material="PURLIN_GALV",
                anchor_mm=origin_pt,
                primitives=fallback_prims,
                brep_parts=brep_parts,
                keep_nozzles=False,
                preview_glb=preview_glb,
                preview_transform=preview_transform,
                nozzles=[],
                source=SourceRef(file=plant_arch_dwg, sheet_id="A-ROOF", sheet_title=sheet_title, method="deterministic", raw_text=raw_text, confirmation_status="confirmed"),
            )
        )

    for code, name, mkey, org, yaw, flen in (
        ("CLAD_GUTTER_SOUTH", "南侧A轴钢屋面镀锌钢板内天沟", "plant_gutter_south", (-350.0, 0.0, 8660.0), 0.0, 69800.0),
        ("CLAD_GUTTER_NORTH_L", "北侧J轴低跨钢屋面镀锌钢板内天沟", "plant_gutter_north_l", (38260.0, 60000.0, 8660.0), 180.0, 38610.0),
        ("CLAD_GUTTER_NORTH_H", "北侧J轴高跨钢屋面镀锌钢板内天沟", "plant_gutter_north_h", (69450.0, 60000.0, 12460.0), 180.0, 31070.0),
    ):
        sgn = 1.0 if yaw == 0.0 else -1.0
        fb = [EquipmentPrimitive(shape="box", part_role="gutter_body", center_mm=Point3D(x_mm=org[0] + sgn * 0.5 * flen, y_mm=org[1] + sgn * 250.0, z_mm=org[2] + 250.0), size_x_mm=flen, size_y_mm=500.0, size_z_mm=500.0, material="PURLIN_GALV")]
        _wire_master(code, name, "500x500 t>=3mm 镀锌钢板女儿墙内天沟 (17J925-1 2-26)", "屋面排水平面图 女儿墙内天沟", "500x500 镀锌钢板天沟", mkey, org, yaw, fb)

    ds_specs: list[tuple[str, float, float, float, str, float]] = (
        [(f"CLAD_DOWNSPOUT_A{i}", x, 250.0, 0.0, "plant_downspout_dn150_low", 8660.0) for i, x in enumerate(south_xs, 1)]
        + [(f"CLAD_DOWNSPOUT_JL{i}", x, 59750.0, 180.0, "plant_downspout_dn150_low", 8660.0) for i, x in enumerate(north_l_xs, 1)]
        + [(f"CLAD_DOWNSPOUT_JH{i}", x, 59750.0, 180.0, "plant_downspout_dn150_high", 12460.0) for i, x in enumerate(north_h_xs, 1)]
    )
    for code, dx, py, yaw, mkey, gz in ds_specs:
        fb = [EquipmentPrimitive(shape="cylinder", part_role="downspout_pipe", start_mm=Point3D(x_mm=dx, y_mm=py, z_mm=gz), end_mm=Point3D(x_mm=dx, y_mm=py, z_mm=380.0), radius_mm=82.5, material="PURLIN_GALV")]
        _wire_master(code, f"车间屋面DN150镀锌钢内落水管 {code.replace('CLAD_DOWNSPOUT_', '')}", "DN150 (OD165) 镀锌钢管室内立管及底层穿墙外排弯头", "屋面排水平面图 室内DN150落水管", "DN150镀锌钢管", mkey, (dx, py, 0.0), yaw, fb)

    return items


def _build_process_transfer_chutes(
    project_id: str,
    process_dwg: str,
    masters_dir: Path | None = None,
) -> list[EquipmentElement]:
    """Build 25 CadQuery BRep self-fabricated sheet-metal chutes, hoppers & diverter hoods."""
    from bim_ai_studio.cadquery_models.process_chutes import CHUTE_SPECS

    base_masters = masters_dir or (Path(__file__).resolve().parents[3] / "output" / project_id / "cadquery_parts" / "_masters")
    items: list[EquipmentElement] = []
    for cs in CHUTE_SPECS:
        ox, oy, oz = cs.origin_mm
        origin_pt = Point3D(x_mm=round(ox, 2), y_mm=round(oy, 2), z_mm=round(oz, 2))
        m_path = base_masters / cs.master_key / f"{cs.master_key}_manifest.json"
        brep_parts: list[EquipmentBrepPart] = []
        preview_glb = ""
        preview_transform: dict[str, Any] | None = None
        if m_path.exists():
            mf = json.loads(m_path.read_text(encoding="utf-8"))
            brep_parts = [
                EquipmentBrepPart(
                    step_path=p["step_path"],
                    material=p.get("material", "EQUIP_SS304"),
                    part_role=p.get("part_role", "equip_ss304"),
                    origin_mm=origin_pt,
                    yaw_deg=0.0,
                    mirror_x=False,
                )
                for p in mf.get("parts", [])
            ]
            preview_glb = mf.get("preview_glb_rel", "")
            preview_transform = {"origin_mm": origin_pt.model_dump(), "yaw_deg": 0.0, "mirror_x": False}

        items.append(
            EquipmentElement(
                business_id=make_business_id(project_id, "equipment", cs.code),
                code=cs.code,
                name=cs.name,
                equipment_type="transfer_chute",
                zone=cs.zone,
                spec=cs.spec,
                material="EQUIP_SS304",
                anchor_mm=origin_pt,
                primitives=[
                    EquipmentPrimitive(
                        shape="box",
                        part_role="chute_body",
                        center_mm=origin_pt,
                        size_x_mm=500.0,
                        size_y_mm=500.0,
                        size_z_mm=500.0,
                        material="EQUIP_SS304",
                    )
                ],
                brep_parts=brep_parts,
                keep_nozzles=False,
                preview_glb=preview_glb,
                preview_transform=preview_transform,
                nozzles=[],
                source=SourceRef(
                    file=process_dwg,
                    sheet_id="P-CHUTE",
                    sheet_title=cs.sheet_ref,
                    method="deterministic",
                    raw_text=cs.spec,
                    confirmation_status="confirmed",
                ),
            )
        )
    return items


def _build_plant_bridge_crane(
    project_id: str,
    plant_dwg_name: str,
    masters_dir: Path | None = None,
) -> EquipmentElement:
    """Build 1# Workshop Overhead Bridge Crane (Gn=30t, S=28.2m, A7, floor-controlled)."""
    base_masters = masters_dir or (Path(__file__).resolve().parents[3] / "output" / project_id / "cadquery_parts" / "_masters")
    origin_pt = Point3D(x_mm=25000.0, y_mm=900.0, z_mm=6250.0)
    m_path = base_masters / "bridge_crane_30t_28m" / "bridge_crane_30t_28m_manifest.json"
    brep_parts: list[EquipmentBrepPart] = []
    preview_glb = ""
    preview_transform: dict[str, Any] | None = None
    if m_path.exists():
        mf = json.loads(m_path.read_text(encoding="utf-8"))
        brep_parts = [
            EquipmentBrepPart(
                step_path=p["step_path"],
                material=p.get("material", "EQUIP_SAFETY"),
                part_role=p.get("part_role", "body"),
                origin_mm=origin_pt,
                yaw_deg=0.0,
                mirror_x=False,
            )
            for p in mf.get("parts", [])
        ]
        preview_glb = mf.get("preview_glb_rel", "")
        preview_transform = {"origin_mm": origin_pt.model_dump(), "yaw_deg": 0.0, "mirror_x": False}

    fallback_prims = [
        EquipmentPrimitive(
            shape="box",
            part_role="crane_girder",
            center_mm=Point3D(x_mm=25000.0, y_mm=15000.0, z_mm=6800.0),
            size_x_mm=560.0,
            size_y_mm=28200.0,
            size_z_mm=920.0,
            material="EQUIP_SAFETY",
        )
    ]
    return EquipmentElement(
        business_id=make_business_id(project_id, "equipment", "CRANE_1"),
        code="CRANE_1",
        name="1#电动桥式起重机 (航车)",
        equipment_type="bridge_crane",
        zone="plant",
        spec="Gn=30t S=28.2m A7重级 地面操纵 (轨顶+6.250m)",
        material="EQUIP_SAFETY",
        anchor_mm=origin_pt,
        primitives=fallback_prims,
        brep_parts=brep_parts,
        keep_nozzles=False,
        preview_glb=preview_glb,
        preview_transform=preview_transform,
        nozzles=[],
        source=SourceRef(file=plant_dwg_name, sheet_id="S-CRANE", sheet_title="吊车梁平面布置图 1#行车", method="deterministic", raw_text="1#行车 Gn=30t S=28.2m", confirmation_status="confirmed"),
    )


def build_unified_master_model(
    *,
    config: StudioConfig | None = None,
    examples_dir: Path | None = None,
    visible_only: bool = True,
) -> tuple[StructuralProjectModel, dict[str, Any]]:
    """Assemble the complete Plant + Steel Bracing/Purlins + Tower Taper + Real Stairs/Railings + Core Openings."""
    cfg = config or StudioConfig()
    ex_dir = examples_dir or (cfg.project_root / "examples" / "yuntianhua_mvp")
    project_id = "yuntianhua_master"

    plant_dwg = cfg.drawings_dir / PLANT_DWG_NAME
    pit_dwg = cfg.drawings_dir / PIT_DWG_NAME
    equip_dwg = cfg.drawings_dir / EQUIP_DWG_NAME
    tower_struct_dwg = "青海云天化造粒塔结构图26.9.22--修改洞和螺栓.dwg"
    tower_arch_dwg = "造粒塔（第三版）_t3(1).dwg"
    plant_arch_dwg = "生产车间--建筑（第九版图审版后增加1m高度）-26.8.4_t3(4).dwg"

    plant_dxf = Path(convert_dwg_to_dxf(plant_dwg, config=cfg).output_dxf)
    pit_dxf = Path(convert_dwg_to_dxf(pit_dwg, config=cfg).output_dxf)
    equip_dxf = Path(convert_dwg_to_dxf(equip_dwg, config=cfg).output_dxf)

    plant_doc = parse_dxf(plant_dxf)
    plant_sheets = split_sheets(plant_doc)

    # 1. Master levels spine
    master_levels: list[LevelElement] = [
        LevelElement(
            business_id=make_business_id(project_id, "level", name),
            name=name,
            elevation_mm=elev,
            source=SourceRef(
                file=str(plant_dwg.name),
                sheet_id="MASTER",
                sheet_title="全厂统一标高基准",
                raw_text=f"EL={name}",
                method="explicit_user_spec",
                confirmation_status="confirmed",
            ),
        )
        for name, elev in MASTER_ELEVATIONS_MM
    ]

    # 2. Extract Plant S06 & S07 + Footing Detail S08-S10 + Cross-Sheet Verification
    phase2_spec = load_levels_file(ex_dir / "plant_phase2_spec.json")
    auto_fdn_sched = extract_footing_schedule_from_dxf(plant_dxf, plant_sheets)
    phase2_spec["foundation_schedule"] = {**auto_fdn_sched, **(phase2_spec.get("foundation_schedule") or {})}

    model_s06 = extract_structural_project_model(
        plant_dxf,
        phase2_spec,
        project_id=project_id,
        model_version="v1",
        source_dwg=str(plant_dwg),
        sheet_id="S06",
        parsed_doc=plant_doc,
        include_walls=False,
        include_foundations=True,
    )
    model_s07 = extract_structural_project_model(
        plant_dxf,
        phase2_spec,
        project_id=project_id,
        model_version="v1",
        source_dwg=str(plant_dwg),
        title_keyword="挡墙及基础梁平面布置图",
        parsed_doc=plant_doc,
        include_walls=True,
        include_foundations=False,
    )
    cross_report = cross_check_structural_models(model_s06, model_s07)
    dx_shift = float(cross_report.grid_alignment_summary.get("dx_shift_mm", 0.0))
    dy_shift = float(cross_report.grid_alignment_summary.get("dy_shift_mm", 0.0))

    aligned_s06_footings: list[FoundationElement] = [
        FoundationElement.model_validate(
            {
                **fnd.model_dump(),
                "center_mm": Point2D(
                    x_mm=round(fnd.center_mm.x_mm - dx_shift, 2),
                    y_mm=round(fnd.center_mm.y_mm - dy_shift, 2),
                ),
                "payload_hash": "",
            }
        )
        for fnd in model_s06.foundations
    ]

    # 3. Extend Plant H-steel columns to exact stepped roof height + add Gable Wind Columns (KZ)
    full_columns: list[ColumnElement] = []
    roof_col_nodes: list[ColumnElement] = []
    for col in model_s07.columns:
        if _inside_tower_or_core(col.center_mm.x_mm, col.center_mm.y_mm, margin=400.0):
            full_columns.append(col)
            continue
        top_z = _plant_col_top_z_mm(col.center_mm.x_mm, col.center_mm.y_mm)
        ext = ColumnElement.model_validate(
            {
                **col.model_dump(),
                "top_level": "+8.650",
                "top_offset_mm": round(top_z - 8650.0, 2),
                "payload_hash": "",
            }
        )
        full_columns.append(ext)
        roof_col_nodes.append(ext)

    wind_sec = SectionSpec(shape="h_steel", width_mm=280.0, depth_mm=350.0, web_thickness_mm=8.0, flange_thickness_mm=12.0, raw_text="KZ H350x280x8x12")
    wind_ys = [11250.0, 18750.0, 26250.0, 33750.0, 41250.0, 48750.0]
    for gx, g_label in ((0.0, "1"), (69100.0, "10")):
        for wy in wind_ys:
            top_z = _plant_col_top_z_mm(gx, wy)
            full_columns.append(
                ColumnElement(
                    business_id=make_business_id(project_id, "column", f"S12:KZ_{g_label}:{int(wy)}"),
                    code=f"KZ_{g_label}_{int(wy)}",
                    center_mm=Point2D(x_mm=gx, y_mm=wy),
                    section=wind_sec,
                    base_level="±0.000",
                    top_level="+8.650",
                    top_offset_mm=round(top_z - 8650.0, 2),
                    material="Q355B",
                    source=SourceRef(
                        file=str(plant_dwg.name),
                        sheet_id="S33-S35",
                        sheet_title="山墙抗风柱",
                        method="deterministic",
                        raw_text="KZ H350x280x8x12",
                        confirmation_status="confirmed",
                    ),
                )
            )

    # 4. Plant Portal Frame Rafters (GJ-1..7), Tie Beams (XL), 1500mm Purlins (WXL), Wall Girts (QXL), Column/Roof X-Bracing (ZC/SC)
    super_beams: list[BeamElement] = []
    rafter_sec = SectionSpec(shape="h_steel", width_mm=300.0, depth_mm=550.0, web_thickness_mm=14.0, flange_thickness_mm=16.0, raw_text="GJ H550x300x14x16")
    tl1_sec = SectionSpec(shape="double_channel_steel", width_mm=80.0, depth_mm=250.0, web_thickness_mm=8.0, flange_thickness_mm=12.0, raw_text="TL1 2[25a")
    tl1_c25a_sec = SectionSpec(shape="channel_steel", width_mm=78.0, depth_mm=250.0, web_thickness_mm=7.0, flange_thickness_mm=12.0, raw_text="TL1 [25a")
    purlin_sec = SectionSpec(shape="channel_steel", width_mm=75.0, depth_mm=220.0, web_thickness_mm=4.0, flange_thickness_mm=5.0, raw_text="LT1 C220x75x20x2.5")
    girt_sec = SectionSpec(shape="channel_steel", width_mm=75.0, depth_mm=200.0, web_thickness_mm=4.0, flange_thickness_mm=5.0, raw_text="QL1 C200x75x20x2.5")
    xg1_sec = SectionSpec(shape="pipe_steel", diameter_mm=180.0, width_mm=180.0, depth_mm=180.0, web_thickness_mm=5.0, raw_text="XG1 Ø180x5")
    xg2_sec = SectionSpec(shape="pipe_steel", diameter_mm=121.0, width_mm=121.0, depth_mm=121.0, web_thickness_mm=4.0, raw_text="XG2 Ø121x4")
    sc1_sec = SectionSpec(shape="angle_steel", width_mm=100.0, depth_mm=100.0, web_thickness_mm=6.0, flange_thickness_mm=6.0, raw_text="SC1 L100x6")
    sc2_sec = SectionSpec(shape="angle_steel", width_mm=90.0, depth_mm=90.0, web_thickness_mm=6.0, flange_thickness_mm=6.0, raw_text="SC2 L90x6")
    zc_sec = SectionSpec(shape="double_angle_steel", width_mm=125.0, depth_mm=125.0, web_thickness_mm=8.0, flange_thickness_mm=8.0, raw_text="ZC 2L125x8")
    wyc1_sec = SectionSpec(shape="angle_steel", width_mm=60.0, depth_mm=60.0, web_thickness_mm=5.0, flange_thickness_mm=5.0, raw_text="WYC1 L60x5")
    qyc1_sec = SectionSpec(shape="angle_steel", width_mm=50.0, depth_mm=50.0, web_thickness_mm=5.0, flange_thickness_mm=5.0, raw_text="QYC1 L50x5")
    cz1_sec = SectionSpec(shape="double_channel_steel", width_mm=75.0, depth_mm=220.0, web_thickness_mm=4.0, flange_thickness_mm=5.0, raw_text="CZ1 2C220x75x20x2.5")
    mz1_sec = SectionSpec(shape="double_channel_steel", width_mm=80.0, depth_mm=220.0, web_thickness_mm=7.5, flange_thickness_mm=11.5, raw_text="MZ1/ML1 2[22a")

    x_lines: list[list[ColumnElement]] = []
    for c in sorted(roof_col_nodes, key=lambda item: (item.center_mm.x_mm, item.center_mm.y_mm)):
        if not x_lines or abs(c.center_mm.x_mm - x_lines[-1][0].center_mm.x_mm) > 600.0:
            x_lines.append([c])
        else:
            x_lines[-1].append(c)

    for line_idx, col_group in enumerate(x_lines, 1):
        ordered = sorted(col_group, key=lambda item: item.center_mm.y_mm)
        for i in range(len(ordered) - 1):
            c1, c2 = ordered[i], ordered[i + 1]
            if _segment_hits_tower_or_core(c1.center_mm.x_mm, c1.center_mm.y_mm, c2.center_mm.x_mm, c2.center_mm.y_mm):
                continue
            y1, y2 = c1.center_mm.y_mm, c2.center_mm.y_mm
            pts = [(c1.center_mm.x_mm, y1)]
            if y1 < 29900.0 and y2 > 30100.0:
                pts.append(((c1.center_mm.x_mm + c2.center_mm.x_mm) / 2.0, 30000.0))
            pts.append((c2.center_mm.x_mm, y2))
            for k in range(len(pts) - 1):
                sx, sy = pts[k]
                ex, ey = pts[k + 1]
                is_high = sx >= 38500.0 and ex >= 38500.0 and min(sy, ey) >= 29950.0
                ref_lvl = "+12.450" if is_high else "+8.650"
                ref_z = 12450.0 if is_high else 8650.0
                z_fn = _plant_high_roof_z_mm if is_high else _plant_low_roof_z_mm
                code = f"GJ-{line_idx}"
                super_beams.append(
                    BeamElement(
                        business_id=make_business_id(project_id, "beam", f"S12:{code}:{round(sx)}_{round(sy)}_{round(ex)}_{round(ey)}"),
                        code=code,
                        start_mm=Point2D(x_mm=round(sx, 2), y_mm=round(sy, 2)),
                        end_mm=Point2D(x_mm=round(ex, 2), y_mm=round(ey, 2)),
                        section=rafter_sec,
                        reference_level=ref_lvl,
                        z_offset_mm=round(z_fn(sy) - ref_z, 2),
                        end_z_offset_mm=round(z_fn(ey) - ref_z, 2),
                        material="Q355B",
                        source=SourceRef(file=str(plant_dwg.name), sheet_id="S12", sheet_title="屋面钢刚架", method="deterministic", raw_text="GJ H550x300x14x16", confirmation_status="confirmed"),
                    )
                )

    tie_specs = [
        ("XL_A", 8650.0, "+8.650", lambda x, y: y <= 500.0),
        ("XL_E_L", 11520.0, "+8.650", lambda x, y: x <= 38700.0 and 29500.0 <= y <= 30500.0),
        ("XL_E_H", 13950.0, "+12.450", lambda x, y: x >= 38500.0 and 29500.0 <= y <= 30500.0),
        ("XL_J_L", 8650.0, "+8.650", lambda x, y: x <= 38700.0 and y >= 59400.0),
        ("XL_J_H", 12450.0, "+12.450", lambda x, y: x >= 38500.0 and y >= 59400.0),
    ]
    eave_split_ys: dict[str, tuple[tuple[str, float], tuple[str, float]]] = {
        "XL_A": (("OUT", 40.0), ("IN", 460.0)),
        "XL_J_L": (("OUT", 59960.0), ("IN", 59540.0)),
        "XL_J_H": (("OUT", 59960.0), ("IN", 59540.0)),
    }
    for row_code, tie_z, ref_lvl, pred in tie_specs:
        ref_z = 12450.0 if ref_lvl == "+12.450" else 8650.0
        row_cols = sorted([c for c in roof_col_nodes if pred(c.center_mm.x_mm, c.center_mm.y_mm)], key=lambda item: item.center_mm.x_mm)
        for i in range(len(row_cols) - 1):
            c1, c2 = row_cols[i], row_cols[i + 1]
            if _segment_hits_tower_or_core(c1.center_mm.x_mm, c1.center_mm.y_mm, c2.center_mm.x_mm, c2.center_mm.y_mm):
                continue
            if row_code in eave_split_ys:
                for side, y_chan in eave_split_ys[row_code]:
                    super_beams.append(
                        BeamElement(
                            business_id=make_business_id(project_id, "beam", f"S12:{row_code}_{side}:{i}"),
                            code=f"{row_code}_{side}",
                            start_mm=Point2D(x_mm=c1.center_mm.x_mm, y_mm=y_chan),
                            end_mm=Point2D(x_mm=c2.center_mm.x_mm, y_mm=y_chan),
                            section=tl1_c25a_sec,
                            reference_level=ref_lvl,
                            z_offset_mm=round(tie_z - ref_z, 2),
                            end_z_offset_mm=round(tie_z - ref_z, 2),
                            material="Q355B",
                            source=SourceRef(file=str(plant_dwg.name), sheet_id="S12", sheet_title="屋面天沟托梁(TL1 双[25a分置)", method="deterministic", raw_text="TL1 [25a", confirmation_status="confirmed"),
                        )
                    )
            else:
                super_beams.append(
                    BeamElement(
                        business_id=make_business_id(project_id, "beam", f"S12:{row_code}:{i}"),
                        code=row_code,
                        start_mm=Point2D(x_mm=c1.center_mm.x_mm, y_mm=c1.center_mm.y_mm),
                        end_mm=Point2D(x_mm=c2.center_mm.x_mm, y_mm=c2.center_mm.y_mm),
                        section=tl1_sec,
                        reference_level=ref_lvl,
                        z_offset_mm=round(tie_z - ref_z, 2),
                        end_z_offset_mm=round(tie_z - ref_z, 2),
                        material="Q355B",
                        source=SourceRef(file=str(plant_dwg.name), sheet_id="S12", sheet_title="屋面檐口系梁", method="deterministic", raw_text="TL1 2[25a", confirmation_status="confirmed"),
                    )
                )

    # 6-Axis Upper Purlin Support Frame (GJ-1 upper H250x250 posts + H400x250 rafters at X=38600) & Tower-Perimeter Roof Steel Framing (8.14 塔侧突出部分)
    gj6_post_sec = SectionSpec(shape="h_steel", width_mm=250.0, depth_mm=250.0, web_thickness_mm=10.0, flange_thickness_mm=14.0, raw_text="H250x250x10x14")
    gj6_raf_sec = SectionSpec(shape="h_steel", width_mm=250.0, depth_mm=400.0, web_thickness_mm=10.0, flange_thickness_mm=14.0, raw_text="H400x250x10x14")
    t_gl1_sec = SectionSpec(shape="h_steel", width_mm=200.0, depth_mm=400.0, web_thickness_mm=8.0, flange_thickness_mm=13.0, raw_text="GL1 HN400x200x8x13")
    t_gl2_sec = SectionSpec(shape="h_steel", width_mm=175.0, depth_mm=350.0, web_thickness_mm=7.0, flange_thickness_mm=11.0, raw_text="GL2 HN350x175x7x11")

    gj6_ys = (30000.0, 37500.0, 45000.0, 52500.0, 60000.0)
    for zi, gy in enumerate(gj6_ys, 1):
        zb = _plant_low_roof_z_mm(gy)
        zt = _plant_high_roof_z_mm(gy) - 400.0
        b_lvl, b_el = _nearest_base_level(zb)
        t_lvl, t_el = _nearest_base_level(zt)
        full_columns.append(
            ColumnElement(
                business_id=make_business_id(project_id, "column", f"S31:GJ6_UP_Z:{zi}"),
                code=f"GJ6_UP_Z{zi}",
                center_mm=Point2D(x_mm=38600.0, y_mm=gy),
                section=gj6_post_sec,
                base_level=b_lvl,
                base_offset_mm=round(zb - b_el, 2),
                top_level=t_lvl,
                top_offset_mm=round(zt - t_el, 2),
                material="Q355B",
                source=SourceRef(file=str(plant_dwg.name), sheet_id="S31", sheet_title="6轴GJ-1上部檩条支架立柱", method="deterministic", raw_text="H250x250x10x14", confirmation_status="confirmed"),
            )
        )
    for ri in range(len(gj6_ys) - 1):
        ya, yb = gj6_ys[ri], gj6_ys[ri + 1]
        za, zb = _plant_high_roof_z_mm(ya), _plant_high_roof_z_mm(yb)
        b_lvl, b_el = _nearest_base_level(min(za, zb))
        super_beams.append(
            BeamElement(
                business_id=make_business_id(project_id, "beam", f"S31:GJ6_UP_RAF:{ri+1}"),
                code=f"GJ6_UP_RAF_{ri+1}",
                start_mm=Point2D(x_mm=38600.0, y_mm=ya),
                end_mm=Point2D(x_mm=38600.0, y_mm=yb),
                section=gj6_raf_sec,
                reference_level=b_lvl,
                z_offset_mm=round(za - b_el, 2),
                end_z_offset_mm=round(zb - b_el, 2),
                material="Q355B",
                source=SourceRef(file=str(plant_dwg.name), sheet_id="S31", sheet_title="6轴GJ-1上部檩条支架斜梁", method="deterministic", raw_text="H400x250x10x14", confirmation_status="confirmed"),
            )
        )

    def _add_twr_roof_steel(tag: str, x1: float, y1: float, x2: float, y2: float, sec: SectionSpec, title: str, bid_tag: str | None = None) -> None:
        z1, z2 = _plant_high_roof_z_mm(y1), _plant_high_roof_z_mm(y2)
        b_lvl, b_el = _nearest_base_level(min(z1, z2))
        super_beams.append(
            BeamElement(
                business_id=make_business_id(project_id, "beam", f"S12_TWR:{bid_tag or tag}"),
                code=tag,
                start_mm=Point2D(x_mm=round(x1, 2), y_mm=round(y1, 2)),
                end_mm=Point2D(x_mm=round(x2, 2), y_mm=round(y2, 2)),
                section=sec,
                reference_level=b_lvl,
                z_offset_mm=round(z1 - b_el, 2),
                end_z_offset_mm=round(z2 - b_el, 2),
                material="Q355B",
                source=SourceRef(file=str(plant_dwg.name), sheet_id="S12", sheet_title=title, method="deterministic", raw_text=sec.raw_text, confirmation_status="confirmed"),
            )
        )

    _add_twr_roof_steel("TWR_TL1_W", 38600.0, 30000.0, 43420.0, 30000.0, tl1_sec, "塔侧E轴西翼檐口系梁(TL1)")
    _add_twr_roof_steel("TWR_TL1_E", 55970.0, 30000.0, 63600.0, 30000.0, tl1_sec, "塔侧E轴东翼檐口系梁(TL1)")
    for wi, (x_e, y_e) in enumerate((
        (43420.0, 34000.0), (43420.0, 37500.0), (43420.0, 38797.0),
        (39630.0, 45000.0), (39830.0, 52500.0), (42350.0, 56675.0),
    ), 1):
        _add_twr_roof_steel(f"TWR_GL1_W{wi}", 38600.0, y_e, x_e, y_e, t_gl1_sec, "塔侧西翼环绕支撑钢梁(GL1 HN400x200)")
    for ei, (x_s, y_s) in enumerate((
        (55970.0, 34000.0), (55970.0, 37500.0), (55970.0, 38797.0),
        (59760.0, 45000.0), (59560.0, 52500.0),
    ), 1):
        _add_twr_roof_steel(f"TWR_GL1_E{ei}", x_s, y_s, 63600.0, y_s, t_gl1_sec, "塔侧东翼环绕支撑钢梁(GL1 HN400x200)")
    _add_twr_roof_steel("GJ-8", 47200.0, 58850.0, 47200.0, 60000.0, t_gl1_sec, "塔北侧短刚架梁 GJ-8")
    _add_twr_roof_steel("GJ-8a", 55400.0, 57480.0, 55400.0, 60000.0, t_gl1_sec, "塔北侧短刚架梁 GJ-8a")

    gl2_ring_pts = [
        (43420.0, 30000.0), (43420.0, 34000.0), (43420.0, 37500.0), (43420.0, 38797.0),
        (42980.0, 40500.0), (39630.0, 45000.0), (39830.0, 52500.0), (42350.0, 56675.0),
        (47200.0, 58850.0), (55400.0, 57480.0), (57150.0, 56050.0), (59560.0, 52500.0),
        (59760.0, 45000.0), (56410.0, 40500.0), (55970.0, 38797.0), (55970.0, 37500.0),
        (55970.0, 34000.0), (55970.0, 30000.0),
    ]
    for ri in range(len(gl2_ring_pts) - 1):
        p0, p1 = gl2_ring_pts[ri], gl2_ring_pts[ri + 1]
        _add_twr_roof_steel(f"TWR_GL2_{ri+1}", p0[0], p0[1], p1[0], p1[1], t_gl2_sec, "贴塔环绕多边形屋面边梁(GL2 HN350x175)")

    # Dense Roof Purlins (WXL1 @ ~1500mm Y-spacing) top=+230mm (bottom=+10mm above GJ top -> zero clash!)
    south_x_bays = [(0.0, 21000.0), (21000.0, 38600.0), (38600.0, 56600.0), (56600.0, 69100.0)]
    for py in range(1500, 29000, 1500):
        pz = _plant_low_roof_z_mm(float(py)) + 230.0
        for bx0, bx1 in south_x_bays:
            super_beams.append(
                BeamElement(
                    business_id=make_business_id(project_id, "beam", f"S13:WXL_S:{py}:{int(bx0)}_{int(bx1)}"),
                    code="WXL1",
                    start_mm=Point2D(x_mm=bx0, y_mm=float(py)),
                    end_mm=Point2D(x_mm=bx1, y_mm=float(py)),
                    section=purlin_sec,
                    reference_level="+8.650",
                    z_offset_mm=round(pz - 8650.0, 2),
                    end_z_offset_mm=round(pz - 8650.0, 2),
                    material="BRACING_STEEL",
                    source=SourceRef(file=str(plant_dwg.name), sheet_id="S13", sheet_title="南跨屋面檩条", method="deterministic", raw_text="WXL 2C220x75x20x2.5", confirmation_status="confirmed"),
                )
            )
    north_low_bays = [(0.0, 21000.0), (21000.0, 38600.0)]
    north_high_bays = [(38600.0, 56600.0), (56600.0, 69100.0)]
    r_purlin_clear = 10700.0
    tcx_p, tcy_p = TOWER_CENTER
    for py in range(31500, 59500, 1500):
        pz_l = _plant_low_roof_z_mm(float(py)) + 230.0
        for bx0, bx1 in north_low_bays:
            super_beams.append(
                BeamElement(
                    business_id=make_business_id(project_id, "beam", f"S13:WXL_NL:{py}:{int(bx0)}_{int(bx1)}"),
                    code="WXL1",
                    start_mm=Point2D(x_mm=bx0, y_mm=float(py)),
                    end_mm=Point2D(x_mm=bx1, y_mm=float(py)),
                    section=purlin_sec,
                    reference_level="+8.650",
                    z_offset_mm=round(pz_l - 8650.0, 2),
                    end_z_offset_mm=round(pz_l - 8650.0, 2),
                    material="BRACING_STEEL",
                    source=SourceRef(file=str(plant_dwg.name), sheet_id="S13", sheet_title="北低跨屋面檩条", method="deterministic", raw_text="WXL 2C220x75x20x2.5", confirmation_status="confirmed"),
                )
            )
        pz_h = _plant_high_roof_z_mm(float(py)) + 230.0
        nh_blocks: list[tuple[float, float]] = []
        if py <= 40000.0:
            nh_blocks.append((43370.0, 56020.0))
        if abs(float(py) - tcy_p) < r_purlin_clear:
            dx_p = math.sqrt(r_purlin_clear * r_purlin_clear - (float(py) - tcy_p) ** 2)
            nh_blocks.append((tcx_p - dx_p, tcx_p + dx_p))
        for bx0, bx1 in north_high_bays:
            spans = [(bx0, bx1)]
            for b_a, b_b in nh_blocks:
                nxt_spans: list[tuple[float, float]] = []
                for s0, s1 in spans:
                    if b_b <= s0 or b_a >= s1:
                        nxt_spans.append((s0, s1))
                    else:
                        if s0 < b_a:
                            nxt_spans.append((s0, b_a))
                        if b_b < s1:
                            nxt_spans.append((b_b, s1))
                spans = nxt_spans
            for sx, ex in spans:
                if ex - sx < 600.0:
                    continue
                super_beams.append(
                    BeamElement(
                        business_id=make_business_id(project_id, "beam", f"S13:WXL_NH:{py}:{int(round(sx))}_{int(round(ex))}"),
                        code="WXL1",
                        start_mm=Point2D(x_mm=round(sx, 2), y_mm=float(py)),
                        end_mm=Point2D(x_mm=round(ex, 2), y_mm=float(py)),
                        section=purlin_sec,
                        reference_level="+12.450",
                        z_offset_mm=round(pz_h - 12450.0, 2),
                        end_z_offset_mm=round(pz_h - 12450.0, 2),
                        material="BRACING_STEEL",
                        source=SourceRef(file=str(plant_dwg.name), sheet_id="S13", sheet_title="东北高跨塔侧屋面檩条", method="deterministic", raw_text="WXL 2C220x75x20x2.5", confirmation_status="confirmed"),
                    )
                )

    # Single-source Plant Facade Openings (Doors + Multi-tier Windows) shared by QXL1 girts & CLAD_* walls!
    # Each tuple: (center_coord_mm_along_wall_axis, width_mm, abs_z_bot_mm, abs_z_top_mm, code)
    south_raw_ops: list[tuple[float, float, float, float, str]] = [
        (16500.0, 6000.0, 0.0, 5000.0, "JLM6050_1"),
        (34300.0, 6000.0, 0.0, 5000.0, "JLM6050_2"),
        (59500.0, 6000.0, 0.0, 5000.0, "JLM6050_3"),
        (8250.0, 1500.0, 0.0, 2400.0, "M1524_A"),
    ]
    for wcx, ww in ((1500.0, 1500.0), (6750.0, 1500.0), (25500.0, 3000.0), (43100.0, 3000.0), (51300.0, 3000.0), (66350.0, 3000.0)):
        south_raw_ops.append((wcx, ww, 1200.0, 3000.0, f"C{int(ww//100)}18_AL_{int(wcx)}"))
    for wcx, ww in ((1500.0, 1500.0), (7500.0, 3000.0), (16500.0, 6000.0), (25500.0, 3000.0), (34300.0, 6000.0), (43100.0, 3000.0), (51300.0, 3000.0), (59500.0, 6000.0), (66350.0, 3000.0)):
        south_raw_ops.append((wcx, ww, 6200.0, 7700.0, f"C{int(ww//100)}15_AU_{int(wcx)}"))

    north_low_raw_ops: list[tuple[float, float, float, float, str]] = []
    for wcx, ww in ((1500.0, 1500.0), (7500.0, 3000.0), (16500.0, 3000.0), (25500.0, 3000.0), (34300.0, 3000.0)):
        north_low_raw_ops.append((wcx, ww, 1200.0, 3000.0, f"C{int(ww//100)}18_JL_{int(wcx)}"))
        north_low_raw_ops.append((wcx, ww, 6200.0, 7700.0, f"C{int(ww//100)}15_JU_{int(wcx)}"))

    north_high_raw_ops: list[tuple[float, float, float, float, str]] = []
    for abs_x in (43100.0, 51300.0, 59500.0, 66350.0):
        north_high_raw_ops.append((abs_x, 3000.0, 1200.0, 3000.0, f"C3018_JHL_{int(abs_x)}"))
        north_high_raw_ops.append((abs_x, 3000.0, 9300.0, 10800.0, f"C3015_JHU_{int(abs_x)}"))
    for abs_x in (43100.0, 50650.0, 59500.0, 66350.0):
        north_high_raw_ops.append((abs_x, 3000.0, 6200.0, 7700.0, f"C3015_JHM_{int(abs_x)}"))

    west_s_raw_ops: list[tuple[float, float, float, float, str]] = [(3000.0, 1500.0, 0.0, 2400.0, "M1524_1S")]
    for wcy, ww in ((4500.0, 1500.0), (11250.0, 3000.0), (18750.0, 3000.0), (26250.0, 3000.0)):
        west_s_raw_ops.append((wcy, ww, 1200.0, 3000.0, f"C{int(ww//100)}18_1SL_{int(wcy)}"))
    for wcy in (3750.0, 11250.0, 18750.0, 26250.0):
        west_s_raw_ops.append((wcy, 3000.0, 6200.0, 7700.0, f"C3015_1SU_{int(wcy)}"))

    west_n_raw_ops: list[tuple[float, float, float, float, str]] = [
        (36250.0, 1500.0, 0.0, 2400.0, "M1524_1N1"),
        (57000.0, 1500.0, 0.0, 2400.0, "M1524_1N2"),
    ]
    for wcy, ww in ((33000.0, 1500.0), (41250.0, 3000.0), (48750.0, 3000.0), (55500.0, 1500.0)):
        west_n_raw_ops.append((wcy, ww, 1200.0, 3000.0, f"C{int(ww//100)}18_1NL_{int(wcy)}"))
    for wcy in (33750.0, 41250.0, 48750.0, 56250.0):
        west_n_raw_ops.append((wcy, 3000.0, 6200.0, 7700.0, f"C3015_1NU_{int(wcy)}"))

    east_s_raw_ops: list[tuple[float, float, float, float, str]] = [(23550.0, 1500.0, 0.0, 2400.0, "M1524_10S")]
    for wcy, ww in ((3750.0, 3000.0), (11250.0, 3000.0), (18750.0, 3000.0), (27000.0, 1500.0)):
        east_s_raw_ops.append((wcy, ww, 1200.0, 3000.0, f"C{int(ww//100)}18_10SL_{int(wcy)}"))
    for wcy in (3750.0, 11250.0, 18750.0, 26250.0):
        east_s_raw_ops.append((wcy, 3000.0, 6200.0, 7700.0, f"C3015_10SU_{int(wcy)}"))

    east_n_raw_ops: list[tuple[float, float, float, float, str]] = []
    for wcy in (33750.0, 41250.0, 48750.0, 56250.0):
        east_n_raw_ops.append((wcy, 3000.0, 1200.0, 3000.0, f"C3018_10NL_{int(wcy)}"))
        east_n_raw_ops.append((wcy, 3000.0, 6200.0, 7700.0, f"C3015_10NM_{int(wcy)}"))
        east_n_raw_ops.append((wcy, 3000.0, 9300.0, 10800.0, f"C3015_10NU_{int(wcy)}"))
    east_n_raw_ops.append((38000.0, 2200.0, 3700.0, 5900.0, "BELT_L10120"))

    def _to_wall_openings(wall_start_coord: float, raw_ops: list[tuple[float, float, float, float, str]]) -> list[WallOpening]:
        ops_out: list[WallOpening] = []
        for c_mm, w_mm, zb_mm, zt_mm, code in raw_ops:
            sill = 20.0 if zb_mm <= 1200.0 else (zb_mm - 1200.0)
            h_mm = zt_mm - max(zb_mm, 1200.0) - (20.0 if zb_mm <= 1200.0 else 0.0)
            ops_out.append(
                WallOpening(
                    code=code,
                    offset_from_start_mm=round(c_mm - w_mm / 2.0 - wall_start_coord, 2),
                    width_mm=w_mm,
                    sill_height_mm=round(sill, 2),
                    height_mm=round(h_mm, 2),
                )
            )
        return ops_out

    # Horizontal Wall Girts (QXL1 at PS S14/S15 sill/head elevations, offset 280mm outward, split cleanly around every door & window!)
    girt_low_zs = [1200.0, 2100.0, 3200.0, 4200.0, 5200.0, 6200.0, 7900.0, 8650.0]
    girt_high_zs = [1200.0, 2100.0, 3200.0, 4200.0, 5200.0, 6200.0, 7900.0, 9300.0, 11000.0, 12000.0, 12650.0]

    def _split_span(a: float, b: float, gaps: list[tuple[float, float]]) -> list[tuple[float, float]]:
        segs = [(a, b)]
        for g0, g1 in gaps:
            nxt: list[tuple[float, float]] = []
            for s0, s1 in segs:
                if g1 <= s0 or g0 >= s1:
                    nxt.append((s0, s1))
                else:
                    if s0 < g0:
                        nxt.append((s0, g0))
                    if g1 < s1:
                        nxt.append((g1, s1))
            segs = nxt
        return [(s0, s1) for s0, s1 in segs if s1 - s0 >= 250.0]

    def _emit_facade_girts(
        facade_tag: str,
        *,
        is_x_dir: bool,
        fixed_coord: float,
        span_intervals: list[tuple[float, float]],
        gz_list: list[float],
        raw_ops: list[tuple[float, float, float, float, str]],
        roof_clip_fn: Any | None = None,
    ) -> None:
        for gz in gz_list:
            girt_bot = gz - 200.0
            active_gaps = [
                (c_mm - w_mm / 2.0, c_mm + w_mm / 2.0)
                for c_mm, w_mm, zb_mm, zt_mm, _ in raw_ops
                if zb_mm < gz - 1.0 and zt_mm > girt_bot + 1.0
            ]
            b_lvl, b_el = _nearest_base_level(gz)
            seg_i = 0
            for base_a, base_b in span_intervals:
                a, b = base_a, base_b
                if roof_clip_fn is not None:
                    # Clip gable girts strictly inside roof slope envelope
                    valid_pts = [y for y in range(int(a), int(b) + 1, 250) if roof_clip_fn(float(y)) >= gz + 50.0]
                    if len(valid_pts) < 2:
                        continue
                    a, b = float(valid_pts[0]), float(valid_pts[-1])
                for sx0, sx1 in _split_span(a, b, active_gaps):
                    seg_i += 1
                    p0 = Point2D(x_mm=sx0, y_mm=fixed_coord) if is_x_dir else Point2D(x_mm=fixed_coord, y_mm=sx0)
                    p1 = Point2D(x_mm=sx1, y_mm=fixed_coord) if is_x_dir else Point2D(x_mm=fixed_coord, y_mm=sx1)
                    super_beams.append(
                        BeamElement(
                            business_id=make_business_id(project_id, "beam", f"S14:QXL_V2:{facade_tag}:{int(gz)}:{seg_i}"),
                            code="QXL1",
                            start_mm=p0,
                            end_mm=p1,
                            section=girt_sec,
                            reference_level=b_lvl,
                            z_offset_mm=round(gz - b_el, 2),
                            end_z_offset_mm=round(gz - b_el, 2),
                            material="BRACING_STEEL",
                            source=SourceRef(file=str(plant_dwg.name), sheet_id="S14-S15", sheet_title="墙面檩条(避让全门窗洞口)", method="deterministic", raw_text="QXL1 2C200", confirmation_status="confirmed"),
                        )
                    )

    _emit_facade_girts("S", is_x_dir=True, fixed_coord=-280.0, span_intervals=[(0.0, 38600.0), (38600.0, 69100.0)], gz_list=girt_low_zs, raw_ops=south_raw_ops)
    _emit_facade_girts("NL", is_x_dir=True, fixed_coord=60280.0, span_intervals=[(0.0, 38600.0)], gz_list=girt_low_zs, raw_ops=north_low_raw_ops)
    _emit_facade_girts("NH", is_x_dir=True, fixed_coord=60280.0, span_intervals=[(38600.0, 69100.0)], gz_list=girt_high_zs, raw_ops=north_high_raw_ops)
    _emit_facade_girts("1S", is_x_dir=False, fixed_coord=-280.0, span_intervals=[(0.0, 30000.0)], gz_list=girt_low_zs, raw_ops=west_s_raw_ops)
    _emit_facade_girts("1N", is_x_dir=False, fixed_coord=-280.0, span_intervals=[(30000.0, 60000.0)], gz_list=girt_low_zs, raw_ops=west_n_raw_ops)
    _emit_facade_girts("1G", is_x_dir=False, fixed_coord=-280.0, span_intervals=[(0.0, 60000.0)], gz_list=[9600.0, 10800.0], raw_ops=[], roof_clip_fn=_plant_low_roof_z_mm)
    _emit_facade_girts("10S", is_x_dir=False, fixed_coord=69380.0, span_intervals=[(0.0, 30000.0)], gz_list=girt_low_zs, raw_ops=east_s_raw_ops)
    _emit_facade_girts("10SG", is_x_dir=False, fixed_coord=69380.0, span_intervals=[(0.0, 30000.0)], gz_list=[9600.0, 10800.0], raw_ops=[], roof_clip_fn=_plant_low_roof_z_mm)
    _emit_facade_girts("10N", is_x_dir=False, fixed_coord=69380.0, span_intervals=[(30000.0, 60000.0)], gz_list=girt_high_zs, raw_ops=east_n_raw_ops)
    _emit_facade_girts("10NG", is_x_dir=False, fixed_coord=69380.0, span_intervals=[(30000.0, 60000.0)], gz_list=[13400.0], raw_ops=[], roof_clip_fn=_plant_high_roof_z_mm)

    # Column X-Bracing (ZC1..ZC8 on S12/S16/S17) + Roof Horizontal X-Bracing (SC1/SC2) + XG1/XG2 Pipe Ties + WYC1/QYC1 Knee Braces + Opening Steel Frames + JG101-19 Pipe Rack & Hoist Rails
    def _add_brace_seg(
        tag: str,
        x1: float,
        y1: float,
        z1: float,
        x2: float,
        y2: float,
        z2: float,
        sec: SectionSpec,
        sheet: str,
        sheet_title: str,
        mat: str = "BRACING_STEEL",
        bid_suffix: str | None = None,
    ) -> None:
        b_lvl, b_el = _nearest_base_level(min(z1, z2))
        super_beams.append(
            BeamElement(
                business_id=make_business_id(project_id, "beam", f"{sheet}:{bid_suffix or tag}"),
                code=tag,
                start_mm=Point2D(x_mm=round(x1, 2), y_mm=round(y1, 2)),
                end_mm=Point2D(x_mm=round(x2, 2), y_mm=round(y2, 2)),
                section=sec,
                reference_level=b_lvl,
                z_offset_mm=round(z1 - b_el, 2),
                end_z_offset_mm=round(z2 - b_el, 2),
                material=mat,
                source=SourceRef(file=str(plant_dwg.name), sheet_id=sheet, sheet_title=sheet_title, method="deterministic", raw_text=sec.raw_text, confirmation_status="confirmed"),
            )
        )

    def _add_x_brace(
        tag: str,
        x1: float,
        y1: float,
        z1: float,
        x2: float,
        y2: float,
        z2: float,
        sheet: str,
        sec: SectionSpec = zc_sec,
        title: str = "柱间与屋面支撑",
    ) -> None:
        for diag_i, (sa, sb) in enumerate((((x1, y1, z1), (x2, y2, z2)), ((x1, y1, z2), (x2, y2, z1))), 1):
            _add_brace_seg(tag, sa[0], sa[1], sa[2], sb[0], sb[1], sb[2], sec, sheet, title, bid_suffix=f"{tag}:D{diag_i}")

    # Outer Grid A & Grid J two-tier X-braces (snap to exact Grid 7=47200 and Grid 10=68960 column lines)
    zc_outer_specs = [
        ("ZC1_A", 3000.0, 12000.0, 0.0, 4500.0, 8650.0),
        ("ZC2_A", 38600.0, 47200.0, 0.0, 4500.0, 8650.0),
        ("ZC3_A", 63600.0, 68960.0, 0.0, 4500.0, 8650.0),
        ("ZC1_J", 3000.0, 12000.0, 60000.0, 4500.0, 8650.0),
        ("ZC2_J", 30000.0, 38600.0, 60000.0, 4500.0, 8650.0),
        ("ZC7_J", 63600.0, 68960.0, 60000.0, 6200.0, 12450.0),
    ]
    for tag, xa, xb, yy, zmid, ztop in zc_outer_specs:
        _add_x_brace(f"{tag}_L", xa, yy, 200.0, xb, yy, zmid, "S16")
        _add_x_brace(f"{tag}_U", xa, yy, zmid, xb, yy, ztop, "S17")

    # Middle Grid E / Grid E' (8.14 JG101-15/16: upper-only above 7260m; ZC5 starts at 9150m to clear D10101 top handrail at 9006m)
    _add_x_brace("ZC4_E_U", 3000.0, 30000.0, 7260.0, 12000.0, 30000.0, 11520.0, "S16")
    _add_x_brace("ZC5_E_U", 38600.0, 30000.0, 9150.0, 47200.0, 28700.0, 11520.0, "S16")
    _add_x_brace("ZC6_E_U", 63600.0, 28700.0, 7260.0, 68960.0, 28700.0, 11520.0, "S16")
    _add_x_brace("ZC8_E_U", 63600.0, 30000.0, 7260.0, 68960.0, 30000.0, 13950.0, "S17")

    sc_x_bays = [
        ("SC1_B23", 3000.0, 12000.0, sc1_sec, [(0.0, 7500.0), (7500.0, 15000.0), (15000.0, 22500.0), (22500.0, 30000.0), (30000.0, 37500.0), (37500.0, 45000.0), (45000.0, 52500.0), (52500.0, 60000.0)]),
        ("SC1_B56", 30000.0, 38600.0, sc1_sec, [(0.0, 7500.0), (7500.0, 15000.0), (15000.0, 22500.0), (22500.0, 30000.0), (30000.0, 37500.0), (37500.0, 45000.0), (45000.0, 52500.0), (52500.0, 60000.0)]),
        ("SC1_B67", 38600.0, 47200.0, sc1_sec, [(0.0, 7500.0), (7500.0, 15000.0), (15000.0, 22500.0), (22500.0, 30000.0)]),
        ("SC2_B910", 63600.0, 68960.0, sc2_sec, [(0.0, 7500.0), (7500.0, 15000.0), (15000.0, 22500.0), (22500.0, 30000.0), (30000.0, 37500.0), (37500.0, 45000.0), (45000.0, 52500.0), (52500.0, 60000.0)]),
    ]
    for tag, xa, xb, sc_sec, y_bays in sc_x_bays:
        for yi, (ya, yb) in enumerate(y_bays, 1):
            is_h = xa >= 38500.0 and ya >= 30000.0
            zfn = _plant_high_roof_z_mm if is_h else _plant_low_roof_z_mm
            za, zb = zfn(ya) - 150.0, zfn(yb) - 150.0
            for di, ((sx, sy, sz), (ex, ey, ez)) in enumerate((((xa, ya, za), (xb, yb, zb)), ((xa, yb, zb), (xb, ya, za))), 1):
                _add_brace_seg(f"{tag}_Y{yi}", sx, sy, sz, ex, ey, ez, sc_sec, "S12", "屋面水平支撑", bid_suffix=f"{tag}_Y{yi}_D{di}")

    # Rigid Circular Pipe Tie Rods (XG1 Ø180x5 roof ridge/interior, XG2 Ø121x4 end/column lines)
    col_xs_all = [150.0, 3000.0, 12000.0, 21000.0, 30000.0, 38600.0, 47200.0, 55400.0, 63600.0, 68960.0]
    for ry in (7500.0, 15000.0, 22500.0, 37500.0, 45000.0, 52500.0):
        for bi in range(len(col_xs_all) - 1):
            xa, xb = col_xs_all[bi], col_xs_all[bi + 1]
            if _segment_hits_tower_or_core(xa, ry, xb, ry):
                continue
            is_h = xa >= 38500.0 and ry >= 30000.0
            zr = (_plant_high_roof_z_mm(ry) if is_h else _plant_low_roof_z_mm(ry)) - 180.0
            is_end = bi == 0 or bi == len(col_xs_all) - 2
            _add_brace_seg("XG2" if is_end else "XG1", xa, ry, zr, xb, ry, zr, xg2_sec if is_end else xg1_sec, "S12", "屋面刚性系杆", mat="Q355B", bid_suffix=f"XG_R_{int(ry)}_{bi}")

    wall_tie_segs = [
        ("XG2", xg2_sec, [(150.0, 3000.0), (12000.0, 21000.0), (21000.0, 30000.0), (30000.0, 38600.0), (47200.0, 55400.0), (55400.0, 63600.0)], 0.0, 5200.0, "A_5200"),
        ("XG2", xg2_sec, [(150.0, 3000.0), (12000.0, 21000.0), (21000.0, 30000.0)], 60000.0, 4500.0, "JL_4500"),
        ("XG1", xg1_sec, [(38600.0, 47200.0), (47200.0, 55400.0), (55400.0, 63600.0)], 60000.0, 6200.0, "JH_6200"),
        ("XG2", xg2_sec, [(150.0, 3000.0)], 30000.0, 5200.0, "E_5200"),
        ("XG2", xg2_sec, [(150.0, 3000.0), (3000.0, 12000.0)], 30000.0, 7260.0, "E_7260"),
        ("XG1", xg1_sec, [(47200.0, 55400.0)], 28700.0, 7260.0, "Ep_7260"),
        ("XG1", xg1_sec, [(47200.0, 55400.0), (55400.0, 63600.0)], 28700.0, 11520.0, "Ep_11520"),
    ]
    for code_t, sec_t, spans_t, yt, zt, tag_t in wall_tie_segs:
        for bi, (xa, xb) in enumerate(spans_t):
            if _segment_hits_tower_or_core(xa, yt, xb, yt):
                continue
            _add_brace_seg(code_t, xa, yt, zt, xb, yt, zt, sec_t, "S15", "柱列刚性系杆", mat="Q355B", bid_suffix=f"{tag_t}_{bi}")

    # Roof & Wall Knee Braces (WYC1 L60x5, QYC1 L50x5)
    for rx in (3000.0, 12000.0, 21000.0, 30000.0, 38600.0, 47200.0, 55400.0, 63600.0):
        for ry in list(range(3000, 29000, 3000)) + list(range(33000, 59000, 3000)):
            if _inside_tower_or_core(rx, float(ry), margin=600.0):
                continue
            is_h = rx >= 38500.0 and ry >= 30000.0
            zr = _plant_high_roof_z_mm(float(ry)) if is_h else _plant_low_roof_z_mm(float(ry))
            for sgn_i, dx_k in enumerate((-900.0, 900.0)):
                _add_brace_seg("WYC1", rx, float(ry), zr - 520.0, rx + dx_k, float(ry), zr + 120.0, wyc1_sec, "S12", "屋面檩条隅撑", bid_suffix=f"WYC1_{int(rx)}_{ry}_{sgn_i}")

    for fy, gy, f_ops, z_tiers in (
        (0.0, -280.0, south_raw_ops, (3200.0, 6200.0)),
        (60000.0, 60280.0, north_low_raw_ops + north_high_raw_ops, (3200.0, 6200.0)),
    ):
        for qx in (3000.0, 12000.0, 21000.0, 30000.0, 38600.0, 47200.0, 55400.0, 63600.0):
            if _inside_tower_or_core(qx, fy, margin=600.0):
                continue
            for qz in z_tiers:
                for sgn_i, dx_k in enumerate((-650.0, 650.0)):
                    xa_k, xb_k = min(qx, qx + dx_k), max(qx, qx + dx_k)
                    hits_op = any(
                        (oc - 0.5 * ow < xb_k and oc + 0.5 * ow > xa_k and oz0 < qz and oz1 > qz - 450.0)
                        for oc, ow, oz0, oz1, _ in f_ops
                    )
                    if not hits_op:
                        _add_brace_seg("QYC1", qx, fy, qz - 450.0, qx + dx_k, gy, qz - 60.0, qyc1_sec, "S14", "墙梁隅撑", bid_suffix=f"QYC1_{int(fy)}_{int(qx)}_{int(qz)}_{sgn_i}")

    # Window & Door Steel Sub-Frames (CZ1 2C220 jambs + QL2/QL4 sill/head, MZ1/ML1 2[22a door frames)
    def _emit_opening_steel_frames(facade_tag: str, *, is_x_dir: bool, fixed_coord: float, raw_ops: list[tuple[float, float, float, float, str]]) -> None:
        rot_deg = 0.0 if is_x_dir else 90.0
        for oi, (c_mm, w_mm, zb_mm, zt_mm, op_code) in enumerate(raw_ops, 1):
            if op_code.startswith("C"):
                jamb_code, h_code, sub_sec, off_j = "CZ1", ("QL2", "QL4"), cz1_sec, 40.0
            elif op_code.startswith(("JLM", "M1524")):
                jamb_code, h_code, sub_sec, off_j = "MZ1", ("ML1",), mz1_sec, 45.0
            else:
                continue
            b_lvl, b_el = _nearest_base_level(zb_mm)
            for side_i, sc in enumerate((c_mm - 0.5 * w_mm - off_j, c_mm + 0.5 * w_mm + off_j), 1):
                cx = sc if is_x_dir else fixed_coord
                cy = fixed_coord if is_x_dir else sc
                full_columns.append(
                    ColumnElement(
                        business_id=make_business_id(project_id, "column", f"S14:{facade_tag}_{jamb_code}_{oi}_{side_i}"),
                        code=f"{jamb_code}_{facade_tag}_{oi}_{side_i}",
                        center_mm=Point2D(x_mm=round(cx, 2), y_mm=round(cy, 2)),
                        section=sub_sec,
                        base_level=b_lvl,
                        top_level=b_lvl,
                        base_offset_mm=round(zb_mm - b_el, 2),
                        top_offset_mm=round(zt_mm - b_el, 2),
                        rotation_deg=rot_deg,
                        material="BRACING_STEEL",
                        source=SourceRef(file=str(plant_dwg.name), sheet_id="S14-S15", sheet_title="门窗洞口钢框柱", method="deterministic", raw_text=sub_sec.raw_text, confirmation_status="confirmed"),
                    )
                )
            p_a0, p_a1 = c_mm - 0.5 * w_mm, c_mm + 0.5 * w_mm
            sx = p_a0 if is_x_dir else fixed_coord
            sy = fixed_coord if is_x_dir else p_a0
            ex = p_a1 if is_x_dir else fixed_coord
            ey = fixed_coord if is_x_dir else p_a1
            z_headers = [(h_code[0], zb_mm + 200.0), (h_code[1], zt_mm + 220.0)] if len(h_code) == 2 else [(h_code[0], zt_mm + 220.0)]
            for htag, hz in z_headers:
                _add_brace_seg(htag, sx, sy, hz, ex, ey, hz, sub_sec, "S14", "门窗洞口横梁", bid_suffix=f"{facade_tag}_{htag}_{oi}_{int(hz)}")

    _emit_opening_steel_frames("S", is_x_dir=True, fixed_coord=-280.0, raw_ops=south_raw_ops)
    _emit_opening_steel_frames("NL", is_x_dir=True, fixed_coord=60280.0, raw_ops=north_low_raw_ops)
    _emit_opening_steel_frames("NH", is_x_dir=True, fixed_coord=60280.0, raw_ops=north_high_raw_ops)
    _emit_opening_steel_frames("1S", is_x_dir=False, fixed_coord=-280.0, raw_ops=west_s_raw_ops)
    _emit_opening_steel_frames("1N", is_x_dir=False, fixed_coord=-280.0, raw_ops=west_n_raw_ops)
    _emit_opening_steel_frames("10S", is_x_dir=False, fixed_coord=69380.0, raw_ops=east_s_raw_ops)
    _emit_opening_steel_frames("10N", is_x_dir=False, fixed_coord=69380.0, raw_ops=east_n_raw_ops)

    # JG101-19 Pit Overhead Steel Pipe Rack (EL 7.260m GL1/GCL1/GCL2 on existing Z14..Z27) + 3x I36a Electric Hoist Rails (No #3 rail!)
    jg19_gl1_sec = SectionSpec(shape="h_steel", width_mm=200.0, depth_mm=400.0, web_thickness_mm=8.0, flange_thickness_mm=13.0, raw_text="GL1/GCL2 HN400x200x8x13")
    jg19_gcl1_sec = SectionSpec(shape="h_steel", width_mm=150.0, depth_mm=300.0, web_thickness_mm=6.5, flange_thickness_mm=9.0, raw_text="GCL1 HN300x150x6.5x9")
    jg19_rail_sec = SectionSpec(shape="h_steel", width_mm=136.0, depth_mm=360.0, web_thickness_mm=10.0, flange_thickness_mm=15.8, raw_text="I36a 电动葫芦轨道")

    for r_code, r_sec, x0, y0, x1, y1, z_top, r_title in (
        *[("GL1", jg19_gl1_sec, xa, 30000.0, xb, 30000.0, 7260.0, "JG101-19管廊主梁") for xa, xb in ((12000.0, 21000.0), (21000.0, 30000.0), (30000.0, 38600.0))],
        *[("GL1", jg19_gl1_sec, xa, 42050.0, xb, 42050.0, 7260.0, "JG101-19管廊主梁") for xa, xb in ((12000.0, 21000.0), (21000.0, 30000.0), (30000.0, 38600.0))],
        *[("GL1", jg19_gl1_sec, x_k, 30000.0, x_k, 42050.0, 7260.0, "JG101-19管廊主梁") for x_k in (12000.0, 21000.0, 30000.0, 38600.0)],
        *[("GCL2", jg19_gl1_sec, xa, 36025.0, xb, 36025.0, 7260.0, "JG101-19电动葫芦吊挂次梁") for xa, xb in ((12000.0, 21000.0), (21000.0, 30000.0), (30000.0, 38600.0))],
        *[("GCL1", jg19_gcl1_sec, x_m, ya, x_m, yb, 7260.0, "JG101-19管廊次梁") for x_m in (16500.0, 25500.0, 34300.0) for ya, yb in ((30000.0, 36025.0), (36025.0, 42050.0))],
        ("HOIST_RAIL_1", jg19_rail_sec, 13950.0, 28500.0, 13950.0, 43550.0, 6860.0, "1#电动葫芦轨道梁 I36a (rail_bot=6500)"),
        ("HOIST_RAIL_2", jg19_rail_sec, 27450.0, 28500.0, 27450.0, 43550.0, 6860.0, "2#电动葫芦轨道梁 I36a (rail_bot=6500)"),
        ("HOIST_RAIL_4", jg19_rail_sec, 36450.0, 28500.0, 36450.0, 43550.0, 6860.0, "4#电动葫芦轨道梁 I36a (rail_bot=6500)"),
    ):
        _add_brace_seg(r_code, x0, y0, z_top, x1, y1, z_top, r_sec, "JG101-19", r_title, mat="Q355B", bid_suffix=f"JG19_{r_code}_{int(x0)}_{int(y0)}_{int(x1)}_{int(y1)}")

    # 4B. Plant Exterior Plinth Masonry, Sandwich Cladding Walls with Doors/Windows, Step Walls, Sloped Roofs & Canopies
    plant_env_walls: list[WallElement] = []
    plant_roof_slabs: list[SlabElement] = []

    def _add_env_wall(
        code: str,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        thickness_mm: float,
        base_level: str,
        top_level: str,
        material: str,
        *,
        base_offset_mm: float = 0.0,
        top_offset_mm: float = 0.0,
        end_top_offset_mm: float | None = None,
        openings: list[WallOpening] | None = None,
        sheet_id: str = "JZ-ENV",
        sheet_title: str = "厂房外围护及门窗",
    ) -> None:
        bid = make_business_id(project_id, "wall", f"ENV:{code}:{round(x1)}_{round(y1)}_{round(x2)}_{round(y2)}:{base_level}:{top_level}")
        plant_env_walls.append(
            WallElement(
                business_id=bid,
                code=code,
                start_mm=Point2D(x_mm=round(x1, 2), y_mm=round(y1, 2)),
                end_mm=Point2D(x_mm=round(x2, 2), y_mm=round(y2, 2)),
                thickness_mm=thickness_mm,
                base_level=base_level,
                top_level=top_level,
                base_offset_mm=base_offset_mm,
                top_offset_mm=top_offset_mm,
                end_top_offset_mm=end_top_offset_mm,
                openings=openings or [],
                structural=False,
                material=material,
                source=SourceRef(file=plant_arch_dwg, sheet_id=sheet_id, sheet_title=sheet_title, method="deterministic", raw_text=f"{code} t={int(thickness_mm)} {material}", confirmation_status="confirmed"),
            )
        )

    # Plinth masonry (t=240 along A/J/1/10 grids, split cleanly at all 8 PA S09 doors)
    for idx, (px0, px1) in enumerate([(0.0, 7500.0), (9000.0, 13500.0), (19500.0, 31300.0), (37300.0, 56500.0), (62500.0, 69100.0)], 1):
        _add_env_wall(f"PLINTH_A{idx}", px0, -125.0, px1, -125.0, 240.0, "±0.000", "+1.200", "MASONRY")
    _add_env_wall("PLINTH_JL", 0.0, 60125.0, 38600.0, 60125.0, 240.0, "±0.000", "+1.200", "MASONRY")
    _add_env_wall("PLINTH_JH", 38600.0, 60125.0, 69100.0, 60125.0, 240.0, "±0.000", "+1.200", "MASONRY")
    for idx, (py0, py1) in enumerate([(0.0, 2250.0), (3750.0, 35500.0), (37000.0, 56250.0), (57750.0, 60000.0)], 1):
        _add_env_wall(f"PLINTH_1_{idx}", -125.0, py0, -125.0, py1, 240.0, "±0.000", "+1.200", "MASONRY")
    for idx, (py0, py1) in enumerate([(0.0, 22800.0), (24300.0, 32800.0), (33900.0, 60000.0)], 1):
        _add_env_wall(f"PLINTH_10_{idx}", 69225.0, py0, 69225.0, py1, 240.0, "±0.000", "+1.200", "MASONRY")

    # Cladding walls (t=100 shifted OUTWARD 400mm so inner face at 350mm clears QXL1 outer face 340mm -> zero clash!)
    _add_env_wall("CLAD_A", -400.0, -400.0, 69500.0, -400.0, 100.0, "+1.200", "+9.000", "CLADDING_WALL", openings=_to_wall_openings(-400.0, south_raw_ops))
    _add_env_wall("CLAD_JL", -400.0, 60400.0, 38600.0, 60400.0, 100.0, "+1.200", "+9.000", "CLADDING_WALL", openings=_to_wall_openings(-400.0, north_low_raw_ops))
    _add_env_wall("CLAD_JH", 38600.0, 60400.0, 69500.0, 60400.0, 100.0, "+1.200", "+12.800", "CLADDING_WALL", openings=_to_wall_openings(38600.0, north_high_raw_ops))
    _add_env_wall("CLAD_1_S", -400.0, -400.0, -400.0, 30000.0, 100.0, "+1.200", "+9.000", "CLADDING_WALL", top_offset_mm=0.0, end_top_offset_mm=2870.0, openings=_to_wall_openings(-400.0, west_s_raw_ops))
    _add_env_wall("CLAD_1_N", -400.0, 30000.0, -400.0, 60400.0, 100.0, "+1.200", "+9.000", "CLADDING_WALL", top_offset_mm=2870.0, end_top_offset_mm=0.0, openings=_to_wall_openings(30000.0, west_n_raw_ops))
    _add_env_wall("CLAD_10_S", 69500.0, -400.0, 69500.0, 30000.0, 100.0, "+1.200", "+9.000", "CLADDING_WALL", top_offset_mm=0.0, end_top_offset_mm=2870.0, openings=_to_wall_openings(-400.0, east_s_raw_ops))
    _add_env_wall("CLAD_10_N", 69500.0, 30000.0, 69500.0, 60400.0, 100.0, "+1.200", "+12.800", "CLADDING_WALL", top_offset_mm=1500.0, end_top_offset_mm=0.0, openings=_to_wall_openings(30000.0, east_n_raw_ops))

    _add_env_wall("CLAD_STEP_6", 38320.0, 30000.0, 38320.0, 60400.0, 100.0, "+8.650", "+12.450", "CLADDING_WALL", base_offset_mm=0.0, top_offset_mm=1840.0, end_top_offset_mm=340.0)
    _add_env_wall("CLAD_STEP_EW", 38320.0, 30000.0, 43820.0, 30000.0, 100.0, "+11.520", "+13.950", "CLADDING_WALL", top_offset_mm=340.0)
    _add_env_wall("CLAD_STEP_EE", 55570.0, 30000.0, 69500.0, 30000.0, 100.0, "+11.520", "+13.950", "CLADDING_WALL", top_offset_mm=340.0)

    # Roof panels close cleanly at the Y=30000 ridge and X=38320 step line, overhanging 60mm into the 500mm interior parapet gutter troughs
    plant_roof_slabs.append(
        SlabElement(
            business_id=make_business_id(project_id, "slab", "PLANT_ROOF_SOUTH"),
            code="ROOF_SOUTH",
            boundary_mm=_rect_pts(-450.0, 440.0, 69550.0, 30010.0),
            thickness_mm=100.0,
            reference_level="+8.650",
            z_offset_mm=340.0,
            slope_start_mm=Point2D(x_mm=34550.0, y_mm=0.0),
            slope_end_mm=Point2D(x_mm=34550.0, y_mm=30000.0),
            slope_ratio=round((11520.0 - 8650.0) / 30000.0, 6),
            material="CLADDING_ROOF",
            source=SourceRef(file=plant_arch_dwg, sheet_id="S12", sheet_title="南半跨屋面彩钢夹芯板", method="deterministic", raw_text="100mm夹芯板屋面 YX35-190-950", confirmation_status="confirmed"),
        )
    )
    plant_roof_slabs.append(
        SlabElement(
            business_id=make_business_id(project_id, "slab", "PLANT_ROOF_NW"),
            code="ROOF_NW",
            boundary_mm=_rect_pts(-450.0, 29990.0, 38370.0, 59560.0),
            thickness_mm=100.0,
            reference_level="+8.650",
            z_offset_mm=340.0,
            slope_start_mm=Point2D(x_mm=19275.0, y_mm=60000.0),
            slope_end_mm=Point2D(x_mm=19275.0, y_mm=30000.0),
            slope_ratio=round((11520.0 - 8650.0) / 30000.0, 6),
            material="CLADDING_ROOF",
            source=SourceRef(file=plant_arch_dwg, sheet_id="S12", sheet_title="西北跨低区屋面彩钢夹芯板", method="deterministic", raw_text="100mm夹芯板屋面", confirmation_status="confirmed"),
        )
    )
    tcx, tcy = TOWER_CENTER
    r_cut = 10450.0
    dx_cut = tcx - 43820.0
    dy_cut = math.sqrt(r_cut * r_cut - dx_cut * dx_cut)
    th_west = math.degrees(math.atan2(-dy_cut, -dx_cut))
    if th_west < 0:
        th_west += 360.0
    th_east = math.degrees(math.atan2(-dy_cut, dx_cut))
    n_arc = 20
    ne_poly: list[Point2D] = [Point2D(x_mm=38270.0, y_mm=29950.0), Point2D(x_mm=43820.0, y_mm=29950.0)]
    for i in range(n_arc + 1):
        ang = math.radians(th_west + (th_east - th_west) * (i / n_arc))
        ne_poly.append(Point2D(x_mm=round(tcx + r_cut * math.cos(ang), 2), y_mm=round(tcy + r_cut * math.sin(ang), 2)))
    ne_poly.extend([Point2D(x_mm=55570.0, y_mm=29950.0), Point2D(x_mm=69550.0, y_mm=29950.0), Point2D(x_mm=69550.0, y_mm=59560.0), Point2D(x_mm=38270.0, y_mm=59560.0)])
    plant_roof_slabs.append(
        SlabElement(
            business_id=make_business_id(project_id, "slab", "PLANT_ROOF_NE"),
            code="ROOF_NE",
            boundary_mm=ne_poly,
            thickness_mm=100.0,
            reference_level="+12.450",
            z_offset_mm=340.0,
            slope_start_mm=Point2D(x_mm=53875.0, y_mm=60000.0),
            slope_end_mm=Point2D(x_mm=53875.0, y_mm=30000.0),
            slope_ratio=0.05,
            material="CLADDING_ROOF",
            source=SourceRef(file=plant_arch_dwg, sheet_id="S12", sheet_title="东北高区屋面彩钢夹芯板(避让造粒塔及核心筒)", method="deterministic", raw_text="100mm夹芯板屋面 5%单坡", confirmation_status="confirmed"),
        )
    )
    # South door canopies (YP1) at +5.200m centered over all 3 JLM6050 doors
    for yi, (cx0, cx1) in enumerate([(13100.0, 19900.0), (30900.0, 37700.0), (56100.0, 62900.0)], 1):
        plant_roof_slabs.append(
            SlabElement(
                business_id=make_business_id(project_id, "slab", f"PLANT_CANOPY_YP1_{yi}"),
                code=f"YP1_{yi}",
                boundary_mm=_rect_pts(cx0, -2400.0, cx1, -450.0),
                thickness_mm=100.0,
                reference_level="+5.100",
                z_offset_mm=100.0,
                slope_start_mm=Point2D(x_mm=(cx0 + cx1) / 2.0, y_mm=-2400.0),
                slope_end_mm=Point2D(x_mm=(cx0 + cx1) / 2.0, y_mm=-450.0),
                slope_ratio=0.05,
                material="CLADDING_ROOF",
                source=SourceRef(file=str(plant_dwg.name), sheet_id="S39", sheet_title="门口雨棚 YP1", method="deterministic", raw_text="YP1 6800x1950", confirmation_status="confirmed"),
            )
        )

    # 5. Complete Underground Feeding Pit (HY202609G-JG101DK-02..12) + Plant ±0.000m Concrete Ground Floor
    pit_levels_spec = load_levels_file(ex_dir / "pit_sheet12_levels.json")
    pit_model = extract_structural_project_model(
        pit_dxf,
        pit_levels_spec,
        project_id=project_id,
        model_version="v1",
        source_dwg=str(pit_dwg),
        title_keyword="投料地坑0.000m梁配筋平面图",
    )
    pit_dy = 22500.0  # Exact Plant Grid D (Y=22500mm) verified across DK-02..DK-11
    pit_file = str(pit_dwg.name)
    plant_arch_file = plant_arch_dwg

    def _in_west_pit(px: float, py: float, margin: float = 0.0) -> bool:
        return (-250.0 - margin <= px <= 43620.0 + margin) and (24799.5 - margin <= py <= 47249.5 + margin)

    def _in_east_pit(px: float, py: float, margin: float = 0.0) -> bool:
        return (55770.0 - margin <= px <= 67175.0 + margin) and (22173.9 - margin <= py <= 36451.0 + margin)

    def _in_any_pit(px: float, py: float, margin: float = 0.0) -> bool:
        return _in_west_pit(px, py, margin=margin) or _in_east_pit(px, py, margin=margin)

    # 5A. Filter out Plant S07 JLL tie beams whose midpoints cross into open pit excavation zones
    plant_jll_beams: list[BeamElement] = []
    for bm in model_s07.beams:
        mx = 0.5 * (bm.start_mm.x_mm + bm.end_mm.x_mm)
        my = 0.5 * (bm.start_mm.y_mm + bm.end_mm.y_mm)
        if (-300.0 <= mx <= 43620.0 and 24800.0 <= my <= 47250.0) or _in_east_pit(mx, my, margin=50.0):
            continue
        plant_jll_beams.append(bm)

    # 5B. ±0.000m Workshop Concrete Ground Floor (200mm C30) replacing the faulty -2.000m DC1 slab
    dx_tcut = TOWER_CENTER[0] - 43620.0
    dy_tcut = math.sqrt(10450.0**2 - dx_tcut**2)
    ang_w_cut = math.degrees(math.atan2(-dy_tcut, -dx_tcut))
    if ang_w_cut < 0.0:
        ang_w_cut += 360.0  # ~234.5 deg
    ang_e_cut = math.degrees(math.atan2(-dy_tcut, dx_tcut))  # ~-54.5 deg (sweeps clockwise over north +90 deg)
    n_arc_ground = 24
    pit_tower_island_hole: list[Point2D] = [
        Point2D(x_mm=-250.0, y_mm=38087.6),
        Point2D(x_mm=10750.0, y_mm=38087.6),
        Point2D(x_mm=10750.0, y_mm=42250.1),
        Point2D(x_mm=15750.0, y_mm=42250.1),
        Point2D(x_mm=15750.0, y_mm=47249.5),
        Point2D(x_mm=25150.0, y_mm=47249.5),
        Point2D(x_mm=25150.0, y_mm=42250.1),
        Point2D(x_mm=38700.0, y_mm=42250.1),
        Point2D(x_mm=38700.0, y_mm=38801.0),
        Point2D(x_mm=43620.0, y_mm=38801.0),
    ]
    for i in range(n_arc_ground + 1):
        ang = math.radians(ang_w_cut + (ang_e_cut - ang_w_cut) * (i / n_arc_ground))
        pit_tower_island_hole.append(
            Point2D(
                x_mm=round(TOWER_CENTER[0] + 10450.0 * math.cos(ang), 2),
                y_mm=round(TOWER_CENTER[1] + 10450.0 * math.sin(ang), 2),
            )
        )
    pit_tower_island_hole.extend(
        [
            Point2D(x_mm=55770.0, y_mm=36451.0),
            Point2D(x_mm=67175.0, y_mm=36451.0),
            Point2D(x_mm=67175.0, y_mm=22173.9),
            Point2D(x_mm=63575.0, y_mm=22173.9),
            Point2D(x_mm=63575.0, y_mm=29375.0),
            Point2D(x_mm=43620.0, y_mm=29375.0),
            Point2D(x_mm=43620.0, y_mm=29800.1),
            Point2D(x_mm=25150.0, y_mm=29800.1),
            Point2D(x_mm=25150.0, y_mm=24799.5),
            Point2D(x_mm=15750.0, y_mm=24799.5),
            Point2D(x_mm=15750.0, y_mm=29800.1),
            Point2D(x_mm=10750.0, y_mm=29800.1),
            Point2D(x_mm=10750.0, y_mm=35987.6),
            Point2D(x_mm=3050.0, y_mm=35987.6),
            Point2D(x_mm=3050.0, y_mm=29701.0),
            Point2D(x_mm=-250.0, y_mm=29701.0),
        ]
    )
    plant_ground_slabs: list[SlabElement] = [
        SlabElement(
            business_id=make_business_id(project_id, "slab", "PLANT_GROUND_0.000"),
            code="PLANT_GROUND_0.000",
            boundary_mm=_rect_pts(-400.0, -400.0, 69500.0, 60400.0),
            opening_loops_mm=[pit_tower_island_hole],
            thickness_mm=200.0,
            reference_level="±0.000",
            z_offset_mm=0.0,
            material="C30",
            source=SourceRef(
                file=plant_arch_file,
                sheet_id="S06",
                sheet_title="±0.000m厂房水泥混凝土地面",
                method="deterministic",
                raw_text="200厚C30混凝土,内配φ10双向钢筋@150X150，混凝土浇筑后表面收光",
                confirmation_status="confirmed",
            ),
        )
    ]

    # 5C. Underground Pit Rafts (H=600mm, C35) + 150mm C20 Blinding + ±0.000m Roof Slabs (WLB1 H=250mm) with All Openings
    pit_slabs: list[SlabElement] = []
    pit_walls: list[WallElement] = []
    pit_cols: list[ColumnElement] = []
    pit_beams: list[BeamElement] = []
    pit_stairs: list[StairFlightElement] = []
    pit_railings: list[RailingElement] = []

    def _pts(coords: list[tuple[float, float]]) -> list[Point2D]:
        return [Point2D(x_mm=round(x, 2), y_mm=round(y, 2)) for x, y in coords]

    west_deep_raft_coords = [
        (8300.0, 38687.6),
        (9750.0, 38687.6),
        (9750.0, 43250.1),
        (14750.0, 43250.1),
        (14750.0, 48250.5),
        (26150.0, 48250.5),
        (26150.0, 43250.1),
        (39700.0, 43250.1),
        (39700.0, 39850.7),
        (43620.0, 39850.7),
        (43620.0, 28800.1),
        (26150.0, 28800.1),
        (26150.0, 23800.5),
        (14750.0, 23800.5),
        (14750.0, 28800.1),
        (9750.0, 28800.1),
        (9750.0, 35387.6),
        (8300.0, 35387.6),
    ]
    west_deep_blind_coords = [
        (8300.0, 38787.6),
        (9650.0, 38787.6),
        (9650.0, 43350.1),
        (14650.0, 43350.1),
        (14650.0, 48350.5),
        (26250.0, 48350.5),
        (26250.0, 43350.1),
        (39800.0, 43350.1),
        (39800.0, 39950.7),
        (43620.0, 39950.7),
        (43620.0, 28700.1),
        (26250.0, 28700.1),
        (26250.0, 23700.5),
        (14650.0, 23700.5),
        (14650.0, 28700.1),
        (9650.0, 28700.1),
        (9650.0, 35287.6),
        (8300.0, 35287.6),
    ]
    east_raft_coords = [
        (55770.0, 37351.0),
        (67175.0, 37351.0),
        (67175.0, 21175.0),
        (62775.0, 21175.0),
        (62775.0, 28376.0),
        (55770.0, 28376.0),
    ]
    east_blind_coords = [
        (55770.0, 37451.0),
        (67275.0, 37451.0),
        (67275.0, 21075.0),
        (62675.0, 21075.0),
        (62675.0, 28276.0),
        (55770.0, 28276.0),
    ]
    pit_slabs.extend(
        [
            SlabElement(
                business_id=make_business_id(project_id, "slab", "DK_RAFT_W3"),
                code="DK_RAFT_W3",
                boundary_mm=_rect_pts(-1000.0, 28612.6, 3800.0, 38687.6),
                thickness_mm=600.0,
                reference_level="-2.900",
                material="C35",
                source=SourceRef(file=pit_file, sheet_id="DK-02", sheet_title="西侧浅坑(-2.900m)筏板基础3", method="deterministic", raw_text="筏板基础3 H=600mm -2.900m", confirmation_status="confirmed"),
            ),
            SlabElement(
                business_id=make_business_id(project_id, "slab", "DK_BLIND_W3"),
                code="DK_BLIND_W3",
                boundary_mm=_rect_pts(-1100.0, 28512.6, 3800.0, 38787.6),
                thickness_mm=150.0,
                reference_level="-3.500",
                material="C20",
                source=SourceRef(file=pit_file, sheet_id="DK-02", sheet_title="西侧浅坑(-3.500m)C20垫层", method="deterministic", raw_text="150厚C20素砼垫层", confirmation_status="confirmed"),
            ),
            SlabElement(
                business_id=make_business_id(project_id, "slab", "DK_RAFT_RAMP"),
                code="DK_RAFT_RAMP",
                boundary_mm=_rect_pts(3800.0, 35387.6, 8300.0, 38687.6),
                thickness_mm=600.0,
                reference_level="-5.500",
                slope_start_mm=Point2D(x_mm=8300.0, y_mm=37037.6),
                slope_end_mm=Point2D(x_mm=3800.0, y_mm=37037.6),
                slope_ratio=round(2600.0 / 4500.0, 6),
                material="C35",
                source=SourceRef(file=pit_file, sheet_id="DK-02", sheet_title="斜坡通道(-5.500m~-2.900m)筏板基础二", method="deterministic", raw_text="筏板基础二 H=600mm -5.500~-2.900", confirmation_status="confirmed"),
            ),
            SlabElement(
                business_id=make_business_id(project_id, "slab", "DK_RAFT_W1"),
                code="DK_RAFT_W1",
                boundary_mm=_pts(west_deep_raft_coords),
                thickness_mm=600.0,
                reference_level="-5.500",
                material="C35",
                source=SourceRef(file=pit_file, sheet_id="DK-02", sheet_title="主深坑(-5.500m)筏板基础一", method="deterministic", raw_text="筏板基础一 H=600mm -5.500m", confirmation_status="confirmed"),
            ),
            SlabElement(
                business_id=make_business_id(project_id, "slab", "DK_BLIND_W1"),
                code="DK_BLIND_W1",
                boundary_mm=_pts(west_deep_blind_coords),
                thickness_mm=150.0,
                reference_level="-6.100",
                material="C20",
                source=SourceRef(file=pit_file, sheet_id="DK-02", sheet_title="主深坑(-6.100m)C20垫层", method="deterministic", raw_text="150厚C20素砼垫层", confirmation_status="confirmed"),
            ),
            SlabElement(
                business_id=make_business_id(project_id, "slab", "DK_RAFT_EAST"),
                code="DK_RAFT_EAST",
                boundary_mm=_pts(east_raft_coords),
                thickness_mm=600.0,
                reference_level="-5.500",
                material="C35",
                source=SourceRef(file=pit_file, sheet_id="DK-02", sheet_title="东侧深坑(-5.500m)筏板基础", method="deterministic", raw_text="筏板基础 H=600mm -5.500m", confirmation_status="confirmed"),
            ),
            SlabElement(
                business_id=make_business_id(project_id, "slab", "DK_BLIND_EAST"),
                code="DK_BLIND_EAST",
                boundary_mm=_pts(east_blind_coords),
                thickness_mm=150.0,
                reference_level="-6.100",
                material="C20",
                source=SourceRef(file=pit_file, sheet_id="DK-02", sheet_title="东侧深坑(-6.100m)C20垫层", method="deterministic", raw_text="150厚C20素砼垫层", confirmation_status="confirmed"),
            ),
        ]
    )

    # ±0.000m Concrete Pit Roof Slabs (WLB1 H=250mm, C35) with all exact CAD openings
    west_roof_holes: list[list[Point2D]] = []
    for xc in (13950.0, 18450.0, 22950.0, 27450.0, 31950.0, 36450.0):
        west_roof_holes.append(_rect_pts(xc - 1100.0, 30760.5, xc + 1100.0, 32960.5))
        west_roof_holes.append(_rect_pts(xc - 1100.0, 38950.0, xc + 1100.0, 41150.0))
    for rx0, rx1 in ((17100.0, 19800.0), (21640.0, 24340.0)):
        west_roof_holes.append(_rect_pts(rx0, 25199.3, rx1, 27900.1))
        west_roof_holes.append(_rect_pts(rx0, 44150.4, rx1, 46851.3))
    for hx0, hx1 in ((18125.0, 18775.0), (22665.0, 23315.0)):
        west_roof_holes.append(_rect_pts(hx0, 28400.6, hx1, 29800.0))
        west_roof_holes.append(_rect_pts(hx0, 42250.0, hx1, 43650.0))
    west_roof_holes.extend(
        [
            _rect_pts(34100.0, 34900.0, 38300.0, 37550.0),  # 采光井 4200x2650
            _rect_pts(38550.7, 30610.8, 39750.7, 31810.8),  # 1200x1200
            _rect_pts(31749.5, 34848.8, 32149.5, 35248.8),  # 400x400 #1
            _rect_pts(31749.5, 35687.5, 32149.5, 36087.5),  # 400x400 #2
            _rect_pts(0.0, 29951.0, 2800.0, 35100.0),       # 楼梯一梯井洞口(对齐R1起跑线35100)
        ]
    )
    east_roof_holes: list[list[Point2D]] = [
        _rect_pts(60175.0, 34600.8, 60975.0, 35400.8),  # 800x800 #1
        _rect_pts(62335.0, 34600.8, 63135.0, 35400.8),  # 800x800 #2
        _rect_pts(64435.0, 31599.7, 66035.0, 32599.7),  # 斗提洞 1600x1000
        _rect_pts(65775.0, 33951.7, 66775.0, 34951.7),  # 1000x1000
        _rect_pts(63975.0, 24500.0, 66775.0, 29376.0),  # 楼梯二梯井洞口
    ]
    west_roof_poly = _pts(
        [
            (-250.0, 29701.0),
            (3050.0, 29701.0),
            (3050.0, 35987.6),
            (10750.0, 35987.6),
            (10750.0, 29800.1),
            (15750.0, 29800.1),
            (15750.0, 24799.5),
            (25150.0, 24799.5),
            (25150.0, 29800.1),
            (43620.0, 29800.1),
            (43620.0, 38801.0),
            (38700.0, 38801.0),
            (38700.0, 42250.1),
            (25150.0, 42250.1),
            (25150.0, 47249.5),
            (15750.0, 47249.5),
            (15750.0, 42250.1),
            (10750.0, 42250.1),
            (10750.0, 38087.6),
            (-250.0, 38087.6),
        ]
    )
    east_roof_poly = _pts(
        [
            (55770.0, 29376.0),
            (63575.0, 29376.0),
            (63575.0, 22173.9),
            (67175.0, 22173.9),
            (67175.0, 36451.0),
            (55770.0, 36451.0),
        ]
    )
    pit_slabs.extend(
        [
            SlabElement(
                business_id=make_business_id(project_id, "slab", "DK_ROOF_WEST"),
                code="DK_ROOF_WEST",
                boundary_mm=west_roof_poly,
                opening_loops_mm=west_roof_holes,
                thickness_mm=250.0,
                reference_level="±0.000",
                material="C35",
                source=SourceRef(file=pit_file, sheet_id="DK-04/05", sheet_title="西主坑0.000m顶板(WLB1 250厚含25个投料/斗提/采光井/楼梯洞)", method="deterministic", raw_text="WLB1 H=250mm 0.000m", confirmation_status="confirmed"),
            ),
            SlabElement(
                business_id=make_business_id(project_id, "slab", "DK_ROOF_EAST"),
                code="DK_ROOF_EAST",
                boundary_mm=east_roof_poly,
                opening_loops_mm=east_roof_holes,
                thickness_mm=250.0,
                reference_level="±0.000",
                material="C35",
                source=SourceRef(file=pit_file, sheet_id="DK-04/05", sheet_title="东坑0.000m顶板(WLB1 250厚含5个设备/斗提/楼梯洞)", method="deterministic", raw_text="WLB1 H=250mm 0.000m", confirmation_status="confirmed"),
            ),
        ]
    )

    # 5D. Underground Pit Retaining Walls (DWQ1..4: strictly base=-5.500/-2.900 -> top=±0.000) + Skylight Curb + Stairheads
    def _add_pit_wall(
        code: str,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        thick: float,
        b_lvl: str,
        t_lvl: str,
        mat: str = "C35",
        *,
        b_off: float = 0.0,
        t_off: float = 0.0,
        sheet_id: str = "DK-03",
        title: str = "投料地坑地下挡土墙",
        openings: list[WallOpening] | None = None,
    ) -> None:
        pit_walls.append(
            WallElement(
                business_id=make_business_id(project_id, "wall", f"DK:{code}"),
                code=code,
                start_mm=Point2D(x_mm=round(x0, 2), y_mm=round(y0, 2)),
                end_mm=Point2D(x_mm=round(x1, 2), y_mm=round(y1, 2)),
                thickness_mm=thick,
                base_level=b_lvl,
                base_offset_mm=b_off,
                top_level=t_lvl,
                top_offset_mm=t_off,
                openings=openings or [],
                material=mat,
                source=SourceRef(file=pit_file, sheet_id=sheet_id, sheet_title=title, method="deterministic", raw_text=f"{code} t={int(thick)}", confirmation_status="confirmed"),
            )
        )

    # Shallow West Pit & Stair 1 (DWQ4, -2.900m ~ ±0.000m)
    _add_pit_wall("DK_DWQ4_W", -125.0, 29701.0, -125.0, 38087.6, 250.0, "-2.900", "±0.000", title="DWQ4(-2.900~±0.000)")
    _add_pit_wall("DK_DWQ4_S", -125.0, 29826.0, 3050.0, 29826.0, 250.0, "-2.900", "±0.000", title="DWQ4(-2.900~±0.000)")
    _add_pit_wall("DK_DWQ4_E", 2925.0, 29826.0, 2925.0, 36187.6, 250.0, "-2.900", "±0.000", title="DWQ4(-2.900~±0.000)")
    _add_pit_wall("DK_DWQ4_CS", 2925.0, 36187.6, 3800.0, 36187.6, 400.0, "-2.900", "±0.000", b_off=-600.0, title="DWQ4斜道西入口南壁(-3.500~±0.000齐平筏板底)")
    _add_pit_wall("DK_DWQ4_CN", -125.0, 37887.6, 3800.0, 37887.6, 400.0, "-2.900", "±0.000", b_off=-600.0, title="DWQ4斜道西入口北壁(-3.500~±0.000齐平筏板底)")

    # Sloped Ramp Corridor (DWQ3 t=400mm, X=3800..8300, stepped down below 600mm raft soffit -3.50m->-6.10m so ZERO sawtooth gaps)
    for si, b_off in enumerate((1350.0, 700.0, 50.0, -600.0)):
        sx0 = 3800.0 + 1125.0 * si
        sx1 = sx0 + 1125.0
        _add_pit_wall(f"DK_DWQ3_S{si+1}", sx0, 36187.6, sx1, 36187.6, 400.0, "-5.500", "±0.000", b_off=b_off, title="DWQ3阶梯斜坡墙(下伸齐平斜筏板底~±0.000)")
        _add_pit_wall(f"DK_DWQ3_N{si+1}", sx0, 37887.6, sx1, 37887.6, 400.0, "-5.500", "±0.000", b_off=b_off, title="DWQ3阶梯斜坡墙(下伸齐平斜筏板底~±0.000)")

    # Deep West Pit & Wings + East Pit (DWQ1 / DWQ2 t=400mm, -5.500m ~ ±0.000m)
    deep_wall_specs = [
        ("DK_DWQ1_CS", 8300.0, 36187.6, 10950.0, 36187.6),
        ("DK_DWQ1_CN", 8300.0, 37887.6, 10950.0, 37887.6),
        ("DK_DWQ1_WS", 10950.0, 30000.1, 10950.0, 36187.6),
        ("DK_DWQ1_WN", 10950.0, 37887.6, 10950.0, 42050.1),
        ("DK_DWQ1_SW", 10950.0, 30000.1, 15950.0, 30000.1),
        ("DK_DWQ2_SW", 15950.0, 24999.5, 15950.0, 30000.1),
        ("DK_DWQ2_SS", 15950.0, 24999.5, 24950.0, 24999.5),
        ("DK_DWQ2_SE", 24950.0, 24999.5, 24950.0, 30000.1),
        ("DK_DWQ1_SE", 24950.0, 30000.1, 43620.0, 30000.1),
        ("DK_DWQ1_NW", 10950.0, 42050.1, 15950.0, 42050.1),
        ("DK_DWQ2_NW", 15950.0, 42050.1, 15950.0, 47049.5),
        ("DK_DWQ2_NN", 15950.0, 47049.5, 24950.0, 47049.5),
        ("DK_DWQ2_NE", 24950.0, 42050.1, 24950.0, 47049.5),
        ("DK_DWQ1_NE", 24950.0, 42050.1, 38500.0, 42050.1),
        ("DK_DWQ1_ESTEP", 38500.0, 38601.0, 38500.0, 42050.1),
        ("DK_DWQ1_ENECK", 38500.0, 38601.0, 43620.0, 38601.0),
        ("DK_DWQ1_E_N", 55770.0, 36251.0, 66975.0, 36251.0),
        ("DK_DWQ1_E_E1", 66975.0, 22373.9, 66975.0, 32500.0),
        ("DK_DWQ2_E_S", 63775.0, 22373.9, 66975.0, 22373.9),
        ("DK_DWQ2_E_W", 63775.0, 22373.9, 63775.0, 29576.0),
        ("DK_DWQ1_E_S", 55770.0, 29576.0, 63775.0, 29576.0),
    ]
    for wcode, wx0, wy0, wx1, wy1 in deep_wall_specs:
        _add_pit_wall(wcode, wx0, wy0, wx1, wy1, 400.0, "-5.500", "±0.000", title="DWQ1/DWQ2地下挡土墙(-5.500~±0.000)")
    # 东地坑东侧 -5.500m 3550x3000 预留通道上方过梁 (Y=32500..36050, Z=-2.500~±0.000)
    _add_pit_wall("DK_DWQ1_E_EL", 66975.0, 32500.0, 66975.0, 36251.0, 400.0, "-5.500", "±0.000", b_off=3000.0, title="DWQ1东壁通道过梁(-2.500~±0.000)")

    # Skylight Curb Walls (采光井 +1.200m, C35 t=150mm, DK-04/07)
    for cname, cx0, cy0, cx1, cy1 in (
        ("DK_SKYLIGHT_S", 34025.0, 34825.0, 38375.0, 34825.0),
        ("DK_SKYLIGHT_N", 34025.0, 37625.0, 38375.0, 37625.0),
        ("DK_SKYLIGHT_W", 34025.0, 34825.0, 34025.0, 37625.0),
        ("DK_SKYLIGHT_E", 38375.0, 34825.0, 38375.0, 37625.0),
    ):
        _add_pit_wall(cname, cx0, cy0, cx1, cy1, 150.0, "±0.000", "+1.200", sheet_id="DK-04/07", title="采光井混凝土反坎(±0.000~+1.200)")

    # Above-ground +3.400m Masonry Stairheads over Stair 1 & Stair 2 (DK-09, physically open doorways)
    _add_pit_wall("DK_ST1_HEAD_S", -125.0, 29826.0, 2925.0, 29826.0, 240.0, "±0.000", "+3.400", "MASONRY", sheet_id="DK-09", title="楼梯一砌体楼梯间(±0.000~+3.400)")
    _add_pit_wall("DK_ST1_HEAD_N", -125.0, 37888.0, 2925.0, 37888.0, 240.0, "±0.000", "+3.400", "MASONRY", sheet_id="DK-09", title="楼梯一砌体楼梯间(±0.000~+3.400)")
    _add_pit_wall(
        "DK_ST1_HEAD_E",
        2925.0,
        29826.0,
        2925.0,
        37888.0,
        240.0,
        "±0.000",
        "+3.400",
        "MASONRY",
        sheet_id="DK-09",
        title="楼梯一东墙(±0.000~+3.400含GFM1524_ST1)",
        openings=[
            WallOpening(
                code="GFM1524_ST1",
                offset_from_start_mm=round(35500.0 - 29826.0, 2),
                width_mm=1500.0,
                sill_height_mm=0.0,
                height_mm=2400.0,
            )
        ],
    )
    _add_pit_wall("DK_ST1_HEAD_W1", -125.0, 29826.0, -125.0, 35500.0, 240.0, "+1.200", "+3.400", "MASONRY", sheet_id="DK-09", title="楼梯一西墙南段(坐落PLINTH_1_2之上+1.200~+3.400)")
    _add_pit_wall("DK_ST1_HEAD_WL", -125.0, 35500.0, -125.0, 37000.0, 240.0, "+1.200", "+3.400", "MASONRY", b_off=1200.0, sheet_id="DK-09", title="楼梯一西出口过梁(M1524_1N1 +2.400~+3.400)")
    _add_pit_wall("DK_ST1_HEAD_W2", -125.0, 37000.0, -125.0, 37888.0, 240.0, "+1.200", "+3.400", "MASONRY", sheet_id="DK-09", title="楼梯一西墙北段(坐落PLINTH_1_3之上+1.200~+3.400)")
    _add_pit_wall("DK_ST2_HEAD_S", 63775.0, 22374.0, 66975.0, 22374.0, 240.0, "±0.000", "+3.400", "MASONRY", sheet_id="DK-09", title="楼梯二砌体楼梯间(±0.000~+3.400)")
    _add_pit_wall("DK_ST2_HEAD_N", 63775.0, 29576.0, 66975.0, 29576.0, 240.0, "±0.000", "+3.400", "MASONRY", sheet_id="DK-09", title="楼梯二砌体楼梯间(±0.000~+3.400)")
    _add_pit_wall(
        "DK_ST2_HEAD_W",
        63775.0,
        22374.0,
        63775.0,
        29576.0,
        240.0,
        "±0.000",
        "+3.400",
        "MASONRY",
        sheet_id="DK-09",
        title="楼梯二西墙(±0.000~+3.400含GFM1224_ST2)",
        openings=[
            WallOpening(
                code="GFM1224_ST2",
                offset_from_start_mm=round(23000.0 - 22374.0, 2),
                width_mm=1200.0,
                sill_height_mm=0.0,
                height_mm=2400.0,
            )
        ],
    )
    _add_pit_wall("DK_ST2_HEAD_EL", 66975.0, 22374.0, 66975.0, 24500.0, 240.0, "±0.000", "+3.400", "MASONRY", b_off=2400.0, sheet_id="DK-09", title="楼梯二东出口敞开廊过梁(+2.400~+3.400直通M1524)")
    _add_pit_wall("DK_ST2_HEAD_E1", 66975.0, 24500.0, 66975.0, 29576.0, 240.0, "±0.000", "+3.400", "MASONRY", sheet_id="DK-09", title="楼梯二东墙北段(±0.000~+3.400)")
    pit_slabs.extend(
        [
            SlabElement(business_id=make_business_id(project_id, "slab", "DK_ST1_ROOF_3.4"), code="DK_ST1_ROOF_3.4", boundary_mm=_rect_pts(-245.0, 29706.0, 3045.0, 38008.0), thickness_mm=100.0, reference_level="+3.400", material="C35", source=SourceRef(file=pit_file, sheet_id="DK-09", sheet_title="楼梯一3.400m层顶板 WLB1", method="deterministic", raw_text="WLB1 H=100mm +3.400m", confirmation_status="confirmed")),
            SlabElement(business_id=make_business_id(project_id, "slab", "DK_ST2_ROOF_3.4"), code="DK_ST2_ROOF_3.4", boundary_mm=_rect_pts(63655.0, 22254.0, 67095.0, 29696.0), thickness_mm=100.0, reference_level="+3.400", material="C35", source=SourceRef(file=pit_file, sheet_id="DK-09", sheet_title="楼梯二3.400m层顶板 WLB1", method="deterministic", raw_text="WLB1 H=100mm +3.400m", confirmation_status="confirmed")),
        ]
    )
    wkl_head_sec = SectionSpec(shape="rectangular", width_mm=200.0, depth_mm=400.0, raw_text="WKL 200x400")
    for htag, bx0, by0, bx1, by1 in (
        ("ST1_H1", -125.0, 29826.0, 2925.0, 29826.0),
        ("ST1_H2", 2925.0, 29826.0, 2925.0, 37888.0),
        ("ST1_H3", 2925.0, 37888.0, -125.0, 37888.0),
        ("ST1_H4", -125.0, 37888.0, -125.0, 29826.0),
        ("ST2_H1", 63775.0, 22374.0, 66975.0, 22374.0),
        ("ST2_H2", 66975.0, 22374.0, 66975.0, 29576.0),
        ("ST2_H3", 66975.0, 29576.0, 63775.0, 29576.0),
        ("ST2_H4", 63775.0, 29576.0, 63775.0, 22374.0),
    ):
        pit_beams.append(
            BeamElement(
                business_id=make_business_id(project_id, "beam", f"DK:{htag}"),
                code=f"DK_{htag}",
                start_mm=Point2D(x_mm=bx0, y_mm=by0),
                end_mm=Point2D(x_mm=bx1, y_mm=by1),
                section=wkl_head_sec,
                reference_level="+3.400",
                material="C35",
                source=SourceRef(file=pit_file, sheet_id="DK-09", sheet_title="楼梯间3.400m屋面圈梁 WKL", method="deterministic", raw_text="WKL 200x400", confirmation_status="confirmed"),
            )
        )

    # 5E. Underground Pit Columns (10x KZ1 500x500 + 12x Wall Pilasters BKZ1..6) & ±0.000m Roof Beams (DK-03/06)
    pit_kz1_sec = SectionSpec(shape="rectangular", width_mm=500.0, depth_mm=500.0, raw_text="KZ1 500x500")
    for idx, (kx, ky) in enumerate(
        [
            (15299.5, 33210.5),
            (15299.5, 38699.9),
            (21000.0, 33210.5),
            (21000.0, 38699.9),
            (26099.5, 33210.5),
            (26099.5, 38699.9),
            (33299.5, 33210.5),
            (33299.5, 38699.9),
            (38550.0, 33210.5),
            (42740.3, 33210.5),
        ],
        1,
    ):
        pit_cols.append(
            ColumnElement(
                business_id=make_business_id(project_id, "column", f"DK:KZ1_{idx}"),
                code=f"DK_KZ1_{idx}",
                center_mm=Point2D(x_mm=kx, y_mm=ky),
                section=pit_kz1_sec,
                base_level="-5.500",
                top_level="±0.000",
                material="C35",
                source=SourceRef(file=pit_file, sheet_id="DK-03", sheet_title="投料地坑地下内柱 KZ1(-5.500~±0.000)", method="deterministic", raw_text="KZ1 500x500", confirmation_status="confirmed"),
            )
        )

    bkz_specs: list[tuple[str, float, float, float, float, str]] = [
        ("DK_BKZ1", 100.0, 29965.0, 700.0, 800.0, "-2.900"),
        ("DK_BKZ2", 3000.0, 30000.0, 650.0, 900.0, "-2.900"),
        ("DK_BKZ3", 175.0, 37630.0, 850.0, 900.0, "-2.900"),
        ("DK_BKZ4_1", 12000.0, 30000.0, 750.0, 1000.0, "-5.500"),
        ("DK_BKZ4_2", 21000.0, 30000.0, 750.0, 1000.0, "-5.500"),
        ("DK_BKZ4_3", 30000.0, 30000.0, 750.0, 1000.0, "-5.500"),
        ("DK_BKZ4_4", 38600.0, 30000.0, 750.0, 1000.0, "-5.500"),
        ("DK_BKZ5_1", 12000.0, 42050.0, 650.0, 750.0, "-5.500"),
        ("DK_BKZ5_2", 21000.0, 42050.0, 650.0, 750.0, "-5.500"),
        ("DK_BKZ5_3", 30000.0, 42050.0, 650.0, 750.0, "-5.500"),
        ("DK_BKZ5_4", 38600.0, 42050.0, 650.0, 750.0, "-5.500"),
        ("DK_BKZ6", 63600.0, 29950.0, 750.0, 1150.0, "-5.500"),
    ]
    for bcode, bx, by, bw, bd, blvl in bkz_specs:
        pit_cols.append(
            ColumnElement(
                business_id=make_business_id(project_id, "column", f"DK:{bcode}"),
                code=bcode,
                center_mm=Point2D(x_mm=bx, y_mm=by),
                section=SectionSpec(shape="rectangular", width_mm=bw, depth_mm=bd, raw_text=f"{bcode} {int(bw)}x{int(bd)}"),
                base_level=blvl,
                top_level="±0.000",
                material="C35",
                source=SourceRef(file=pit_file, sheet_id="DK-03", sheet_title=f"地坑墙附壁壁柱({blvl}~±0.000)", method="deterministic", raw_text=f"{bcode} {int(bw)}x{int(bd)}", confirmation_status="confirmed"),
            )
        )

    def _add_dk_beam(
        code: str,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        bw: float,
        bd: float,
        label_raw: str,
    ) -> None:
        pit_beams.append(
            BeamElement(
                business_id=make_business_id(project_id, "beam", f"DK06:{code}"),
                code=code,
                start_mm=Point2D(x_mm=round(x0, 2), y_mm=round(y0, 2)),
                end_mm=Point2D(x_mm=round(x1, 2), y_mm=round(y1, 2)),
                section=SectionSpec(
                    shape="rectangular",
                    width_mm=bw,
                    depth_mm=bd,
                    raw_text=label_raw,
                ),
                reference_level="±0.000",
                z_offset_mm=0.0,
                end_z_offset_mm=0.0,
                material="C35",
                source=SourceRef(
                    file=pit_file,
                    sheet_id="DK-06",
                    sheet_title="投料地坑0.000m顶板连续梁系",
                    method="deterministic",
                    raw_text=label_raw,
                    confirmation_status="confirmed",
                ),
            )
        )

    dk06_roof_beam_specs: tuple[tuple[str, float, float, float, float, float, float, str], ...] = (
        # Horizontal (E-W) continuous girders & trimmers snapped to wall/column/beam centerlines (DK-06)
        ("DK_L1_S", 15950.0, 28150.0, 24950.0, 28150.0, 300.0, 600.0, "L1(2) 300x600"),
        ("DK_WKL15", 63775.0, 29576.0, 66975.0, 29576.0, 400.0, 800.0, "WKL15(1) 400x800"),
        ("DK_WKL1", 15950.0, 30050.0, 24950.0, 30050.0, 300.0, 600.0, "WKL1(2) 300x600"),
        ("DK_L7_S1", 12600.0, 30560.6, 15299.5, 30560.6, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L6_S2", 17100.0, 30510.6, 19800.0, 30510.6, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L6_S3", 21600.0, 30510.6, 24300.0, 30510.6, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L7_S4", 26100.0, 30560.6, 28800.0, 30560.6, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L7_S5", 30600.0, 30560.6, 33300.0, 30560.6, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L7_S6", 35100.0, 30560.6, 37800.0, 30560.6, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L6_E1", 64260.0, 31450.0, 66975.0, 31450.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L7_W12", 38400.0, 32011.0, 40000.0, 32011.0, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L6_E2", 64260.0, 32750.0, 66975.0, 32750.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_WKL2", 10950.0, 33260.0, 43820.0, 33260.0, 400.0, 700.0, "WKL2(6) 400x700"),
        ("DK_L6_E3", 64260.0, 33801.0, 66975.0, 33801.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L11_E1", 58946.4, 34451.0, 64260.0, 34451.0, 300.0, 500.0, "L11(2) 300x500"),
        ("DK_L4_S", 33300.0, 34750.0, 38450.0, 34750.0, 300.0, 600.0, "L4(1) 300x600"),
        ("DK_L6_E4", 64260.0, 35101.0, 66975.0, 35101.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L11_E2", 58946.4, 35551.0, 64260.0, 35551.0, 300.0, 500.0, "L11(2) 300x500"),
        ("DK_L2", 10950.0, 36238.0, 33300.0, 36238.0, 300.0, 600.0, "L2(4) 300x600"),
        ("DK_L9", 38450.0, 36350.0, 43820.0, 36350.0, 300.0, 600.0, "L9(1) 300x600"),
        ("DK_L4_N", 33300.0, 37700.0, 38450.0, 37700.0, 300.0, 600.0, "L4(1) 300x600"),
        ("DK_WKL3", 10950.0, 38650.0, 38500.0, 38650.0, 400.0, 700.0, "WKL3(5) 400x700"),
        ("DK_L7_N1", 12600.0, 41350.1, 15299.5, 41350.1, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L10_N2", 17100.0, 41450.1, 19800.0, 41450.1, 400.0, 500.0, "L10(1) 400x500"),
        ("DK_L10_N3", 21600.0, 41450.1, 24300.0, 41450.1, 400.0, 500.0, "L10(1) 400x500"),
        ("DK_L7_N4", 26100.0, 41350.1, 28800.0, 41350.1, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L7_N5", 30600.0, 41350.1, 33300.0, 41350.1, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L7_N6", 35100.0, 41350.1, 37800.0, 41350.1, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_WKL4", 15950.0, 42000.0, 24950.0, 42000.0, 300.0, 600.0, "WKL4(2) 300x600"),
        ("DK_L1_N", 15950.0, 43900.0, 24950.0, 43900.0, 300.0, 600.0, "L1(2) 300x600"),
        # Vertical (N-S) continuous girders & trimmers
        ("DK_WKL5", 3000.0, 36187.6, 3000.0, 37887.6, 400.0, 500.0, "WKL5(1) 400x500"),
        ("DK_L5", 6975.0, 36187.6, 6975.0, 37887.6, 400.0, 500.0, "L5(1) 400x500"),
        ("DK_WKL6", 10950.0, 36187.6, 10950.0, 37887.6, 400.0, 600.0, "WKL6(1) 400x600"),
        ("DK_L6_V1S", 12600.0, 30000.1, 12600.0, 33260.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L6_V1N", 12600.0, 38650.0, 12600.0, 42050.1, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_WKL7", 15299.5, 30000.1, 15299.5, 42050.1, 400.0, 700.0, "WKL7(3) 400x700"),
        ("DK_L6_W1S", 16850.0, 24999.5, 16850.0, 28150.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L6_W1N", 16850.0, 43900.0, 16850.0, 47049.5, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L11_V1", 17100.0, 30050.0, 17100.0, 42000.0, 300.0, 500.0, "L11(3) 300x500"),
        ("DK_L7_H1S", 17925.0, 28150.0, 17925.0, 30050.0, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L7_H1N", 17925.0, 42000.0, 17925.0, 43900.0, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L7_H2S", 18975.0, 28150.0, 18975.0, 30050.0, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L7_H2N", 18975.0, 42000.0, 18975.0, 43900.0, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L6_V2S", 19800.0, 30050.0, 19800.0, 33260.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L6_V2N", 19800.0, 38650.0, 19800.0, 42000.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L6_W2S", 20050.0, 24999.5, 20050.0, 28150.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L6_W2N", 20050.0, 43900.0, 20050.0, 47049.5, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_WKL8", 21000.0, 24999.5, 21000.0, 47049.5, 400.0, 700.0, "WKL8(5) 400x700"),
        ("DK_L6_V3S", 21600.0, 30050.0, 21600.0, 33260.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L6_V3N", 21600.0, 38650.0, 21600.0, 42000.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L7_H3S", 22465.0, 28150.0, 22465.0, 30050.0, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L7_H3N", 22465.0, 42000.0, 22465.0, 43900.0, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L7_H4S", 23515.0, 28150.0, 23515.0, 30050.0, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L7_H4N", 23515.0, 42000.0, 23515.0, 43900.0, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L11_V2", 24300.0, 30050.0, 24300.0, 42000.0, 300.0, 500.0, "L11(3) 300x500"),
        ("DK_WKL9", 26100.0, 30000.1, 26100.0, 42050.1, 400.0, 700.0, "WKL9(3) 400x700"),
        ("DK_L11_V3", 28800.0, 30000.1, 28800.0, 42050.1, 300.0, 500.0, "L11(3) 300x500"),
        ("DK_WKL10", 30000.0, 30000.1, 30000.0, 42050.1, 300.0, 600.0, "WKL10(3) 300x600"),
        ("DK_L6_V5S", 30600.0, 30000.1, 30600.0, 33260.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L6_V5N", 30600.0, 38650.0, 30600.0, 42050.1, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_WKL11", 33300.0, 30000.1, 33300.0, 42050.1, 300.0, 600.0, "WKL11(3) 300x600"),
        ("DK_L6_SKYLIGHT", 33950.0, 34750.0, 33950.0, 37700.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L6_V6S", 35100.0, 30000.1, 35100.0, 33260.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L6_V6N", 35100.0, 38650.0, 35100.0, 42050.1, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L6_V7S", 37800.0, 30000.1, 37800.0, 33260.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L6_V7N", 37800.0, 38650.0, 37800.0, 42050.1, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L6_V7E", 38400.0, 30000.1, 38400.0, 33260.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_WKL12", 38450.0, 33260.0, 38450.0, 38650.0, 300.0, 700.0, "WKL12(2) 300x700"),
        ("DK_L6_V8", 40000.0, 30000.1, 40000.0, 33260.0, 300.0, 500.0, "L6(1) 300x500"),
        ("DK_L8", 41340.0, 30000.1, 41340.0, 38601.0, 300.0, 700.0, "L8(2) 300x700"),
        ("DK_WKL13", 42640.0, 30000.1, 42640.0, 38601.0, 300.0, 600.0, "WKL13(2) 300x600"),
        ("DK_L3_E1", 56646.4, 29576.0, 56646.4, 36251.0, 400.0, 700.0, "L3(1) 400x700"),
        ("DK_L3_E2", 58946.4, 29576.0, 58946.4, 36251.0, 400.0, 700.0, "L3(1) 400x700"),
        ("DK_L7_E1", 60075.0, 34451.0, 60075.0, 35551.0, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L3_E3", 61175.0, 29576.0, 61175.0, 36251.0, 400.0, 700.0, "L3(1) 400x700"),
        ("DK_L7_E2", 62235.0, 34451.0, 62235.0, 35551.0, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L7_E3", 63235.0, 34451.0, 63235.0, 35551.0, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L10_E", 64260.0, 29576.0, 64260.0, 36251.0, 350.0, 700.0, "L10(1) 350x700"),
        ("DK_L7_E4", 65675.0, 33801.0, 65675.0, 35101.0, 200.0, 400.0, "L7(1) 200x400"),
        ("DK_L7_E5", 66135.0, 31450.0, 66135.0, 32750.0, 200.0, 400.0, "L7(1) 200x400"),
    )
    for b_args in dk06_roof_beam_specs:
        _add_dk_beam(*b_args)

    # 5F. Underground Stairs (楼梯一, Sloped Corridor Steps, 楼梯二) & Railings (DK-07/09)
    tl_pit_sec = SectionSpec(shape="rectangular", width_mm=250.0, depth_mm=400.0, raw_text="TL 250x400")
    pit_stairs.extend(
        [
            StairFlightElement(business_id=make_business_id(project_id, "stair", "DK_ST1_R1"), code="DK_ST1_R1", start_mm=Point2D(x_mm=625.0, y_mm=35100.0), end_mm=Point2D(x_mm=625.0, y_mm=32100.0), width_mm=1250.0, base_level="-2.900", base_offset_mm=0.0, rise_mm=1480.0, step_count=10, waist_thickness_mm=150.0, material="STAIR_C30", source=SourceRef(file=pit_file, sheet_id="DK-09", sheet_title="楼梯一下段(-2.900~-1.420)", method="deterministic", raw_text="10步踏步", confirmation_status="confirmed")),
            StairFlightElement(business_id=make_business_id(project_id, "stair", "DK_ST1_R2"), code="DK_ST1_R2", start_mm=Point2D(x_mm=2175.0, y_mm=32100.0), end_mm=Point2D(x_mm=2175.0, y_mm=35100.0), width_mm=1250.0, base_level="-2.900", base_offset_mm=1480.0, rise_mm=1420.0, step_count=9, waist_thickness_mm=150.0, material="STAIR_C30", source=SourceRef(file=pit_file, sheet_id="DK-09", sheet_title="楼梯一上段(-1.420~±0.000)", method="deterministic", raw_text="9步踏步", confirmation_status="confirmed")),
            StairFlightElement(business_id=make_business_id(project_id, "stair", "DK_ST_RAMP"), code="DK_ST_RAMP", start_mm=Point2D(x_mm=8300.0, y_mm=37037.6), end_mm=Point2D(x_mm=3800.0, y_mm=37037.6), width_mm=1300.0, base_level="-5.500", base_offset_mm=0.0, rise_mm=2600.0, step_count=15, waist_thickness_mm=150.0, material="STAIR_C30", source=SourceRef(file=pit_file, sheet_id="DK-07", sheet_title="斜通道阶梯(-5.500~-2.900)", method="deterministic", raw_text="1-1剖面通道踏步", confirmation_status="confirmed")),
            StairFlightElement(business_id=make_business_id(project_id, "stair", "DK_ST2_R1"), code="DK_ST2_R1", start_mm=Point2D(x_mm=64600.0, y_mm=27800.0), end_mm=Point2D(x_mm=64600.0, y_mm=24500.0), width_mm=1250.0, base_level="-5.500", base_offset_mm=0.0, rise_mm=1880.0, step_count=12, waist_thickness_mm=150.0, material="STAIR_C30", source=SourceRef(file=pit_file, sheet_id="DK-09", sheet_title="楼梯二第一跑(-5.500~-3.620)", method="deterministic", raw_text="12步踏步", confirmation_status="confirmed")),
            StairFlightElement(business_id=make_business_id(project_id, "stair", "DK_ST2_R2"), code="DK_ST2_R2", start_mm=Point2D(x_mm=66150.0, y_mm=24500.0), end_mm=Point2D(x_mm=66150.0, y_mm=27800.0), width_mm=1250.0, base_level="-5.500", base_offset_mm=1880.0, rise_mm=1800.0, step_count=12, waist_thickness_mm=150.0, material="STAIR_C30", source=SourceRef(file=pit_file, sheet_id="DK-09", sheet_title="楼梯二第二跑(-3.620~-1.820)", method="deterministic", raw_text="12步踏步", confirmation_status="confirmed")),
            StairFlightElement(business_id=make_business_id(project_id, "stair", "DK_ST2_R3"), code="DK_ST2_R3", start_mm=Point2D(x_mm=64600.0, y_mm=27800.0), end_mm=Point2D(x_mm=64600.0, y_mm=24500.0), width_mm=1250.0, base_level="-5.500", base_offset_mm=3680.0, rise_mm=1820.0, step_count=11, waist_thickness_mm=150.0, material="STAIR_C30", source=SourceRef(file=pit_file, sheet_id="DK-09", sheet_title="楼梯二第三跑(-1.820~±0.000)", method="deterministic", raw_text="11步踏步", confirmation_status="confirmed")),
        ]
    )
    pit_slabs.extend(
        [
            SlabElement(business_id=make_business_id(project_id, "slab", "DK_ST1_LAND_MID"), code="DK_ST1_LAND_MID", boundary_mm=_rect_pts(0.0, 29951.0, 2800.0, 32100.0), thickness_mm=120.0, reference_level="-2.900", z_offset_mm=1480.0, material="STAIR_C30", source=SourceRef(file=pit_file, sheet_id="DK-09", sheet_title="楼梯一中间休息平台(-1.420m)", method="deterministic", raw_text="PTB1=120", confirmation_status="confirmed")),
            SlabElement(business_id=make_business_id(project_id, "slab", "DK_ST2_LAND1"), code="DK_ST2_LAND1", boundary_mm=_rect_pts(63975.0, 22574.0, 66775.0, 24500.0), thickness_mm=120.0, reference_level="-5.500", z_offset_mm=1880.0, material="STAIR_C30", source=SourceRef(file=pit_file, sheet_id="DK-09", sheet_title="楼梯二第一休息平台(-3.620m)", method="deterministic", raw_text="PTB1=120", confirmation_status="confirmed")),
            SlabElement(business_id=make_business_id(project_id, "slab", "DK_ST2_LAND2"), code="DK_ST2_LAND2", boundary_mm=_rect_pts(63975.0, 27800.0, 66775.0, 29376.0), thickness_mm=120.0, reference_level="-5.500", z_offset_mm=3680.0, material="STAIR_C30", source=SourceRef(file=pit_file, sheet_id="DK-09", sheet_title="楼梯二第二休息平台(-1.820m)", method="deterministic", raw_text="PTB1=120", confirmation_status="confirmed")),
        ]
    )
    pit_beams.extend(
        [
            BeamElement(business_id=make_business_id(project_id, "beam", "DK_ST1_TL1"), code="DK_ST1_TL1", start_mm=Point2D(x_mm=0.0, y_mm=32100.0), end_mm=Point2D(x_mm=2800.0, y_mm=32100.0), section=tl_pit_sec, reference_level="-2.900", z_offset_mm=1480.0, end_z_offset_mm=1480.0, material="C35", source=SourceRef(file=pit_file, sheet_id="DK-09", sheet_title="楼梯一梯梁(-1.420m)", method="deterministic", raw_text="TL1 250x400", confirmation_status="confirmed")),
            BeamElement(business_id=make_business_id(project_id, "beam", "DK_ST2_TL1"), code="DK_ST2_TL1", start_mm=Point2D(x_mm=63975.0, y_mm=24500.0), end_mm=Point2D(x_mm=66775.0, y_mm=24500.0), section=tl_pit_sec, reference_level="-5.500", z_offset_mm=1880.0, end_z_offset_mm=1880.0, material="C35", source=SourceRef(file=pit_file, sheet_id="DK-09", sheet_title="楼梯二梯梁(-3.620m)", method="deterministic", raw_text="TL1 250x400", confirmation_status="confirmed")),
            BeamElement(business_id=make_business_id(project_id, "beam", "DK_ST2_TL2"), code="DK_ST2_TL2", start_mm=Point2D(x_mm=63975.0, y_mm=27800.0), end_mm=Point2D(x_mm=66775.0, y_mm=27800.0), section=tl_pit_sec, reference_level="-5.500", z_offset_mm=3680.0, end_z_offset_mm=3680.0, material="C35", source=SourceRef(file=pit_file, sheet_id="DK-09", sheet_title="楼梯二梯梁(-1.820m)", method="deterministic", raw_text="TL2 250x400", confirmation_status="confirmed")),
        ]
    )
    pit_railings.extend(
        [
            RailingElement(
                business_id=make_business_id(project_id, "railing", "DK_RL_ST1"),
                code="DK_RL_ST1",
                points_3d_mm=[
                    Point3D(x_mm=1250.0, y_mm=35100.0, z_mm=-2900.0),
                    Point3D(x_mm=1250.0, y_mm=32100.0, z_mm=-1420.0),
                    Point3D(x_mm=1550.0, y_mm=32100.0, z_mm=-1420.0),
                    Point3D(x_mm=1550.0, y_mm=35100.0, z_mm=0.0),
                    Point3D(x_mm=0.0, y_mm=35100.0, z_mm=0.0),
                ],
                height_mm=1100.0,
                material="RAILING_STEEL",
                source=SourceRef(file=pit_file, sheet_id="DK-09", sheet_title="楼梯一扶手及洞口护栏", method="deterministic", raw_text="栏杆 H=1100", confirmation_status="confirmed"),
            ),
            RailingElement(
                business_id=make_business_id(project_id, "railing", "DK_RL_RAMP"),
                code="DK_RL_RAMP",
                points_3d_mm=[Point3D(x_mm=8300.0, y_mm=36480.0, z_mm=-5500.0), Point3D(x_mm=3800.0, y_mm=36480.0, z_mm=-2900.0)],
                height_mm=1100.0,
                material="RAILING_STEEL",
                source=SourceRef(file=pit_file, sheet_id="DK-07", sheet_title="斜通道扶手", method="deterministic", raw_text="坡道扶手 H=1100", confirmation_status="confirmed"),
            ),
            RailingElement(
                business_id=make_business_id(project_id, "railing", "DK_RL_ST2"),
                code="DK_RL_ST2",
                points_3d_mm=[
                    Point3D(x_mm=65225.0, y_mm=27800.0, z_mm=-5500.0),
                    Point3D(x_mm=65225.0, y_mm=24500.0, z_mm=-3620.0),
                    Point3D(x_mm=65525.0, y_mm=24500.0, z_mm=-3620.0),
                    Point3D(x_mm=65525.0, y_mm=27800.0, z_mm=-1820.0),
                    Point3D(x_mm=65225.0, y_mm=27800.0, z_mm=-1820.0),
                    Point3D(x_mm=65225.0, y_mm=24500.0, z_mm=0.0),
                    Point3D(x_mm=66775.0, y_mm=24500.0, z_mm=0.0),
                ],
                height_mm=1100.0,
                material="RAILING_STEEL",
                source=SourceRef(file=pit_file, sheet_id="DK-09", sheet_title="楼梯二扶手及洞口护栏", method="deterministic", raw_text="栏杆 H=1100", confirmation_status="confirmed"),
            ),
        ]
    )

    # 5G. 20 Underground Steel Equipment Platforms inside -5.500m Deep Pit (W10101..12, M10101..04, M10109..12)
    gz1_sec = SectionSpec(shape="h_steel", width_mm=150.0, depth_mm=150.0, web_thickness_mm=7.0, flange_thickness_mm=10.0, raw_text="GZ1 H150x150x7x10")
    gl1_sec = SectionSpec(shape="h_steel", width_mm=100.0, depth_mm=150.0, web_thickness_mm=6.0, flange_thickness_mm=10.0, raw_text="GL1 H150x100x6x10")
    gl2_sec = SectionSpec(shape="h_steel", width_mm=100.0, depth_mm=150.0, web_thickness_mm=6.0, flange_thickness_mm=10.0, raw_text="GL2 H150x100x6x10")

    def _add_pit_steel_platform(
        tag: str,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        top_z_mm: float,
        beam_sec: SectionSpec,
    ) -> None:
        z_off = round(top_z_mm - (-5500.0), 2)
        inset = 120.0
        for ci, (cx, cy) in enumerate(
            ((x0 + inset, y0 + inset), (x1 - inset, y0 + inset), (x1 - inset, y1 - inset), (x0 + inset, y1 - inset)),
            1,
        ):
            pit_cols.append(
                ColumnElement(
                    business_id=make_business_id(project_id, "column", f"DK_PLAT:{tag}_GZ{ci}"),
                    code=f"DK_{tag}_GZ{ci}",
                    center_mm=Point2D(x_mm=cx, y_mm=cy),
                    section=gz1_sec,
                    base_level="-5.500",
                    top_level="-5.500",
                    top_offset_mm=z_off,
                    material="Q235B",
                    source=SourceRef(file=pit_file, sheet_id="DK-10/11", sheet_title=f"地下钢平台{tag}立柱", method="deterministic", raw_text=gz1_sec.raw_text, confirmation_status="confirmed"),
                )
            )
        for bi, (bx0, by0, bx1, by1) in enumerate(
            ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)),
            1,
        ):
            pit_beams.append(
                BeamElement(
                    business_id=make_business_id(project_id, "beam", f"DK_PLAT:{tag}_GL{bi}"),
                    code=f"DK_{tag}_GL{bi}",
                    start_mm=Point2D(x_mm=bx0, y_mm=by0),
                    end_mm=Point2D(x_mm=bx1, y_mm=by1),
                    section=beam_sec,
                    reference_level="-5.500",
                    z_offset_mm=z_off,
                    end_z_offset_mm=z_off,
                    material="Q235B",
                    source=SourceRef(file=pit_file, sheet_id="DK-10/11", sheet_title=f"地下钢平台{tag}平台梁", method="deterministic", raw_text=beam_sec.raw_text, confirmation_status="confirmed"),
                )
            )
        # Open-center steel equipment support frame (no floor slab inside DK_PLAT per Item #17)

    w_south_specs = [
        ("W10103", 12750.0, 15000.0, -4300.0),
        ("W10104", 17250.0, 19650.0, -4300.0),
        ("W10105", 21750.0, 24150.0, -4300.0),
        ("W10106", 26400.0, 28650.0, -4200.0),
        ("W10107", 30750.0, 32950.0, -4100.0),
        ("W10108", 35250.0, 37650.0, -4000.0),
    ]
    w_north_specs = [
        ("W10102", 12750.0, 15000.0, -4300.0),
        ("W10101", 17250.0, 19650.0, -4300.0),
        ("W10109", 21750.0, 24150.0, -4300.0),
        ("W10110", 26400.0, 28650.0, -4200.0),
        ("W10111", 30750.0, 32950.0, -4000.0),
        ("W10112", 35250.0, 37650.0, -3800.0),
    ]
    for ptag, px0, px1, pz in w_south_specs:
        _add_pit_steel_platform(ptag, px0, 30760.0, px1, 32860.0, pz, gl1_sec)
    for ptag, px0, px1, pz in w_north_specs:
        _add_pit_steel_platform(ptag, px0, 39050.0, px1, 41150.0, pz, gl1_sec)
    for ptag, px0, py0, px1, py1, pz in (
        ("M10102", 16150.0, 26049.0, 19130.0, 27549.0, -2200.0),
        ("M10103", 20650.0, 26049.0, 23630.0, 27549.0, -2200.0),
        ("M10101", 16150.0, 44799.0, 19130.0, 46299.0, -2200.0),
        ("M10104", 20650.0, 44799.0, 23630.0, 46299.0, -2200.0),
        ("M10110", 19650.0, 32600.0, 20650.0, 33800.0, -2800.0),
        ("M10111", 24250.0, 32600.0, 25650.0, 33800.0, -2800.0),
        ("M10109", 19650.0, 38600.0, 20650.0, 39800.0, -2800.0),
        ("M10112", 24250.0, 38600.0, 25650.0, 39800.0, -2800.0),
    ):
        _add_pit_steel_platform(
            ptag,
            px0,
            py0,
            px1,
            py1,
            pz,
            gl2_sec if pz == -2200.0 else gl1_sec,
        )

    # JG101DK-13 失重称钢平台 (relocated directly around W10113A/B @ EL+1.580m + side steel stair + C-shaped railing without East edge)
    w13_x0, w13_x1 = 31180.0, 32680.0
    w13_ys = (34056.0, 35580.0, 36680.0, 38596.0)
    for cx in (w13_x0, w13_x1):
        for cy in w13_ys:
            pit_cols.append(
                ColumnElement(
                    business_id=make_business_id(project_id, "column", f"JG101DK13:GZ_{int(cx)}_{int(cy)}"),
                    code="DK_W10113_GZ",
                    center_mm=Point2D(x_mm=cx, y_mm=cy),
                    section=gz1_sec,
                    base_level="±0.000",
                    top_level="±0.000",
                    top_offset_mm=1560.0,
                    material="Q355B",
                    source=SourceRef(file=pit_file, sheet_id="JG101DK-13", sheet_title="失重称钢平台立柱", method="deterministic", raw_text=gz1_sec.raw_text, confirmation_status="confirmed"),
                )
            )
    w13_beam_segs = [
        (w13_x0, w13_ys[0], w13_x0, w13_ys[-1]),
        (w13_x1, w13_ys[0], w13_x1, w13_ys[-1]),
        *[(w13_x0, wy, w13_x1, wy) for wy in w13_ys],
        (31360.0, w13_ys[0], 31360.0, w13_ys[1]),
        (32494.0, w13_ys[0], 32494.0, w13_ys[1]),
        (31360.0, w13_ys[2], 31360.0, w13_ys[3]),
        (32494.0, w13_ys[2], 32494.0, w13_ys[3]),
    ]
    for bi, (bx0, by0, bx1, by1) in enumerate(w13_beam_segs, 1):
        pit_beams.append(
            BeamElement(
                business_id=make_business_id(project_id, "beam", f"JG101DK13:GL_{bi}"),
                code="DK_W10113_GL",
                start_mm=Point2D(x_mm=bx0, y_mm=by0),
                end_mm=Point2D(x_mm=bx1, y_mm=by1),
                section=gl1_sec,
                reference_level="±0.000",
                z_offset_mm=1560.0,
                end_z_offset_mm=1560.0,
                material="Q355B",
                source=SourceRef(file=pit_file, sheet_id="JG101DK-13", sheet_title="失重称钢平台梁", method="deterministic", raw_text=gl1_sec.raw_text, confirmation_status="confirmed"),
            )
        )
    w13_holes = [
        _rect_pts(31360.0, 34360.0, 32494.0, 35494.0),
        _rect_pts(31360.0, 36800.0, 32494.0, 37934.0),
    ]
    pit_slabs.append(
        SlabElement(
            business_id=make_business_id(project_id, "slab", "JG101DK13:PLAT_W10113"),
            code="DK_PLAT_W10113",
            boundary_mm=_rect_pts(w13_x0, w13_ys[0], w13_x1, w13_ys[-1]),
            opening_loops_mm=w13_holes,
            thickness_mm=16.0,
            reference_level="±0.000",
            z_offset_mm=1580.0,
            material="STEEL_PLATE",
            source=SourceRef(file=pit_file, sheet_id="JG101DK-13", sheet_title="失重称钢平台花纹钢板 (+1.580m)", method="deterministic", raw_text="δ16 花纹钢板 top=1.580m", confirmation_status="confirmed"),
        )
    )
    # Continuous C-shaped guardrail: West, North, and South (ZERO guardrail on East facing circular tower!)
    pit_railings.append(
        RailingElement(
            business_id=make_business_id(project_id, "railing", "JG101DK13:RAIL_C"),
            code="DK_W10113_RAIL",
            points_3d_mm=[
                Point3D(x_mm=w13_x1 - 40.0, y_mm=w13_ys[0] + 40.0, z_mm=1580.0),
                Point3D(x_mm=w13_x0 + 40.0, y_mm=w13_ys[0] + 40.0, z_mm=1580.0),
                Point3D(x_mm=w13_x0 + 40.0, y_mm=w13_ys[-1] - 40.0, z_mm=1580.0),
                Point3D(x_mm=w13_x1 - 40.0, y_mm=w13_ys[-1] - 40.0, z_mm=1580.0),
            ],
            height_mm=1100.0,
            material="RAILING_STEEL",
            source=SourceRef(file=pit_file, sheet_id="JG101DK-13", sheet_title="失重称钢平台C形防护栏杆(东侧敞开)", method="deterministic", raw_text="C形护栏 H=1100", confirmation_status="confirmed"),
        )
    )
    # East-side longitudinal steel stair facing the granulating tower (+X), climbing along +Y with inner handrail hugging East beam (X=32680)
    st_x_ctr = 33155.0
    st_x_outer = 33580.0
    st_y0, st_y1, st_y2 = 34256.0, 36256.0, 37256.0
    for lpy in (st_y1, st_y2):
        pit_cols.append(
            ColumnElement(
                business_id=make_business_id(project_id, "column", f"JG101DK13:LAND_GZ_{int(st_x_outer)}_{int(lpy)}"),
                code="DK_W10113_LAND_GZ",
                center_mm=Point2D(x_mm=st_x_outer, y_mm=lpy),
                section=gz1_sec,
                base_level="±0.000",
                top_level="±0.000",
                top_offset_mm=1560.0,
                material="Q355B",
                source=SourceRef(file=pit_file, sheet_id="JG101DK-13", sheet_title="失重称东侧楼梯平台立柱", method="deterministic", raw_text=gz1_sec.raw_text, confirmation_status="confirmed"),
            )
        )
    for lbi, (lbx0, lby0, lbx1, lby1) in enumerate(
        (
            (w13_x1, st_y1, st_x_outer, st_y1),
            (st_x_outer, st_y1, st_x_outer, st_y2),
            (st_x_outer, st_y2, w13_x1, st_y2),
        ),
        1,
    ):
        pit_beams.append(
            BeamElement(
                business_id=make_business_id(project_id, "beam", f"JG101DK13:LAND_GL_{lbi}"),
                code="DK_W10113_LAND_GL",
                start_mm=Point2D(x_mm=lbx0, y_mm=lby0),
                end_mm=Point2D(x_mm=lbx1, y_mm=lby1),
                section=gl1_sec,
                reference_level="±0.000",
                z_offset_mm=1560.0,
                end_z_offset_mm=1560.0,
                material="Q355B",
                source=SourceRef(file=pit_file, sheet_id="JG101DK-13", sheet_title="失重称东侧楼梯平台梁", method="deterministic", raw_text=gl1_sec.raw_text, confirmation_status="confirmed"),
            )
        )
    pit_slabs.append(
        SlabElement(
            business_id=make_business_id(project_id, "slab", "JG101DK13:STAIR_LAND_W10113"),
            code="DK_W10113_STAIR_LAND",
            boundary_mm=_rect_pts(w13_x1, st_y1, st_x_outer, st_y2),
            opening_loops_mm=[],
            thickness_mm=16.0,
            reference_level="±0.000",
            z_offset_mm=1580.0,
            material="STEEL_PLATE",
            source=SourceRef(file=pit_file, sheet_id="JG101DK-13", sheet_title="失重称东侧钢楼梯顶部休整平台 (+1.580m)", method="deterministic", raw_text="δ16 花纹钢板 top=1.580m", confirmation_status="confirmed"),
        )
    )
    pit_stairs.append(
        StairFlightElement(
            business_id=make_business_id(project_id, "stair", "JG101DK13:STAIR_W10113"),
            code="DK_W10113_STAIR",
            start_mm=Point2D(x_mm=st_x_ctr, y_mm=st_y0),
            end_mm=Point2D(x_mm=st_x_ctr, y_mm=st_y1),
            width_mm=850.0,
            base_level="±0.000",
            base_offset_mm=0.0,
            rise_mm=1580.0,
            step_count=8,
            waist_thickness_mm=120.0,
            material="Q355B",
            source=SourceRef(file=pit_file, sheet_id="JG101DK-13", sheet_title="失重称钢平台东侧纵向钢楼梯", method="deterministic", raw_text="东侧纵向钢楼梯 ±0.000->+1.580", confirmation_status="confirmed"),
        )
    )
    pit_railings.append(
        RailingElement(
            business_id=make_business_id(project_id, "railing", "JG101DK13:STAIR_HR_W"),
            code="DK_W10113_STAIR_HR_W",
            points_3d_mm=[
                Point3D(x_mm=w13_x1 + 75.0, y_mm=st_y0, z_mm=0.0),
                Point3D(x_mm=w13_x1 + 75.0, y_mm=st_y1, z_mm=1580.0),
            ],
            height_mm=1100.0,
            material="RAILING_STEEL",
            source=SourceRef(file=pit_file, sheet_id="JG101DK-13", sheet_title="失重称钢楼梯内侧扶手(贴平台梁)", method="deterministic", raw_text="钢梯扶手 H=1100", confirmation_status="confirmed"),
        )
    )
    pit_railings.append(
        RailingElement(
            business_id=make_business_id(project_id, "railing", "JG101DK13:STAIR_HR_E"),
            code="DK_W10113_STAIR_HR_E",
            points_3d_mm=[
                Point3D(x_mm=st_x_outer - 25.0, y_mm=st_y0, z_mm=0.0),
                Point3D(x_mm=st_x_outer - 25.0, y_mm=st_y1, z_mm=1580.0),
                Point3D(x_mm=st_x_outer - 25.0, y_mm=st_y2 - 40.0, z_mm=1580.0),
                Point3D(x_mm=w13_x1, y_mm=st_y2 - 40.0, z_mm=1580.0),
            ],
            height_mm=1100.0,
            material="RAILING_STEEL",
            source=SourceRef(file=pit_file, sheet_id="JG101DK-13", sheet_title="失重称钢楼梯外侧扶手及平台栏杆", method="deterministic", raw_text="钢梯扶手 H=1100", confirmation_status="confirmed"),
        )
    )

    # 6. 125m Granulating Tower Outer Barrel: TRUE TAPER (450mm below 20.4m R_c=10225 -> 300mm above 20.4m R_c=10150, R_inner=10000!)
    def _banded_arc_story(
        *,
        code_prefix: str,
        radius: float,
        thickness_mm: float,
        base_level: str,
        next_level: str,
        story_h_mm: float,
        material: str,
        sheet_id: str,
        sheet_title: str,
        band_openings: list[tuple[float, float, float, float, str]],
    ) -> list[WallElement]:
        """Slice one story height along exact opening sill/head Z breaks so doors & windows match TA plans."""
        cuts = sorted({0.0, story_h_mm, *(zb for _, _, zb, _, _ in band_openings), *(zt for _, _, _, zt, _ in band_openings)})
        out_w: list[WallElement] = []
        for bi in range(len(cuts) - 1):
            z0, z1 = cuts[bi], cuts[bi + 1]
            if z1 - z0 < 50.0:
                continue
            zmid = (z0 + z1) / 2.0
            active = [(deg, w, tag) for deg, w, zb, zt, tag in band_openings if zb < zmid < zt]
            b_lvl = next_level if abs(z0 - story_h_mm) < 1e-6 else base_level
            b_off = 0.0 if abs(z0 - story_h_mm) < 1e-6 else z0
            t_lvl = next_level if abs(z1 - story_h_mm) < 1e-6 else base_level
            t_off = 0.0 if abs(z1 - story_h_mm) < 1e-6 else z1
            tag_id = f"{code_prefix}B{bi+1}"
            if active:
                out_w.extend(
                    _segmented_arc_ring(
                        project_id=project_id,
                        code_prefix=tag_id,
                        cx=tcx,
                        cy=tcy,
                        radius=radius,
                        thickness_mm=thickness_mm,
                        base_level=b_lvl,
                        base_offset_mm=b_off,
                        top_level=t_lvl,
                        top_offset_mm=t_off,
                        material=material,
                        openings_deg_width=active,
                        source_file=tower_arch_dwg,
                        sheet_id=sheet_id,
                        sheet_title=sheet_title,
                    )
                )
            else:
                out_w.extend(
                    _arc_wall_pair(
                        project_id=project_id,
                        code_prefix=tag_id,
                        cx=tcx,
                        cy=tcy,
                        radius=radius,
                        thickness_mm=thickness_mm,
                        base_level=b_lvl,
                        base_offset_mm=b_off,
                        top_level=t_lvl,
                        top_offset_mm=t_off,
                        material=material,
                        source_file=tower_arch_dwg,
                        sheet_id=sheet_id,
                        sheet_title=sheet_title,
                    )
                )
        return out_w

    tower_walls: list[WallElement] = []
    # Below ±0.000m closed; ±0.000~+3.200m 9 ground doors (MD3432/MD2432); +3.2~+7.7m closed;
    # +7.700~+12.200m Tier-1 louvers; +12.2~+14.4m closed; +14.400~+18.900m Tier-2 louvers; +18.9~+20.4m closed
    tower_walls.extend(_arc_wall_pair(project_id=project_id, code_prefix="ZLT_BASE", cx=tcx, cy=tcy, radius=10225.0, thickness_mm=450.0, base_level="-8.500", top_level="±0.000", material="C40", source_file=tower_struct_dwg, sheet_id="TOWER", sheet_title="1#造粒塔地下450mm筒体(-8.500~±0.000)"))
    gnd_openings = [(-29.0, 4400.0, "BYC4432") if deg == -33.5 else (deg, w, tag) for deg, w, tag in TOWER_LOUVER_OPENINGS]
    tower_walls.extend(_segmented_arc_ring(project_id=project_id, code_prefix="ZLT_GND", cx=tcx, cy=tcy, radius=10225.0, thickness_mm=450.0, base_level="±0.000", top_level="±0.000", top_offset_mm=3200.0, material="TOWER_WHITE", openings_deg_width=gnd_openings, source_file=tower_arch_dwg, sheet_id="S06", sheet_title="1#造粒塔±0.000m底层大门洞(L10120皮带出口4.4m+8扇门洞)"))
    tower_walls.extend(_arc_wall_pair(project_id=project_id, code_prefix="ZLT_RING0", cx=tcx, cy=tcy, radius=10225.0, thickness_mm=450.0, base_level="±0.000", base_offset_mm=3200.0, top_level="+7.500", top_offset_mm=200.0, material="TOWER_WHITE", source_file=tower_struct_dwg, sheet_id="TOWER", sheet_title="1#造粒塔门顶至下百叶下环梁带(+3.200~+7.700)"))
    tower_walls.extend(_segmented_arc_ring(project_id=project_id, code_prefix="ZLT_LVR1", cx=tcx, cy=tcy, radius=10225.0, thickness_mm=450.0, base_level="+7.500", base_offset_mm=200.0, top_level="+7.500", top_offset_mm=4700.0, material="TOWER_WHITE", openings_deg_width=TOWER_LOUVER_OPENINGS, source_file=tower_arch_dwg, sheet_id="S08", sheet_title="1#造粒塔下层进风百叶窗(+7.700~+12.200)"))
    tower_walls.extend(_arc_wall_pair(project_id=project_id, code_prefix="ZLT_RING1", cx=tcx, cy=tcy, radius=10225.0, thickness_mm=450.0, base_level="+7.500", base_offset_mm=4700.0, top_level="+14.400", material="TOWER_WHITE", source_file=tower_struct_dwg, sheet_id="TOWER", sheet_title="1#造粒塔百叶间环梁带(+12.200~+14.400)"))
    tower_walls.extend(_segmented_arc_ring(project_id=project_id, code_prefix="ZLT_LVR2", cx=tcx, cy=tcy, radius=10225.0, thickness_mm=450.0, base_level="+14.400", top_level="+14.400", top_offset_mm=4500.0, material="TOWER_WHITE", openings_deg_width=TOWER_LOUVER_OPENINGS, source_file=tower_arch_dwg, sheet_id="S09", sheet_title="1#造粒塔上层进风百叶窗(+14.400~+18.900)"))
    tower_walls.extend(_arc_wall_pair(project_id=project_id, code_prefix="ZLT_C40U", cx=tcx, cy=tcy, radius=10225.0, thickness_mm=450.0, base_level="+14.400", base_offset_mm=4500.0, top_level="+20.400", material="TOWER_WHITE", source_file=tower_struct_dwg, sheet_id="TOWER", sheet_title="1#造粒塔C40筒体(+18.900~+20.400)"))

    # Above +20.400m: wall steps INWARD 150mm on outer face (t=300mm, R_center=10150.0, R_inner=10000.0 constant!)
    tower_walls.extend(_arc_wall_pair(project_id=project_id, code_prefix="ZLT_C35M", cx=tcx, cy=tcy, radius=10150.0, thickness_mm=300.0, base_level="+20.400", top_level="+98.000", material="TOWER_WHITE", source_file=tower_struct_dwg, sheet_id="S50", sheet_title="1#造粒塔300mm变截面空心筒体(+20.400~+98.000)"))

    upper_story_specs: list[tuple[int, str, str, float, list[tuple[float, float, float, float, str]]]] = [
        (1, "+98.000", "+102.500", 4500.0, [(-99.8, 2800.0, 0.0, 3500.0, "MD2835"), (-80.2, 2800.0, 0.0, 3500.0, "MD2835"), (77.9, 900.0, 0.0, 2400.0, "M0924"), (102.0, 1200.0, 1200.0, 2700.0, "C1215")]),
        (2, "+102.500", "+107.000", 4500.0, [(-99.8, 2800.0, 0.0, 3500.0, "MD2835"), (-80.2, 2800.0, 0.0, 3500.0, "MD2835"), (78.0, 1200.0, 1200.0, 2700.0, "C1215"), (102.0, 1200.0, 1200.0, 2700.0, "C1215")]),
        (3, "+107.000", "+111.500", 4500.0, [(-99.8, 2800.0, 0.0, 3500.0, "MD2835"), (-80.2, 2800.0, 0.0, 3500.0, "MD2835"), (78.0, 1200.0, 1200.0, 2700.0, "C1215"), (102.0, 1200.0, 1200.0, 2700.0, "C1215")]),
        (4, "+111.500", "+116.000", 4500.0, [(-102.1, 2075.0, 0.0, 3500.0, "MD2135"), (-90.1, 900.0, 0.0, 3500.0, "MD0935"), (-78.1, 2125.0, 0.0, 3500.0, "MD2135"), (78.0, 1200.0, 1200.0, 2700.0, "C1215"), (102.0, 1200.0, 1200.0, 2700.0, "C1215")]),
        (5, "+116.000", "+121.900", 5900.0, [(-99.4, 2500.0, 500.0, 3300.0, "MD2528"), (-82.0, 1200.0, 1200.0, 2700.0, "C1215"), (78.0, 1200.0, 1200.0, 2700.0, "C1215"), (102.0, 1200.0, 1200.0, 2700.0, "C1215")]),
    ]
    for b_idx, b_lvl, t_lvl, st_h, band_ops in upper_story_specs:
        tower_walls.extend(
            _banded_arc_story(
                code_prefix=f"ZLT_TB{b_idx}",
                radius=10150.0,
                thickness_mm=300.0,
                base_level=b_lvl,
                next_level=t_lvl,
                story_h_mm=st_h,
                material="TOWER_WHITE",
                sheet_id="S14-S17",
                sheet_title=f"造粒塔上部{b_lvl}层实图门窗环带",
                band_openings=band_ops,
            )
        )

    # Top parapet wall ONLY (+121.900~+123.100m, pure concrete parapet, NO railing on top!)
    tower_walls.extend(_arc_wall_pair(project_id=project_id, code_prefix="ZLT_PARAPET", cx=tcx, cy=tcy, radius=10150.0, thickness_mm=300.0, base_level="+121.900", top_level="+121.900", top_offset_mm=1200.0, material="TOWER_WHITE", source_file=tower_arch_dwg, sheet_id="S17", sheet_title="造粒塔顶层300mm混凝土女儿墙(无护栏)"))

    # Exterior twin crimson-red bands (CLAD_ZLT_RED_*, t=50mm architectural coating, clean cutouts around +116.0m windows)
    def _add_red_arc(rc_code: str, a0_deg: float, a1_deg: float, b_lvl: str, b_off: float, t_lvl: str, t_off: float) -> None:
        r_band = 10330.0
        ra0, ra1, ram = math.radians(a0_deg), math.radians(a1_deg), math.radians(0.5 * (a0_deg + a1_deg))
        tower_walls.append(
            WallElement(
                business_id=make_business_id(project_id, "wall", f"TOWER_COAT:{rc_code}"),
                code=rc_code,
                start_mm=Point2D(x_mm=round(tcx + r_band * math.cos(ra0), 2), y_mm=round(tcy + r_band * math.sin(ra0), 2)),
                end_mm=Point2D(x_mm=round(tcx + r_band * math.cos(ra1), 2), y_mm=round(tcy + r_band * math.sin(ra1), 2)),
                arc_mid_mm=Point2D(x_mm=round(tcx + r_band * math.cos(ram), 2), y_mm=round(tcy + r_band * math.sin(ram), 2)),
                thickness_mm=50.0,
                base_level=b_lvl,
                top_level=t_lvl,
                base_offset_mm=b_off,
                top_offset_mm=t_off,
                structural=False,
                material="TOWER_RED",
                source=SourceRef(file=tower_arch_dwg, sheet_id="COAT", sheet_title="造粒塔外立面红色装饰涂装带", method="deterministic", raw_text=f"{rc_code} t=50", confirmation_status="confirmed"),
            )
        )

    def _add_red_line(rc_code: str, x0: float, y0: float, x1: float, y1: float, b_lvl: str, b_off: float, t_lvl: str, t_off: float) -> None:
        tower_walls.append(
            WallElement(
                business_id=make_business_id(project_id, "wall", f"TOWER_COAT:{rc_code}"),
                code=rc_code,
                start_mm=Point2D(x_mm=round(x0, 2), y_mm=round(y0, 2)),
                end_mm=Point2D(x_mm=round(x1, 2), y_mm=round(y1, 2)),
                thickness_mm=50.0,
                base_level=b_lvl,
                top_level=t_lvl,
                base_offset_mm=b_off,
                top_offset_mm=t_off,
                structural=False,
                material="TOWER_RED",
                source=SourceRef(file=tower_arch_dwg, sheet_id="COAT", sheet_title="方塔外立面红色装饰涂装带", method="deterministic", raw_text=f"{rc_code} t=50", confirmation_status="confirmed"),
            )
        )

    # Upper continuous red band (+121.500m ~ +123.100m)
    _add_red_arc("CLAD_ZLT_RED_U_ARC1", -54.88, 90.0, "+116.000", 5500.0, "+121.900", 1200.0)
    _add_red_arc("CLAD_ZLT_RED_U_ARC2", 90.0, 234.88, "+116.000", 5500.0, "+121.900", 1200.0)
    _add_red_line("CLAD_ZLT_RED_U_E", 55650.0, 29520.0, 55650.0, 40080.0, "+116.000", 5500.0, "+121.900", 1200.0)
    _add_red_line("CLAD_ZLT_RED_U_W", 43740.0, 29520.0, 43740.0, 40080.0, "+116.000", 5500.0, "+121.900", 1200.0)
    _add_red_line("CLAD_ZLT_RED_U_S", 43715.0, 29495.0, 55675.0, 29495.0, "+116.000", 5500.0, "+121.900", 1200.0)

    # Lower red band sill strip (+116.800m ~ +117.200m, continuous beneath +116.0m window sills)
    _add_red_arc("CLAD_ZLT_RED_LA_ARC1", -54.88, 90.0, "+116.000", 800.0, "+116.000", 1200.0)
    _add_red_arc("CLAD_ZLT_RED_LA_ARC2", 90.0, 234.88, "+116.000", 800.0, "+116.000", 1200.0)
    _add_red_line("CLAD_ZLT_RED_LA_E", 55650.0, 29520.0, 55650.0, 40080.0, "+116.000", 800.0, "+116.000", 1200.0)
    _add_red_line("CLAD_ZLT_RED_LA_W", 43740.0, 29520.0, 43740.0, 40080.0, "+116.000", 800.0, "+116.000", 1200.0)
    _add_red_line("CLAD_ZLT_RED_LA_S", 43715.0, 29495.0, 55675.0, 29495.0, "+116.000", 800.0, "+116.000", 1200.0)

    # Lower red band window-tier piers (+117.200m ~ +118.350m, cleanly split around +116.0m C1215 windows)
    _add_red_arc("CLAD_ZLT_RED_LB_ARC1", -54.88, 74.6, "+116.000", 1200.0, "+116.000", 2350.0)
    _add_red_arc("CLAD_ZLT_RED_LB_ARC2", 81.4, 98.6, "+116.000", 1200.0, "+116.000", 2350.0)
    _add_red_arc("CLAD_ZLT_RED_LB_ARC3", 105.4, 234.88, "+116.000", 1200.0, "+116.000", 2350.0)
    _add_red_line("CLAD_ZLT_RED_LB_E1", 55650.0, 29520.0, 55650.0, 34250.0, "+116.000", 1200.0, "+116.000", 2350.0)
    _add_red_line("CLAD_ZLT_RED_LB_E2", 55650.0, 35450.0, 55650.0, 40080.0, "+116.000", 1200.0, "+116.000", 2350.0)
    _add_red_line("CLAD_ZLT_RED_LB_W1", 43740.0, 29520.0, 43740.0, 30300.0, "+116.000", 1200.0, "+116.000", 2350.0)
    _add_red_line("CLAD_ZLT_RED_LB_W2", 43740.0, 31500.0, 43740.0, 34250.0, "+116.000", 1200.0, "+116.000", 2350.0)
    _add_red_line("CLAD_ZLT_RED_LB_W3", 43740.0, 35450.0, 43740.0, 40080.0, "+116.000", 1200.0, "+116.000", 2350.0)
    _add_red_line("CLAD_ZLT_RED_LB_S1", 43715.0, 29495.0, 50895.0, 29495.0, "+116.000", 1200.0, "+116.000", 2350.0)
    _add_red_line("CLAD_ZLT_RED_LB_S2", 52095.0, 29495.0, 55675.0, 29495.0, "+116.000", 1200.0, "+116.000", 2350.0)

    # Two north-south interior channel partition walls inside circular tower (+98.000~+116.600m per ARCH 116/118.5 plans, X=tcx±3575)
    y_chord = round(math.sqrt(10000.0**2 - 3575.0**2), 2)  # 9339.08mm
    ch_wall_len = 2.0 * y_chord
    ch_openings: list[WallOpening] = []
    for ch_z in (98000.0, 102500.0, 107000.0, 111500.0):
        ch_openings.append(WallOpening(code=f"CH_W_{int(ch_z)}", offset_from_start_mm=round(y_chord + 2100.0 - 600.0, 1), width_mm=1200.0, sill_height_mm=(ch_z - 98000.0) + 1200.0, height_mm=1500.0))
        ch_openings.append(WallOpening(code=f"CH_F_{int(ch_z)}", offset_from_start_mm=round(y_chord - 4600.0 - 500.0, 1), width_mm=1000.0, sill_height_mm=(ch_z - 98000.0) + 1200.0, height_mm=1000.0))
    for ch_side, dx_ch in (("W", -3575.0), ("E", 3575.0)):
        tower_walls.append(
            WallElement(
                business_id=make_business_id(project_id, "wall", f"TS_EQ:ZLT_CH_{ch_side}"),
                code=f"ZLT_CH_{ch_side}",
                start_mm=Point2D(x_mm=tcx + dx_ch, y_mm=round(tcy - y_chord, 2)),
                end_mm=Point2D(x_mm=tcx + dx_ch, y_mm=round(tcy + y_chord, 2)),
                thickness_mm=150.0,
                base_level="+98.000",
                top_level="+116.000",
                top_offset_mm=600.0,
                openings=ch_openings,
                material="C35",
                source=SourceRef(file=tower_struct_dwg, sheet_id="S30-S40", sheet_title="圆塔上部通风道150mm混凝土隔墙(+98.000~+116.600)", method="deterministic", raw_text="ZLT_CH t=150", confirmation_status="confirmed"),
            )
        )

    # 7. Tower Internal Pure Concrete Conical Receiving Trays (+5.1m / +7.0m), Lowered Non-Clashing Columns/Beams, + Exterior Walkways (7.5m / 14.4m) & Canopy (19.75m)!
    tower_cols: list[ColumnElement] = []
    tower_beams: list[BeamElement] = []
    tower_slabs: list[SlabElement] = []
    ext_railings: list[RailingElement] = []

    col_500 = SectionSpec(shape="rectangular", width_mm=500.0, depth_mm=500.0, raw_text="Z 500x500")
    col_400 = SectionSpec(shape="rectangular", width_mm=400.0, depth_mm=400.0, raw_text="Z 400x400")
    kl4_sec = SectionSpec(shape="rectangular", width_mm=350.0, depth_mm=700.0, raw_text="KL4 350x700")
    kl3_sec = SectionSpec(shape="rectangular", width_mm=350.0, depth_mm=600.0, raw_text="KL3 350x600")
    wkl1_sec = SectionSpec(shape="rectangular", width_mm=300.0, depth_mm=500.0, raw_text="WKL1 300x500")
    xl1_sec = SectionSpec(shape="rectangular", width_mm=350.0, depth_mm=450.0, raw_text="XL1 350x450")

    # Lower ZLT_KZ_IN (-620mm -> +4.480m < tray soffit +4.485m); KZ-1 stepped outer col (500x1000 radial -> +4.900m, 500x500 -> +6.665m) per S08 & S15
    col_500x1000 = SectionSpec(shape="rectangular", width_mm=1000.0, depth_mm=500.0, raw_text="KZ-1 500x1000")
    for i in range(6):
        ang = math.radians(60.0 * i)
        tower_cols.append(ColumnElement(business_id=make_business_id(project_id, "column", f"TS_S08:KZ_IN_{i+1}"), code=f"ZLT_KZ_IN{i+1}", center_mm=Point2D(x_mm=round(tcx + 3500.0 * math.cos(ang), 2), y_mm=round(tcy + 3500.0 * math.sin(ang), 2)), section=col_500, base_level="-8.500", top_level="+5.100", top_offset_mm=-620.0, material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id="S08", sheet_title="刮料层内环KZ-2支撑柱(-8.500~+4.480, 贴接料盘斜底)", method="deterministic", raw_text="KZ-2 500x500 R=3500", confirmation_status="confirmed")))
    for i in range(12):
        ang = math.radians(30.0 * i)
        cx_out = round(tcx + 8400.0 * math.cos(ang), 2)
        cy_out = round(tcy + 8400.0 * math.sin(ang), 2)
        tower_cols.append(ColumnElement(business_id=make_business_id(project_id, "column", f"TS_S08:KZ_OUT_L_{i+1}"), code=f"ZLT_KZ_OUT_L{i+1}", center_mm=Point2D(x_mm=cx_out, y_mm=cy_out), section=col_500x1000, base_level="-8.500", top_level="+5.100", top_offset_mm=-200.0, rotation_deg=30.0 * i, material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id="S08", sheet_title="刮料层外环KZ-1下段柱(500x1000, -8.500~+4.900)", method="deterministic", raw_text="KZ-1 500x1000 R=8400", confirmation_status="confirmed")))
        tower_cols.append(ColumnElement(business_id=make_business_id(project_id, "column", f"TS_S15:KZ_OUT_U_{i+1}"), code=f"ZLT_KZ_OUT_U{i+1}", center_mm=Point2D(x_mm=cx_out, y_mm=cy_out), section=col_500, base_level="+5.100", base_offset_mm=-200.0, top_level="+7.000", top_offset_mm=-335.0, rotation_deg=30.0 * i, material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id="S15", sheet_title="刮料层外环KZ-1上段柱(500x500, +4.900~+6.665)", method="deterministic", raw_text="KZ-1 500x500 R=8400", confirmation_status="confirmed")))

    def _add_ring_beams(prefix: str, radius: float, n_seg: int, level_name: str, sec: SectionSpec, mat: str, sheet: str, *, z_offset_mm: float = 0.0) -> None:
        for i in range(n_seg):
            a0, a1 = math.radians(360.0 * i / n_seg), math.radians(360.0 * (i + 1) / n_seg)
            tower_beams.append(BeamElement(business_id=make_business_id(project_id, "beam", f"{sheet}:{prefix}_{i+1}"), code=f"{prefix}_{i+1}", start_mm=Point2D(x_mm=round(tcx + radius * math.cos(a0), 2), y_mm=round(tcy + radius * math.sin(a0), 2)), end_mm=Point2D(x_mm=round(tcx + radius * math.cos(a1), 2), y_mm=round(tcy + radius * math.sin(a1), 2)), section=sec, reference_level=level_name, z_offset_mm=z_offset_mm, end_z_offset_mm=z_offset_mm, material=mat, source=SourceRef(file=tower_struct_dwg, sheet_id=sheet, sheet_title="刮料层环梁", method="deterministic", raw_text=sec.raw_text, confirmation_status="confirmed")))

    def _add_radial_beams(prefix: str, r0: float, r1: float, n_seg: int, level_name: str, sec: SectionSpec, sheet: str, *, z_offset_mm: float = 0.0, end_z_offset_mm: float | None = None) -> None:
        ez = z_offset_mm if end_z_offset_mm is None else end_z_offset_mm
        for i in range(n_seg):
            a = math.radians(360.0 * i / n_seg)
            tower_beams.append(BeamElement(business_id=make_business_id(project_id, "beam", f"{sheet}:{prefix}_{i+1}"), code=f"{prefix}_{i+1}", start_mm=Point2D(x_mm=round(tcx + r0 * math.cos(a), 2), y_mm=round(tcy + r0 * math.sin(a), 2)), end_mm=Point2D(x_mm=round(tcx + r1 * math.cos(a), 2), y_mm=round(tcy + r1 * math.sin(a), 2)), section=sec, reference_level=level_name, z_offset_mm=z_offset_mm, end_z_offset_mm=ez, material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id=sheet, sheet_title="刮料层径向斜梁", method="deterministic", raw_text=sec.raw_text, confirmation_status="confirmed")))

    # Sloped & lowered support beams sitting flush under trays + -1.500m basement ring tie beams (S08)
    m15_sec = SectionSpec(shape="rectangular", width_mm=300.0, depth_mm=500.0, raw_text="KL 300x500")
    _add_ring_beams("ZLT_M15_RIN", 3500.0, 6, "-1.500", m15_sec, "C35", "S08")
    _add_ring_beams("ZLT_M15_ROUT", 8400.0, 12, "-1.500", m15_sec, "C35", "S08")
    _add_ring_beams("ZLT_51_RIN", 3500.0, 6, "+5.100", kl3_sec, "C35", "S13", z_offset_mm=-620.0)
    _add_ring_beams("ZLT_51_ROUT", 8400.0, 12, "+5.100", kl3_sec, "C35", "S13", z_offset_mm=-200.0)
    _add_radial_beams("ZLT_51_RAD_IN", 1000.0, 7600.0, 6, "+5.100", kl4_sec, "S13", z_offset_mm=-785.0, end_z_offset_mm=-205.0)
    _add_radial_beams("ZLT_51_RAD_OUT", 7600.0, 8400.0, 6, "+5.100", kl4_sec, "S13", z_offset_mm=-205.0, end_z_offset_mm=-205.0)
    _add_ring_beams("ZLT_70_ROUT", 8400.0, 12, "+7.000", wkl1_sec, "C35", "S15", z_offset_mm=-335.0)
    _add_radial_beams("ZLT_70_RAD_S", 6000.0, 10000.0, 12, "+7.000", xl1_sec, "S15", z_offset_mm=-505.0, end_z_offset_mm=-155.0)

    tower_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", "ZLT_TRAY_5.1"), code="ZLT_TRAY_5.1", boundary_mm=_circle_polygon(tcx, tcy, 7600.0, 64), opening_loops_mm=[_circle_polygon(tcx, tcy, 783.0, 48)], thickness_mm=200.0, reference_level="+5.100", conical_slope_drop_mm=596.0, material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id="S11-S13", sheet_title="下层5度纯混凝土锥形接料盘(+5.100~+4.504)", method="deterministic", raw_text="刮料层纯混凝土锥面接料盘 t=200", confirmation_status="confirmed")))
    tower_walls.extend(_arc_wall_pair(project_id=project_id, code_prefix="ZLT_HOPPER_CURB", cx=tcx, cy=tcy, radius=850.0, thickness_mm=220.0, base_level="±0.000", base_offset_mm=3640.0, top_level="+5.100", top_offset_mm=-596.0, material="C35", source_file=tower_struct_dwg, sheet_id="S11", sheet_title="中心下料斗混凝土筒壁(+3.640~+4.504)"))
    tower_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", "ZLT_TRAY_7.0"), code="ZLT_TRAY_7.0", boundary_mm=_circle_polygon(tcx, tcy, 10000.0, 64), opening_loops_mm=[_circle_polygon(tcx, tcy, 6000.0, 48)], thickness_mm=150.0, reference_level="+7.000", conical_slope_drop_mm=350.0, material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id="S11-S15", sheet_title="上层环形5度纯混凝土接料盘(+7.000~+6.650)", method="deterministic", raw_text="上层环形纯混凝土接料盘 t=150", confirmation_status="confirmed")))
    tower_walls.extend(_arc_wall_pair(project_id=project_id, code_prefix="ZLT_TRAY_CURB", cx=tcx, cy=tcy, radius=9900.0, thickness_mm=200.0, base_level="+7.000", top_level="+7.000", top_offset_mm=700.0, material="C35", source_file=tower_struct_dwg, sheet_id="S11", sheet_title="接料盘外圈混凝土挡边(+7.000~+7.700)"))

    # 7B. +7.500m Exterior Concrete Walkway + Stainless Guardrail extending along E/W Square Core flanks (TS S16/S17 + TA_7.500m)
    core_out_w, core_out_e, flank_y_south = 43620.0, 55770.0, 33750.0
    tower_slabs.append(
        SlabElement(
            business_id=make_business_id(project_id, "slab", "ZLT_EXT_WALK_7.5"),
            code="ZLT_EXT_WALK_7.5",
            boundary_mm=_horseshoe_walkway_polygon(tcx, tcy, 10450.0, 11650.0, core_out_w, core_out_e, flank_y_south, 48),
            thickness_mm=120.0,
            reference_level="+7.500",
            z_offset_mm=0.0,
            material="C35",
            source=SourceRef(file=tower_struct_dwg, sheet_id="S16-S17", sheet_title="7.500m圆塔外环形悬挑砼走道板(含方塔东西翼延伸至Y=33750)", method="deterministic", raw_text="7.500m砼走道板 t=120mm", confirmation_status="confirmed"),
        )
    )
    r_rail75, x_rail_e, x_rail_w, y_rail_s = 11580.0, 56900.0, 42490.0, 33820.0
    a_rail_e = math.degrees(math.atan2(-math.sqrt(r_rail75**2 - (x_rail_e - tcx) ** 2), x_rail_e - tcx)) % 360.0
    a_rail_w = math.degrees(math.atan2(-math.sqrt(r_rail75**2 - (x_rail_w - tcx) ** 2), x_rail_w - tcx)) % 360.0
    walk75_sweep = (a_rail_w - a_rail_e) % 360.0
    walk75_rail_pts = [
        Point3D(x_mm=55820.0, y_mm=y_rail_s, z_mm=7500.0),
        Point3D(x_mm=x_rail_e, y_mm=y_rail_s, z_mm=7500.0),
    ]
    for i in range(49):
        ang = math.radians(a_rail_e + walk75_sweep * (i / 48.0))
        walk75_rail_pts.append(Point3D(x_mm=round(tcx + r_rail75 * math.cos(ang), 2), y_mm=round(tcy + r_rail75 * math.sin(ang), 2), z_mm=7500.0))
    walk75_rail_pts.extend([
        Point3D(x_mm=x_rail_w, y_mm=y_rail_s, z_mm=7500.0),
        Point3D(x_mm=43570.0, y_mm=y_rail_s, z_mm=7500.0),
    ])
    ext_railings.append(
        RailingElement(
            business_id=make_business_id(project_id, "railing", "RL_EXT_WALK_7.5"),
            code="RL_EXT_WALK_7.5",
            points_3d_mm=walk75_rail_pts,
            height_mm=1100.0,
            material="RAILING_STEEL",
            source=SourceRef(file=tower_arch_dwg, sheet_id="S16", sheet_title="7.500m外走道不锈钢防护栏杆", method="deterministic", raw_text="不锈钢栏杆 H=1100", confirmation_status="confirmed"),
        )
    )

    # 7C. +14.400m Exterior Cantilevered Steel Walkway with Full-Wrap White Corrugated Cladding extending along E/W Square Core flanks
    walk14_angles = [
        313.4, 321.6, 332.9, 346.1, 355.2, 6.5, 15.6, 28.9, 40.0, 51.2, 62.5, 73.7, 84.8,
        96.0, 107.2, 118.5, 129.6, 140.9, 152.1, 163.2, 174.4, 185.6, 193.9, 208.1, 219.2, 227.4,
    ]
    gz1_angles = {332.9, 355.2, 15.6, 152.1, 174.4, 193.9}
    hgl1_sec = SectionSpec(shape="h_steel", width_mm=175.0, depth_mm=350.0, web_thickness_mm=7.0, flange_thickness_mm=11.0, raw_text="HN350x175x7x11")
    gz1_sec = SectionSpec(shape="h_steel", width_mm=200.0, depth_mm=200.0, web_thickness_mm=8.0, flange_thickness_mm=12.0, raw_text="GZ1 HW200x200x8x12")
    xc1_sec = SectionSpec(shape="h_steel", width_mm=100.0, depth_mm=180.0, web_thickness_mm=10.0, flange_thickness_mm=10.0, raw_text="XC-1 2L90x10")
    post14_sec = SectionSpec(shape="h_steel", width_mm=180.0, depth_mm=120.0, web_thickness_mm=10.0, flange_thickness_mm=10.0, raw_text="2L90x10 外框立柱")
    ch126_sec = SectionSpec(shape="h_steel", width_mm=100.0, depth_mm=150.0, web_thickness_mm=6.0, flange_thickness_mm=9.0, raw_text="[12.6 镀锌槽钢檩条")
    girt63_sec = SectionSpec(shape="h_steel", width_mm=100.0, depth_mm=150.0, web_thickness_mm=6.0, flange_thickness_mm=6.0, raw_text="L63x6 环向角钢檩条")

    tower_slabs.append(
        SlabElement(
            business_id=make_business_id(project_id, "slab", "ZLT_STEEL_WALK_14.4"),
            code="ZLT_STEEL_WALK_14.4",
            boundary_mm=_horseshoe_walkway_polygon(tcx, tcy, 10450.0, 12950.0, core_out_w, core_out_e, flank_y_south, 48),
            thickness_mm=40.0,
            reference_level="+14.400",
            z_offset_mm=0.0,
            material="STEEL_GRATING",
            source=SourceRef(file=tower_struct_dwg, sheet_id="S19-S23", sheet_title="14.400m外圈悬挑镀锌钢格栅走道板(含方塔东西翼延伸至Y=33750, HY202609G-JG101A-24)", method="deterministic", raw_text="镀锌钢格栅板 R10.45~12.95+方塔翼", confirmation_status="confirmed"),
        )
    )
    # Full-wrap white corrugated Al-Mg cladding enclosing the +14.400m walkway (vertical R=12990 + E/W core flanks + 45 deg upper hood)
    r_clad = 12990.0
    x_clad_e, x_clad_w, y_clad_s = 58310.0, 41080.0, 33710.0
    dy_clad_junc = -math.sqrt(r_clad**2 - (x_clad_e - tcx) ** 2)
    y_clad_junc = round(tcy + dy_clad_junc, 2)
    a_clad_e = math.degrees(math.atan2(dy_clad_junc, x_clad_e - tcx)) % 360.0
    a_clad_w = math.degrees(math.atan2(dy_clad_junc, x_clad_w - tcx)) % 360.0
    for w_idx, (a0_c, a1_c) in enumerate(((a_clad_e, 90.0), (90.0, a_clad_w)), 1):
        sw_c = (a1_c - a0_c) % 360.0
        am_c = a0_c + sw_c / 2.0
        tower_walls.append(
            WallElement(
                business_id=make_business_id(project_id, "wall", f"TS_S23:W14_CLAD_V_{w_idx}"),
                code=f"W14_CLAD_V_{w_idx}",
                start_mm=Point2D(x_mm=round(tcx + r_clad * math.cos(math.radians(a0_c)), 2), y_mm=round(tcy + r_clad * math.sin(math.radians(a0_c)), 2)),
                end_mm=Point2D(x_mm=round(tcx + r_clad * math.cos(math.radians(a1_c)), 2), y_mm=round(tcy + r_clad * math.sin(math.radians(a1_c)), 2)),
                arc_mid_mm=Point2D(x_mm=round(tcx + r_clad * math.cos(math.radians(am_c)), 2), y_mm=round(tcy + r_clad * math.sin(math.radians(am_c)), 2)),
                thickness_mm=50.0,
                base_level="+14.400",
                base_offset_mm=-200.0,
                top_level="+14.400",
                top_offset_mm=3857.0,
                structural=False,
                material="CLADDING_WALL",
                source=SourceRef(file=tower_arch_dwg, sheet_id="S23", sheet_title="14.4m钢走道外侧白色铝镁锰波纹彩板全包立面", method="deterministic", raw_text="白色压型铝镁锰板 t=50", confirmation_status="confirmed"),
            )
        )
    for ftag, sx_f, sy0_f, sy1_f in (
        ("FE", x_clad_e, y_clad_s, y_clad_junc),
        ("FW", x_clad_w, y_clad_junc, y_clad_s),
    ):
        tower_walls.append(
            WallElement(
                business_id=make_business_id(project_id, "wall", f"TS_S23:W14_CLAD_V_{ftag}"),
                code=f"W14_CLAD_V_{ftag}",
                start_mm=Point2D(x_mm=sx_f, y_mm=sy0_f),
                end_mm=Point2D(x_mm=sx_f, y_mm=sy1_f),
                thickness_mm=50.0,
                base_level="+14.400",
                base_offset_mm=-200.0,
                top_level="+14.400",
                top_offset_mm=3857.0,
                structural=False,
                material="CLADDING_WALL",
                source=SourceRef(file=tower_arch_dwg, sheet_id="S23", sheet_title="14.4m钢走道方塔翼外侧白色铝镁锰波纹彩板", method="deterministic", raw_text="方塔翼白色压型铝镁锰板 t=50", confirmation_status="confirmed"),
            )
        )
    x_top_e, x_top_w = 56840.0, 42550.0
    for end_id, ex0, ex1, etop0, etop1 in (
        ("E1", core_out_e, x_top_e, 5350.0, None),
        ("E2", x_clad_e, x_top_e, 3880.0, 5350.0),
        ("W1", core_out_w, x_top_w, 5350.0, None),
        ("W2", x_top_w, x_clad_w, 5350.0, 3880.0),
    ):
        tower_walls.append(
            WallElement(
                business_id=make_business_id(project_id, "wall", f"TS_S23:W14_CLAD_END_{end_id}"),
                code=f"W14_CLAD_END_{end_id}",
                start_mm=Point2D(x_mm=ex0, y_mm=y_clad_s),
                end_mm=Point2D(x_mm=ex1, y_mm=y_clad_s),
                thickness_mm=50.0,
                base_level="+14.400",
                base_offset_mm=-200.0,
                top_level="+14.400",
                top_offset_mm=etop0,
                end_top_offset_mm=etop1,
                structural=False,
                material="CLADDING_WALL",
                source=SourceRef(file=tower_arch_dwg, sheet_id="S23", sheet_title="14.4m钢走道方塔翼南端白色彩板封头", method="deterministic", raw_text="方塔翼端部彩板封堵 t=50", confirmation_status="confirmed"),
            )
        )

    gz1_idx = 0
    xc1_idx = 0
    for wi, ang_deg in enumerate(walk14_angles, 1):
        rad = math.radians(ang_deg)
        ca, sa = math.cos(rad), math.sin(rad)
        # 26 radial HN350x175x7x11 cantilever deck beams (GL1)
        tower_beams.append(BeamElement(business_id=make_business_id(project_id, "beam", f"TS_S19:GL1_{wi}"), code=f"GL1_{wi}", start_mm=Point2D(x_mm=round(tcx + 10450.0 * ca, 2), y_mm=round(tcy + 10450.0 * sa, 2)), end_mm=Point2D(x_mm=round(tcx + 12850.0 * ca, 2), y_mm=round(tcy + 12850.0 * sa, 2)), section=hgl1_sec, reference_level="+14.400", z_offset_mm=-40.0, end_z_offset_mm=-40.0, material="BRACING_STEEL", source=SourceRef(file=tower_struct_dwg, sheet_id="S19", sheet_title="14.4m钢走道径向主梁(HN350x175)", method="deterministic", raw_text="HN350X175X7X11", confirmation_status="confirmed")))
        # 11 cantilevered diagonal knee-braces (XC-1, Section A-A: 14.010m down to 13.097m embed on barrel wall)
        if 28.0 <= ang_deg <= 142.0:
            xc1_idx += 1
            tower_beams.append(BeamElement(business_id=make_business_id(project_id, "beam", f"TS_S23:XC1_{xc1_idx}"), code=f"XC1_{xc1_idx}", start_mm=Point2D(x_mm=round(tcx + 12700.0 * ca, 2), y_mm=round(tcy + 12700.0 * sa, 2)), end_mm=Point2D(x_mm=round(tcx + 10450.0 * ca, 2), y_mm=round(tcy + 10450.0 * sa, 2)), section=xc1_sec, reference_level="+14.400", z_offset_mm=-390.0, end_z_offset_mm=-1303.0, material="BRACING_STEEL", source=SourceRef(file=tower_struct_dwg, sheet_id="S23", sheet_title="Section A-A 斜撑(14.010->13.097)", method="deterministic", raw_text="XC-1 2L90x10", confirmation_status="confirmed")))
        # 6 arc steel support columns (GZ1 HW200x200x8x12, Section B-B: plant roof top -> +14.040m) + 4 flank GZ1 below
        if ang_deg in gz1_angles:
            gz1_idx += 1
            gx = round(tcx + 12850.0 * ca, 2)
            gy = round(tcy + 12850.0 * sa, 2)
            base_z = _plant_col_top_z_mm(gx, gy)
            b_lvl, b_el = _nearest_base_level(base_z)
            tower_cols.append(ColumnElement(business_id=make_business_id(project_id, "column", f"TS_S19:GZ1_{gz1_idx}"), code=f"GZ1_{gz1_idx}", center_mm=Point2D(x_mm=gx, y_mm=gy), section=gz1_sec, base_level=b_lvl, base_offset_mm=round(base_z - b_el, 2), top_level="+14.400", top_offset_mm=-360.0, rotation_deg=ang_deg, material="Q355B", source=SourceRef(file=tower_struct_dwg, sheet_id="S19", sheet_title="Section B-B 钢走道支承钢柱(GZ1 +14.040m)", method="deterministic", raw_text="GZ1 HW200X200X8X12", confirmation_status="confirmed")))
        # 26 outer vertical frame posts (+14.400 -> +18.257m) + 45 deg upper rafters (+18.257 -> +19.750m) per TS S23
        tower_cols.append(ColumnElement(business_id=make_business_id(project_id, "column", f"TS_S23:W14_POST_{wi}"), code=f"W14_POST_{wi}", center_mm=Point2D(x_mm=round(tcx + 12900.0 * ca, 2), y_mm=round(tcy + 12900.0 * sa, 2)), section=post14_sec, base_level="+14.400", top_level="+14.400", top_offset_mm=3857.0, rotation_deg=ang_deg, material="BRACING_STEEL", source=SourceRef(file=tower_struct_dwg, sheet_id="S23", sheet_title="14.4m钢走道外围护竖向钢架立柱(2L90x10)", method="deterministic", raw_text="2L90x10 H=3857", confirmation_status="confirmed")))
        tower_beams.append(BeamElement(business_id=make_business_id(project_id, "beam", f"TS_S23:W14_RAF_{wi}"), code=f"W14_RAF_{wi}", start_mm=Point2D(x_mm=round(tcx + 12900.0 * ca, 2), y_mm=round(tcy + 12900.0 * sa, 2)), end_mm=Point2D(x_mm=round(tcx + 11350.0 * ca, 2), y_mm=round(tcy + 11350.0 * sa, 2)), section=xc1_sec, reference_level="+14.400", z_offset_mm=3857.0, end_z_offset_mm=5350.0, material="BRACING_STEEL", source=SourceRef(file=tower_struct_dwg, sheet_id="S23", sheet_title="14.4m钢走道45度上部斜撑钢梁(至19.750雨篷底)", method="deterministic", raw_text="45度斜撑 2L90x10", confirmation_status="confirmed")))

    for ci in range(len(walk14_angles) - 1):
        a0_deg, a1_deg = walk14_angles[ci], walk14_angles[ci + 1]
        da_deg = (a1_deg - a0_deg) % 360.0
        a0, a1 = math.radians(a0_deg), math.radians(a1_deg)
        am = math.radians(a0_deg + da_deg / 2.0)
        x0, y0 = round(tcx + 12850.0 * math.cos(a0), 2), round(tcy + 12850.0 * math.sin(a0), 2)
        x1, y1 = round(tcx + 12850.0 * math.cos(a1), 2), round(tcy + 12850.0 * math.sin(a1), 2)
        tower_beams.append(BeamElement(business_id=make_business_id(project_id, "beam", f"TS_S19:HGL1_{ci+1}"), code=f"HGL1_{ci+1}", start_mm=Point2D(x_mm=x0, y_mm=y0), end_mm=Point2D(x_mm=x1, y_mm=y1), section=hgl1_sec, reference_level="+14.400", z_offset_mm=-40.0, end_z_offset_mm=-40.0, material="BRACING_STEEL", source=SourceRef(file=tower_struct_dwg, sheet_id="S19", sheet_title="14.4m钢走道外环梁(HGL1 HN350x175)", method="deterministic", raw_text="HGL1 HN350X175X7X11", confirmation_status="confirmed")))
        for ch_idx, r_ch in ((1, 11250.0), (2, 12050.0)):
            tower_beams.append(BeamElement(business_id=make_business_id(project_id, "beam", f"TS_S23:W14_CH{ch_idx}_{ci+1}"), code=f"W14_CH{ch_idx}_{ci+1}", start_mm=Point2D(x_mm=round(tcx + r_ch * math.cos(a0), 2), y_mm=round(tcy + r_ch * math.sin(a0), 2)), end_mm=Point2D(x_mm=round(tcx + r_ch * math.cos(a1), 2), y_mm=round(tcy + r_ch * math.sin(a1), 2)), section=ch126_sec, reference_level="+14.400", z_offset_mm=-40.0, end_z_offset_mm=-40.0, material="BRACING_STEEL", source=SourceRef(file=tower_struct_dwg, sheet_id="S23", sheet_title="钢格栅下镀锌[12.6环向槽钢", method="deterministic", raw_text="[12.6", confirmation_status="confirmed")))
        for tier, (r_g, z_g_off) in enumerate(((12900.0, 800.0), (12900.0, 1800.0), (12900.0, 2800.0), (12900.0, 3750.0), (12125.0, 4600.0)), 1):
            tower_beams.append(BeamElement(business_id=make_business_id(project_id, "beam", f"TS_S23:W14_GIRT_{tier}_{ci+1}"), code=f"W14_GIRT_{tier}_{ci+1}", start_mm=Point2D(x_mm=round(tcx + r_g * math.cos(a0), 2), y_mm=round(tcy + r_g * math.sin(a0), 2)), end_mm=Point2D(x_mm=round(tcx + r_g * math.cos(a1), 2), y_mm=round(tcy + r_g * math.sin(a1), 2)), section=girt63_sec, reference_level="+14.400", z_offset_mm=z_g_off, end_z_offset_mm=z_g_off, material="BRACING_STEEL", source=SourceRef(file=tower_struct_dwg, sheet_id="S23", sheet_title="14.4m钢走道L63x6环向角钢檩条", method="deterministic", raw_text="L63x6", confirmation_status="confirmed")))
        # 45 deg sloped upper white corrugated Al-Mg cladding hood spanning R=12990 (18.28m) up-inward to R=11520 (19.75m)
        r_mid_factor = math.cos(math.radians(da_deg / 2.0))
        hood_poly = [
            Point2D(x_mm=round(tcx + 12990.0 * math.cos(a0), 2), y_mm=round(tcy + 12990.0 * math.sin(a0), 2)),
            Point2D(x_mm=round(tcx + 12990.0 * math.cos(a1), 2), y_mm=round(tcy + 12990.0 * math.sin(a1), 2)),
            Point2D(x_mm=round(tcx + 11520.0 * math.cos(a1), 2), y_mm=round(tcy + 11520.0 * math.sin(a1), 2)),
            Point2D(x_mm=round(tcx + 11520.0 * math.cos(a0), 2), y_mm=round(tcy + 11520.0 * math.sin(a0), 2)),
        ]
        tower_slabs.append(
            SlabElement(
                business_id=make_business_id(project_id, "slab", f"TS_S23:W14_CLAD_TOP_{ci+1}"),
                code=f"W14_CLAD_TOP_{ci+1}",
                boundary_mm=hood_poly,
                thickness_mm=50.0,
                reference_level="+14.400",
                z_offset_mm=3880.0,
                slope_start_mm=Point2D(x_mm=round(tcx + 12990.0 * r_mid_factor * math.cos(am), 2), y_mm=round(tcy + 12990.0 * r_mid_factor * math.sin(am), 2)),
                slope_end_mm=Point2D(x_mm=round(tcx + 11520.0 * r_mid_factor * math.cos(am), 2), y_mm=round(tcy + 11520.0 * r_mid_factor * math.sin(am), 2)),
                slope_ratio=1.0,
                material="CLADDING_WALL",
                source=SourceRef(file=tower_arch_dwg, sheet_id="S23", sheet_title="14.4m钢走道45度上部斜包白色铝镁锰板", method="deterministic", raw_text="45度斜顶彩板 t=50", confirmation_status="confirmed"),
            )
        )

    # Square Core East & West flank steel walkway framing, GZ1 columns, girts, and 45 deg sloped cladding hoods (TS S19 & S23)
    flank_ys = (33850.0, 34450.0, 36450.0, 38500.0)
    flank_gz1_ys = {33850.0, 38500.0}
    for side, core_x, sgn, arc_ang in (
        ("E", core_out_e, 1.0, walk14_angles[0]),
        ("W", core_out_w, -1.0, walk14_angles[-1]),
    ):
        x_hgl = core_x + sgn * 2400.0
        x_post = core_x + sgn * 2450.0
        x_raf_in = core_x + sgn * 900.0
        x_girt5 = core_x + sgn * 1675.0
        x_c_out = core_x + sgn * 2540.0
        x_c_in = core_x + sgn * 1070.0
        arc_rad = math.radians(arc_ang)

        gz1_f_idx = 0
        for fi, fy in enumerate(flank_ys, 1):
            tower_beams.append(BeamElement(business_id=make_business_id(project_id, "beam", f"TS_S19:GL1_F{side}_{fi}"), code=f"GL1_F{side}_{fi}", start_mm=Point2D(x_mm=core_x, y_mm=fy), end_mm=Point2D(x_mm=x_hgl, y_mm=fy), section=hgl1_sec, reference_level="+14.400", z_offset_mm=-40.0, end_z_offset_mm=-40.0, material="BRACING_STEEL", source=SourceRef(file=tower_struct_dwg, sheet_id="S19", sheet_title="14.4m方塔翼横梁(GL1 HN350x175)", method="deterministic", raw_text="GL1 HN350X175X7X11", confirmation_status="confirmed")))
            tower_cols.append(ColumnElement(business_id=make_business_id(project_id, "column", f"TS_S23:W14_POST_F{side}_{fi}"), code=f"W14_POST_F{side}_{fi}", center_mm=Point2D(x_mm=x_post, y_mm=fy), section=post14_sec, base_level="+14.400", top_level="+14.400", top_offset_mm=3857.0, rotation_deg=0.0, material="BRACING_STEEL", source=SourceRef(file=tower_struct_dwg, sheet_id="S23", sheet_title="14.4m方塔翼外围护竖向钢架立柱", method="deterministic", raw_text="2L90x10 H=3857", confirmation_status="confirmed")))
            tower_beams.append(BeamElement(business_id=make_business_id(project_id, "beam", f"TS_S23:W14_RAF_F{side}_{fi}"), code=f"W14_RAF_F{side}_{fi}", start_mm=Point2D(x_mm=x_post, y_mm=fy), end_mm=Point2D(x_mm=x_raf_in, y_mm=fy), section=xc1_sec, reference_level="+14.400", z_offset_mm=3857.0, end_z_offset_mm=5350.0, material="BRACING_STEEL", source=SourceRef(file=tower_struct_dwg, sheet_id="S23", sheet_title="14.4m方塔翼45度上部斜撑钢梁", method="deterministic", raw_text="45度斜撑 2L90x10", confirmation_status="confirmed")))
            if fy in flank_gz1_ys:
                gz1_f_idx += 1
                base_z = _plant_col_top_z_mm(x_hgl, fy)
                b_lvl, b_el = _nearest_base_level(base_z)
                tower_cols.append(ColumnElement(business_id=make_business_id(project_id, "column", f"TS_S19:GZ1_F{side}_{gz1_f_idx}"), code=f"GZ1_F{side}_{gz1_f_idx}", center_mm=Point2D(x_mm=x_hgl, y_mm=fy), section=gz1_sec, base_level=b_lvl, base_offset_mm=round(base_z - b_el, 2), top_level="+14.400", top_offset_mm=-360.0, rotation_deg=0.0, material="Q355B", source=SourceRef(file=tower_struct_dwg, sheet_id="S19", sheet_title="Section B-B 方塔翼钢走道支承钢柱(GZ1 +14.040m)", method="deterministic", raw_text="GZ1 HW200X200X8X12", confirmation_status="confirmed")))

        def _emit_flank_longitudinal(prefix: str, x_line: float, r_arc: float, sec: SectionSpec, z_off: float, sh: str, title: str) -> None:
            y_junc = round(tcy - math.sqrt(max(0.0, r_arc * r_arc - (x_line - tcx) ** 2)), 2)
            x_arc = round(tcx + r_arc * math.cos(arc_rad), 2)
            y_arc = round(tcy + r_arc * math.sin(arc_rad), 2)
            for seg_i, (sx_a, sy_a, sx_b, sy_b) in enumerate(((x_line, flank_ys[0], x_line, y_junc), (x_line, y_junc, x_arc, y_arc)), 1):
                tower_beams.append(BeamElement(business_id=make_business_id(project_id, "beam", f"{sh}:{prefix}_{seg_i}"), code=f"{prefix}_{seg_i}", start_mm=Point2D(x_mm=sx_a, y_mm=sy_a), end_mm=Point2D(x_mm=sx_b, y_mm=sy_b), section=sec, reference_level="+14.400", z_offset_mm=z_off, end_z_offset_mm=z_off, material=("PURLIN_GALV" if ("W14_CH" in prefix or "W14_GIRT" in prefix) else "BRACING_STEEL"), source=SourceRef(file=tower_struct_dwg, sheet_id=sh, sheet_title=title, method="deterministic", raw_text=sec.raw_text, confirmation_status="confirmed")))

        _emit_flank_longitudinal(f"HGL1_F{side}", x_hgl, 12850.0, hgl1_sec, -40.0, "S19", "14.4m方塔翼外纵梁(HGL1 HN350x175)")
        for ch_idx, r_ch in ((1, 11250.0), (2, 12050.0)):
            _emit_flank_longitudinal(f"W14_CH{ch_idx}_F{side}", core_x + sgn * (r_ch - 10450.0), r_ch, ch126_sec, -40.0, "S23", "方塔翼钢格栅下镀锌[12.6纵梁")
        for tier, (r_g, x_g, z_g_off) in enumerate(((12900.0, x_post, 800.0), (12900.0, x_post, 1800.0), (12900.0, x_post, 2800.0), (12900.0, x_post, 3750.0), (12125.0, x_girt5, 4600.0)), 1):
            _emit_flank_longitudinal(f"W14_GIRT_{tier}_F{side}", x_g, r_g, girt63_sec, z_g_off, "S23", "14.4m方塔翼L63x6纵向角钢檩条")

        y_top_junc = round(tcy - math.sqrt(max(0.0, 11520.0**2 - (x_c_in - tcx) ** 2)), 2)
        if side == "E":
            flank_hood_poly = [
                Point2D(x_mm=x_c_out, y_mm=y_clad_s),
                Point2D(x_mm=x_c_out, y_mm=y_clad_junc),
                Point2D(x_mm=x_c_in, y_mm=y_top_junc),
                Point2D(x_mm=x_c_in, y_mm=y_clad_s),
            ]
        else:
            flank_hood_poly = [
                Point2D(x_mm=x_c_out, y_mm=y_clad_junc),
                Point2D(x_mm=x_c_out, y_mm=y_clad_s),
                Point2D(x_mm=x_c_in, y_mm=y_clad_s),
                Point2D(x_mm=x_c_in, y_mm=y_top_junc),
            ]
        tower_slabs.append(
            SlabElement(
                business_id=make_business_id(project_id, "slab", f"TS_S23:W14_CLAD_TOP_F{side}"),
                code=f"W14_CLAD_TOP_F{side}",
                boundary_mm=flank_hood_poly,
                thickness_mm=50.0,
                reference_level="+14.400",
                z_offset_mm=3880.0,
                slope_start_mm=Point2D(x_mm=x_c_out, y_mm=36000.0),
                slope_end_mm=Point2D(x_mm=x_c_in, y_mm=36000.0),
                slope_ratio=1.0,
                material="CLADDING_WALL",
                source=SourceRef(file=tower_arch_dwg, sheet_id="S23", sheet_title="14.4m方塔翼45度斜包白色铝镁锰板", method="deterministic", raw_text="方塔翼45度斜顶彩板 t=50", confirmation_status="confirmed"),
            )
        )
        p_out_arc = (round(tcx + 12990.0 * math.cos(arc_rad), 2), round(tcy + 12990.0 * math.sin(arc_rad), 2))
        p_in_arc = (round(tcx + 11520.0 * math.cos(arc_rad), 2), round(tcy + 11520.0 * math.sin(arc_rad), 2))
        if side == "E":
            m_p0, m_p1 = (x_c_out, y_clad_junc), p_out_arc
            miter_poly = [Point2D(x_mm=m_p0[0], y_mm=m_p0[1]), Point2D(x_mm=m_p1[0], y_mm=m_p1[1]), Point2D(x_mm=p_in_arc[0], y_mm=p_in_arc[1]), Point2D(x_mm=x_c_in, y_mm=y_top_junc)]
        else:
            m_p0, m_p1 = p_out_arc, (x_c_out, y_clad_junc)
            miter_poly = [Point2D(x_mm=m_p0[0], y_mm=m_p0[1]), Point2D(x_mm=m_p1[0], y_mm=m_p1[1]), Point2D(x_mm=x_c_in, y_mm=y_top_junc), Point2D(x_mm=p_in_arc[0], y_mm=p_in_arc[1])]
        mdx, mdy = m_p1[0] - m_p0[0], m_p1[1] - m_p0[1]
        mlen = math.hypot(mdx, mdy) or 1.0
        m_mid_x, m_mid_y = (m_p0[0] + m_p1[0]) / 2.0, (m_p0[1] + m_p1[1]) / 2.0
        nx, ny = -mdy / mlen, mdx / mlen
        if nx * (tcx - m_mid_x) + ny * (tcy - m_mid_y) < 0.0:
            nx, ny = -nx, -ny
        tower_slabs.append(
            SlabElement(
                business_id=make_business_id(project_id, "slab", f"TS_S23:W14_CLAD_TOP_M{side}"),
                code=f"W14_CLAD_TOP_M{side}",
                boundary_mm=miter_poly,
                thickness_mm=50.0,
                reference_level="+14.400",
                z_offset_mm=3880.0,
                slope_start_mm=Point2D(x_mm=round(m_mid_x, 2), y_mm=round(m_mid_y, 2)),
                slope_end_mm=Point2D(x_mm=round(m_mid_x + 1470.0 * nx, 2), y_mm=round(m_mid_y + 1470.0 * ny, 2)),
                slope_ratio=1.0,
                material="CLADDING_WALL",
                source=SourceRef(file=tower_arch_dwg, sheet_id="S23", sheet_title="14.4m方塔翼转角45度斜包过渡彩板", method="deterministic", raw_text="转角45度斜顶彩板 t=50", confirmation_status="confirmed"),
            )
        )

    # 7D. +19.750m Exterior Reinforced Concrete Rain Canopy extending along E/W Square Core flanks (TS S22 HY202609G-JG101A-25 & S23)
    tower_slabs.append(
        SlabElement(
            business_id=make_business_id(project_id, "slab", "ZLT_CANOPY_19.75"),
            code="ZLT_CANOPY_19.75",
            boundary_mm=_horseshoe_walkway_polygon(tcx, tcy, 10450.0, 11650.0, core_out_w, core_out_e, flank_y_south, 48),
            thickness_mm=150.0,
            reference_level="+19.750",
            z_offset_mm=150.0,
            material="C35",
            source=SourceRef(file=tower_struct_dwg, sheet_id="S22-S23", sheet_title="19.750m圆塔外环悬挑钢筋混凝土雨篷(含方塔东西翼延伸至Y=33750)", method="deterministic", raw_text="19.750m砼雨篷 t=150mm", confirmation_status="confirmed"),
        )
    )

    # 7E. +98.000m (97.930m struct) Exterior Cantilevered Concrete Walkway (R=10300..11500, 63 deg CCW to Core West Flank Y=37200) + LG4-1500 Railing
    x_core98_w, x_walk98_w, y_walk98_s = 43770.0, 42570.0, 37200.0
    a98_out_sw = math.degrees(math.atan2(-math.sqrt(11500.0**2 - (x_walk98_w - tcx) ** 2), x_walk98_w - tcx)) % 360.0
    a98_in_sw = math.degrees(math.atan2(-math.sqrt(10300.0**2 - (x_core98_w - tcx) ** 2), x_core98_w - tcx)) % 360.0
    walk98_poly: list[Point2D] = [
        Point2D(x_mm=round(tcx + 10300.0 * math.cos(math.radians(63.0)), 2), y_mm=round(tcy + 10300.0 * math.sin(math.radians(63.0)), 2)),
    ]
    n_arc98 = 36
    sweep98_out = (a98_out_sw - 63.0) % 360.0
    for i in range(n_arc98 + 1):
        ang = math.radians(63.0 + sweep98_out * (i / n_arc98))
        walk98_poly.append(Point2D(x_mm=round(tcx + 11500.0 * math.cos(ang), 2), y_mm=round(tcy + 11500.0 * math.sin(ang), 2)))
    walk98_poly.extend([
        Point2D(x_mm=x_walk98_w, y_mm=y_walk98_s),
        Point2D(x_mm=x_core98_w, y_mm=y_walk98_s),
    ])
    sweep98_in = (a98_in_sw - 63.0) % 360.0
    for i in range(n_arc98, -1, -1):
        ang = math.radians(63.0 + sweep98_in * (i / n_arc98))
        walk98_poly.append(Point2D(x_mm=round(tcx + 10300.0 * math.cos(ang), 2), y_mm=round(tcy + 10300.0 * math.sin(ang), 2)))
    tower_slabs.append(
        SlabElement(
            business_id=make_business_id(project_id, "slab", "ZLT_EXT_WALK_98.0"),
            code="ZLT_EXT_WALK_98.0",
            boundary_mm=walk98_poly,
            thickness_mm=150.0,
            reference_level="+98.000",
            z_offset_mm=0.0,
            material="C35",
            source=SourceRef(file=tower_struct_dwg, sheet_id="S32", sheet_title="97.930m/98.000m圆塔外侧悬挑混凝土走道板", method="deterministic", raw_text="97.930m外走道 R10.3~11.5 t=150mm", confirmation_status="confirmed"),
        )
    )
    a98_rail_sw = math.degrees(math.atan2(-math.sqrt(11420.0**2 - (42650.0 - tcx) ** 2), 42650.0 - tcx)) % 360.0
    sweep98_rail = (a98_rail_sw - 63.0) % 360.0
    walk98_rail_pts: list[Point3D] = [
        Point3D(x_mm=round(tcx + 10350.0 * math.cos(math.radians(63.0)), 2), y_mm=round(tcy + 10350.0 * math.sin(math.radians(63.0)), 2), z_mm=98000.0),
    ]
    for i in range(n_arc98 + 1):
        ang = math.radians(63.0 + sweep98_rail * (i / n_arc98))
        walk98_rail_pts.append(Point3D(x_mm=round(tcx + 11420.0 * math.cos(ang), 2), y_mm=round(tcy + 11420.0 * math.sin(ang), 2), z_mm=98000.0))
    walk98_rail_pts.extend([
        Point3D(x_mm=42650.0, y_mm=37280.0, z_mm=98000.0),
        Point3D(x_mm=43720.0, y_mm=37280.0, z_mm=98000.0),
    ])
    ext_railings.append(
        RailingElement(
            business_id=make_business_id(project_id, "railing", "RL_EXT_WALK_98.0"),
            code="RL_EXT_WALK_98.0",
            points_3d_mm=walk98_rail_pts,
            height_mm=1500.0,
            material="RAILING_STEEL",
            source=SourceRef(file=tower_arch_dwg, sheet_id="S14", sheet_title="98.000m外走道不锈钢护栏(15J401 LG4-1500)", method="deterministic", raw_text="LG4-1500 不锈钢栏杆 H=1500", confirmation_status="confirmed"),
        )
    )

    # 8. Circular Tower Raft, Lower Slabs, & EXACT Floors 1-5 (+98.0..+116.0), Floor 6 (+118.5 twin platforms), Floor 7 (+121.9 perimeter concrete ring)
    def _central_tower_polygon(x_lo: float, x_hi: float, *, y_min: float | None = None, y_max: float | None = None, r_c: float = 10000.0, n_arc_pts: int = 10) -> list[Point2D]:
        pts: list[Point2D] = []
        for i in range(n_arc_pts + 1):
            px = x_lo + (x_hi - x_lo) * (i / n_arc_pts)
            dy_c = math.sqrt(max(0.0, r_c * r_c - (px - tcx) ** 2))
            py = max(y_min, tcy - dy_c) if y_min is not None else (tcy - dy_c)
            pts.append(Point2D(x_mm=round(px, 2), y_mm=round(py, 2)))
        for i in range(n_arc_pts + 1):
            px = x_hi - (x_hi - x_lo) * (i / n_arc_pts)
            dy_c = math.sqrt(max(0.0, r_c * r_c - (px - tcx) ** 2))
            py = min(y_max, tcy + dy_c) if y_max is not None else (tcy + dy_c)
            pts.append(Point2D(x_mm=round(px, 2), y_mm=round(py, 2)))
        return pts

    tower_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", "ZLT_RAFT_-8.500"), code="ZLT_RAFT", boundary_mm=_circle_polygon(tcx, tcy, 12000.0, 32), thickness_mm=1200.0, reference_level="-8.500", material="C40", source=SourceRef(file=tower_struct_dwg, sheet_id="S01", sheet_title="造粒塔筏板基础", method="deterministic", raw_text="Raft R=12000 t=1200", confirmation_status="confirmed")))
    tower_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", "ZLT_SLAB:±0.000"), code="ZLT_B_±0.000", boundary_mm=_circle_polygon(tcx, tcy, 10000.0, 24), opening_loops_mm=[_rect_pts(tcx - 1200.0, tcy - 1200.0, tcx + 1200.0, tcy + 1200.0)], thickness_mm=180.0, reference_level="±0.000", material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id="S09-S10", sheet_title="±0.000m圆塔楼板(留中心皮带洞)", method="deterministic", raw_text="t=180mm", confirmation_status="confirmed")))

    # Central Main Floors 1-5 (98.0, 102.5, 107.0, 116.0) + Half-Floor 4F (111.5 south) + Floor 6 (118.5 twin platforms) + Floor 7 (121.9 perimeter ring)
    ch_x0, ch_x1 = tcx - 3575.0, tcx + 3575.0
    central_poly = _central_tower_polygon(ch_x0, ch_x1)

    def _add_tower_beam(tag: str, x1: float, y1: float, x2: float, y2: float, w_mm: float, h_mm: float, lvl: str, sheet: str) -> None:
        sec = SectionSpec(shape="rectangular", width_mm=w_mm, depth_mm=h_mm, raw_text=f"{tag} {int(w_mm)}x{int(h_mm)}")
        tower_beams.append(
            BeamElement(
                business_id=make_business_id(project_id, "beam", f"TS_{sheet}:{lvl}:{tag}"),
                code=tag,
                start_mm=Point2D(x_mm=round(x1, 2), y_mm=round(y1, 2)),
                end_mm=Point2D(x_mm=round(x2, 2), y_mm=round(y2, 2)),
                section=sec,
                reference_level=lvl,
                material="C35",
                source=SourceRef(file=tower_struct_dwg, sheet_id=sheet, sheet_title=f"圆塔上部{lvl}楼面梁", method="deterministic", raw_text=sec.raw_text, confirmation_status="confirmed"),
            )
        )

    central_main_specs: list[tuple[str, float, list[list[Point2D]], str]] = [
        ("+98.000", 120.0, [_rect_pts(tcx - 950.0, tcy - 1395.0, tcx + 950.0, tcy + 1395.0)], "S31"),
        ("+102.500", 120.0, [_circle_polygon(48995.0, 45750.0, 1280.0, 16), _rect_pts(51745.0, 46900.0, 52945.0, 51400.0), _rect_pts(48420.0, 48450.0, 50370.0, 51350.0)], "S33"),
        ("+107.000", 120.0, [_circle_polygon(50295.0, 42750.0, 1380.0, 16), _rect_pts(50795.0, 49450.0, 51895.0, 52450.0)], "S35"),
        ("+116.000", 200.0, [_rect_pts(tcx - 1275.0, 42700.0, tcx + 1275.0, 44300.0), _rect_pts(tcx - 2200.0, 48700.0, tcx - 1500.0, 50300.0), _rect_pts(tcx + 1500.0, 48700.0, tcx + 2200.0, 50300.0)], "S40"),
    ]
    for lvl_name, slb_thick, holes, sh_id in central_main_specs:
        tower_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", f"ZLT_EQ_SLAB:{lvl_name}"), code=f"ZLT_EQ_{lvl_name}", boundary_mm=central_poly, opening_loops_mm=holes, thickness_mm=slb_thick, reference_level=lvl_name, material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id=sh_id, sheet_title=f"造粒塔主体设备层中部区楼板({lvl_name})", method="deterministic", raw_text=f"圆塔中部主层板厚{int(slb_thick)}", confirmation_status="confirmed")))
        _add_tower_beam("L-1_1", 46195.0, 38982.0, 46195.0, 58018.0, 500.0, 1600.0, lvl_name, sh_id)
        _add_tower_beam("L-1_2", 53195.0, 38982.0, 53195.0, 58018.0, 500.0, 1600.0, lvl_name, sh_id)

    # +98.000m (S31) exact E-W & N-S beams
    for yi, y_c in enumerate((40100.0, 42600.0, 44835.0, 47035.0, 50035.0, 52900.0, 55700.0), 1):
        _add_tower_beam(f"ZLT98_EW_{yi}", 46445.0, y_c, 52945.0, y_c, 300.0, 600.0, "+98.000", "S31")
    _add_tower_beam("ZLT98_NS_1", 49695.0, 40250.0, 49695.0, 42450.0, 250.0, 450.0, "+98.000", "S31")
    _add_tower_beam("ZLT98_NS_2", 48945.0, 47185.0, 48945.0, 49885.0, 250.0, 400.0, "+98.000", "S31")
    _add_tower_beam("ZLT98_NS_3", 50445.0, 47185.0, 50445.0, 49885.0, 250.0, 400.0, "+98.000", "S31")

    # A10108A & A10108B Dedicated Steel Support Frames (+98.000m -> +100.000m, avoiding central hole 48745..50645)
    a08_col_sec = SectionSpec(shape="h_steel", width_mm=150.0, depth_mm=150.0, web_thickness_mm=7.0, flange_thickness_mm=10.0, raw_text="HW150x150x7x10")
    a08_bm_sec = SectionSpec(shape="h_steel", width_mm=100.0, depth_mm=200.0, web_thickness_mm=5.5, flange_thickness_mm=8.0, raw_text="HN200x100x5.5x8")
    for s_tag, legs_xy, bm_list in (
        (
            "A",
            [(46900.0, 47035.0), (48680.0, 47035.0), (48680.0, 47560.0), (46900.0, 47560.0)],
            [
                (46900.0, 47035.0, 48680.0, 47035.0),
                (46900.0, 47560.0, 48680.0, 47560.0),
                (46900.0, 47035.0, 46900.0, 47560.0),
                (48680.0, 47035.0, 48680.0, 47560.0),
                (46900.0, 47300.0, 48680.0, 47300.0),
            ],
        ),
        (
            "B",
            [(49280.0, 47035.0), (51100.0, 47035.0), (51100.0, 47560.0), (49280.0, 47560.0)],
            [
                (49280.0, 47035.0, 51100.0, 47035.0),
                (49280.0, 47560.0, 51100.0, 47560.0),
                (51100.0, 47035.0, 51100.0, 47560.0),
                (49280.0, 47035.0, 49280.0, 47560.0),
                (49280.0, 47300.0, 51100.0, 47300.0),
            ],
        ),
    ):
        for li, (lx, ly) in enumerate(legs_xy, 1):
            tower_cols.append(
                ColumnElement(
                    business_id=make_business_id(project_id, "column", f"A10108{s_tag}:GZ_{li}"),
                    code=f"A10108{s_tag}_GZ{li}",
                    center_mm=Point2D(x_mm=lx, y_mm=ly),
                    section=a08_col_sec,
                    base_level="+98.000",
                    top_level="+98.000",
                    top_offset_mm=1950.0,
                    material="Q355B",
                    source=SourceRef(file=tower_struct_dwg, sheet_id="S31", sheet_title=f"2#乳化机A10108{s_tag}钢结构支架立柱", method="deterministic", raw_text="HW150x150", confirmation_status="confirmed"),
                )
            )
        for bi, (bx0, by0, bx1, by1) in enumerate(bm_list, 1):
            tower_beams.append(
                BeamElement(
                    business_id=make_business_id(project_id, "beam", f"A10108{s_tag}:GL_{bi}"),
                    code=f"A10108{s_tag}_GL{bi}",
                    start_mm=Point2D(x_mm=bx0, y_mm=by0),
                    end_mm=Point2D(x_mm=bx1, y_mm=by1),
                    section=a08_bm_sec,
                    reference_level="+98.000",
                    z_offset_mm=1950.0,
                    end_z_offset_mm=1950.0,
                    material="Q355B",
                    source=SourceRef(file=tower_struct_dwg, sheet_id="S31", sheet_title=f"2#乳化机A10108{s_tag}钢结构支架顶梁", method="deterministic", raw_text="HN200x100", confirmation_status="confirmed"),
                )
            )

    # +102.500m (S33) exact E-W & N-S beams (ZLT102_EW_4 shifted to Y=51450 & stopped at X=51620 to clear stair & equipment openings)
    for yi, (y_c, x_b_end, bw, bh) in enumerate((
        (41455.0, 52945.0, 300.0, 600.0), (44275.0, 52945.0, 300.0, 700.0), (47225.0, 52945.0, 300.0, 700.0),
        (51450.0, 51620.0, 250.0, 400.0), (53800.0, 52945.0, 300.0, 700.0), (56100.0, 52945.0, 300.0, 600.0),
    ), 1):
        _add_tower_beam(f"ZLT102_EW_{yi}", 46445.0, y_c, x_b_end, y_c, bw, bh, "+102.500", "S33")
    _add_tower_beam("ZLT102_NS_1", 49695.0, 38500.0, 49695.0, 41305.0, 250.0, 400.0, "+102.500", "S33")
    _add_tower_beam("ZLT102_NS_2", 47520.0, 44425.0, 47520.0, 47075.0, 250.0, 500.0, "+102.500", "S33")
    _add_tower_beam("ZLT102_NS_3", 50470.0, 44425.0, 50470.0, 47075.0, 300.0, 500.0, "+102.500", "S33")
    _add_tower_beam("ZLT102_NS_4", 51620.0, 47375.0, 51620.0, 51450.0, 250.0, 400.0, "+102.500", "S33")

    # +107.000m (S35) exact E-W & N-S beams
    for yi, (y_c, bw, bh) in enumerate(((41175.0, 300.0, 700.0), (44325.0, 300.0, 700.0), (47092.0, 300.0, 700.0), (49300.0, 300.0, 800.0), (52600.0, 300.0, 800.0), (56000.0, 300.0, 800.0)), 1):
        _add_tower_beam(f"ZLT107_EW_{yi}", 46445.0, y_c, 52945.0, y_c, bw, bh, "+107.000", "S35")
    for ni, (x_c, ya, yb, bw, bh) in enumerate(((48720.0, 41325.0, 44175.0, 300.0, 550.0), (51870.0, 41325.0, 44175.0, 300.0, 550.0), (48096.0, 44475.0, 46942.0, 250.0, 400.0), (47255.0, 49450.0, 55850.0, 300.0, 450.0), (50095.0, 49450.0, 55850.0, 300.0, 450.0), (52020.0, 49450.0, 52450.0, 250.0, 400.0)), 1):
        _add_tower_beam(f"ZLT107_NS_{ni}", x_c, ya, x_c, yb, bw, bh, "+107.000", "S35")

    # Half-Floor 4F (+111.500m, S37): South-half central platform ONLY (Y <= 44650; R10101 melter opening!)
    tower_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", "ZLT_HALF_SLAB:+111.500"), code="ZLT_HALF_+111.500", boundary_mm=_central_tower_polygon(ch_x0, ch_x1, y_max=44650.0), opening_loops_mm=[_circle_polygon(tcx, 40250.0, 1330.0, 16)], thickness_mm=120.0, reference_level="+111.500", material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id="S37", sheet_title="造粒塔111.500m半层平台(留R10101洞)", method="deterministic", raw_text="半层平台板厚120", confirmation_status="confirmed")))
    _add_tower_beam("L-1_1", 46195.0, 38982.0, 46195.0, 44650.0, 500.0, 1600.0, "+111.500", "S37")
    _add_tower_beam("L-1_2", 53195.0, 38982.0, 53195.0, 44650.0, 500.0, 1600.0, "+111.500", "S37")
    _add_tower_beam("ZLT111_EW_1", 48320.0, 38725.0, 51070.0, 38725.0, 300.0, 500.0, "+111.500", "S37")
    _add_tower_beam("ZLT111_EW_2", 46445.0, 41775.0, 52945.0, 41775.0, 300.0, 700.0, "+111.500", "S37")
    _add_tower_beam("ZLT111_EW_3", 46445.0, 44501.0, 52945.0, 44501.0, 300.0, 600.0, "+111.500", "S37")
    _add_tower_beam("ZLT111_NS_1", 48170.0, 38595.0, 48170.0, 41625.0, 300.0, 550.0, "+111.500", "S37")
    _add_tower_beam("ZLT111_NS_2", 51220.0, 38595.0, 51220.0, 41625.0, 300.0, 550.0, "+111.500", "S37")

    # +116.000m (S40): 9 heavy 300x700 E-W granulator beams + 10 N-S trimmers
    for yi, y_c in enumerate((40500.0, 42500.0, 44500.0, 46500.0, 48500.0, 50500.0, 52500.0, 54700.0, 56850.0), 1):
        _add_tower_beam(f"ZLT116_EW_{yi}", 46445.0, y_c, 52945.0, y_c, 300.0, 700.0, "+116.000", "S40")
    for ni, (x_c, ya, yb, bh) in enumerate((
        (47895.0, 38641.0, 40350.0, 450.0), (47895.0, 40650.0, 42350.0, 450.0), (47895.0, 44650.0, 46350.0, 450.0),
        (48895.0, 38523.0, 40350.0, 450.0), (48895.0, 40650.0, 42350.0, 450.0), (48895.0, 44650.0, 46350.0, 450.0),
        (50195.0, 46650.0, 48350.0, 450.0), (48295.0, 54850.0, 56700.0, 400.0), (49851.0, 54850.0, 56700.0, 400.0),
        (50951.0, 54850.0, 56700.0, 400.0),
    ), 1):
        _add_tower_beam(f"ZLT116_NS_{ni}", x_c, ya, x_c, yb, 250.0, bh, "+116.000", "S40")

    # Granulation Floors 1-5 Internal 45 deg Steel Stairs (15J401 T2B10a-4.5) + Stair/Opening/Edge Guardrails (LG4-1200)
    tower_stairs: list[StairFlightElement] = [
        StairFlightElement(
            business_id=make_business_id(project_id, "stair", "ZLT_ST:98_102"),
            code="ZLT_ST_98_102",
            start_mm=Point2D(x_mm=52445.0, y_mm=51400.0),
            end_mm=Point2D(x_mm=52445.0, y_mm=46900.0),
            width_mm=800.0,
            base_level="+98.000",
            base_offset_mm=0.0,
            rise_mm=4500.0,
            step_count=22,
            waist_thickness_mm=120.0,
            material="Q235B",
            source=SourceRef(file=tower_arch_dwg, sheet_id="S14-S15", sheet_title="圆塔1F->2F内部钢楼梯(+98.000~+102.500)", method="deterministic", raw_text="15J401 参T2B10a-4.5", confirmation_status="confirmed"),
        ),
        StairFlightElement(
            business_id=make_business_id(project_id, "stair", "ZLT_ST:102_107"),
            code="ZLT_ST_102_107",
            start_mm=Point2D(x_mm=51345.0, y_mm=47950.0),
            end_mm=Point2D(x_mm=51345.0, y_mm=52450.0),
            width_mm=800.0,
            base_level="+102.500",
            base_offset_mm=0.0,
            rise_mm=4500.0,
            step_count=22,
            waist_thickness_mm=120.0,
            material="Q235B",
            source=SourceRef(file=tower_arch_dwg, sheet_id="S15", sheet_title="圆塔2F->3F内部钢楼梯(+102.500~+107.000)", method="deterministic", raw_text="15J401 参T2B10a-4.5", confirmation_status="confirmed"),
        ),
        StairFlightElement(
            business_id=make_business_id(project_id, "stair", "ZLT_ST:107_111"),
            code="ZLT_ST_107_111",
            start_mm=Point2D(x_mm=52445.0, y_mm=49150.0),
            end_mm=Point2D(x_mm=52445.0, y_mm=44650.0),
            width_mm=800.0,
            base_level="+107.000",
            base_offset_mm=0.0,
            rise_mm=4500.0,
            step_count=22,
            waist_thickness_mm=120.0,
            material="Q235B",
            source=SourceRef(file=tower_arch_dwg, sheet_id="S15-S16", sheet_title="圆塔3F->4F内部钢楼梯(+107.000~+111.500)", method="deterministic", raw_text="15J401 参T2B10a-4.5", confirmation_status="confirmed"),
        ),
    ]
    for rcode, pts_r, r_h, r_title in (
        ("RL_ZLT_ST1_W", [(52025.0, 51400.0, 98000.0), (52025.0, 46900.0, 102500.0)], 1200.0, "1F->2F钢梯西扶手"),
        ("RL_ZLT_ST1_E", [(52865.0, 51400.0, 98000.0), (52865.0, 46900.0, 102500.0)], 1200.0, "1F->2F钢梯东扶手"),
        ("RL_ZLT_ST2_W", [(50925.0, 47950.0, 102500.0), (50925.0, 52450.0, 107000.0)], 1200.0, "2F->3F钢梯西扶手"),
        ("RL_ZLT_ST2_E", [(51765.0, 47950.0, 102500.0), (51765.0, 52450.0, 107000.0)], 1200.0, "2F->3F钢梯东扶手"),
        ("RL_ZLT_ST3_W", [(52025.0, 49150.0, 107000.0), (52025.0, 44650.0, 111500.0)], 1200.0, "3F->4F钢梯西扶手"),
        ("RL_ZLT_ST3_E", [(52865.0, 49150.0, 107000.0), (52865.0, 44650.0, 111500.0)], 1200.0, "3F->4F钢梯东扶手"),
        ("RL_ZLT_102_ST", [(51745.0, 46900.0, 102500.0), (51745.0, 51400.0, 102500.0), (52945.0, 51400.0, 102500.0), (52945.0, 46900.0, 102500.0)], 1200.0, "102.5m钢梯洞U型护栏"),
        ("RL_ZLT_102_OP", [(48400.0, 48430.0, 102500.0), (50390.0, 48430.0, 102500.0), (50390.0, 51370.0, 102500.0), (48400.0, 51370.0, 102500.0), (48400.0, 48430.0, 102500.0)], 1200.0, "102.5m中部设备洞封闭护栏"),
        ("RL_ZLT_107_ST", [(50795.0, 52450.0, 107000.0), (50795.0, 49450.0, 107000.0), (51895.0, 49450.0, 107000.0), (51895.0, 52450.0, 107000.0)], 1200.0, "107.0m钢梯洞U型护栏"),
        ("RL_ZLT_111_EDGE", [(46395.0, 44600.0, 111500.0), (52025.0, 44600.0, 111500.0)], 1200.0, "111.5m半层楼板临边护栏"),
    ):
        ext_railings.append(
            RailingElement(
                business_id=make_business_id(project_id, "railing", f"ZLT_RL:{rcode}"),
                code=rcode,
                points_3d_mm=[Point3D(x_mm=px, y_mm=py, z_mm=pz) for px, py, pz in pts_r],
                height_mm=r_h,
                material="RAILING_STEEL",
                source=SourceRef(file=tower_arch_dwg, sheet_id="S14-S16", sheet_title=r_title, method="deterministic", raw_text=f"LG4-{int(r_h)} 不锈钢护栏", confirmation_status="confirmed"),
            )
        )
    for rside, rx_r in (("W", 46120.0), ("E", 53270.0)):
        for seg_i, (ry0, ry1) in enumerate(((39400.0, 43250.0), (43750.0, 48250.0), (48750.0, 53250.0), (53750.0, 57600.0)), 1):
            ext_railings.append(
                RailingElement(
                    business_id=make_business_id(project_id, "railing", f"ZLT_RL:116_{rside}_{seg_i}"),
                    code=f"RL_ZLT_116_{rside}{seg_i}",
                    points_3d_mm=[Point3D(x_mm=rx_r, y_mm=ry0, z_mm=116600.0), Point3D(x_mm=rx_r, y_mm=ry1, z_mm=116600.0)],
                    height_mm=600.0,
                    material="RAILING_STEEL",
                    source=SourceRef(file=tower_arch_dwg, sheet_id="S16", sheet_title="116.0m翻沿顶临边不锈钢护栏(避让LZ1柱)", method="deterministic", raw_text="翻沿600+护栏600=1200", confirmation_status="confirmed"),
                )
            )

    # Floor 6 (+118.500m, S42): Two rectangular drip/collector platforms (outer 4 bays open!) + 6 LZ1 400x400 columns + 200mm curbs + LG4-1200 guardrails
    for side, cx_lz in (("W", 46195.0), ("E", 53195.0)):
        for yi, cy_lz in enumerate((43500.0, 48500.0, 53500.0), 1):
            tower_cols.append(
                ColumnElement(
                    business_id=make_business_id(project_id, "column", f"TS_S42:LZ1_{side}_{yi}"),
                    code=f"ZLT_LZ1_{side}{yi}",
                    center_mm=Point2D(x_mm=cx_lz, y_mm=cy_lz),
                    section=col_400,
                    base_level="+116.000",
                    top_level="+121.900",
                    material="C35",
                    source=SourceRef(file=tower_struct_dwg, sheet_id="S40-S43", sheet_title="圆塔116.0~121.9m立柱 LZ1 400x400", method="deterministic", raw_text="LZ1 400x400", confirmation_status="confirmed"),
                )
            )

    for side, x_sp, x_edge, rx0, rx1 in (
        ("W", ch_x0, 46245.0, 43070.0, 46395.0),
        ("E", ch_x1, 53145.0, 52995.0, 56320.0),
    ):
        tower_slabs.append(
            SlabElement(
                business_id=make_business_id(project_id, "slab", f"ZLT_HALF_118:{side}"),
                code=f"ZLT_HALF_+118.500_{side}",
                boundary_mm=_rect_pts(rx0, 43300.0, rx1, 53700.0),
                thickness_mm=120.0,
                reference_level="+118.500",
                material="C35",
                source=SourceRef(file=tower_struct_dwg, sheet_id="S42", sheet_title="造粒塔118.500m东西侧矩形收水小平台", method="deterministic", raw_text="收水小平台 t=120 (外四格镂空)", confirmation_status="confirmed"),
            )
        )
        _add_tower_beam(f"ZLT118_{side}_KL3", x_edge, 43450.0, x_edge, 53550.0, 300.0, 700.0, "+118.500", "S42")
        x_mid_w = 43195.0 if side == "W" else 56195.0
        _add_tower_beam(f"ZLT118_{side}_L2", x_mid_w, 43450.0, x_mid_w, 53550.0, 250.0, 400.0, "+118.500", "S42")
        for bi, (y_b, bw) in enumerate(((43450.0, 300.0), (46000.0, 250.0), (48500.0, 300.0), (51000.0, 250.0), (53550.0, 300.0)), 1):
            x_arc = tcx - math.sqrt(max(0.0, 10050.0**2 - (y_b - tcy) ** 2)) if side == "W" else tcx + math.sqrt(max(0.0, 10050.0**2 - (y_b - tcy) ** 2))
            _add_tower_beam(f"ZLT118_{side}_EW{bi}", x_sp, y_b, x_arc, y_b, bw, 600.0, "+118.500", "S42")

        cx_in_curb = 46320.0 if side == "W" else 53070.0
        cx_out_curb = 43145.0 if side == "W" else 56245.0
        for cdir, sx_c, sy_c, ex_c, ey_c in (
            ("OUT", cx_out_curb, 43300.0, cx_out_curb, 53700.0),
            ("IN", cx_in_curb, 43300.0, cx_in_curb, 53700.0),
            ("S", rx0, 43375.0, rx1, 43375.0),
            ("N", rx0, 53625.0, rx1, 53625.0),
        ):
            tower_walls.append(
                WallElement(
                    business_id=make_business_id(project_id, "wall", f"TS_S42:CURB_118_{side}_{cdir}"),
                    code=f"ZLT118_{side}_CURB_{cdir}",
                    start_mm=Point2D(x_mm=sx_c, y_mm=sy_c),
                    end_mm=Point2D(x_mm=ex_c, y_mm=ey_c),
                    thickness_mm=150.0,
                    base_level="+118.500",
                    top_level="+118.500",
                    top_offset_mm=200.0,
                    material="C35",
                    source=SourceRef(file=tower_struct_dwg, sheet_id="S42", sheet_title="118.500m收水平台150x200mm混凝土翻沿", method="deterministic", raw_text="翻沿高200 宽150", confirmation_status="confirmed"),
                )
            )
        ext_railings.append(
            RailingElement(
                business_id=make_business_id(project_id, "railing", f"ZLT_RL:118_{side}"),
                code=f"RL_ZLT_118_{side}",
                points_3d_mm=[
                    Point3D(x_mm=cx_out_curb, y_mm=43375.0, z_mm=118500.0),
                    Point3D(x_mm=cx_in_curb, y_mm=43375.0, z_mm=118500.0),
                    Point3D(x_mm=cx_in_curb, y_mm=53625.0, z_mm=118500.0),
                    Point3D(x_mm=cx_out_curb, y_mm=53625.0, z_mm=118500.0),
                    Point3D(x_mm=cx_out_curb, y_mm=43375.0, z_mm=118500.0),
                ],
                height_mm=1200.0,
                material="RAILING_STEEL",
                source=SourceRef(file=tower_arch_dwg, sheet_id="S16", sheet_title="118.500m收水平台四周临边不锈钢护栏", method="deterministic", raw_text="15J401 LG4-1200", confirmation_status="confirmed"),
            )
        )

    # Floor 7 (+121.900m, S44): Outer Concrete Ring Slabs ONLY (central shaft & side 4-bays hollow!) + L-1 + LZ1_CORE + 122.500m Perimeter Weirs
    _add_tower_beam("L-1_1", 46195.0, 38982.0, 46195.0, 58018.0, 500.0, 1600.0, "+121.900", "S44")
    _add_tower_beam("L-1_2", 53195.0, 38982.0, 53195.0, 58018.0, 500.0, 1600.0, "+121.900", "S44")
    _add_tower_beam("ZLT121_L10", 46445.0, 39550.0, 52945.0, 39550.0, 300.0, 500.0, "+121.900", "S44")
    tower_cols.append(
        ColumnElement(
            business_id=make_business_id(project_id, "column", "TS_S44:LZ1_CORE"),
            code="ZLT_LZ1_CORE",
            center_mm=Point2D(x_mm=51995.0, y_mm=38500.0),
            section=col_400,
            base_level="+121.900",
            top_level="+125.000",
            material="C35",
            source=SourceRef(file=tower_struct_dwg, sheet_id="S44-S45", sheet_title="121.9~125.0m电梯机房北角立柱 LZ1", method="deterministic", raw_text="LZ1 400x400", confirmation_status="confirmed"),
        )
    )

    y_ch121 = math.sqrt(10000.0**2 - 3500.0**2)
    y_s121, y_n121 = round(tcy - y_ch121, 2), round(tcy + y_ch121, 2)
    a121_nw = math.degrees(math.atan2(y_ch121, -3500.0)) % 360.0
    a121_sw = math.degrees(math.atan2(-y_ch121, -3500.0)) % 360.0
    sw121_w = (a121_sw - a121_nw) % 360.0
    poly121_w: list[Point2D] = [
        Point2D(x_mm=46195.0, y_mm=y_s121),
        Point2D(x_mm=46195.0, y_mm=43500.0),
        Point2D(x_mm=43195.0, y_mm=43500.0),
        Point2D(x_mm=43195.0, y_mm=53500.0),
        Point2D(x_mm=46195.0, y_mm=53500.0),
        Point2D(x_mm=46195.0, y_mm=y_n121),
    ]
    for i in range(1, 32):
        ang = math.radians(a121_nw + sw121_w * (i / 32.0))
        poly121_w.append(Point2D(x_mm=round(tcx + 10000.0 * math.cos(ang), 2), y_mm=round(tcy + 10000.0 * math.sin(ang), 2)))
    tower_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", "ZLT_TOP_121.9:W"), code="ZLT_TOP_121.9_W", boundary_mm=poly121_w, thickness_mm=120.0, reference_level="+121.900", material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id="S44", sheet_title="121.900m顶层西圈外环混凝土板(中部及外4格镂空)", method="deterministic", raw_text="顶层外圈板 t=120", confirmation_status="confirmed")))

    a121_se = math.degrees(math.atan2(-y_ch121, 3500.0)) % 360.0
    a121_ne = math.degrees(math.atan2(y_ch121, 3500.0)) % 360.0
    sw121_e = (a121_ne - a121_se) % 360.0
    poly121_e: list[Point2D] = [
        Point2D(x_mm=53195.0, y_mm=y_n121),
        Point2D(x_mm=53195.0, y_mm=53500.0),
        Point2D(x_mm=56195.0, y_mm=53500.0),
        Point2D(x_mm=56195.0, y_mm=43500.0),
        Point2D(x_mm=53195.0, y_mm=43500.0),
        Point2D(x_mm=53195.0, y_mm=y_s121),
    ]
    for i in range(1, 32):
        ang = math.radians(a121_se + sw121_e * (i / 32.0))
        poly121_e.append(Point2D(x_mm=round(tcx + 10000.0 * math.cos(ang), 2), y_mm=round(tcy + 10000.0 * math.sin(ang), 2)))
    tower_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", "ZLT_TOP_121.9:E"), code="ZLT_TOP_121.9_E", boundary_mm=poly121_e, thickness_mm=120.0, reference_level="+121.900", material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id="S44", sheet_title="121.900m顶层东圈外环混凝土板(中部及外4格镂空)", method="deterministic", raw_text="顶层外圈板 t=120", confirmation_status="confirmed")))

    tower_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", "ZLT_TOP_121.9:S"), code="ZLT_TOP_121.9_S", boundary_mm=_central_tower_polygon(46195.0, 53195.0, y_max=39600.0), thickness_mm=120.0, reference_level="+121.900", material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id="S44", sheet_title="121.900m顶层南侧贴方塔混凝土板带", method="deterministic", raw_text="顶层南圈板带 t=120", confirmation_status="confirmed")))

    for side, x_sp in (("W", ch_x0), ("E", ch_x1)):
        x_mid_w = 43195.0 if side == "W" else 56195.0
        _add_tower_beam(f"ZLT121_{side}_L14", x_mid_w, 43500.0, x_mid_w, 53500.0, 250.0, 400.0, "+121.900", "S44")
        for bi, y_b in enumerate((43500.0, 46000.0, 48500.0, 51000.0, 53500.0), 1):
            x_arc = tcx - math.sqrt(max(0.0, 10050.0**2 - (y_b - tcy) ** 2)) if side == "W" else tcx + math.sqrt(max(0.0, 10050.0**2 - (y_b - tcy) ** 2))
            _add_tower_beam(f"ZLT121_{side}_EW{bi}", x_sp, y_b, x_arc, y_b, 300.0, 700.0, "+121.900", "S44")

    for wcode, wx0, wy0, wx1, wy1, wth in (
        ("ZLT121_WEIR_W", 46195.0, 39550.0, 46195.0, 57867.0, 240.0),
        ("ZLT121_WEIR_E", 53195.0, 39550.0, 53195.0, 57867.0, 240.0),
        ("ZLT121_WEIR_S", 46195.0, 39550.0, 53195.0, 39550.0, 240.0),
        ("ZLT121_WEIR_WW", 43195.0, 43500.0, 43195.0, 53500.0, 200.0),
        ("ZLT121_WEIR_WS", 43195.0, 43500.0, 46195.0, 43500.0, 200.0),
        ("ZLT121_WEIR_WN", 43195.0, 53500.0, 46195.0, 53500.0, 200.0),
        ("ZLT121_WEIR_EW", 56195.0, 43500.0, 56195.0, 53500.0, 200.0),
        ("ZLT121_WEIR_ES", 53195.0, 43500.0, 56195.0, 43500.0, 200.0),
        ("ZLT121_WEIR_EN", 53195.0, 53500.0, 56195.0, 53500.0, 200.0),
    ):
        tower_walls.append(
            WallElement(
                business_id=make_business_id(project_id, "wall", f"TS_S44:{wcode}"),
                code=wcode,
                start_mm=Point2D(x_mm=wx0, y_mm=wy0),
                end_mm=Point2D(x_mm=wx1, y_mm=wy1),
                thickness_mm=wth,
                base_level="+121.900",
                top_level="+121.900",
                top_offset_mm=600.0,
                material="C35",
                source=SourceRef(file=tower_struct_dwg, sheet_id="S44", sheet_title="121.900~122.500m顶层镂空洞口混凝土围堰", method="deterministic", raw_text=f"围堰宽{int(wth)} 顶标高122.500", confirmation_status="confirmed"),
            )
        )

    # 9. Square Core Taper (400mm->250mm), Arc-Hugged Interface, ALL 18 Floor Beam Systems + 125m Roof Beams, & Real Stairs!
    sx0, sy0, sx1, sy1 = TOWER_STAIR_BOX
    core_walls: list[WallElement] = []
    core_slabs: list[SlabElement] = []
    core_beams: list[BeamElement] = []
    core_stairs: list[StairFlightElement] = []
    all_railings: list[RailingElement] = list(ext_railings)

    core_main_elevs = [
        -5500.0, 0.0, 7500.0, 14400.0, 21600.0, 32400.0, 43200.0,
        54000.0, 64800.0, 75600.0, 86400.0, 92400.0, 98000.0, 102500.0,
        107000.0, 111500.0, 116000.0, 121900.0,
    ]
    elev_name_by_val = {elev: name for name, elev in MASTER_ELEVATIONS_MM}

    south_win_low: list[WallOpening] = []
    south_win_high: list[WallOpening] = []
    part_3_doors: list[WallOpening] = []
    part_b_doors: list[WallOpening] = [
        WallOpening(code="GFM1224_B_-8500", offset_from_start_mm=51320.0 - sx0, width_mm=1200.0, sill_height_mm=20.0, height_mm=2400.0),
        WallOpening(code="GFM1224_B_-5500", offset_from_start_mm=51320.0 - sx0, width_mm=1200.0, sill_height_mm=3020.0, height_mm=2400.0),
    ]
    part_e_doors: list[WallOpening] = [
        WallOpening(code="DK_DOOR_PE_M85", offset_from_start_mm=30350.0 - sy0, width_mm=1200.0, sill_height_mm=20.0, height_mm=2200.0),
        WallOpening(code="DK_DOOR_PE_M55", offset_from_start_mm=30350.0 - sy0, width_mm=1200.0, sill_height_mm=3020.0, height_mm=2400.0),
    ]
    core_w_low: list[WallOpening] = [
        WallOpening(code="DK_DOOR_W_M55", offset_from_start_mm=30350.0 - sy0, width_mm=1200.0, sill_height_mm=3020.0, height_mm=2400.0),
        WallOpening(code="DK_PASS_W_4530", offset_from_start_mm=33600.0 - sy0, width_mm=4500.0, sill_height_mm=3020.0, height_mm=3000.0),
    ]
    core_w_high: list[WallOpening] = []
    core_e_low: list[WallOpening] = [
        WallOpening(code="DK_DOOR_E_M55", offset_from_start_mm=30350.0 - sy0, width_mm=1200.0, sill_height_mm=3020.0, height_mm=2400.0),
        WallOpening(code="DK_PASS_E_3530", offset_from_start_mm=32500.0 - sy0, width_mm=3550.0, sill_height_mm=3020.0, height_mm=3000.0),
    ]
    core_e_high: list[WallOpening] = []

    for z_fl in core_main_elevs:
        if z_fl < 0.0 or z_fl > 122000.0:
            continue
        sill_rel = z_fl - (-8500.0)
        # ZLT_PART_3 starts at ±0.000m (clear of -5.500m stairwell & -8.500m basement), so sill is relative to 0.0
        part_3_doors.append(WallOpening(code=f"GFM1224_3_{int(z_fl)}", offset_from_start_mm=30950.0 - 600.0 - sy0, width_mm=1200.0, sill_height_mm=z_fl + 20.0, height_mm=2200.0))
        if z_fl < 121500.0:
            part_b_doors.append(WallOpening(code=f"GFM1224_B_{int(z_fl)}", offset_from_start_mm=51495.0 - 600.0 - sx0, width_mm=1200.0, sill_height_mm=sill_rel + 20.0, height_mm=2200.0))
            part_e_doors.append(WallOpening(code=f"TLM1122_{int(z_fl)}", offset_from_start_mm=30950.0 - 550.0 - sy0, width_mm=1100.0, sill_height_mm=sill_rel + 20.0, height_mm=2100.0))
        else:
            part_e_doors.append(WallOpening(code=f"GFM1222_MROOM", offset_from_start_mm=30950.0 - 600.0 - sy0, width_mm=1200.0, sill_height_mm=sill_rel + 20.0, height_mm=2200.0))

        # South outer wall openings at lobby center X=51495
        if z_fl == 0.0:
            south_win_low.append(WallOpening(code="GFM1224_S0", offset_from_start_mm=51495.0 - 600.0 - sx0, width_mm=1200.0, sill_height_mm=sill_rel + 20.0, height_mm=2400.0))
        elif 7500.0 <= z_fl < 20000.0:
            south_win_low.append(WallOpening(code=f"C1215_S_{int(z_fl)}", offset_from_start_mm=51495.0 - 600.0 - sx0, width_mm=1200.0, sill_height_mm=sill_rel + 1200.0, height_mm=1500.0))
        elif z_fl >= 21600.0:
            south_win_high.append(WallOpening(code=f"C1215_S_{int(z_fl)}", offset_from_start_mm=51495.0 - 600.0 - 43895.0, width_mm=1200.0, sill_height_mm=(z_fl - 20400.0) + 1200.0, height_mm=1500.0))

        # West & East outer core wall doors/windows (MD3030@0.0, MD2445@7.5/14.4, C1215@21.6..121.9)
        if z_fl == 0.0:
            core_w_low.append(WallOpening(code="MD3030_W0", offset_from_start_mm=35750.0 - 1500.0 - sy0, width_mm=3000.0, sill_height_mm=sill_rel + 20.0, height_mm=3000.0))
            core_e_low.append(WallOpening(code="MD3030_E0", offset_from_start_mm=35750.0 - 1500.0 - sy0, width_mm=3000.0, sill_height_mm=sill_rel + 20.0, height_mm=3000.0))
        elif z_fl in (7500.0, 14400.0):
            core_w_low.append(WallOpening(code=f"MD2445_W_{int(z_fl)}", offset_from_start_mm=35750.0 - 1200.0 - sy0, width_mm=2400.0, sill_height_mm=sill_rel + 20.0, height_mm=4500.0))
            core_e_low.append(WallOpening(code=f"MD2445_E_{int(z_fl)}", offset_from_start_mm=35750.0 - 1200.0 - sy0, width_mm=2400.0, sill_height_mm=sill_rel + 20.0, height_mm=4500.0))
        elif z_fl >= 21600.0 and z_fl != 118500.0:
            if z_fl == 98000.0:
                core_w_high.append(WallOpening(code="M0924_W_98000", offset_from_start_mm=37400.0 - 29650.0, width_mm=900.0, sill_height_mm=(z_fl - 20400.0) + 20.0, height_mm=2400.0))
            core_w_high.append(WallOpening(code=f"C1215_WS_{int(z_fl)}", offset_from_start_mm=30900.0 - 600.0 - 29650.0, width_mm=1200.0, sill_height_mm=(z_fl - 20400.0) + 1200.0, height_mm=1500.0))
            if z_fl < 121500.0:
                core_w_high.append(WallOpening(code=f"C1215_WH_{int(z_fl)}", offset_from_start_mm=34850.0 - 600.0 - 29650.0, width_mm=1200.0, sill_height_mm=(z_fl - 20400.0) + 1200.0, height_mm=1500.0))
                core_e_high.append(WallOpening(code=f"C1215_EH_{int(z_fl)}", offset_from_start_mm=34850.0 - 600.0 - 29650.0, width_mm=1200.0, sill_height_mm=(z_fl - 20400.0) + 1200.0, height_mm=1500.0))

    core_wall_specs = [
        ("ZLT_CORE_S_L", sx0, sy0, sx1, sy0, 400.0, "-8.500", "+20.400", "TOWER_WHITE", south_win_low),
        ("ZLT_CORE_W_L", sx0, sy0, sx0, 39920.0, 400.0, "-8.500", "+20.400", "TOWER_WHITE", core_w_low),
        ("ZLT_CORE_E_L", sx1, sy0, sx1, 39920.0, 400.0, "-8.500", "+20.400", "TOWER_WHITE", core_e_low),
        ("ZLT_CORE_S_U", 43895.0, 29650.0, 55495.0, 29650.0, 250.0, "+20.400", "+125.000", "TOWER_WHITE", south_win_high),
        ("ZLT_CORE_W_U", 43895.0, 29650.0, 43895.0, 40050.0, 250.0, "+20.400", "+125.000", "TOWER_WHITE", core_w_high),
        ("ZLT_CORE_E_U", 55495.0, 29650.0, 55495.0, 40050.0, 250.0, "+20.400", "+125.000", "TOWER_WHITE", core_e_high),
        ("ZLT_PART_B", sx0, 32250.0, sx1, 32250.0, 250.0, "-8.500", "+125.000", "C35", part_b_doors),
        ("ZLT_PART_3", 49695.0, sy0, 49695.0, 32250.0, 250.0, "±0.000", "+125.000", "C35", part_3_doors),
        ("ZLT_PART_E", 53020.0, sy0, 53020.0, 32250.0, 250.0, "-8.500", "+125.000", "C35", part_e_doors),
    ]
    for cname, x1, y1, x2, y2, wthick, blvl, tlvl, mat, ops in core_wall_specs:
        core_walls.append(WallElement(business_id=make_business_id(project_id, "wall", f"TOWER_CORE:{cname}"), code=cname, start_mm=Point2D(x_mm=x1, y_mm=y1), end_mm=Point2D(x_mm=x2, y_mm=y2), thickness_mm=wthick, base_level=blvl, top_level=tlvl, openings=ops, material=mat, source=SourceRef(file=tower_struct_dwg, sheet_id="S47", sheet_title="方塔变截面核心筒剪力墙(圆弧贴合+精确门窗)", method="deterministic", raw_text=f"{cname} t={int(wthick)}", confirmation_status="confirmed")))

    for pname, px0, py0, px1, py1 in (
        ("ZLT_CORE_PARAPET_S", 43895.0, 29650.0, 55495.0, 29650.0),
        ("ZLT_CORE_PARAPET_W", 43895.0, 29650.0, 43895.0, 40050.0),
        ("ZLT_CORE_PARAPET_E", 55495.0, 29650.0, 55495.0, 40050.0),
    ):
        core_walls.append(WallElement(business_id=make_business_id(project_id, "wall", f"TOWER_CORE:{pname}"), code=pname, start_mm=Point2D(x_mm=px0, y_mm=py0), end_mm=Point2D(x_mm=px1, y_mm=py1), thickness_mm=250.0, base_level="+125.000", top_level="+125.000", top_offset_mm=900.0, material="TOWER_WHITE", source=SourceRef(file=tower_arch_dwg, sheet_id="S17", sheet_title="电梯机房250mm女儿墙", method="deterministic", raw_text=f"{pname} H=900", confirmation_status="confirmed")))

    def _core_arc_poly(hx0: float, hy0: float, hx1: float, r_hub: float, n_pts: int = 20) -> list[Point2D]:
        pts: list[Point2D] = [Point2D(x_mm=round(hx0, 2), y_mm=round(hy0, 2)), Point2D(x_mm=round(hx1, 2), y_mm=round(hy0, 2))]
        for k in range(n_pts + 1):
            px = hx1 - (hx1 - hx0) * (k / n_pts)
            py = tcy - math.sqrt(max(0.0, r_hub * r_hub - (px - tcx) ** 2))
            pts.append(Point2D(x_mm=round(px, 2), y_mm=round(py, 2)))
        return pts

    # Exact 6 CAD openings from TS PROBE 2B in Bucket Elevator & Hoist Hall (44020..55370, north arc hugs circular barrel!)
    bucket_hole_1 = _rect_pts(44820.0, 36050.0, 46720.0, 37150.0)
    bucket_hole_2 = _rect_pts(49145.0, 35650.0, 50245.0, 37550.0)
    bucket_hole_3 = _rect_pts(52745.0, 33050.0, 54645.0, 34150.0)
    hoist_hole = _rect_pts(52350.0, 35500.0, 55250.0, 38350.0)
    pipe_sw = _rect_pts(44100.0, 32460.0, 45500.0, 32960.0)
    pipe_w = _rect_pts(44100.0, 33350.0, 44650.0, 34350.0)
    chute_hole_107 = _rect_pts(47020.0, 36050.0, 47820.0, 37150.0)   # M10115 800x1100 drop opening (east of CORE_L1=46870)
    chute_hole_111 = _rect_pts(51395.0, 33250.0, 52095.0, 33950.0)   # M10114 700x700 drop opening (west of CORE_L3=52245)
    chute_hole_116 = _rect_pts(49345.0, 37600.0, 50045.0, 38300.0)   # L10115->M10113 700x700 drop opening (south of Y=38350 arc)

    def _add_core_beam(tag: str, x1: float, y1: float, x2: float, y2: float, w_mm: float, h_mm: float, lvl: str, sheet: str) -> None:
        sec = SectionSpec(shape="rectangular", width_mm=w_mm, depth_mm=h_mm, raw_text=f"{tag} {int(w_mm)}x{int(h_mm)}")
        core_beams.append(
            BeamElement(
                business_id=make_business_id(project_id, "beam", f"TS_{sheet}:{lvl}:{tag}"),
                code=tag,
                start_mm=Point2D(x_mm=round(x1, 2), y_mm=round(y1, 2)),
                end_mm=Point2D(x_mm=round(x2, 2), y_mm=round(y2, 2)),
                section=sec,
                reference_level=lvl,
                material="C35",
                source=SourceRef(file=tower_struct_dwg, sheet_id=sheet, sheet_title=f"方塔斗提间及核心筒{lvl}楼面梁", method="deterministic", raw_text=sec.raw_text, confirmation_status="confirmed"),
            )
        )

    # Square Core -8.500m waterproof basement raft/floor slab + ±0.000m stair floor + -1.900m elevator pit
    core_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", "ZLT_CORE_BASE_-8.500"), code="ZLT_CORE_BASE_-8.500", boundary_mm=_core_arc_poly(43620.0, 29375.0, 55770.0, 10250.0), thickness_mm=1000.0, reference_level="-8.500", material="C40", source=SourceRef(file=tower_struct_dwg, sheet_id="S01/TA04", sheet_title="方塔-8.500m地下一层全跨防水底板", method="deterministic", raw_text="t=1000mm C40P8", confirmation_status="confirmed")))
    core_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", "CORE_ST_FLOOR_0.000"), code="CORE_ST_FLOOR_0.000", boundary_mm=_rect_pts(44020.0, 29775.0, 49570.0, 32125.0), thickness_mm=180.0, reference_level="±0.000", material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id="S09", sheet_title="±0.000m楼梯间起跑底板(封隔-5.500m)", method="deterministic", raw_text="t=180mm", confirmation_status="confirmed")))
    core_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", "CORE_ELEV_PIT_-1.900"), code="CORE_ELEV_PIT_-1.900", boundary_mm=_rect_pts(53145.0, 29775.0, 55370.0, 32125.0), thickness_mm=300.0, reference_level="±0.000", z_offset_mm=-1900.0, material="C40", source=SourceRef(file=tower_struct_dwg, sheet_id="S09", sheet_title="电梯机坑底板(-1.900m)", method="deterministic", raw_text="电梯机坑 -1.900m", confirmation_status="confirmed")))

    for z_fl in core_main_elevs:
        lvl_name = elev_name_by_val[z_fl]
        slb_t = 180.0 if z_fl <= 0.0 else 120.0
        r_hub = 10250.0 if z_fl <= 14400.0 else 10150.0
        r_beam_hub = 10225.0 if z_fl <= 14400.0 else 10150.0
        if z_fl < 107000.0:
            hall_holes = [bucket_hole_1, bucket_hole_2, bucket_hole_3, hoist_hole, pipe_sw, pipe_w]
        elif z_fl == 107000.0:
            hall_holes = [bucket_hole_1, bucket_hole_2, bucket_hole_3, chute_hole_107, hoist_hole, pipe_sw, pipe_w]
        elif z_fl == 111500.0:
            hall_holes = [bucket_hole_2, bucket_hole_3, chute_hole_111, hoist_hole, pipe_sw, pipe_w]
        elif z_fl == 116000.0:
            hall_holes = [bucket_hole_2, chute_hole_116, hoist_hole, pipe_sw]
        else:
            hall_holes = [hoist_hole, pipe_sw]

        core_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", f"CORE_HALL:{lvl_name}"), code=f"CORE_HALL_{lvl_name}", boundary_mm=_core_arc_poly(44020.0, 32375.0, 55370.0, r_hub), opening_loops_mm=hall_holes, thickness_mm=slb_t, reference_level=lvl_name, material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id="S24-S39", sheet_title="方塔斗提与吊装洞楼板(弧面贴合+实图洞口)", method="deterministic", raw_text=f"方塔楼板 t={int(slb_t)} 洞口={len(hall_holes)}", confirmation_status="confirmed")))
        if z_fl < 0.0:
            core_ab_m55_poly = _pts([
                (44020.0, 29775.0),
                (55370.0, 29775.0),
                (55370.0, 32125.0),
                (50895.0, 32125.0),
                (50895.0, 31125.0),
                (47895.0, 31125.0),
                (47895.0, 32125.0),
                (44020.0, 32125.0),
            ])
            core_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", "CORE_AB_-5.500"), code="CORE_AB_-5.500", boundary_mm=core_ab_m55_poly, thickness_mm=180.0, reference_level="-5.500", material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id="S06/S07", sheet_title="核心筒A~B轴-5.500m全跨楼板(含3000x1000下地下一层钢梯凹口)", method="deterministic", raw_text="板厚180 钢梯洞3000x1000", confirmation_status="confirmed")))
            _add_core_beam("CORE_L6", 47895.0, 31125.0, 50895.0, 31125.0, 250.0, 450.0, "-5.500", "S07")
            _add_core_beam("CORE_L7W", 47895.0, 29775.0, 47895.0, 32125.0, 250.0, 500.0, "-5.500", "S07")
            _add_core_beam("CORE_L7E", 50895.0, 29775.0, 50895.0, 32125.0, 250.0, 500.0, "-5.500", "S07")
        else:
            core_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", f"CORE_LOBBY:{lvl_name}"), code=f"CORE_LOBBY_{lvl_name}", boundary_mm=_rect_pts(49820.0, 29775.0, 52895.0, 32125.0), thickness_mm=slb_t, reference_level=lvl_name, material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id="S06-S44", sheet_title="核心筒中跨合用前室楼板", method="deterministic", raw_text=f"前室板厚{int(slb_t)}", confirmation_status="confirmed")))

        # Square Core CAD Floor Beams across ALL 18 levels (S07, S10, S17, S21, S25, S26, S29, S31..S40, S44)
        def _y_arc_at(x_pos: float, _rb: float = r_beam_hub) -> float:
            return tcy - math.sqrt(max(0.0, _rb * _rb - (x_pos - tcx) ** 2))

        if z_fl < 121500.0:
            sh_core = "S07" if z_fl < 0.0 else ("S10" if z_fl == 0.0 else ("S40" if z_fl == 116000.0 else "S25"))
            p_depth = 650.0 if z_fl <= 0.0 else 600.0
            for btag, bx in (("CORE_L1", 46870.0), ("CORE_L2W", 48995.0), ("CORE_L2E", 50395.0), ("CORE_L3", 52245.0)):
                _add_core_beam(btag, bx, 32250.0, bx, _y_arc_at(bx), 300.0, p_depth, lvl_name, sh_core)
            if z_fl < 116000.0:
                _add_core_beam("CORE_L4W1", 44020.0, 35925.0, 46720.0, 35925.0, 250.0, 400.0, lvl_name, sh_core)
                _add_core_beam("CORE_L4W2", 44020.0, 37275.0, 46720.0, 37275.0, 250.0, 400.0, lvl_name, sh_core)
                if z_fl >= 14400.0:
                    _add_core_beam("CORE_L7W", 44020.0, 38400.0, 46720.0, 38400.0, 250.0, 350.0, lvl_name, sh_core)
                _add_core_beam("CORE_L5", 49145.0, 35550.0, 50245.0, 35550.0, 200.0 if z_fl >= 0.0 else 250.0, 300.0 if z_fl >= 0.0 else 350.0, lvl_name, sh_core)
                _add_core_beam("CORE_L4E1", 52395.0, 32925.0, 55370.0, 32925.0, 250.0, 400.0, lvl_name, sh_core)
                _add_core_beam("CORE_L4E2", 52395.0, 34275.0, 55370.0, 34275.0, 250.0, 400.0, lvl_name, sh_core)
                _add_core_beam("CORE_L4E3", 52395.0, 35375.0, 55370.0, 35375.0, 250.0, 400.0, lvl_name, sh_core)
            else:
                _add_core_beam("CORE_L4W1", 44020.0, 34700.0, 46720.0, 34700.0, 250.0, 400.0, lvl_name, sh_core)
                _add_core_beam("CORE_L4W2", 44020.0, 36700.0, 46720.0, 36700.0, 250.0, 400.0, lvl_name, sh_core)
                _add_core_beam("CORE_L7W", 44020.0, 38170.0, 46720.0, 38170.0, 250.0, 350.0, lvl_name, sh_core)
                _add_core_beam("CORE_L5", 49145.0, 35550.0, 50245.0, 35550.0, 200.0, 300.0, lvl_name, sh_core)
                _add_core_beam("CORE_L4E1", 52395.0, 33750.0, 55370.0, 33750.0, 250.0, 400.0, lvl_name, sh_core)
                _add_core_beam("CORE_L4E3", 52395.0, 35375.0, 55370.0, 35375.0, 250.0, 400.0, lvl_name, sh_core)
        else:
            # +121.900m (S44): 5 heavy N-S 300x800 + L2 300x600 + L3 400x700 + East E-W/N-S trimmers
            for btag, bx, bw, bd in (
                ("CORE_L1_1", 45292.0, 300.0, 800.0),
                ("CORE_L1_2", 46042.0, 300.0, 800.0),
                ("CORE_L1_3", 47042.0, 300.0, 800.0),
                ("CORE_L1_4", 48042.0, 300.0, 800.0),
                ("CORE_L1_5", 48792.0, 300.0, 800.0),
                ("CORE_L2", 50392.0, 300.0, 600.0),
                ("CORE_L3", 51992.0, 400.0, 700.0),
            ):
                _add_core_beam(btag, bx, 32250.0, bx, _y_arc_at(bx), bw, bd, lvl_name, "S44")
            _add_core_beam("CORE_L7", 52192.0, 34179.0, 55367.0, 34179.0, 250.0, 400.0, lvl_name, "S44")
            _add_core_beam("CORE_L6_1", 52192.0, 36179.0, 55367.0, 36179.0, 300.0, 550.0, lvl_name, "S44")
            _add_core_beam("CORE_L6_2", 52192.0, 37959.0, 55367.0, 37959.0, 300.0, 550.0, lvl_name, "S44")
            _add_core_beam("CORE_L5", 52192.0, 38548.0, 55367.0, 38548.0, 300.0, 500.0, lvl_name, "S44")
            _add_core_beam("CORE_L4", 52982.0, 36329.0, 52982.0, 37809.0, 250.0, 350.0, lvl_name, "S44")
            _add_core_beam("CORE_L9", 44017.0, 38205.0, 45142.0, 38205.0, 250.0, 350.0, lvl_name, "S44")

        if z_fl in core_main_elevs:
            all_railings.append(
                RailingElement(
                    business_id=make_business_id(project_id, "railing", f"RL_HOIST:{int(z_fl)}"),
                    code=f"RL_HOIST_{int(z_fl)}",
                    points_3d_mm=[
                        Point3D(x_mm=52300.0, y_mm=38350.0, z_mm=z_fl),
                        Point3D(x_mm=52300.0, y_mm=35450.0, z_mm=z_fl),
                        Point3D(x_mm=55250.0, y_mm=35450.0, z_mm=z_fl),
                    ],
                    height_mm=1100.0,
                    material="RAILING_STEEL",
                    source=SourceRef(file=tower_arch_dwg, sheet_id="S14-S16", sheet_title="方塔吊装孔临边防护栏杆", method="deterministic", raw_text="吊装孔栏杆 H=1100", confirmation_status="confirmed"),
                )
            )

    # Granulating tower top parapet guardrail (open across South square-tower junction -54.88..234.88 deg for personnel access)
    zlt_top_rail_pts = [
        Point3D(
            x_mm=round(tcx + 10150.0 * math.cos(math.radians(-54.88 + 289.76 * k / 56)), 2),
            y_mm=round(tcy + 10150.0 * math.sin(math.radians(-54.88 + 289.76 * k / 56)), 2),
            z_mm=123100.0,
        )
        for k in range(57)
    ]
    all_railings.extend([
        RailingElement(
            business_id=make_business_id(project_id, "railing", "RL_ZLT_TOP_PARAPET"),
            code="RL_ZLT_TOP_PARAPET",
            points_3d_mm=zlt_top_rail_pts,
            height_mm=1100.0,
            material="RAILING_STEEL",
            source=SourceRef(file=tower_arch_dwg, sheet_id="S17", sheet_title="造粒塔顶部女儿墙防护栏杆", method="deterministic", raw_text="圆塔顶护栏 H=1100", confirmation_status="confirmed"),
        ),
        RailingElement(
            business_id=make_business_id(project_id, "railing", "RL_CORE_TOP_PARAPET"),
            code="RL_CORE_TOP_PARAPET",
            points_3d_mm=[
                Point3D(x_mm=43895.0, y_mm=40050.0, z_mm=125900.0),
                Point3D(x_mm=43895.0, y_mm=29650.0, z_mm=125900.0),
                Point3D(x_mm=55495.0, y_mm=29650.0, z_mm=125900.0),
                Point3D(x_mm=55495.0, y_mm=40050.0, z_mm=125900.0),
            ],
            height_mm=1100.0,
            material="RAILING_STEEL",
            source=SourceRef(file=tower_arch_dwg, sheet_id="S17", sheet_title="方塔顶部女儿墙临边防护栏杆", method="deterministic", raw_text="方塔顶护栏 H=1100", confirmation_status="confirmed"),
        ),
        RailingElement(
            business_id=make_business_id(project_id, "railing", "RL_CORE_ROOF_125_EDGE"),
            code="RL_CORE_ROOF_125_EDGE",
            points_3d_mm=[
                Point3D(x_mm=43895.0, y_mm=32375.0, z_mm=125000.0),
                Point3D(x_mm=52000.0, y_mm=32375.0, z_mm=125000.0),
                Point3D(x_mm=52000.0, y_mm=38450.0, z_mm=125000.0),
                Point3D(x_mm=55495.0, y_mm=38450.0, z_mm=125000.0),
            ],
            height_mm=1100.0,
            material="RAILING_STEEL",
            source=SourceRef(file=tower_arch_dwg, sheet_id="S17", sheet_title="方塔125.0m屋面内临边护栏", method="deterministic", raw_text="方塔屋面内临边护栏 H=1100", confirmation_status="confirmed"),
        ),
        RailingElement(
            business_id=make_business_id(project_id, "railing", "RL_ZLT_121_WEIR_C"),
            code="RL_ZLT_121_WEIR_C",
            points_3d_mm=[
                Point3D(x_mm=46195.0, y_mm=57867.0, z_mm=122500.0),
                Point3D(x_mm=46195.0, y_mm=39550.0, z_mm=122500.0),
                Point3D(x_mm=53195.0, y_mm=39550.0, z_mm=122500.0),
                Point3D(x_mm=53195.0, y_mm=57867.0, z_mm=122500.0),
            ],
            height_mm=1100.0,
            material="RAILING_STEEL",
            source=SourceRef(file=tower_arch_dwg, sheet_id="S17", sheet_title="顶层中部镂空围堰护栏", method="deterministic", raw_text="121.9m围堰护栏 H=1100", confirmation_status="confirmed"),
        ),
        RailingElement(
            business_id=make_business_id(project_id, "railing", "RL_ZLT_121_WEIR_W"),
            code="RL_ZLT_121_WEIR_W",
            points_3d_mm=[
                Point3D(x_mm=46195.0, y_mm=43500.0, z_mm=122500.0),
                Point3D(x_mm=43195.0, y_mm=43500.0, z_mm=122500.0),
                Point3D(x_mm=43195.0, y_mm=53500.0, z_mm=122500.0),
                Point3D(x_mm=46195.0, y_mm=53500.0, z_mm=122500.0),
            ],
            height_mm=1100.0,
            material="RAILING_STEEL",
            source=SourceRef(file=tower_arch_dwg, sheet_id="S17", sheet_title="顶层西侧镂空围堰护栏", method="deterministic", raw_text="121.9m西围堰护栏 H=1100", confirmation_status="confirmed"),
        ),
        RailingElement(
            business_id=make_business_id(project_id, "railing", "RL_ZLT_121_WEIR_E"),
            code="RL_ZLT_121_WEIR_E",
            points_3d_mm=[
                Point3D(x_mm=53195.0, y_mm=43500.0, z_mm=122500.0),
                Point3D(x_mm=56195.0, y_mm=43500.0, z_mm=122500.0),
                Point3D(x_mm=56195.0, y_mm=53500.0, z_mm=122500.0),
                Point3D(x_mm=53195.0, y_mm=53500.0, z_mm=122500.0),
            ],
            height_mm=1100.0,
            material="RAILING_STEEL",
            source=SourceRef(file=tower_arch_dwg, sheet_id="S17", sheet_title="顶层东侧镂空围堰护栏", method="deterministic", raw_text="121.9m东围堰护栏 H=1100", confirmation_status="confirmed"),
        ),
    ])

    core_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", "CORE_ELEV_MROOM"), code="CORE_ELEV_121.9", boundary_mm=_rect_pts(53145.0, 29775.0, 55370.0, 32125.0), thickness_mm=150.0, reference_level="+121.900", material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id="S43-S44", sheet_title="东跨电梯机房底板", method="deterministic", raw_text="电梯机房板厚150", confirmation_status="confirmed")))
    # +125.000m L-shaped roof slab covering stairwell/lobby/elevator machine room (Y<=32375) + east hoist bay (X>=52000), leaving west roof open to sky for 高位水箱
    core_roof_l_pts = [
        Point2D(x_mm=43895.0, y_mm=29650.0),
        Point2D(x_mm=55495.0, y_mm=29650.0),
        Point2D(x_mm=55495.0, y_mm=38450.0),
        Point2D(x_mm=52000.0, y_mm=38450.0),
        Point2D(x_mm=52000.0, y_mm=32375.0),
        Point2D(x_mm=43895.0, y_mm=32375.0),
    ]
    core_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", "CORE_ROOF_125"), code="CORE_ROOF_125", boundary_mm=core_roof_l_pts, thickness_mm=120.0, reference_level="+125.000", material="C35", source=SourceRef(file=tower_struct_dwg, sheet_id="S45", sheet_title="125.000m楼梯电梯井及吊装井屋顶板(避让高位水箱)", method="deterministic", raw_text="屋顶板厚120", confirmation_status="confirmed")))
    # +125.000m Roof Structural Beams (S45 HY202609G-JG101A-47)
    _add_core_beam("CORE_ROOF_WKL2_B", 43895.0, 32250.0, 55495.0, 32250.0, 250.0, 500.0, "+125.000", "S45")
    _add_core_beam("CORE_ROOF_WKL2_NS", 51995.0, 32250.0, 51995.0, tcy - math.sqrt(10150.0**2 - (51995.0 - tcx) ** 2), 250.0, 500.0, "+125.000", "S45")
    _add_core_beam("CORE_ROOF_L1_W", 47835.0, 29775.0, 47835.0, 32250.0, 250.0, 450.0, "+125.000", "S45")
    _add_core_beam("CORE_ROOF_L2_1", 52120.0, 34200.0, 55370.0, 34200.0, 250.0, 400.0, "+125.000", "S45")
    _add_core_beam("CORE_ROOF_L2_2", 52120.0, 36200.0, 55370.0, 36200.0, 250.0, 400.0, "+125.000", "S45")
    _add_core_beam("CORE_ROOF_WKL1_E", 52120.0, 38100.0, 55370.0, 38100.0, 250.0, 400.0, "+125.000", "S45")

    # Real Stepped Double-Run Stairs (±0.000m -> +121.900m) + Basement Steel Stair (-8.500m -> -5.500m)
    tl1_sec = SectionSpec(shape="rectangular", width_mm=250.0, depth_mm=500.0, raw_text="TL-1 250x500")
    tl2_sec = SectionSpec(shape="rectangular", width_mm=250.0, depth_mm=400.0, raw_text="TL-2 250x400")
    core_stair_elevs = [z for z in core_main_elevs if z >= 0.0]
    turn_idx = 0
    for idx_i in range(len(core_stair_elevs) - 1):
        z_start, z_end = core_stair_elevs[idx_i], core_stair_elevs[idx_i + 1]
        n_turns = max(1, round((z_end - z_start) / 3600.0))
        dz_turn = (z_end - z_start) / n_turns
        for k in range(n_turns):
            turn_idx += 1
            z0 = round(z_start + dz_turn * k, 2)
            z1 = round(z_start + dz_turn * (k + 1), 2)
            z_mid = round((z0 + z1) / 2.0, 2)
            b_lvl, b_elev = _nearest_base_level(z0)
            m_lvl, m_elev = _nearest_base_level(z_mid)

            core_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", f"ST_LAND_E:{turn_idx}"), code=f"ST_LE_{turn_idx}", boundary_mm=_rect_pts(48270.0, 29775.0, 49570.0, 32125.0), thickness_mm=120.0, reference_level=b_lvl, z_offset_mm=round(z0 - b_elev, 2), material="STAIR_C30", source=SourceRef(file=tower_struct_dwg, sheet_id="S57-S59", sheet_title="楼梯层间休息平台", method="deterministic", raw_text="PTB δ=120", confirmation_status="confirmed")))
            core_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", f"ST_LAND_W:{turn_idx}"), code=f"ST_LW_{turn_idx}", boundary_mm=_rect_pts(44020.0, 29775.0, 45320.0, 32125.0), thickness_mm=120.0, reference_level=m_lvl, z_offset_mm=round(z_mid - m_elev, 2), material="STAIR_C30", source=SourceRef(file=tower_struct_dwg, sheet_id="S57-S59", sheet_title="楼梯中间转角平台", method="deterministic", raw_text="PTB δ=120", confirmation_status="confirmed")))

            core_stairs.append(StairFlightElement(business_id=make_business_id(project_id, "stair", f"ST_RUN1:{turn_idx}"), code=f"ST_R1_{turn_idx}", start_mm=Point2D(x_mm=48270.0, y_mm=31572.5), end_mm=Point2D(x_mm=45320.0, y_mm=31572.5), width_mm=1105.0, base_level=b_lvl, base_offset_mm=round(z0 - b_elev, 2), rise_mm=round(z_mid - z0, 2), step_count=10, waist_thickness_mm=150.0, material="STAIR_C30", source=SourceRef(file=tower_struct_dwg, sheet_id="S57-S59", sheet_title="楼梯第一跑实心踏步梯段", method="deterministic", raw_text="10步双跑梯段", confirmation_status="confirmed")))
            core_stairs.append(StairFlightElement(business_id=make_business_id(project_id, "stair", f"ST_RUN2:{turn_idx}"), code=f"ST_R2_{turn_idx}", start_mm=Point2D(x_mm=45320.0, y_mm=30327.5), end_mm=Point2D(x_mm=48270.0, y_mm=30327.5), width_mm=1105.0, base_level=m_lvl, base_offset_mm=round(z_mid - m_elev, 2), rise_mm=round(z1 - z_mid, 2), step_count=10, waist_thickness_mm=150.0, material="STAIR_C30", source=SourceRef(file=tower_struct_dwg, sheet_id="S57-S59", sheet_title="楼梯第二跑实心踏步梯段", method="deterministic", raw_text="10步双跑梯段", confirmation_status="confirmed")))

            all_railings.append(
                RailingElement(
                    business_id=make_business_id(project_id, "railing", f"RL_ST:{turn_idx}"),
                    code=f"RL_ST_{turn_idx}",
                    points_3d_mm=[
                        Point3D(x_mm=48270.0, y_mm=31020.0, z_mm=z0),
                        Point3D(x_mm=45320.0, y_mm=31020.0, z_mm=z_mid),
                        Point3D(x_mm=45320.0, y_mm=30880.0, z_mm=z_mid),
                        Point3D(x_mm=48270.0, y_mm=30880.0, z_mm=z1),
                    ],
                    height_mm=1100.0,
                    material="RAILING_STEEL",
                    source=SourceRef(file=tower_arch_dwg, sheet_id="S24-S25", sheet_title="楼梯间内井护栏与扶手", method="deterministic", raw_text="楼梯扶手 H=1100", confirmation_status="confirmed"),
                )
            )
            core_beams.append(BeamElement(business_id=make_business_id(project_id, "beam", f"ST_TL1:{turn_idx}"), code=f"TL-1_{turn_idx}", start_mm=Point2D(x_mm=48270.0, y_mm=29775.0), end_mm=Point2D(x_mm=48270.0, y_mm=32125.0), section=tl1_sec, reference_level=b_lvl, z_offset_mm=round(z0 - b_elev, 2), end_z_offset_mm=round(z0 - b_elev, 2), material="C30", source=SourceRef(file=tower_struct_dwg, sheet_id="S57-S58", sheet_title="楼梯梯梁", method="deterministic", raw_text="TL-1 250x500", confirmation_status="confirmed")))
            core_beams.append(BeamElement(business_id=make_business_id(project_id, "beam", f"ST_TL2:{turn_idx}"), code=f"TL-2_{turn_idx}", start_mm=Point2D(x_mm=45320.0, y_mm=29775.0), end_mm=Point2D(x_mm=45320.0, y_mm=32125.0), section=tl2_sec, reference_level=m_lvl, z_offset_mm=round(z_mid - m_elev, 2), end_z_offset_mm=round(z_mid - m_elev, 2), material="C30", source=SourceRef(file=tower_struct_dwg, sheet_id="S57-S58", sheet_title="楼梯平台梁", method="deterministic", raw_text="TL-2 250x400", confirmation_status="confirmed")))

    core_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", "ST_LAND_TOP_121.9"), code="ST_LE_TOP", boundary_mm=_rect_pts(48270.0, 29775.0, 49570.0, 32125.0), thickness_mm=120.0, reference_level="+121.900", material="STAIR_C30", source=SourceRef(file=tower_struct_dwg, sheet_id="S58", sheet_title="121.900m顶层楼梯平台", method="deterministic", raw_text="PTB δ=120", confirmation_status="confirmed")))
    # -8.500m -> -5.500m Basement Steel Stair (15J401 T2B08a-3.0, X=47895->50895, w=800mm) + Guardrail
    core_stairs.append(
        StairFlightElement(
            business_id=make_business_id(project_id, "stair", "CORE_ST_B1"),
            code="CORE_ST_B1",
            start_mm=Point2D(x_mm=47895.0, y_mm=31625.0),
            end_mm=Point2D(x_mm=50895.0, y_mm=31625.0),
            width_mm=800.0,
            base_level="-8.500",
            base_offset_mm=0.0,
            rise_mm=3000.0,
            step_count=15,
            waist_thickness_mm=120.0,
            material="Q235B",
            source=SourceRef(file=tower_arch_dwg, sheet_id="TA04/TS10", sheet_title="方塔地下一层钢梯(-8.500m~-5.500m)", method="deterministic", raw_text="参15J401 T2B08a-3.0 地下一层钢梯 -8.500m~-5.500m", confirmation_status="confirmed"),
        )
    )
    all_railings.append(
        RailingElement(
            business_id=make_business_id(project_id, "railing", "RL_CORE_ST_B1"),
            code="RL_CORE_ST_B1",
            points_3d_mm=[
                Point3D(x_mm=47895.0, y_mm=31225.0, z_mm=-8500.0),
                Point3D(x_mm=50895.0, y_mm=31225.0, z_mm=-5500.0),
                Point3D(x_mm=50895.0, y_mm=31125.0, z_mm=-5500.0),
                Point3D(x_mm=47895.0, y_mm=31125.0, z_mm=-5500.0),
                Point3D(x_mm=47895.0, y_mm=32125.0, z_mm=-5500.0),
            ],
            height_mm=1100.0,
            material="RAILING_STEEL",
            source=SourceRef(file=tower_arch_dwg, sheet_id="TA04/TA05", sheet_title="方塔地下一层钢梯扶手及-5.500m洞口护栏", method="deterministic", raw_text="钢梯栏杆 H=1100", confirmation_status="confirmed"),
        )
    )

    # 10. Dedusting Silos & East Equipment Pedestals (equip_fdn S02)
    equip_walls: list[WallElement] = []
    equip_slabs: list[SlabElement] = []
    for silo in DEDUSTING_SILOS:
        r_mid = (silo["r_outer_mm"] + silo["r_inner_mm"]) / 2.0
        thick = silo["r_outer_mm"] - silo["r_inner_mm"]
        equip_walls.extend(_arc_wall_pair(project_id=project_id, code_prefix=silo["code"], cx=silo["cx_mm"], cy=silo["cy_mm"], radius=r_mid, thickness_mm=thick, base_level="-1.200", top_level="±0.000", material="C30", source_file=str(equip_dwg.name), sheet_id="S02", sheet_title="设备基础平面布置图"))
        equip_slabs.append(SlabElement(business_id=make_business_id(project_id, "slab", f"EQ_PAD:{silo['code']}"), code=f"{silo['code']}_PAD", boundary_mm=_circle_polygon(silo["cx_mm"], silo["cy_mm"], silo["r_outer_mm"], 24), thickness_mm=400.0, reference_level="-1.200", z_offset_mm=400.0, material="C30", source=SourceRef(file=str(equip_dwg.name), sheet_id="S02", sheet_title="设备基础平面布置图", method="deterministic", raw_text=f"{silo['code']} Base Pad t=400", confirmation_status="confirmed")))

    equip_doc = parse_dxf(equip_dxf)
    eq_sheet = split_sheets(equip_doc)[1]
    eq_grids, eq_offset, _ = detect_grids(eq_sheet, project_id="eq", source_file=str(equip_dxf))
    y_A_eq = next((g.start_mm.y_mm for g in eq_grids if g.name == "A"), 0.0)
    raw_eq_fdns, _, _ = detect_foundations(eq_sheet, project_id=project_id, source_file=str(equip_dxf), origin_offset=eq_offset, columns=[], default_level_name="-1.200", foundation_schedule={"*": {"thickness_mm": 800.0}})
    east_equip_fdns: list[FoundationElement] = []
    for idx, fnd in enumerate(raw_eq_fdns, 1):
        wx, wy = round(fnd.center_mm.x_mm, 2), round(fnd.center_mm.y_mm - y_A_eq, 2)
        if wx <= 70000.0:
            continue
        code = f"EQ_DJ{idx}"
        east_equip_fdns.append(FoundationElement(business_id=make_business_id(project_id, "foundation", f"EQ_S02:{code}:{round(wx)}_{round(wy)}"), code=code, center_mm=Point2D(x_mm=wx, y_mm=wy), width_mm=fnd.width_mm, length_mm=fnd.length_mm, thickness_mm=800.0, level_name="-1.200", elevation_offset_mm=0.0, rotation_deg=fnd.rotation_deg, material="C30", source=SourceRef(file=str(equip_dwg.name), sheet_id="S02", sheet_title="设备基础平面布置图", method="schedule_binding", raw_text=f"{code} {int(fnd.width_mm)}x{int(fnd.length_mm)}x800", confirmation_status="confirmed")))

    # 11. Reused Process Frame (利旧框架: Concrete C30/C35 + Steel Q355B + Exact Voids + NWD Pipe Clearance)
    lj_cols, lj_beams, lj_walls, lj_slabs, lj_fdns, lj_stairs, lj_railings = _build_reused_frame_elements(project_id)

    # 12. Process Equipment (工艺施工图1016 全厂116项~138台设备 + 管口对接)
    process_equipments = build_yuntianhua_process_equipment(project_id)

    master_grids = list(model_s07.grids)
    master_unconfirmed = list(model_s07.unconfirmed_items) + [u for u in model_s06.unconfirmed_items if u.element_kind == "foundation"]
    master_failures = list(model_s07.recognition_failures) + [f for f in model_s06.recognition_failures if f.element_kind == "foundation"]

    if visible_only:
        elev_lookup = dict(MASTER_ELEVATIONS_MM)
        # 1) Remove all buried footings (S06 plant + east equipment + reused-frame)
        aligned_s06_footings = []
        east_equip_fdns = []
        lj_fdns = []
        # 2) Remove buried tie beams below EL ±0.000m (JLL1/2/3 & unlabeled -0.300m tie beams)
        plant_jll_beams = []
        # 3) Remove buried dedusting silo ring foundations & pads (-1.200m ~ ±0.000m)
        equip_walls = []
        equip_slabs = []
        # 4) Remove concrete blinding layers buried underneath pit raft slabs (keep visible pit rafts/walls/platforms/roofs)
        pit_slabs = [s for s in pit_slabs if not s.code.startswith("DK_BLIND_")]
        # 5) Trim buried column stubs below ±0.000m up to ±0.000m while keeping visible pit/core basement columns intact
        full_columns = [
            c.model_copy(update={"base_level": "±0.000", "base_offset_mm": 0.0})
            if elev_lookup.get(c.base_level, 0.0) + c.base_offset_mm < -1.0
            else c
            for c in full_columns
        ]
        lj_cols = [
            c.model_copy(update={"base_level": "±0.000", "base_offset_mm": 0.0})
            if c.code != "LJ_PITS_GZ" and elev_lookup.get(c.base_level, 0.0) + c.base_offset_mm < -1.0
            else c
            for c in lj_cols
        ]
        # 6) Remove all structural grid lines
        master_grids = []
        # 7) Clear buried unconfirmed items & recognition failures
        master_unconfirmed = []
        master_failures = []

    merged_columns = full_columns + pit_cols + tower_cols + lj_cols
    merged_beams = plant_jll_beams + super_beams + pit_beams + tower_beams + core_beams + lj_beams
    merged_walls = pit_walls + plant_env_walls + tower_walls + core_walls + equip_walls + lj_walls
    merged_slabs = plant_ground_slabs + pit_slabs + plant_roof_slabs + tower_slabs + core_slabs + equip_slabs + lj_slabs
    merged_foundations = aligned_s06_footings + east_equip_fdns + lj_fdns
    merged_stairs = core_stairs + tower_stairs + pit_stairs + lj_stairs
    all_railings = all_railings + pit_railings + lj_railings

    # 13. Connect solids transfer chutes and calibrate 0mm NWD piping tie-ins (after all structural obstacles assembled)
    chutes_added = add_solid_transfer_chutes(
        process_equipments, merged_slabs, merged_columns, merged_walls, dict(MASTER_ELEVATIONS_MM)
    )
    tiein_stats = attach_zero_gap_nwd_tieins(
        process_equipments, merged_slabs, merged_columns, merged_walls, dict(MASTER_ELEVATIONS_MM)
    )

    process_equipments.extend([
        EquipmentElement(
            business_id=make_business_id(project_id, "equipment", "PLANT_LAD_WT3C"),
            code="PLANT_LAD_WT3C",
            name="厂房东山墙室外上屋面钢爬梯 WT3c-14.4",
            equipment_type="architectural_ladder",
            zone="plant",
            spec="15J401 WT3c-14.4 护笼直爬梯",
            material="RAILING_STEEL",
            anchor_mm=Point3D(x_mm=69960.0, y_mm=31200.0, z_mm=0.0),
            primitives=[EquipmentPrimitive(shape="box", part_role="ladder", center_mm=Point3D(x_mm=69960.0, y_mm=31200.0, z_mm=7200.0), size_x_mm=600.0, size_y_mm=600.0, size_z_mm=14400.0, material="RAILING_STEEL")],
            nozzles=[],
            source=SourceRef(file=plant_arch_dwg, sheet_id="A-PLAN", sheet_title="15J401 WT3c-14.4 室外钢爬梯", method="deterministic", raw_text="WT3c-14.4", confirmation_status="confirmed"),
        ),
        EquipmentElement(
            business_id=make_business_id(project_id, "equipment", "PLANT_LAD_WT2A"),
            code="PLANT_LAD_WT2A",
            name="厂房高跨高低错屋面室外钢爬梯 WT2a-4.80",
            equipment_type="architectural_ladder",
            zone="plant",
            spec="15J401 WT2a-4.80 护笼直爬梯",
            material="RAILING_STEEL",
            anchor_mm=Point3D(x_mm=64250.0, y_mm=29710.0, z_mm=11520.0),
            primitives=[EquipmentPrimitive(shape="box", part_role="ladder", center_mm=Point3D(x_mm=64250.0, y_mm=29710.0, z_mm=13000.0), size_x_mm=600.0, size_y_mm=600.0, size_z_mm=3200.0, material="RAILING_STEEL")],
            nozzles=[],
            source=SourceRef(file=plant_arch_dwg, sheet_id="A-ROOF", sheet_title="15J401 WT2a-4.80 室外钢爬梯", method="deterministic", raw_text="WT2a-4.80", confirmation_status="confirmed"),
        ),
    ])

    process_equipments.extend(
        _build_plant_gutters_and_downspouts(
            project_id,
            plant_arch_dwg,
            masters_dir=cfg.project_root / "output" / project_id / "cadquery_parts" / "_masters",
        )
    )
    process_equipments.extend(
        _build_process_transfer_chutes(
            project_id,
            "云天化工艺施工图纸1016.dwg",
            masters_dir=cfg.project_root / "output" / project_id / "cadquery_parts" / "_masters",
        )
    )

    process_equipments.append(
        EquipmentElement(
            business_id=make_business_id(project_id, "equipment", "ZLT_LOGO_YTH"),
            code="ZLT_LOGO_YTH",
            name="造粒塔东立面云天化企业标识与竖排字",
            equipment_type="architectural_signage",
            zone="tower",
            spec="R=10.325m 弧面立体标识 (Z=+70.8~+114.6m)",
            material="TOWER_LOGO_BLUE",
            anchor_mm=Point3D(x_mm=tcx + 10325.0, y_mm=tcy, z_mm=96500.0),
            primitives=[
                EquipmentPrimitive(shape="box", part_role="signage_emblem", center_mm=Point3D(x_mm=tcx + 10325.0, y_mm=tcy, z_mm=111100.0), size_x_mm=40.0, size_y_mm=5200.0, size_z_mm=5200.0, material="TOWER_LOGO_BLUE"),
                EquipmentPrimitive(shape="box", part_role="signage_gold", center_mm=Point3D(x_mm=tcx + 10335.0, y_mm=tcy, z_mm=111100.0), size_x_mm=30.0, size_y_mm=1950.0, size_z_mm=1950.0, material="TOWER_LOGO_GOLD"),
                EquipmentPrimitive(shape="box", part_role="signage_header", center_mm=Point3D(x_mm=tcx + 10325.0, y_mm=tcy, z_mm=104750.0), size_x_mm=40.0, size_y_mm=8200.0, size_z_mm=2600.0, material="TOWER_LOGO_BLUE"),
                EquipmentPrimitive(shape="box", part_role="signage_text", center_mm=Point3D(x_mm=tcx + 10325.0, y_mm=tcy, z_mm=85600.0), size_x_mm=40.0, size_y_mm=6800.0, size_z_mm=29400.0, material="TOWER_LOGO_BLUE"),
            ],
            nozzles=[],
            source=SourceRef(file=tower_arch_dwg, sheet_id="COAT", sheet_title="造粒塔东立面云天化集团企业标识", method="deterministic", raw_text="ZLT_LOGO_YTH", confirmation_status="confirmed"),
        )
    )

    master_model = StructuralProjectModel(
        project_id=project_id,
        model_version="v1",
        source_dwg=str(plant_dwg),
        source_dxf=str(plant_dxf.resolve()),
        selected_sheet=model_s07.selected_sheet.model_copy(update={"title": "青海云天化高塔复合肥全厂总装（土建+钢结构+工艺设备+管线协同）"}) if model_s07.selected_sheet else None,
        cad_origin_offset_mm=model_s07.cad_origin_offset_mm,
        levels=master_levels,
        grids=master_grids,
        columns=merged_columns,
        beams=merged_beams,
        walls=merged_walls,
        slabs=merged_slabs,
        foundations=merged_foundations,
        stairs=merged_stairs,
        railings=all_railings,
        equipments=process_equipments,
        unconfirmed_items=master_unconfirmed,
        recognition_failures=master_failures,
        metadata={
            "visible_only": visible_only,
            "assembly_scope": [
                "plant_substructure",
                "plant_0_000m_concrete_ground_floor",
                "plant_stepped_portal_frame_purlins_girts_bracing_wind_cols",
                "plant_cladding_walls_and_sloped_roof_panels",
                "underground_feeding_pit_rafts_walls_roof_stairs_steel_platforms",
                "granulating_tower_tapered_450_to_300_louvers_scraper_trays_equipment_floors",
                "core_tapered_400_to_250_six_holes_stepped_stairs_and_railings",
                "dedusting_equipment",
                "reused_process_frame_concrete_and_steel",
                "process_equipment_116_items",
            ],
            "auto_foundation_schedule": auto_fdn_sched,
            "cross_sheet_passed": cross_report.passed,
            "cross_sheet_discrepancies": len(cross_report.discrepancies),
        },
    )

    stats = {
        "site_origin": build_site_origin_manifest(),
        "auto_foundation_schedule": auto_fdn_sched,
        "cross_sheet_report": cross_report,
        "breakdown": {
            "plant_columns": len(full_columns),
            "pit_columns": len(pit_cols),
            "tower_scraper_and_equip_columns": len(tower_cols),
            "reused_frame_columns": len(lj_cols),
            "plant_jll_beams": len([b for b in plant_jll_beams if b.source.confirmation_status == "confirmed"]),
            "plant_roof_frame_purlins_girts_bracing": len(super_beams),
            "pit_beams": len(pit_beams),
            "tower_tray_walkway_equip_beams": len(tower_beams),
            "core_and_stair_beams": len(core_beams),
            "reused_frame_beams": len(lj_beams),
            "pit_retaining_and_stairhead_walls": len(pit_walls),
            "plant_cladding_and_plinth_walls": len(plant_env_walls),
            "tower_barrel_and_curb_walls": len(tower_walls),
            "core_outer_and_partition_walls": len(core_walls),
            "dedusting_ring_walls": len(equip_walls),
            "reused_frame_pit_walls": len(lj_walls),
            "plant_ground_slab": len(plant_ground_slabs),
            "pit_raft_and_roof_slabs": len(pit_slabs),
            "pit_steel_platforms": sum(1 for s in pit_slabs if s.code.startswith("DK_PLAT_")),
            "plant_sloped_roof_and_canopies": len(plant_roof_slabs),
            "tower_tray_walkway_equip_slabs": len(tower_slabs),
            "core_hall_and_landing_slabs": len(core_slabs),
            "dedusting_pads": len(equip_slabs),
            "reused_frame_slabs_and_roofs": len(lj_slabs),
            "stair_flights": len(merged_stairs),
            "pit_stairs": len(pit_stairs),
            "reused_frame_stairs": len(lj_stairs),
            "safety_railings": len(all_railings),
            "reused_frame_railings": len(lj_railings),
            "s06_confirmed_footings": len([f for f in aligned_s06_footings if f.source.confirmation_status == "confirmed"]),
            "east_equipment_footings": len(east_equip_fdns),
            "reused_frame_footings": len(lj_fdns),
            "process_equipments": len(process_equipments),
            "process_equipments_pit": sum(1 for e in process_equipments if e.zone == "pit"),
            "process_equipments_plant": sum(1 for e in process_equipments if e.zone == "plant"),
            "process_equipments_tower": sum(1 for e in process_equipments if e.zone == "tower"),
            "process_equipments_reused_frame": sum(1 for e in process_equipments if e.zone == "reused_frame"),
            "solid_transfer_chutes_added": chutes_added,
            "nwd_tieins_total": tiein_stats["tieins_total"],
            "nwd_tieins_swept_bridges": tiein_stats["swept_bridges"],
        },
    }
    return master_model, stats
