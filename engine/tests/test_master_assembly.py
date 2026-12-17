from __future__ import annotations

import math
from pathlib import Path

from bim_ai_studio.cad.nwd_extractor import extract_nwd_piping_mesh
from bim_ai_studio.ifc.exporter import export_structural_model_to_ifc4
from bim_ai_studio.ifc.verifier import verify_ifc_against_model
from bim_ai_studio.pipeline.master_assembler import (
    MASTER_ELEVATIONS_MM,
    TOWER_CENTER,
    build_site_origin_manifest,
    build_unified_master_model,
)
from bim_ai_studio.revit_client.mock_adapter import MockRevitAdapter
from bim_ai_studio.schema.models import (
    BeamElement,
    Point2D,
    Point3D,
    RailingElement,
    SectionSpec,
    SlabElement,
    SourceRef,
    StairFlightElement,
    WallElement,
    WallOpening,
)
from bim_ai_studio.validation.validator import validate_structural_model


def test_site_origin_and_unified_master_assembly(tmp_path):
    origin = build_site_origin_manifest()
    assert origin["granulating_tower"]["center_mm"] == {"x_mm": 49695.0, "y_mm": 48500.0}
    assert origin["feeding_pit_transform"]["scale"] == 0.5
    assert origin["feeding_pit_transform"]["dy_mm"] == 22500.0
    assert len(origin["dedusting_silos_mm"]) == 2

    model, stats = build_unified_master_model()
    assert model.project_id == "yuntianhua_master"
    assert len(model.levels) >= 35
    assert stats["breakdown"]["plant_roof_frame_purlins_girts_bracing"] >= 200
    assert stats["breakdown"]["plant_cladding_and_plinth_walls"] >= 20
    assert stats["breakdown"]["plant_sloped_roof_and_canopies"] == 6
    assert stats["breakdown"]["tower_scraper_and_equip_columns"] == 89  # +8 for A10108A/B steel support frames
    assert stats["breakdown"]["tower_tray_walkway_equip_slabs"] == 47  # 46 - 3 old 121.9 + 3 perimeter ring 121.9 + 1 exterior 97.93m walkway
    assert stats["breakdown"]["core_hall_and_landing_slabs"] >= 100
    assert stats["breakdown"]["stair_flights"] >= 66
    assert stats["breakdown"]["pit_stairs"] == 7
    assert stats["breakdown"]["pit_steel_platforms"] == 1
    assert stats["breakdown"]["safety_railings"] >= 85
    assert stats["breakdown"]["dedusting_ring_walls"] == 0
    assert stats["breakdown"]["east_equipment_footings"] == 0
    assert stats["breakdown"]["s06_confirmed_footings"] == 0
    assert stats["breakdown"]["reused_frame_footings"] == 0
    assert stats["breakdown"]["plant_jll_beams"] == 0
    assert len(model.grids) == 0
    assert len(model.foundations) == 0

    # Check plant non-clashing cladding offset (+400mm), closed roof ridge at Y=30000, purlin clearance, and ZERO girt-opening overlap
    wall_codes = {w.code for w in model.walls}
    slab_codes = {s.code for s in model.slabs}
    beam_codes = {b.code for b in model.beams}
    rail_codes = {r.code for r in model.railings}
    elev_map = dict(MASTER_ELEVATIONS_MM)
    tcx, tcy = TOWER_CENTER

    assert {"CLAD_A", "CLAD_JL", "CLAD_JH", "CLAD_1_S", "CLAD_STEP_6"} <= wall_codes
    assert {"ROOF_SOUTH", "ROOF_NW", "ROOF_NE", "YP1_1", "YP1_2", "YP1_3"} <= slab_codes
    clad_a = next(w for w in model.walls if w.code == "CLAD_A")
    assert clad_a.start_mm.y_mm == -400.0
    assert {o.code for o in clad_a.openings if o.code.startswith("JLM6050")} == {"JLM6050_1", "JLM6050_2", "JLM6050_3"}
    assert all(s.z_offset_mm == 340.0 for s in model.slabs if s.code.startswith("ROOF_"))

    # Fix 2: Roof ridge closure & step walls flush (+340mm)
    roof_s = next(s for s in model.slabs if s.code == "ROOF_SOUTH")
    roof_nw = next(s for s in model.slabs if s.code == "ROOF_NW")
    roof_ne = next(s for s in model.slabs if s.code == "ROOF_NE")
    assert max(p.y_mm for p in roof_s.boundary_mm) >= 30000.0
    assert min(p.y_mm for p in roof_nw.boundary_mm) <= 30000.0 and max(p.x_mm for p in roof_nw.boundary_mm) >= 38320.0
    assert min(p.y_mm for p in roof_ne.boundary_mm) <= 30000.0 and min(p.x_mm for p in roof_ne.boundary_mm) <= 38320.0
    for step_code in ("CLAD_STEP_EW", "CLAD_STEP_EE"):
        assert next(w for w in model.walls if w.code == step_code).top_offset_mm == 340.0

    # Fix 3: ZERO 3D overlap between any QXL1 girt and any door/window opening on all 7 CLAD_* facades
    south_wxl = [b for b in model.beams if b.code == "WXL1" and b.reference_level == "+8.650" and b.start_mm.y_mm == 1500.0]
    assert south_wxl and south_wxl[0].z_offset_mm < 340.0 + 100.0
    qxl_all = [b for b in model.beams if b.code == "QXL1"]
    assert len(qxl_all) >= 60
    clad_walls = [w for w in model.walls if w.code in ("CLAD_A", "CLAD_JL", "CLAD_JH", "CLAD_1_S", "CLAD_1_N", "CLAD_10_S", "CLAD_10_N")]
    for girt in qxl_all:
        gz_top = elev_map[girt.reference_level] + girt.z_offset_mm
        gz_bot = gz_top - (girt.section.depth_mm or 200.0)
        is_x = abs(girt.start_mm.y_mm - girt.end_mm.y_mm) < 1.0
        g_coord = girt.start_mm.y_mm if is_x else girt.start_mm.x_mm
        ga = min(girt.start_mm.x_mm, girt.end_mm.x_mm) if is_x else min(girt.start_mm.y_mm, girt.end_mm.y_mm)
        gb = max(girt.start_mm.x_mm, girt.end_mm.x_mm) if is_x else max(girt.start_mm.y_mm, girt.end_mm.y_mm)
        for cw in clad_walls:
            cw_is_x = abs(cw.start_mm.y_mm - cw.end_mm.y_mm) < 1.0
            if cw_is_x != is_x:
                continue
            cw_coord = cw.start_mm.y_mm if is_x else cw.start_mm.x_mm
            if abs(cw_coord - g_coord) > 200.0:
                continue
            w_base_z = elev_map[cw.base_level] + cw.base_offset_mm
            w_start_axis = cw.start_mm.x_mm if is_x else cw.start_mm.y_mm
            for op in cw.openings:
                op_a = w_start_axis + op.offset_from_start_mm
                op_b = op_a + op.width_mm
                op_zb = w_base_z + (0.0 if op.sill_height_mm <= 30.0 else op.sill_height_mm)
                op_zt = w_base_z + op.sill_height_mm + op.height_mm
                span_hit = min(gb, op_b) - max(ga, op_a) > 1.0
                z_hit = min(gz_top, op_zt) - max(gz_bot, op_zb) > 1.0
                assert not (span_hit and z_hit), f"Girt at Z={gz_top} [{ga},{gb}] overlaps {cw.code}:{op.code}!"

    assert sum(1 for b in model.beams if b.code == "WXL1") >= 100
    assert sum(1 for b in model.beams if b.code.startswith("ZC")) == 32
    assert sum(1 for b in model.beams if b.code.startswith("SC")) == 56
    assert sum(1 for b in model.beams if b.code in ("XG1", "XG2")) >= 40
    assert sum(1 for b in model.beams if b.code == "WYC1") >= 100
    assert sum(1 for b in model.beams if b.code == "QYC1") >= 10
    assert sum(1 for c in model.columns if c.code.startswith(("CZ1_", "MZ1_"))) >= 60
    assert sum(1 for b in model.beams if b.code in ("QL2", "QL4", "ML1")) >= 60
    beam_codes = {b.code for b in model.beams}
    assert {"GL1", "GCL1", "GCL2", "HOIST_RAIL_1", "HOIST_RAIL_2", "HOIST_RAIL_4"}.issubset(beam_codes)
    assert "HOIST_RAIL_3" not in beam_codes
    assert any(s.code == "DK_PLAT_W10113" for s in model.slabs)
    eq_codes = {e.code for e in model.equipments}
    for i in range(1, 6):
        assert f"RS10101_{i}" in eq_codes and f"RS10102_{i}" in eq_codes

    # Check true outer-face inward taper on circular tower (450 -> 300mm) & core (400 -> 250mm) + snow-white & red bands + East logo
    upper_tower_walls = [
        w for w in model.walls
        if w.code.startswith("ZLT_C35M") or w.code.startswith("ZLT_TB") or w.code.startswith("ZLT_PARAPET")
    ]
    assert len(upper_tower_walls) >= 40 and all(w.thickness_mm == 300.0 and w.material == "TOWER_WHITE" for w in upper_tower_walls)
    lower_tower_walls = [w for w in model.walls if w.code.startswith("ZLT_C40U") or w.code.startswith("ZLT_GND")]
    assert len(lower_tower_walls) >= 4 and all(w.thickness_mm == 450.0 and w.material == "TOWER_WHITE" for w in lower_tower_walls)
    assert all(w.material == "C40" for w in model.walls if w.code.startswith("ZLT_BASE"))
    core_upper_walls = [w for w in model.walls if w.code.startswith("ZLT_CORE_") and w.code.endswith("_U")]
    core_lower_walls = [w for w in model.walls if w.code.startswith("ZLT_CORE_") and w.code.endswith("_L")]
    assert len(core_upper_walls) == 3 and all(w.thickness_mm == 250.0 and w.material == "TOWER_WHITE" for w in core_upper_walls)
    assert len(core_lower_walls) == 3 and all(w.thickness_mm == 400.0 and w.material == "TOWER_WHITE" for w in core_lower_walls)
    assert all(w.material == "C35" for w in model.walls if w.code.startswith("ZLT_PART_"))

    red_bands = [w for w in model.walls if w.code.startswith("CLAD_ZLT_RED_")]
    assert len(red_bands) == 20 and all(w.material == "TOWER_RED" and w.thickness_mm == 50.0 and not w.structural for w in red_bands)
    for rb in red_bands:
        if "_LB_ARC" in rb.code:
            a_s = math.degrees(math.atan2(rb.start_mm.y_mm - tcy, rb.start_mm.x_mm - tcx))
            a_e = math.degrees(math.atan2(rb.end_mm.y_mm - tcy, rb.end_mm.x_mm - tcx))
            if a_e < a_s:
                a_e += 360.0
            for win_deg in (78.0, 102.0):
                assert not (a_s + 0.1 < win_deg < a_e - 0.1), f"{rb.code} overlaps +116m window at {win_deg} deg"
        elif rb.code.startswith("CLAD_ZLT_RED_LB_E"):
            assert max(rb.start_mm.y_mm, rb.end_mm.y_mm) <= 34250.0 or min(rb.start_mm.y_mm, rb.end_mm.y_mm) >= 35450.0
        elif rb.code.startswith("CLAD_ZLT_RED_LB_W"):
            y0_r, y1_r = min(rb.start_mm.y_mm, rb.end_mm.y_mm), max(rb.start_mm.y_mm, rb.end_mm.y_mm)
            assert (y1_r <= 30300.0 or y0_r >= 31500.0) and (y1_r <= 34250.0 or y0_r >= 35450.0)
        elif rb.code.startswith("CLAD_ZLT_RED_LB_S"):
            assert max(rb.start_mm.x_mm, rb.end_mm.x_mm) <= 50895.0 or min(rb.start_mm.x_mm, rb.end_mm.x_mm) >= 52095.0
    logo_eq = next(e for e in model.equipments if e.code == "ZLT_LOGO_YTH")
    assert logo_eq.equipment_type == "architectural_signage"

    # Fix 1: Check pure-concrete conical receiving trays & ZERO beam/column protrusion above soffits
    tray_51 = next(s for s in model.slabs if s.code == "ZLT_TRAY_5.1")
    tray_70 = next(s for s in model.slabs if s.code == "ZLT_TRAY_7.0")
    assert tray_51.conical_slope_drop_mm == 596.0 and tray_51.material == "C35" and len(tray_51.opening_loops_mm) == 1
    assert tray_70.conical_slope_drop_mm == 350.0 and tray_70.material == "C35" and len(tray_70.opening_loops_mm) == 1

    def _tray51_soffit(r_mm: float) -> float:
        return 4504.0 + 596.0 * (r_mm - 783.0) / (7600.0 - 783.0) - 200.0

    def _tray70_soffit(r_mm: float) -> float:
        return 6650.0 + 350.0 * (r_mm - 6000.0) / (10000.0 - 6000.0) - 150.0

    assert not any(c.code.startswith("ZLT_EQ_Z") for c in model.columns)
    assert sum(1 for c in model.columns if c.code.startswith("ZLT_KZ_OUT_L") and c.section.width_mm == 1000.0 and c.section.depth_mm == 500.0) == 12
    assert sum(1 for c in model.columns if c.code.startswith("ZLT_KZ_OUT_U") and c.section.width_mm == 500.0 and c.section.depth_mm == 500.0) == 12
    assert sum(1 for b in model.beams if b.code.startswith("ZLT_M15_")) == 18

    for col in model.columns:
        if col.code.startswith("ZLT_KZ_IN"):
            assert col.top_offset_mm == -620.0
            assert elev_map[col.top_level] + col.top_offset_mm <= _tray51_soffit(3500.0 - 250.0)
        elif col.code.startswith("ZLT_KZ_OUT_U"):
            assert col.top_offset_mm == -335.0
            assert elev_map[col.top_level] + col.top_offset_mm <= _tray70_soffit(8400.0 - 250.0)
    for bm in model.beams:
        if bm.code.startswith("ZLT_51_RIN_") or bm.code.startswith("ZLT_51_RAD_IN_"):
            for k in range(5):
                t = k / 4.0
                px = bm.start_mm.x_mm + (bm.end_mm.x_mm - bm.start_mm.x_mm) * t
                py = bm.start_mm.y_mm + (bm.end_mm.y_mm - bm.start_mm.y_mm) * t
                r_p = math.hypot(px - tcx, py - tcy)
                z_p = elev_map[bm.reference_level] + bm.z_offset_mm + ((bm.end_z_offset_mm or bm.z_offset_mm) - bm.z_offset_mm) * t
                if r_p <= 7600.0:
                    assert z_p <= _tray51_soffit(r_p) + 0.5, f"{bm.code} clashed tray5.1 at r={r_p:.1f}"
        elif bm.code.startswith("ZLT_70_ROUT_") or bm.code.startswith("ZLT_70_RAD_S_"):
            for k in range(5):
                t = k / 4.0
                px = bm.start_mm.x_mm + (bm.end_mm.x_mm - bm.start_mm.x_mm) * t
                py = bm.start_mm.y_mm + (bm.end_mm.y_mm - bm.start_mm.y_mm) * t
                r_p = math.hypot(px - tcx, py - tcy)
                z_p = elev_map[bm.reference_level] + bm.z_offset_mm + ((bm.end_z_offset_mm or bm.z_offset_mm) - bm.z_offset_mm) * t
                if 6000.0 <= r_p <= 10000.0:
                    assert z_p <= _tray70_soffit(r_p) + 0.5, f"{bm.code} clashed tray7.0 at r={r_p:.1f}"

    # Fixes 1 & 2: 7.5m walkway+railing, 14.4m steel walkway full-wrap white corrugated cladding (NO railing!), 19.75m canopy — all extending along E/W Square Core flanks to Y=33750!
    assert not any(rl.code == "RL_ROOF_PARAPET" for rl in model.railings)
    assert "RL_STEEL_WALK_14.4" not in rail_codes and "RL_EXT_WALK_7.5" in rail_codes
    assert {"W14_CLAD_V_1", "W14_CLAD_V_2", "W14_CLAD_V_FE", "W14_CLAD_V_FW", "W14_CLAD_END_E1", "W14_CLAD_END_E2", "W14_CLAD_END_W1", "W14_CLAD_END_W2"} <= wall_codes
    assert all(w.material == "CLADDING_WALL" for w in model.walls if w.code.startswith("W14_CLAD_"))
    assert sum(1 for s in model.slabs if s.code.startswith("W14_CLAD_TOP_") and s.material == "CLADDING_WALL") == 29
    assert sum(1 for b in model.beams if b.code.startswith("W14_GIRT_")) == 145  # 5 tiers x (25 arc + 4 flank)
    for fside in ("FE", "FW"):
        fw = next(w for w in model.walls if w.code == f"W14_CLAD_V_{fside}")
        assert min(fw.start_mm.y_mm, fw.end_mm.y_mm) == 33710.0

    walk75 = next(s for s in model.slabs if s.code == "ZLT_EXT_WALK_7.5")
    assert walk75.reference_level == "+7.500" and walk75.thickness_mm == 120.0 and walk75.material == "C35"
    assert min(p.y_mm for p in walk75.boundary_mm) == 33750.0
    assert min(p.x_mm for p in walk75.boundary_mm if p.y_mm == 33750.0) == 42420.0
    assert max(p.x_mm for p in walk75.boundary_mm if p.y_mm == 33750.0) == 56970.0
    assert abs(max(math.hypot(p.x_mm - tcx, p.y_mm - tcy) for p in walk75.boundary_mm if p.y_mm >= tcy) - 11650.0) < 10.0
    rl75 = next(r for r in model.railings if r.code == "RL_EXT_WALK_7.5")
    assert rl75.height_mm == 1100.0 and rl75.points_3d_mm[0].z_mm == 7500.0
    assert min(p.y_mm for p in rl75.points_3d_mm) == 33820.0

    walk14 = next(s for s in model.slabs if s.code == "ZLT_STEEL_WALK_14.4")
    assert walk14.reference_level == "+14.400" and walk14.material == "STEEL_GRATING"
    assert min(p.y_mm for p in walk14.boundary_mm) == 33750.0
    assert min(p.x_mm for p in walk14.boundary_mm if p.y_mm == 33750.0) == 41120.0
    assert max(p.x_mm for p in walk14.boundary_mm if p.y_mm == 33750.0) == 58270.0
    assert abs(max(math.hypot(p.x_mm - tcx, p.y_mm - tcy) for p in walk14.boundary_mm if p.y_mm >= tcy) - 12950.0) < 10.0
    assert sum(1 for b in model.beams if b.code.startswith("GL1_")) == 34
    assert sum(1 for b in model.beams if b.code.startswith("HGL1_")) == 29
    assert sum(1 for b in model.beams if b.code.startswith("XC1_")) == 11
    assert all(b.end_z_offset_mm == -1303.0 for b in model.beams if b.code.startswith("XC1_"))
    assert sum(1 for c in model.columns if c.code.startswith("GZ1_")) == 10
    assert all(c.top_offset_mm == -360.0 for c in model.columns if c.code.startswith("GZ1_"))
    assert sum(1 for c in model.columns if c.code.startswith("W14_POST_")) == 34
    assert sum(1 for b in model.beams if b.code.startswith("W14_RAF_")) == 34

    canopy1975 = next(s for s in model.slabs if s.code == "ZLT_CANOPY_19.75")
    assert canopy1975.reference_level == "+19.750" and canopy1975.z_offset_mm == 150.0 and canopy1975.thickness_mm == 150.0
    assert min(p.y_mm for p in canopy1975.boundary_mm) == 33750.0
    assert min(p.x_mm for p in canopy1975.boundary_mm if p.y_mm == 33750.0) == 42420.0
    assert max(p.x_mm for p in canopy1975.boundary_mm if p.y_mm == 33750.0) == 56970.0
    assert abs(max(math.hypot(p.x_mm - tcx, p.y_mm - tcy) for p in canopy1975.boundary_mm if p.y_mm >= tcy) - 11650.0) < 10.0

    core_w_low = next(w for w in model.walls if w.code == "ZLT_CORE_W_L")
    md14_w = next(op for op in core_w_low.openings if op.code == "MD2445_W_14400")
    assert 29575.0 + md14_w.offset_from_start_mm >= 33750.0

    # Check circular tower 5 main floors + 2 half floors + 97.93m exterior walkway + tower-perimeter steel + 1-5F steel stairs & guardrails + 6F twin rect platforms + 7F hollow-center concrete ring
    assert {"ZLT_CH_W", "ZLT_CH_E"} <= wall_codes
    assert {"ZLT_EQ_+98.000", "ZLT_EQ_+102.500", "ZLT_EQ_+107.000", "ZLT_EQ_+116.000", "ZLT_TOP_121.9_W", "ZLT_TOP_121.9_E", "ZLT_TOP_121.9_S", "ZLT_EXT_WALK_98.0"} <= slab_codes
    assert "ZLT_EQ_+121.900" not in slab_codes
    assert {"ZLT_HALF_+111.500", "ZLT_HALF_+118.500_W", "ZLT_HALF_+118.500_E"} <= slab_codes
    assert "ZLT_B_+32.400" not in slab_codes and "ZLT_B_+64.800" not in slab_codes
    assert "L-1_1" in beam_codes
    assert sum(1 for b in model.beams if b.code.startswith("ZLT116_EW_") and b.section.width_mm == 300.0 and b.section.depth_mm == 700.0) == 9
    assert sum(1 for b in model.beams if b.code.startswith("ZLT118_")) == 14  # 10 E-W + 4 N-S wing beams

    # Tower-perimeter roof steel & 6-axis upper frame (8.14 塔侧突出部分)
    assert sum(1 for b in model.beams if b.code.startswith("TWR_GL1_")) == 11
    assert sum(1 for b in model.beams if b.code.startswith("TWR_GL2_")) == 17
    assert {"GJ-8", "GJ-8a", "TWR_TL1_W", "TWR_TL1_E"} <= beam_codes
    assert sum(1 for c in model.columns if c.code.startswith("GJ6_UP_Z")) == 5
    assert sum(1 for b in model.beams if b.code.startswith("GJ6_UP_RAF_")) == 4

    # 97.93m/98.000m exterior walkway + LG4-1500 railing + M0924 core exit door
    walk98 = next(s for s in model.slabs if s.code == "ZLT_EXT_WALK_98.0")
    assert walk98.reference_level == "+98.000" and walk98.material == "C35"
    assert abs(max(math.hypot(p.x_mm - tcx, p.y_mm - tcy) for p in walk98.boundary_mm if p.y_mm >= tcy) - 11500.0) < 15.0
    rl98 = next(r for r in model.railings if r.code == "RL_EXT_WALK_98.0")
    assert rl98.height_mm == 1500.0 and rl98.points_3d_mm[0].z_mm == 98000.0
    core_w_u = next(w for w in model.walls if w.code == "ZLT_CORE_W_U")
    assert any(op.code == "M0924_W_98000" for op in core_w_u.openings)

    # Verify 17-item structural upgrades (+98m no circle holes, A10108A/B frames, 18-level hoist rails, exterior ladders, PURLIN_GALV, STEEL_PLATE)
    slab98 = next(s for s in model.slabs if s.code == "ZLT_EQ_+98.000")
    assert len(slab98.opening_loops_mm) == 1
    assert sum(1 for c in model.columns if c.code.startswith("A10108")) == 8
    assert sum(1 for r in model.railings if r.code.startswith("RL_HOIST_")) >= 18
    assert any(b.material == "PURLIN_GALV" for b in model.beams)
    assert any(s.material == "STEEL_PLATE" for s in model.slabs)
    assert {"PLANT_LAD_WT3C", "PLANT_LAD_WT2A"} <= {e.code for e in model.equipments}
    rl_top = next(r for r in model.railings if r.code == "RL_ZLT_TOP_PARAPET")
    assert not any(p.y_mm < 40100.0 and 43900.0 < p.x_mm < 55490.0 for p in rl_top.points_3d_mm)

    # Granulation floors 1-5 steel stairs, guardrails, and trimmed ZLT_CH partition walls (+116.6m top)
    stair_codes = {st.code for st in model.stairs}
    assert {"ZLT_ST_98_102", "ZLT_ST_102_107", "ZLT_ST_107_111"} <= stair_codes
    for sc in ("ZLT_ST_98_102", "ZLT_ST_102_107", "ZLT_ST_107_111"):
        assert next(st for st in model.stairs if st.code == sc).material == "Q235B"
    assert {"RL_ZLT_ST1_W", "RL_ZLT_ST1_E", "RL_ZLT_ST2_W", "RL_ZLT_ST2_E", "RL_ZLT_ST3_W", "RL_ZLT_ST3_E", "RL_ZLT_102_ST", "RL_ZLT_102_OP", "RL_ZLT_107_ST", "RL_ZLT_111_EDGE"} <= rail_codes
    assert sum(1 for r in model.railings if r.code.startswith("RL_ZLT_116_")) == 8
    for chw in ("ZLT_CH_W", "ZLT_CH_E"):
        cw = next(w for w in model.walls if w.code == chw)
        assert cw.top_level == "+116.000" and cw.top_offset_mm == 600.0

    # Floor 6 (+118.500m) twin rectangular platforms + LZ1 columns + curbs + guardrails
    for pside in ("W", "E"):
        plat118 = next(s for s in model.slabs if s.code == f"ZLT_HALF_+118.500_{pside}")
        assert len(plat118.boundary_mm) == 4
        assert f"RL_ZLT_118_{pside}" in rail_codes
    assert sum(1 for c in model.columns if c.code.startswith("ZLT_LZ1_") and c.code != "ZLT_LZ1_CORE") == 6
    assert sum(1 for w in model.walls if w.code.startswith("ZLT118_")) == 8

    # Floor 7 (+121.900m) perimeter concrete ring with hollow center & open side bays + weirs
    def _pip_slab(slb, px: float, py: float) -> bool:
        pts = slb.boundary_mm
        inside = False
        n = len(pts)
        for ii in range(n):
            x1, y1 = pts[ii].x_mm, pts[ii].y_mm
            x2, y2 = pts[(ii + 1) % n].x_mm, pts[(ii + 1) % n].y_mm
            if ((y1 > py) != (y2 > py)) and (px < (x2 - x1) * (py - y1) / ((y2 - y1) or 1e-12) + x1):
                inside = not inside
        return inside

    slabs_121 = [s for s in model.slabs if s.reference_level == "+121.900" and s.code.startswith("ZLT_TOP_121.9_")]
    assert len(slabs_121) == 3
    for hx, hy in ((tcx, tcy), (44695.0, tcy), (54695.0, tcy)):
        assert not any(_pip_slab(s, hx, hy) for s in slabs_121), f"+121.900m should be hollow at ({hx}, {hy})"
    assert sum(1 for w in model.walls if w.code.startswith("ZLT121_WEIR_")) == 9
    assert "ZLT_LZ1_CORE" in {c.code for c in model.columns}

    # Check square core: no phantom +5.1/+118.5 slabs, AND every one of 18 core floors + 125m roof has >= 5 CAD floor beams!
    assert {"ZLT_PART_B", "ZLT_PART_3", "ZLT_PART_E"} <= wall_codes
    assert "CORE_HALL_+5.100" not in slab_codes and "CORE_HALL_+118.500" not in slab_codes
    assert "ZLT_B_-5.500" not in slab_codes
    assert {"ZLT_CORE_BASE_-8.500", "CORE_AB_-5.500", "CORE_ST_FLOOR_0.000", "CORE_ELEV_PIT_-1.900"} <= slab_codes
    core_ab_m55 = next(s for s in model.slabs if s.code == "CORE_AB_-5.500")
    assert len(core_ab_m55.boundary_mm) == 8 and any(p.x_mm == 47895.0 and p.y_mm == 31125.0 for p in core_ab_m55.boundary_mm)
    assert len(next(s for s in model.slabs if s.code == "ZLT_TRAY_5.1").boundary_mm) == 64
    assert len(next(s for s in model.slabs if s.code == "ZLT_TRAY_7.0").boundary_mm) == 64
    core_expected_lvls = [
        "-5.500", "±0.000", "+7.500", "+14.400", "+21.600", "+32.400", "+43.200",
        "+54.000", "+64.800", "+75.600", "+86.400", "+92.400", "+98.000", "+102.500",
        "+107.000", "+111.500", "+116.000", "+121.900", "+125.000",
    ]
    for clvl in core_expected_lvls:
        cnt = sum(1 for b in model.beams if (b.code.startswith("CORE_L") or b.code.startswith("CORE_ROOF_")) and b.reference_level == clvl)
        assert cnt >= 5, f"Square core level {clvl} missing floor beams (found {cnt})"
    assert sum(1 for b in model.beams if b.code.startswith("CORE_L") or b.code.startswith("CORE_ROOF_")) >= 180
    core_hall_0 = next(s for s in model.slabs if s.code == "CORE_HALL_±0.000")
    assert len(core_hall_0.opening_loops_mm) == 6
    assert len(core_hall_0.boundary_mm) >= 20
    assert "CORE_LOBBY_±0.000" in slab_codes
    assert "CORE_EAST_±0.000" not in slab_codes and "CORE_ELEV_121.9" in slab_codes
    part_b = next(w for w in model.walls if w.code == "ZLT_PART_B")
    assert any(op.code == "GFM1224_B_-8500" for op in part_b.openings)
    assert any(op.code == "GFM1224_B_-5500" for op in part_b.openings)
    assert len([op for op in part_b.openings if op.code.startswith("GFM1224_B_")]) >= 17
    part_3 = next(w for w in model.walls if w.code == "ZLT_PART_3")
    assert part_3.base_level == "±0.000" and all(op.sill_height_mm >= 0.0 for op in part_3.openings)
    part_e = next(w for w in model.walls if w.code == "ZLT_PART_E")
    assert {"DK_DOOR_PE_M85", "DK_DOOR_PE_M55"} <= {op.code for op in part_e.openings}
    assert len(model.stairs) >= 64
    assert all(st.step_count == 10 and st.rise_mm > 0 and elev_map[st.base_level] + st.base_offset_mm >= -0.1 for st in model.stairs if st.code.startswith("ST_R"))
    b1_stair = next(st for st in model.stairs if st.code == "CORE_ST_B1")
    assert b1_stair.base_level == "-8.500" and b1_stair.rise_mm == 3000.0 and b1_stair.step_count == 15 and b1_stair.width_mm == 800.0
    assert b1_stair.start_mm.x_mm == 47895.0 and b1_stair.end_mm.x_mm == 50895.0
    rl_b1 = next(rl for rl in model.railings if rl.code == "RL_CORE_ST_B1")
    assert rl_b1.points_3d_mm[0].x_mm == 47895.0 and rl_b1.points_3d_mm[0].z_mm == -8500.0
    assert rl_b1.points_3d_mm[1].x_mm == 50895.0 and rl_b1.points_3d_mm[1].z_mm == -5500.0
    assert len(model.railings) >= 85 and all(len(rl.points_3d_mm) >= 2 for rl in model.railings)

    # Feeding Pit (地下) + ±0.000m Concrete Workshop Ground Floor strict verification
    assert "DC1" not in slab_codes
    assert "PLANT_GROUND_0.000" in slab_codes
    plant_gnd = next(s for s in model.slabs if s.code == "PLANT_GROUND_0.000")
    assert plant_gnd.reference_level == "±0.000" and plant_gnd.thickness_mm == 200.0 and plant_gnd.material == "C30"
    assert len(plant_gnd.opening_loops_mm) == 1

    dk_roof_w = next(s for s in model.slabs if s.code == "DK_ROOF_WEST")
    dk_roof_e = next(s for s in model.slabs if s.code == "DK_ROOF_EAST")
    assert dk_roof_w.reference_level == "±0.000" and dk_roof_w.thickness_mm == 250.0 and len(dk_roof_w.opening_loops_mm) >= 24
    assert dk_roof_e.reference_level == "±0.000" and dk_roof_e.thickness_mm == 250.0 and len(dk_roof_e.opening_loops_mm) == 5

    for rcode, r_lvl in (("DK_RAFT_W3", "-2.900"), ("DK_RAFT_RAMP", "-5.500"), ("DK_RAFT_W1", "-5.500"), ("DK_RAFT_EAST", "-5.500")):
        rslab = next(s for s in model.slabs if s.code == rcode)
        assert rslab.thickness_mm == 600.0 and rslab.reference_level == r_lvl
    assert not any(s.code.startswith("DK_BLIND_") for s in model.slabs)
    # Visible underground indoor spaces preserved (feeding pit rafts/walls/stairs, tower core -8.5m basement, LJ elevator pits)
    assert {"DK_RAFT_W3", "DK_RAFT_W1", "ZLT_CORE_BASE_-8.500", "CORE_ST_B1", "LJ_PIT_S_BOT", "LJ_PIT_N_BOT"} <= (slab_codes | {s.code for s in model.stairs})
    assert any(c.code == "LJ_PITS_GZ" for c in model.columns)
    for col in model.columns:
        if not col.code.startswith(("DK_", "ZLT_")) and col.code != "LJ_PITS_GZ":
            assert elev_map[col.base_level] + col.base_offset_mm >= -0.1, f"Buried column stub not trimmed: {col.code}"

    dwq_walls = [w for w in model.walls if w.code.startswith("DK_DWQ")]
    assert len(dwq_walls) >= 30
    for dw in dwq_walls:
        base_z = elev_map[dw.base_level] + dw.base_offset_mm
        top_z = elev_map[dw.top_level] + dw.top_offset_mm
        assert top_z <= 0.0, f"{dw.code} rises above ±0.000m (top_z={top_z})"
        if dw.code == "DK_DWQ1_E_EL":
            assert base_z == -2500.0
        else:
            assert base_z <= -2900.0 + 0.5, f"{dw.code} base_z too high ({base_z})"
    assert not any(w.code.startswith("DWQ") for w in model.walls)  # old Plant S07 +1.200m DWQ walls completely gone

    for idx_s, exp_bz in enumerate((-4150.0, -4800.0, -5450.0, -6100.0), 1):
        for side_c in ("S", "N"):
            rw = next(w for w in model.walls if w.code == f"DK_DWQ3_{side_c}{idx_s}")
            assert elev_map[rw.base_level] + rw.base_offset_mm == exp_bz

    # -5.500m 通道与 ±0.000m 楼梯间进出口贯通校验
    wall_by_code = {w.code: w for w in model.walls}
    assert any(op.code == "DK_PASS_W_4530" and op.width_mm == 4500.0 and op.height_mm == 3000.0 for op in wall_by_code["ZLT_CORE_W_L"].openings)
    assert any(op.code == "DK_DOOR_W_M55" for op in wall_by_code["ZLT_CORE_W_L"].openings)
    assert any(op.code == "DK_PASS_E_3530" and op.width_mm == 3550.0 and op.height_mm == 3000.0 for op in wall_by_code["ZLT_CORE_E_L"].openings)
    assert any(op.code == "DK_DOOR_E_M55" for op in wall_by_code["ZLT_CORE_E_L"].openings)
    assert "DK_DWQ1_E_EL" in wall_by_code and "DK_ST1_HEAD_WL" in wall_by_code and "DK_ST1_HEAD_EL" in wall_by_code
    assert "DK_ST2_HEAD_WL" in wall_by_code and "DK_ST2_HEAD_EL" in wall_by_code
    assert wall_by_code["DK_ST1_HEAD_W1"].start_mm.x_mm == -125.0 and wall_by_code["DK_ST1_HEAD_W1"].base_level == "+1.200"

    dk_kz1 = [c for c in model.columns if c.code.startswith("DK_KZ1_")]
    assert len(dk_kz1) == 10 and all(c.section.width_mm == 500.0 and c.section.depth_mm == 500.0 and c.base_level == "-5.500" and c.top_level == "±0.000" for c in dk_kz1)

    dk_stairs = [st for st in model.stairs if st.code.startswith("DK_ST")]
    assert {st.code for st in dk_stairs} == {"DK_ST1_R1", "DK_ST1_R2", "DK_ST_RAMP", "DK_ST2_R1", "DK_ST2_R2", "DK_ST2_R3"}
    st_by_code = {st.code: st for st in dk_stairs}
    assert st_by_code["DK_ST1_R1"].start_mm.x_mm == 625.0 and st_by_code["DK_ST1_R2"].start_mm.x_mm == 2175.0
    assert st_by_code["DK_ST_RAMP"].width_mm == 1300.0
    assert st_by_code["DK_ST2_R1"].start_mm.x_mm == 64600.0 and st_by_code["DK_ST2_R2"].start_mm.x_mm == 66150.0
    for st in dk_stairs:
        st_top = elev_map[st.base_level] + st.base_offset_mm + st.rise_mm
        assert st.step_count >= 9 and st.rise_mm > 0 and st_top <= 5.0

    dk_plats = [s for s in model.slabs if s.code.startswith("DK_PLAT_")]
    assert len(dk_plats) == 1
    assert dk_plats[0].code == "DK_PLAT_W10113"
    pz = elev_map[dk_plats[0].reference_level] + dk_plats[0].z_offset_mm
    assert pz == 1580.0, f"DK_PLAT_W10113 unexpected elevation {pz}"
    assert dk_plats[0].material == "STEEL_PLATE"
    assert any(st.code == "DK_W10113_STAIR" for st in model.stairs)
    assert any(r.code == "DK_W10113_RAIL" for r in model.railings)

    plat_rails = [r for r in model.railings if r.code.startswith("DK_RL_W") or r.code.startswith("DK_RL_M")]
    assert len(plat_rails) == 0, "Feeding pit steel equipment bases must NOT have guardrails"
    assert {"DK_RL_ST1", "DK_RL_RAMP", "DK_RL_ST2"} <= rail_codes

    dk_roof_beams = [b for b in model.beams if b.code.startswith("DK_") and b.reference_level == "±0.000"]
    assert len(dk_roof_beams) >= 75
    assert {"DK_WKL1", "DK_WKL2", "DK_WKL3", "DK_WKL4", "DK_WKL7", "DK_WKL8", "DK_WKL9", "DK_WKL10", "DK_WKL11", "DK_WKL12", "DK_WKL13", "DK_WKL15", "DK_L2"} <= beam_codes
    assert all(min(b.start_mm.y_mm, b.end_mm.y_mm) >= 22100.0 for b in dk_roof_beams)

    def _pt_seg_dist(px: float, py: float, x0: float, y0: float, x1: float, y1: float) -> float:
        dx, dy = x1 - x0, y1 - y0
        l2 = dx * dx + dy * dy
        t = 0.0 if l2 < 1e-9 else max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / l2))
        return math.hypot(px - (x0 + t * dx), py - (y0 + t * dy))

    dk_top_cols = [c for c in model.columns if c.code.startswith("DK_") and c.top_level == "±0.000"]
    dk_top_walls = [
        w for w in model.walls
        if (w.code.startswith("DK_") or w.code.startswith("ZLT_CORE_"))
        and elev_map[w.base_level] + w.base_offset_mm <= 0.0 <= elev_map[w.top_level] + w.top_offset_mm
    ]
    for bm in dk_roof_beams:
        for pt in (bm.start_mm, bm.end_mm):
            best = min(
                [
                    max(0.0, _pt_seg_dist(pt.x_mm, pt.y_mm, w.start_mm.x_mm, w.start_mm.y_mm, w.end_mm.x_mm, w.end_mm.y_mm) - w.thickness_mm / 2.0)
                    for w in dk_top_walls
                ]
                + [
                    max(0.0, math.hypot(pt.x_mm - c.center_mm.x_mm, pt.y_mm - c.center_mm.y_mm) - max(c.section.width_mm or 500.0, c.section.depth_mm or 500.0) / 2.0)
                    for c in dk_top_cols
                ]
                + [
                    _pt_seg_dist(pt.x_mm, pt.y_mm, ob.start_mm.x_mm, ob.start_mm.y_mm, ob.end_mm.x_mm, ob.end_mm.y_mm)
                    for ob in dk_roof_beams
                    if ob.business_id != bm.business_id
                ]
            )
            assert best <= 10.0, f"{bm.code} endpoint ({pt.x_mm}, {pt.y_mm}) dangling by {best:.1f}mm"

    dk_holes = [
        (min(p.x_mm for p in lp), min(p.y_mm for p in lp), max(p.x_mm for p in lp), max(p.y_mm for p in lp))
        for slb in (dk_roof_w, dk_roof_e)
        for lp in slb.opening_loops_mm
    ]
    for bm in dk_roof_beams:
        hw = (bm.section.width_mm or 300.0) / 2.0
        bx0 = min(bm.start_mm.x_mm, bm.end_mm.x_mm) - hw
        bx1 = max(bm.start_mm.x_mm, bm.end_mm.x_mm) + hw
        by0 = min(bm.start_mm.y_mm, bm.end_mm.y_mm) - hw
        by1 = max(bm.start_mm.y_mm, bm.end_mm.y_mm) + hw
        for hx0, hy0, hx1, hy1 in dk_holes:
            assert not (min(bx1, hx1) - max(bx0, hx0) > 2.0 and min(by1, hy1) - max(by0, hy0) > 2.0), (
                f"{bm.code} overlaps DK slab opening ({hx0},{hy0})..({hx1},{hy1})"
            )

    val = validate_structural_model(model)
    assert val.is_valid is True
    assert val.confirmed_counts["columns"] >= 80
    assert val.confirmed_counts["beams"] >= 450
    assert val.confirmed_counts["walls"] >= 90
    assert val.confirmed_counts["slabs"] >= 110
    assert val.confirmed_counts["stairs"] >= 60
    assert val.confirmed_counts["railings"] >= 35
    assert val.confirmed_counts["grids"] == 0
    assert val.confirmed_counts["foundations"] == 0

    mock = MockRevitAdapter()
    r1 = mock.apply_batch(model, run_id="m_r1")
    r2 = mock.apply_batch(model, run_id="m_r2")
    assert all(x["status"] == "created" for x in r1["results"])
    assert all(x["status"] == "skipped" for x in r2["results"])

    ifc_path = tmp_path / "master_mock.ifc"
    exp = export_structural_model_to_ifc4(model, ifc_path)
    assert exp["status"] == "success"
    rep = verify_ifc_against_model(ifc_path, model)
    assert rep.passed is True


def test_arc_wall_and_sloped_beam_hash_fields():
    src = SourceRef(file="t.dxf", sheet_id="S1", method="deterministic", confirmation_status="confirmed")
    w = WallElement(
        business_id="wal_arc_1",
        code="ZLT_W",
        start_mm=Point2D(x_mm=0, y_mm=10000),
        end_mm=Point2D(x_mm=0, y_mm=-10000),
        arc_mid_mm=Point2D(x_mm=-10000, y_mm=0),
        thickness_mm=300.0,
        base_level="+20.400",
        top_level="+98.000",
        end_top_offset_mm=1500.0,
        openings=[WallOpening(code="C1515", offset_from_start_mm=1000, width_mm=1500, sill_height_mm=500, height_mm=1500)],
        source=src,
    )
    b = BeamElement(
        business_id="bm_slope_1",
        code="GJ-1",
        start_mm=Point2D(x_mm=0, y_mm=0),
        end_mm=Point2D(x_mm=0, y_mm=30000),
        section=SectionSpec(shape="h_steel", width_mm=300, depth_mm=550, web_thickness_mm=14, flange_thickness_mm=16),
        reference_level="+12.450",
        z_offset_mm=0.0,
        end_z_offset_mm=1500.0,
        source=src,
    )
    s = SlabElement(
        business_id="slb_tray_1",
        code="ZLT_TRAY_5.1",
        boundary_mm=[Point2D(x_mm=0, y_mm=0), Point2D(x_mm=5000, y_mm=0), Point2D(x_mm=5000, y_mm=5000), Point2D(x_mm=0, y_mm=5000)],
        opening_loops_mm=[[Point2D(x_mm=1500, y_mm=1500), Point2D(x_mm=3500, y_mm=1500), Point2D(x_mm=3500, y_mm=3500), Point2D(x_mm=1500, y_mm=3500)]],
        thickness_mm=200.0,
        reference_level="+5.100",
        conical_slope_drop_mm=588.0,
        source=src,
    )
    st = StairFlightElement(
        business_id="st_1",
        code="ST_R1_1",
        start_mm=Point2D(x_mm=48270, y_mm=31572.5),
        end_mm=Point2D(x_mm=45320, y_mm=31572.5),
        width_mm=1105.0,
        base_level="-5.500",
        rise_mm=1375.0,
        step_count=10,
        waist_thickness_mm=150.0,
        source=src,
    )
    rl = RailingElement(
        business_id="rl_1",
        code="RL_ST_1",
        points_3d_mm=[Point3D(x_mm=48270, y_mm=31020, z_mm=-5500), Point3D(x_mm=45320, y_mm=31020, z_mm=-4125)],
        height_mm=1100.0,
        source=src,
    )
    assert w.payload_hash and w.arc_mid_mm is not None and len(w.openings) == 1
    assert b.payload_hash and b.end_z_offset_mm == 1500.0
    assert s.payload_hash and s.conical_slope_drop_mm == 588.0 and len(s.opening_loops_mm) == 1
    assert st.payload_hash and st.step_count == 10
    assert rl.payload_hash and len(rl.points_3d_mm) == 2


def test_nwd_piping_extractor(tmp_path):
    nwd_path = Path(r"c:\Users\Administrator\Desktop\云天化bim\云天化三维.nwd")
    assert nwd_path.exists()
    meta = extract_nwd_piping_mesh(nwd_path, tmp_path)
    assert meta["available"] is True
    assert meta["excluded_arch_fragments"] >= 80
    assert meta["total_fragments"] >= 4000
    assert meta["total_triangles"] >= 700000
    assert (tmp_path / "nwd_piping_meta.json").exists()
    assert (tmp_path / "nwd_piping_mesh.bin").exists()
    colors = {b["color_hex"] for b in meta["batches"]}
    assert {"#ff0000", "#00ff00", "#00ffff", "#ffff00"} <= colors
    xs = [b["bbox_mm"][0] for b in meta["batches"]] + [b["bbox_mm"][3] for b in meta["batches"]]
    zs = [b["bbox_mm"][2] for b in meta["batches"]] + [b["bbox_mm"][5] for b in meta["batches"]]
    assert min(xs) >= 10000.0 and max(xs) <= 85000.0
    assert min(zs) >= -6000.0 and max(zs) <= 130000.0


def test_reused_frame_complete_and_zero_nwd_clash():
    import json
    import struct
    from bim_ai_studio.pipeline.master_assembler import _build_reused_frame_elements

    elev_map = dict(MASTER_ELEVATIONS_MM)
    cols, beams, walls, slabs, fdns, stairs, railings = _build_reused_frame_elements("yuntianhua_master")

    assert sum(1 for c in cols if c.code.startswith("LJ_KZ_")) == 14
    assert sum(1 for c in cols if c.code.startswith("LJ_GZ1_")) == 10
    assert sum(1 for c in cols if c.code.startswith("LJ_ST")) == 4  # 2 east mid + 2 north mid
    assert any(c.code == "LJ_PITS_GZ" for c in cols)
    assert len(fdns) == 14
    assert len(walls) == 8  # South (-4.0m) + North (-2.6m) ground pit walls
    assert sum(1 for s in slabs if s.code.startswith("LJ_MEZZ_")) == 5
    assert {"LJ_ROOF_N30", "LJ_ROOF_35_W", "LJ_ROOF_35_E", "LJ_SLAB_22.5", "LJ_LAND_101", "LJ_PITS_LAND"} <= {s.code for s in slabs}
    assert not any("22.9" in s.code for s in slabs)
    assert any(b.material == "BRACING_STEEL" and b.section.shape == "circular" for b in beams)
    assert len(stairs) == 29  # 12 east + 4 north + 3 west + 3 pit + 7 interior
    assert len(railings) >= 85

    def _pip(px: float, py: float, poly: list[tuple[float, float]]) -> bool:
        inside = False
        n = len(poly)
        j = n - 1
        for i in range(n):
            xi, yi = poly[i]
            xj, yj = poly[j]
            if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-12) + xi):
                inside = not inside
            j = i
        return inside

    def _pt_poly_edge_dist(px: float, py: float, poly: list[tuple[float, float]]) -> float:
        best = 1e9
        for i in range(len(poly)):
            ax, ay = poly[i]
            bx, by = poly[(i + 1) % len(poly)]
            dx, dy = bx - ax, by - ay
            l2 = dx * dx + dy * dy
            t = 0.0 if l2 < 1e-9 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
            best = min(best, math.hypot(px - (ax + t * dx), py - (ay + t * dy)))
        return best

    def _on_slab(slab: SlabElement, px: float, py: float, tol: float = 150.0) -> bool:
        bnd = [(p.x_mm, p.y_mm) for p in slab.boundary_mm]
        in_bnd = _pip(px, py, bnd) or _pt_poly_edge_dist(px, py, bnd) <= tol
        if not in_bnd:
            return False
        for lp in slab.opening_loops_mm:
            hpoly = [(p.x_mm, p.y_mm) for p in lp]
            if _pip(px, py, hpoly) and _pt_poly_edge_dist(px, py, hpoly) > 10.0:
                return False
        return True

    def _pt_in_poly_only(slab: SlabElement, px: float, py: float) -> bool:
        bnd = [(p.x_mm, p.y_mm) for p in slab.boundary_mm]
        if not _pip(px, py, bnd):
            return False
        for lp in slab.opening_loops_mm:
            hpoly = [(p.x_mm, p.y_mm) for p in lp]
            if _pip(px, py, hpoly) or _pt_poly_edge_dist(px, py, hpoly) <= 10.0:
                return False
        return True

    # 1. Verify all slab openings sit cleanly inside outer boundary (>= 45mm margin) and do not overlap
    for s in slabs:
        xs = [p.x_mm for p in s.boundary_mm]
        ys = [p.y_mm for p in s.boundary_mm]
        ox0, ox1, oy0, oy1 = min(xs), max(xs), min(ys), max(ys)
        has_notch = any(abs(p.x_mm - 71350.0) < 1.0 for p in s.boundary_mm)
        seen_holes: list[tuple[float, float, float, float]] = []
        for lp in s.opening_loops_mm:
            hxs = [p.x_mm for p in lp]
            hys = [p.y_mm for p in lp]
            hx0, hx1, hy0, hy1 = min(hxs), max(hxs), min(hys), max(hys)
            eff_ox0 = 71350.0 if (has_notch and hy1 > 19600.0 and hy0 < 21400.0) else ox0
            assert hx0 - eff_ox0 >= 45.0 and ox1 - hx1 >= 45.0 and hy0 - oy0 >= 45.0 and oy1 - hy1 >= 45.0, (
                f"{s.code} hole touches outer boundary: {(hx0, hy0, hx1, hy1)}"
            )
            for ax0, ay0, ax1, ay1 in seen_holes:
                assert max(ax0 - hx1, hx0 - ax1, ay0 - hy1, hy0 - ay1) >= 45.0, (
                    f"{s.code} overlapping holes"
                )
            seen_holes.append((hx0, hy0, hx1, hy1))

    # 2. Zero Floating / Misaligned Stairs check
    flat_slabs_by_z: dict[float, list[SlabElement]] = {}
    for s in slabs:
        if s.slope_ratio:
            continue
        sz = round(elev_map[s.reference_level] + s.z_offset_mm, 1)
        flat_slabs_by_z.setdefault(sz, []).append(s)

    for st in stairs:
        bz = elev_map[st.base_level] + st.base_offset_mm
        tz = bz + st.rise_mm
        run_len = math.hypot(st.end_mm.x_mm - st.start_mm.x_mm, st.end_mm.y_mm - st.start_mm.y_mm)
        ang = math.degrees(math.atan2(st.rise_mm, run_len))
        assert 34.0 <= ang <= 62.0, f"{st.code} invalid slope angle {ang:.1f}°"
        start_cands = [s for zval, arr in flat_slabs_by_z.items() if abs(zval - bz) <= 10.0 for s in arr]
        end_cands = [s for zval, arr in flat_slabs_by_z.items() if abs(zval - tz) <= 10.0 for s in arr]
        assert any(_on_slab(s, st.start_mm.x_mm, st.start_mm.y_mm, tol=160.0) for s in start_cands), (
            f"Floating stair START {st.code}: ({st.start_mm.x_mm},{st.start_mm.y_mm},{bz})"
        )
        assert any(_on_slab(s, st.end_mm.x_mm, st.end_mm.y_mm, tol=160.0) for s in end_cands), (
            f"Floating stair END {st.code}: ({st.end_mm.x_mm},{st.end_mm.y_mm},{tz})"
        )

    # 3. Zero Floating Railings & Zero Blocked Stair Access check
    def _matches_any_stair(p0: Point3D, p1: Point3D) -> bool:
        for st in stairs:
            bz = elev_map[st.base_level] + st.base_offset_mm
            tz = bz + st.rise_mm
            lo, hi = sorted((p0, p1), key=lambda pt: pt.z_mm)
            if abs(lo.z_mm - bz) > 25.0 or abs(hi.z_mm - tz) > 25.0:
                continue
            sx, sy = st.start_mm.x_mm, st.start_mm.y_mm
            ex, ey = st.end_mm.x_mm, st.end_mm.y_mm
            d_s = math.hypot(lo.x_mm - sx, lo.y_mm - sy)
            d_e = math.hypot(hi.x_mm - ex, hi.y_mm - ey)
            if d_s <= st.width_mm / 2 + 80.0 and d_e <= st.width_mm / 2 + 80.0:
                return True
        return False

    horiz_rail_segs: list[tuple[str, float, float, float, float, float]] = []
    for rl in railings:
        pts = rl.points_3d_mm
        for k in range(len(pts) - 1):
            p0, p1 = pts[k], pts[k + 1]
            if abs(p1.z_mm - p0.z_mm) <= 5.0:
                rz = round(p0.z_mm, 1)
                cands = [s for zval, arr in flat_slabs_by_z.items() if abs(zval - rz) <= 10.0 for s in arr]
                mx, my = 0.5 * (p0.x_mm + p1.x_mm), 0.5 * (p0.y_mm + p1.y_mm)
                for lbl, px, py in (("start", p0.x_mm, p0.y_mm), ("mid", mx, my), ("end", p1.x_mm, p1.y_mm)):
                    assert any(_on_slab(s, px, py, tol=120.0) for s in cands), (
                        f"Floating horiz rail {rl.code}[{k}] {lbl}=({px},{py},{rz})"
                    )
                horiz_rail_segs.append((rl.code, p0.x_mm, p0.y_mm, p1.x_mm, p1.y_mm, rz))
            else:
                assert _matches_any_stair(p0, p1), (
                    f"Floating sloped rail {rl.code}[{k}]: ({p0.x_mm},{p0.y_mm},{p0.z_mm})->({p1.x_mm},{p1.y_mm},{p1.z_mm})"
                )

    for st in stairs:
        bz = elev_map[st.base_level] + st.base_offset_mm
        tz = bz + st.rise_mm
        dx, dy = st.end_mm.x_mm - st.start_mm.x_mm, st.end_mm.y_mm - st.start_mm.y_mm
        L = math.hypot(dx, dy) or 1.0
        ux, uy = dx / L, dy / L
        # Check narrow corridor right across stair entry/exit threshold
        for end_pt, ez in ((st.start_mm, bz), (st.end_mm, tz)):
            cx, cy = end_pt.x_mm, end_pt.y_mm
            for rcode, x0, y0, x1, y1, rz in horiz_rail_segs:
                if abs(rz - ez) > 15.0:
                    continue
                # Sample 5 points along rail seg and check if any crosses the middle half of stair opening
                for t in (0.0, 0.25, 0.5, 0.75, 1.0):
                    rx, ry = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                    along = (rx - cx) * ux + (ry - cy) * uy
                    perp = abs(-(rx - cx) * uy + (ry - cy) * ux)
                    assert not (abs(along) <= 95.0 and perp <= st.width_mm * 0.25), (
                        f"Rail {rcode} blocks stair {st.code} threshold at ({cx},{cy},{ez})"
                    )

    # 3D triangle-level clash verification against 云天化三维.nwd piping & equipment
    out_dir = Path(r"c:\Users\Administrator\Desktop\云天化bim\bim-ai-studio\output\yuntianhua_master")
    meta_path = out_dir / "nwd_piping_meta.json"
    bin_path = out_dir / "nwd_piping_mesh.bin"
    if not (meta_path.exists() and bin_path.exists()):
        nwd_path = Path(r"c:\Users\Administrator\Desktop\云天化bim\云天化三维.nwd")
        extract_nwd_piping_mesh(nwd_path, out_dir)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    raw = bin_path.read_bytes()
    idx_off = meta["idx_byte_offset"]
    tris: list[tuple[str, float, float, float, float, float, float]] = []
    for b in meta["batches"]:
        bb = b["bbox_mm"]
        if bb[3] < 69000.0 or bb[0] > 86000.0 or bb[4] < 4000.0 or bb[1] > 62000.0:
            continue
        verts = struct.unpack_from(f"<{b['v_count'] * 3}f", raw, b["v_offset_floats"] * 4)
        idxs = struct.unpack_from(f"<{b['i_count']}H", raw, idx_off + b["i_offset_u16"] * 2)
        lay = b["layer"]
        for t in range(0, b["i_count"], 3):
            a, c, d = idxs[t] * 3, idxs[t + 1] * 3, idxs[t + 2] * 3
            x0 = min(verts[a], verts[c], verts[d])
            x1 = max(verts[a], verts[c], verts[d])
            if x1 < 69000.0 or x0 > 86000.0:
                continue
            y0 = min(verts[a + 1], verts[c + 1], verts[d + 1])
            y1 = max(verts[a + 1], verts[c + 1], verts[d + 1])
            if y1 < 4000.0 or y0 > 62000.0:
                continue
            z0 = min(verts[a + 2], verts[c + 2], verts[d + 2])
            z1 = max(verts[a + 2], verts[c + 2], verts[d + 2])
            tris.append((lay, x0, x1, y0, y1, z0, z1))

    def _hits(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, tol: float = 15.0) -> list[str]:
        ax0, ax1 = x0 + min(tol, (x1 - x0) * 0.1), x1 - min(tol, (x1 - x0) * 0.1)
        ay0, ay1 = y0 + min(tol, (y1 - y0) * 0.1), y1 - min(tol, (y1 - y0) * 0.1)
        az0, az1 = z0 + min(tol, (z1 - z0) * 0.1), z1 - min(tol, (z1 - z0) * 0.1)
        return sorted({
            lay for lay, tx0, tx1, ty0, ty1, tz0, tz1 in tris
            if not (tx1 <= ax0 or tx0 >= ax1 or ty1 <= ay0 or ty0 >= ay1 or tz1 <= az0 or tz0 >= az1)
        })

    clashes: list[tuple[str, str, list[str]]] = []
    for c in cols:
        w = c.section.width_mm or 350.0
        d = c.section.depth_mm or 350.0
        bz = elev_map[c.base_level] + c.base_offset_mm
        tz = elev_map[c.top_level] + c.top_offset_mm
        h = _hits(c.center_mm.x_mm - w / 2, c.center_mm.x_mm + w / 2, c.center_mm.y_mm - d / 2, c.center_mm.y_mm + d / 2, bz, tz)
        if h:
            clashes.append(("COL", c.code, h))
    for bm in beams:
        w = bm.section.width_mm or 250.0
        d = bm.section.depth_mm or 500.0
        zs = elev_map[bm.reference_level] + bm.z_offset_mm
        ze = elev_map[bm.reference_level] + (bm.end_z_offset_mm if bm.end_z_offset_mm is not None else bm.z_offset_mm)
        dx = bm.end_mm.x_mm - bm.start_mm.x_mm
        dy = bm.end_mm.y_mm - bm.start_mm.y_mm
        for k in range(8):
            t0, t1 = k / 8.0, (k + 1) / 8.0
            sx0, sx1 = bm.start_mm.x_mm + dx * t0, bm.start_mm.x_mm + dx * t1
            sy0, sy1 = bm.start_mm.y_mm + dy * t0, bm.start_mm.y_mm + dy * t1
            sz0, sz1 = zs + (ze - zs) * t0, zs + (ze - zs) * t1
            h = _hits(min(sx0, sx1) - w / 2, max(sx0, sx1) + w / 2, min(sy0, sy1) - w / 2, max(sy0, sy1) + w / 2, min(sz0, sz1) - d, max(sz0, sz1))
            if h:
                clashes.append(("BEAM", bm.code, h))
                break
    for s in slabs:
        if s.slope_ratio:
            continue
        xs = [p.x_mm for p in s.boundary_mm]
        ys = [p.y_mm for p in s.boundary_mm]
        sx0, sx1, sy0, sy1 = min(xs), max(xs), min(ys), max(ys)
        zt = elev_map[s.reference_level] + s.z_offset_mm
        zb = zt - s.thickness_mm
        has_notch = any(abs(p.x_mm - 71350.0) < 1.0 for p in s.boundary_mm)
        holes = [(min(p.x_mm for p in lp), min(p.y_mm for p in lp), max(p.x_mm for p in lp), max(p.y_mm for p in lp)) for lp in s.opening_loops_mm]
        for lay, tx0, tx1, ty0, ty1, tz0, tz1 in tris:
            if tz1 <= zb + 12.0 or tz0 >= zt - 12.0:
                continue
            if tx1 <= sx0 + 12.0 or tx0 >= sx1 - 12.0 or ty1 <= sy0 + 12.0 or ty0 >= sy1 - 12.0:
                continue
            if has_notch and tx1 <= 71350.0 + 12.0 and ty1 > 19600.0 and ty0 < 21400.0:
                continue
            cx_tri, cy_tri = 0.5 * (tx0 + tx1), 0.5 * (ty0 + ty1)
            if _pt_in_poly_only(s, cx_tri, cy_tri):
                clashes.append(("SLAB", s.code, [lay]))
                break
    for st in stairs:
        bz = elev_map[st.base_level] + st.base_offset_mm
        dx = st.end_mm.x_mm - st.start_mm.x_mm
        dy = st.end_mm.y_mm - st.start_mm.y_mm
        hw = st.width_mm / 2.0
        wx_pad = hw if abs(dx) < abs(dy) else 0.0
        wy_pad = hw if abs(dy) < abs(dx) else 0.0
        for k in range(6):
            t0, t1 = k / 6.0, (k + 1) / 6.0
            px0, px1 = st.start_mm.x_mm + dx * t0, st.start_mm.x_mm + dx * t1
            py0, py1 = st.start_mm.y_mm + dy * t0, st.start_mm.y_mm + dy * t1
            pz0, pz1 = bz + st.rise_mm * t0, bz + st.rise_mm * t1
            h = _hits(min(px0, px1) - wx_pad, max(px0, px1) + wx_pad, min(py0, py1) - wy_pad, max(py0, py1) + wy_pad, pz0 - 120.0, pz1)
            if h:
                clashes.append(("STAIR", st.code, h))
                break
    for rl in railings:
        pts = rl.points_3d_mm
        for k in range(len(pts) - 1):
            p0, p1 = pts[k], pts[k + 1]
            dx = p1.x_mm - p0.x_mm
            dy = p1.y_mm - p0.y_mm
            dz = p1.z_mm - p0.z_mm
            segs = 6 if abs(dz) > 10.0 else 1
            hit_flag = False
            for s_idx in range(segs):
                t0, t1 = s_idx / segs, (s_idx + 1) / segs
                sx0, sx1 = p0.x_mm + dx * t0, p0.x_mm + dx * t1
                sy0, sy1 = p0.y_mm + dy * t0, p0.y_mm + dy * t1
                sz0, sz1 = p0.z_mm + dz * t0, p0.z_mm + dz * t1
                h = _hits(min(sx0, sx1) - 30.0, max(sx0, sx1) + 30.0, min(sy0, sy1) - 30.0, max(sy0, sy1) + 30.0, min(sz0, sz1), max(sz0, sz1) + rl.height_mm, tol=5.0)
                if h:
                    clashes.append(("RAIL", rl.code, h))
                    hit_flag = True
                    break
            if hit_flag:
                break
    assert clashes == [], f"Unexpected NWD piping/equipment clashes: {clashes}"
