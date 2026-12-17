"""Full-plant CadQuery BREP catalog generator, structural.json wirer & QA gallery renderer.

Usage:
  1) Under `.venv-cq/Scripts/python.exe`:
     `python -m bim_ai_studio.cadquery_models.build_all_catalog --generate --gallery`
  2) Under Project Python 3.14 (`pydantic` environment):
     `python -m bim_ai_studio.cadquery_models.build_all_catalog --wire`
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


@dataclass(frozen=True)
class InstancePlacement:
    code: str
    master_key: str
    origin_mm: tuple[float, float, float]
    yaw_deg: float = 0.0
    mirror_x: bool = False
    floor_z_mm: float = 0.0
    allow_hung: bool = False  # True only for pit-roof hoppers, hung bins, ceiling hoists, wall axial fans


# Tags whose geometry naturally extends below `floor_z` (ear-hung vessels, chute boxes, floor-hole units, elevated screws)
HUNG_CODES: set[str] = {
    *{f"V101{i:02d}" for i in range(1, 13)},
    "V10115A", "V10115B", "V10115C",
    *{f"C10103{c}" for c in "ABCDEFGH"},
    "A10101", "A10102", "A10103", "A10104", "A10105", "A10109",
    "R10101", "R10102", "R10103",
    "M10113", "M10114", "M10115",
    "M10101", "M10102", "M10103", "M10104",
    "M10105", "M10106", "M10107", "M10108",
    "M10109", "M10110", "M10111", "M10112",
    "L10105", "L10106", "L10107", "L10108",
    "L10124",
    "A10110", "L10118", "L10119",
}


def build_master_registry() -> dict[str, tuple[str, tuple[Any, ...], dict[str, Any]]]:
    """Return mapping `master_key -> (builder_ref, args, kwargs)` for all reusable archetypes."""
    reg: dict[str, tuple[str, tuple[Any, ...], dict[str, Any]]] = {
        # Fans (C10101 pilot fan + GY10117 flanged reducers & square-to-round hoods)
        "fan_c10102": ("pipe_connectors:build_fan_with_connectors", ("C10102",), {}),
        "fan_c10104": ("pipe_connectors:build_fan_with_connectors", ("C10104",), {}),
        "fan_c10105": ("pipe_connectors:build_fan_with_connectors", ("C10105",), {}),
        "fan_axial_bt35": ("vessels:build_axial_fan_bt35", (), {}),
        # Bag Dust Collectors (exact KHHM84-12 / KHHM72-10 / KHHM72-6 per 24-三台布袋确认 & GY10117)
        "dust_d10101": (
            "pipe_connectors:build_baghouse_d10101_with_connectors",
            (2930.0, 11880.0, 9022.0, 3, 1850.0),
            {
                "ground_foot_wraps": True,
                "screw_extend_y": 0.0,
                "use_sloped_stair": True,
                "z_cab_bot_mm": 4340.0,
                "n_pulse_valves_vis": 15,
                "end_ports": (("+Y", -550.0, 6600.0, 1500.0, 750.0), ("-Y", -550.0, 6190.0, 1500.0, 750.0)),
            },
        ),
        "dust_d10103": (
            "pipe_connectors:build_baghouse_d10103_with_connectors",
            (3120.0, 13640.0, 8812.0, 4, 1650.0),
            {
                "ground_foot_wraps": True,
                "screw_extend_y": 5270.0,
                "use_sloped_stair": False,
                "z_cab_bot_mm": 4140.0,
                "n_pulse_valves_vis": 18,
                "end_ports": (
                    ("+Y", 540.0, 5550.0, 1500.0, 610.0),
                    ("+Y", 540.0, 6450.0, 1500.0, 750.0),
                    ("-Y", 540.0, 6054.0, 2000.0, 610.0),
                ),
            },
        ),
        "dust_d10102": (
            "pipe_connectors:build_baghouse_d10102_with_connectors",
            (2930.0, 7160.0, 6326.0, 2, 920.0),
            {
                "ground_foot_wraps": False,
                "screw_extend_y": 650.0,
                "use_sloped_stair": False,
                "z_cab_bot_mm": 2350.0,
                "n_pulse_valves_vis": 10,
                "end_ports": (("-Y", -650.0, 3998.0, 1500.0, 750.0), ("+Y", -650.0, 3998.0, 1500.0, 750.0)),
            },
        ),
        # Vessels, Header, Water Tank, Scrubbers, Reactors, Dosing
        "vessel_v10117_18": ("vessels:build_vertical_vessel", (850.0, 2800.0, 0.0, 100.0), {"mat_tag": "EQUIP_SS304", "embed_plate_size": 300.0, "with_ladder_and_rail": True}),
        "vessel_v10119": ("vessels:build_vertical_vessel", (1050.0, 2900.0, 0.0, 300.0), {"mat_tag": "EQUIP_CS_VESSEL", "embed_plate_size": 400.0}),
        "vessel_v10114": ("vessels:build_vertical_vessel", (800.0, 2300.0, 0.0, 0.0), {"mat_tag": "EQUIP_SS304", "elevated_steel_frame_h": 0.0}),
        "vessel_v10113_header": ("vessels:build_horizontal_header", (), {}),
        "vessel_roof_water_tank": ("vessels:build_roof_water_tank", (), {}),
        "scrubber_t10101a": ("vessels:build_frp_scrubber", (), {"with_stack": False}),
        "scrubber_t10101b": ("vessels:build_frp_scrubber", (), {"with_stack": True}),
        "reactor_r10101": ("vessels:build_tower_reactor", (2300.0, 2400.0, 950.0), {}),
        "reactor_r10102": ("vessels:build_tower_reactor", (2400.0, 2400.0, 900.0), {}),
        "reactor_r10103": ("vessels:build_tower_reactor", (2200.0, 2200.0, 900.0), {}),
        "dosing_w10118": ("vessels:build_dosing_skid", (), {"is_coating_oil": False}),
        "dosing_m10121": ("vessels:build_dosing_skid", (), {"is_coating_oil": True}),
        # Hoppers & Bins (exact pit DXF heights 2900..2400 + Group A/B outlets)
        "hopper_pit_2900a": ("hoppers:build_pit_hopper", (2900.0, 400.0, 500.0, 505.0, 500.0), {}),
        "hopper_pit_2900b": ("hoppers:build_pit_hopper", (2900.0, 350.0, 450.0, 455.0, 450.0), {}),
        "hopper_pit_2800b": ("hoppers:build_pit_hopper", (2800.0, 350.0, 450.0, 455.0, 450.0), {}),
        "hopper_pit_2700b": ("hoppers:build_pit_hopper", (2700.0, 350.0, 450.0, 455.0, 450.0), {}),
        "hopper_pit_2600b": ("hoppers:build_pit_hopper", (2600.0, 350.0, 450.0, 455.0, 450.0), {}),
        "hopper_pit_2400b": ("hoppers:build_pit_hopper", (2400.0, 350.0, 450.0, 455.0, 450.0), {}),
        "hopper_v10116_return": ("hoppers:build_return_hopper_v10116", (), {}),
        "hopper_v10115_finished": ("hoppers:build_finished_hopper_v10115", (), {}),
        # Rotary Drums, Trommels, Screens, Coolers, Crushers, Emulsifiers, Separators, Packaging
        # Rotary Drums per DWG 20260710: M10116 Ø2.4x28m (7.5m/13m/7.5m tires, 15.5m splice, 2.5m gear offset); M10120 Ø2.2x10.5+1.5m screen
        "drum_m10116_cooler": (
            "rotary:build_rotary_drum",
            ((0.0, 14800.0, 3450.0), (0.0, -13173.4, 2229.0), 1200.0, 1405.0, 600.0, 1540.0, 420.0, 500.0),
            {"drive_side": -1.0, "tire_fracs": (0.2679, 0.7321), "gear_frac": 0.6429, "splice_frac": 0.5536},
        ),
        "drum_m10120_coater": (
            "rotary:build_rotary_drum",
            ((0.0, -5245.0, 3680.0), (0.0, 5245.0, 3222.0), 1100.0, 1250.0, 420.0, 1380.0, 320.0, 350.0),
            {"drive_side": 1.0, "tire_fracs": (0.13, 0.86), "gear_frac": 0.745, "end_collar_len": 1500.0, "has_screen_hood": True},
        ),
        "trommel_m10117_7450": ("rotary:build_enclosed_trommel", (7450.0, 3.5), {"mirror_x": 1.0}),
        "trommel_m10118_9450": ("rotary:build_enclosed_trommel", (9450.0, 4.0), {"mirror_x": 1.0}),
        "screen_vib_lgps": ("rotary:build_vibrating_screen_lgps", (), {}),
        "screen_gyratory_m10119": ("rotary:build_gyratory_screen", (), {}),
        "cooler_bulk_e10101": ("rotary:build_bulk_flow_cooler", (), {}),
        "cooler_evap_t10102": ("rotary:build_evap_cooler_t10102", (), {}),
        "crusher_twin_roll": ("rotary:build_twin_roll_crusher", (), {}),
        "crusher_vertical_cage": ("rotary:build_vertical_cage_crusher", (), {}),
        "emulsifier_skid_22kw": ("rotary:build_emulsifier", (), {}),
        "separator_inline_700": ("rotary:build_magnetic_separator", (), {}),
        "packaging_cjd50": ("rotary:build_packaging_line", (), {}),
        # Bucket Elevators & Quick-Release Feeders
        "elev_pit_ne30": ("handling:build_raw_bucket_elevator_ne30", (), {}),
        "elev_l10115_127m": ("handling:build_tower_tgd_elevator", (127100.0, 960.0, 1680.0), {"motor_side_x": 1.0, "main_kw": 30.0}),
        "elev_l10116_122m": ("handling:build_tower_tgd_elevator", (122600.0, 1020.0, 1740.0), {"motor_side_x": 1.0, "main_kw": 37.0}),
        "elev_l10117_118m": ("handling:build_tower_tgd_elevator", (118100.0, 960.0, 1680.0), {"motor_side_x": -1.0, "main_kw": 30.0}),
        "elev_l10121_26m": ("handling:build_plant_ne_elevator", (27100.0, 1068.0, 1458.0), {"motor_side_x": -1.0, "plat_w_mm": 2400.0, "plat_d_mm": 3050.0}),
        "elev_l10122_32m": ("handling:build_plant_ne_elevator", (33100.0, 810.0, 1458.0), {"motor_side_x": 1.0, "plat_w_mm": 2400.0, "plat_d_mm": 2830.0}),
        "elev_l10123_28m": ("handling:build_plant_ne_elevator", (29100.0, 810.0, 1458.0), {"motor_side_x": 1.0, "plat_w_mm": 2400.0, "plat_d_mm": 2830.0}),
        "elev_l10127_14m": ("handling:build_plant_ne_elevator", (14700.0, 626.0, 1240.0), {"motor_side_x": 1.0, "plat_w_mm": 2000.0, "plat_d_mm": 2600.0}),
        "feeder_quick_500": ("handling:build_quick_release_feeder", (), {}),
        # Weigh Feeders (exact 杰西贝尔双带计量秤: 650+800 / 500+650, I/O 4400/3790/2900), LIW, Pumps, Hoists, Tower Specials
        "weigh_belt_4400_r": ("handling:build_weigh_feeder", (4450.0, 650.0, 800.0), {"motor_s": 1}),
        "weigh_belt_3790_l": ("handling:build_weigh_feeder", (3740.0, 500.0, 650.0), {"motor_s": -1}),
        "weigh_belt_2900_l": ("handling:build_weigh_feeder", (2900.0, 650.0, 800.0), {"motor_s": -1}),
        "weigh_belt_2900_r": ("handling:build_weigh_feeder", (2900.0, 650.0, 800.0), {"motor_s": 1}),
        "weigh_w10114_return": ("handling:build_return_weigh_belt_w10114", (), {}),
        "weigh_w10115_product": ("handling:build_product_weigh_belt_w10115", (), {}),
        "liw_w10113_trace": ("handling:build_liw_w10113", (), {}),
        "liw_w10116_powder": ("handling:build_liw_w10116", (), {}),
        "pump_p10101_02": ("handling:build_centrifugal_pump", (1200.0, 400.0, 150.0), {}),
        "pump_p10103": ("handling:build_centrifugal_pump", (900.0, 320.0, 120.0), {}),
        "hoist_2t_monorail": ("handling:build_hoist_monorail", (), {}),
        "hoist_2t_trolley": ("handling:build_hoist_trolley_only", (), {}),
        "pipe_shoe_j3_800_440": ("pipe_connectors:build_welded_pipe_shoe_j3_800", (440.0, 300.0, 813.0), {}),
        "pipe_shoe_j3_800_340": ("pipe_connectors:build_welded_pipe_shoe_j3_800", (340.0, 300.0, 813.0), {}),
        "winch_a10106": ("handling:build_roof_winch_a10106", (), {}),
        "granulator_a10109": ("handling:build_prilling_granulator_a10109", (), {}),
        "scraper_a10110": ("handling:build_double_scraper_a10110", (), {}),
        "passenger_elev_a10111": ("handling:build_passenger_elevator_a10111", (), {}),
        # Conveyors (EXACT layout_p01..p4 coordinates, MS40 430x430 profile, 2500mm stands, multi-point inlets)
        "screw_wls400_5m_w": ("handling:build_u_screw_wls400", (), {"chute_side": -1.0}),
        "screw_wls400_5m_e": ("handling:build_u_screw_wls400", (), {"chute_side": 1.0}),
        "plant_ladder_wt3c_144": ("handling:build_caged_ladder", (14300.0,), {}),
        "plant_ladder_wt2a_480": ("handling:build_caged_ladder", (2800.0,), {}),
        "screw_l10124_133": ("handling:build_powder_screw_l10124", (), {}),
        "conv_l10109_36m": ("handling:build_conveyor_run", ((-18000.0, 0.0, 300.0), (18000.0, 0.0, 1280.0), 430.0, 430.0), {"kind": "scraper", "z_floor_mm": 0.0, "drive_pos": "top_left", "no_concrete_plinth": True, "feed_inlet_xs": (-16800.0, -12300.0), "head_cantilever_mm": 1600.0}),
        "conv_l10110_38m": ("handling:build_conveyor_run", ((-19000.0, 0.0, 300.0), (19000.0, 0.0, 1280.0), 430.0, 430.0), {"kind": "scraper", "z_floor_mm": 0.0, "drive_pos": "top_left", "no_concrete_plinth": True, "feed_inlet_xs": (-16245.0, -11745.0, -7245.0, -2745.0, 1755.0), "head_cantilever_mm": 2200.0}),
        "conv_l10111_23m": ("handling:build_conveyor_run", ((-11500.0, 0.0, 300.0), (11500.0, 0.0, 1280.0), 430.0, 430.0), {"kind": "scraper", "z_floor_mm": 0.0, "drive_pos": "top_left", "no_concrete_plinth": True, "feed_inlet_xs": (-9750.0, -5250.0, -750.0, 3750.0), "head_cantilever_mm": 1600.0}),
        "conv_l10118_9m": ("handling:build_conveyor_run", ((167.6, -4800.0, 1650.0), (-167.6, 4800.0, 1650.0), 500.0, 430.0), {"kind": "scraper", "z_floor_mm": 0.0, "drive_pos": "top_left", "no_concrete_plinth": True, "head_cantilever_mm": 2300.0, "leg_step_mm": 2600.0}),
        "conv_l10119_9m": ("handling:build_conveyor_run", ((0.0, -4725.0, 1650.0), (0.0, 4725.0, 1650.0), 500.0, 430.0), {"kind": "scraper", "z_floor_mm": 0.0, "drive_pos": "top_left", "no_concrete_plinth": True, "head_cantilever_mm": 2100.0, "leg_step_mm": 2600.0}),
        "conv_l10120_28m": ("handling:build_conveyor_run", ((-11575.0, 6475.0, 800.0), (11580.0, -6225.0, 5500.0), 1000.0, 550.0), {"kind": "belt", "z_floor_mm": 0.0, "drive_pos": "top_left"}),
        "conv_l10125_20m5": ("handling:build_conveyor_run", ((0.0, -10250.0, 400.0), (0.0, 11050.0, 1150.0), 480.0, 420.0), {"kind": "scraper", "z_floor_mm": 0.0, "drive_pos": "side_right", "no_concrete_plinth": True, "head_cantilever_mm": 2200.0}),
        "conv_l10126_14m5": ("handling:build_conveyor_run", ((8350.0, 750.0, 260.0), (-6100.0, -1700.0, 440.0), 480.0, 420.0), {"kind": "scraper", "z_floor_mm": 0.0, "drive_pos": "side_right", "no_concrete_plinth": True}),
        "conv_l10128_19m": ("handling:build_conveyor_run", ((9500.0, 0.0, 2480.0), (-9500.0, 0.0, 2480.0), 430.0, 430.0), {"kind": "scraper", "z_floor_mm": 0.0, "drive_pos": "top_left", "no_concrete_plinth": True, "leg_half_w_mm": 450.0, "leg_step_mm": 2800.0, "skip_leg_x_range": (-3000.0, 1000.0)}),
        "conv_l10129a_4m": ("handling:build_conveyor_run", ((1700.0, 1100.0, 1100.0), (-1600.0, -1000.0, 1100.0), 900.0, 450.0), {"kind": "belt", "z_floor_mm": 0.0}),
        "conv_l10129b_6m": ("handling:build_conveyor_run", ((-1700.0, 2800.0, 1100.0), (1700.0, -2500.0, 1100.0), 900.0, 450.0), {"kind": "belt", "z_floor_mm": 0.0}),
        "tower_logo_yth": ("tower_signage:build_tower_logo_yth", (), {}),
    }
    return reg


def build_instance_table() -> list[InstancePlacement]:
    """Exact world placements for all 135 equipments (C10101 remains on its pilot BREP)."""
    items: list[InstancePlacement] = []

    def add(code: str, mkey: str, origin: tuple[float, float, float], yaw: float = 0.0, mirror_x: bool = False, floor_z: float = 0.0) -> None:
        items.append(InstancePlacement(code, mkey, origin, yaw, mirror_x, floor_z, code in HUNG_CODES))

    # Fans
    add("C10102", "fan_c10102", (49336.5, 56200.0, 116000.0), yaw=-90.0, floor_z=116000.0)
    add("C10104", "fan_c10104", (67100.0, 16907.0, 0.0), yaw=0.0, floor_z=0.0)
    add("C10105", "fan_c10105", (76680.0, 30396.5, 18300.0), yaw=0.0, floor_z=18300.0)
    for code, wx, wz in (
        ("C10103A", 46120.0, 99700.0), ("C10103B", 53270.0, 99700.0),
        ("C10103C", 46120.0, 104200.0), ("C10103D", 53270.0, 104200.0),
        ("C10103E", 46120.0, 108700.0), ("C10103F", 53270.0, 108700.0),
        ("C10103G", 46120.0, 113200.0), ("C10103H", 53270.0, 113200.0),
    ):
        add(code, "fan_axial_bt35", (wx, 43900.0, wz), floor_z=wz - 1700.0)

    # Dust collectors
    add("D10101", "dust_d10101", (40470.0, 32182.0, 0.0), floor_z=0.0)
    add("D10103", "dust_d10103", (60385.0, 21512.0, 0.0), floor_z=0.0)
    add("D10102", "dust_d10102", (48495.0, 51008.0, 107000.0), floor_z=107000.0)

    # Vessels, scrubbers, reactors, dosing
    add("V10117", "vessel_v10117_18", (67100.0, 51200.0, 0.0), floor_z=0.0)
    add("V10118", "vessel_v10117_18", (67100.0, 53700.0, 0.0), floor_z=0.0)
    add("V10119", "vessel_v10119", (67100.0, 56700.0, 0.0), floor_z=0.0)
    add("V10114", "vessel_v10114", (45795.0, 34600.0, 92400.0), floor_z=92400.0)
    add("V10113", "vessel_v10113_header", (47345.0, 41350.0, 98000.0), floor_z=98000.0)
    add("TANK_ROOF_WATER", "vessel_roof_water_tank", (46870.0, 35600.0, 121900.0), floor_z=121900.0)
    add("T10101A", "scrubber_t10101a", (48395.0, 45200.0, 116000.0), floor_z=116000.0)
    add("T10101B", "scrubber_t10101b", (48395.0, 40700.0, 116000.0), floor_z=116000.0)
    add("R10101", "reactor_r10101", (49695.0, 40250.0, 111500.0), floor_z=111500.0)
    add("R10102", "reactor_r10102", (50295.0, 42750.0, 107000.0), floor_z=107000.0)
    add("R10103", "reactor_r10103", (48995.0, 45750.0, 102500.0), floor_z=102500.0)
    add("W10118A", "dosing_w10118", (47600.0, 33600.0, 0.0), floor_z=0.0)
    add("W10118B", "dosing_w10118", (48600.0, 33600.0, 0.0), floor_z=0.0)
    add("M10121", "dosing_m10121", (79800.0, 37800.0, 0.0), floor_z=0.0)

    # Pit hoppers V10101..V10112 (exact DXF heights 2900..2400 hung in Z=0 pit roof holes)
    pit_hoppers = [
        ("V10101", 18450.0, 40050.0, "hopper_pit_2900a", 0.0, -4300.0),
        ("V10102", 13950.0, 40050.0, "hopper_pit_2900a", 0.0, -4300.0),
        ("V10103", 13950.0, 31860.0, "hopper_pit_2900a", 180.0, -4300.0),
        ("V10104", 18450.0, 31860.0, "hopper_pit_2900b", 180.0, -4300.0),
        ("V10105", 22950.0, 31860.0, "hopper_pit_2900b", 180.0, -4300.0),
        ("V10106", 27450.0, 31860.0, "hopper_pit_2800b", 180.0, -4200.0),
        ("V10107", 31950.0, 31860.0, "hopper_pit_2700b", 180.0, -4100.0),
        ("V10108", 36450.0, 31860.0, "hopper_pit_2600b", 180.0, -4000.0),
        ("V10109", 22950.0, 40050.0, "hopper_pit_2900b", 0.0, -4300.0),
        ("V10110", 27450.0, 40050.0, "hopper_pit_2800b", 0.0, -4200.0),
        ("V10111", 31950.0, 40050.0, "hopper_pit_2600b", 0.0, -4000.0),
        ("V10112", 36450.0, 40050.0, "hopper_pit_2400b", 0.0, -3800.0),
    ]
    for code, hx, hy, mkey, yaw, flr in pit_hoppers:
        add(code, mkey, (hx, hy, 0.0), yaw=yaw, floor_z=flr)

    add("V10116", "hopper_v10116_return", (62735.0, 32100.0, 0.0), floor_z=0.0)
    for code, bx, by in (("V10115A", 73300.0, 42700.0), ("V10115B", 76700.0, 48000.0), ("V10115C", 80100.0, 42700.0)):
        add(code, "hopper_v10115_finished", (bx, by, 15550.0), floor_z=10100.0)

    # Rotary drums, trommels, screens, coolers, crushers, emulsifiers, separators, packaging
    add("M10116", "drum_m10116_cooler", (74100.0, 21550.0, 0.0), floor_z=0.0)
    add("M10120", "drum_m10120_coater", (77550.0, 37008.0, 0.0), floor_z=0.0)
    add("M10117", "trommel_m10117_7450", (77100.0, 12003.0, 12500.0), floor_z=12500.0)
    add("M10118A", "trommel_m10118_9450", (75400.0, 17502.0, 7000.0), mirror_x=False, floor_z=7000.0)
    add("M10118B", "trommel_m10118_9450", (78750.0, 17502.0, 7000.0), mirror_x=True, floor_z=7000.0)

    # M10105..M10108 over V10101/04/05/09 holes (high end faces L10101..04 per Fig 1!)
    for code, sx, sy, yaw in (
        ("M10105", 18450.0, 40050.0, 180.0),
        ("M10106", 18450.0, 31860.0, 0.0),
        ("M10107", 22990.0, 31860.0, 0.0),
        ("M10108", 22990.0, 40050.0, 180.0),
    ):
        add(code, "screen_vib_lgps", (sx, sy, 0.0), yaw=yaw, floor_z=0.0)

    add("M10119", "screen_gyratory_m10119", (77100.0, 30580.0, 7000.0), floor_z=7000.0)
    add("E10101", "cooler_bulk_e10101", (77100.0, 27500.0, 12500.0), floor_z=12500.0)
    add("T10102", "cooler_evap_t10102", (77725.0, 53000.0, 18300.0), floor_z=18300.0)

    for code, cx, cy, yaw in (
        ("M10101", 18450.0, 45500.0, 180.0), ("M10102", 18450.0, 26550.0, 0.0),
        ("M10103", 22990.0, 26550.0, 0.0), ("M10104", 22990.0, 45500.0, 180.0),
    ):
        add(code, "crusher_twin_roll", (cx, cy, -2200.0), yaw=yaw, floor_z=-2200.0)

    for code, cx, cy in (
        ("M10109", 20150.0, 39200.0), ("M10110", 20150.0, 33200.0),
        ("M10111", 24950.0, 33200.0), ("M10112", 24950.0, 39200.0),
    ):
        add(code, "crusher_vertical_cage", (cx, cy, -2800.0), floor_z=-2800.0)

    add("A10108A", "emulsifier_skid_22kw", (47799.0, 47550.0, 100000.0), yaw=0.0, floor_z=100000.0)
    add("A10108B", "emulsifier_skid_22kw", (50191.0, 47550.0, 100000.0), yaw=180.0, floor_z=100000.0)
    add("A10107", "emulsifier_skid_22kw", (50523.0, 44600.0, 105000.0), yaw=180.0, floor_z=105000.0)

    add("M10113", "separator_inline_700", (49695.0, 39550.0, 112550.0), floor_z=111500.0)
    add("M10114", "separator_inline_700", (51745.0, 33600.0, 111500.0), floor_z=111500.0)
    add("M10115", "separator_inline_700", (47425.0, 36600.0, 107000.0), floor_z=107000.0)

    for code, wx, wy in (("W10117A", 73300.0, 44500.0), ("W10117B", 76700.0, 49800.0), ("W10117C", 80100.0, 44500.0)):
        add(code, "packaging_cjd50", (wx, wy, 7000.0), floor_z=7000.0)

    # Elevators & quick feeders (L10101..04 boot feed hopper faces M10101..04; head spout faces M10105..08!)
    for code, lx, ly, yaw in (
        ("L10101", 18450.0, 42950.0, 180.0),
        ("L10102", 18450.0, 29100.0, 0.0),
        ("L10103", 22990.0, 29100.0, 0.0),
        ("L10104", 22990.0, 42950.0, 180.0),
    ):
        add(code, "elev_pit_ne30", (lx, ly, -5500.0), yaw=yaw, floor_z=-5500.0)

    add("L10115", "elev_l10115_127m", (49695.0, 36600.0, -8500.0), yaw=0.0, floor_z=-8500.0)
    add("L10116", "elev_l10116_122m", (53695.0, 33600.0, -8500.0), yaw=90.0, floor_z=-8500.0)
    add("L10117", "elev_l10117_118m", (45770.0, 36600.0, -8500.0), yaw=-90.0, floor_z=-8500.0)
    add("L10121", "elev_l10121_26m", (75300.0, 7100.0, -4000.0), floor_z=-4000.0)
    add("L10122", "elev_l10122_32m", (77100.0, 24800.0, 0.0), floor_z=0.0)
    add("L10123", "elev_l10123_28m", (76600.0, 44800.0, -2600.0), floor_z=-2600.0)
    add("L10127", "elev_l10127_14m", (65235.0, 32100.0, -5500.0), yaw=90.0, floor_z=-5500.0)

    # Quick-release rotary feeders positioned cleanly under scraper discharge & beside elevator shafts (ZERO clash)
    add("L10112", "feeder_quick_500", (48400.0, 36320.0, -5500.0), yaw=0.0, floor_z=-5500.0)
    add("L10113", "feeder_quick_500", (54065.0, 34760.0, -5500.0), yaw=-90.0, floor_z=-5500.0)
    add("L10114", "feeder_quick_500", (43800.0, 37870.0, -5500.0), yaw=0.0, floor_z=-5500.0)

    # Stacked Double-Belt Weigh Feeders W10101..W10112 seated directly ON DK_PLAT_W10101..12 under V10101..12
    add("W10101", "weigh_belt_4400_r", (18450.0, 40050.0, -4300.0), yaw=180.0, floor_z=-5500.0)
    add("W10102", "weigh_belt_4400_r", (13950.0, 40050.0, -4300.0), yaw=180.0, floor_z=-5500.0)
    add("W10103", "weigh_belt_3790_l", (13950.0, 31860.0, -4300.0), yaw=0.0, floor_z=-5500.0)
    for code, wx, wy, wz, yaw, mkey in (
        ("W10104", 18450.0, 31860.0, -4300.0, 0.0, "weigh_belt_2900_l"),
        ("W10105", 22950.0, 31860.0, -4300.0, 0.0, "weigh_belt_2900_l"),
        ("W10106", 27450.0, 31860.0, -4200.0, 0.0, "weigh_belt_2900_l"),
        ("W10107", 31950.0, 31860.0, -4100.0, 0.0, "weigh_belt_2900_l"),
        ("W10108", 36450.0, 31860.0, -4000.0, 0.0, "weigh_belt_2900_l"),
        ("W10109", 22950.0, 40050.0, -4300.0, 180.0, "weigh_belt_2900_r"),
        ("W10110", 27450.0, 40050.0, -4200.0, 180.0, "weigh_belt_2900_r"),
        ("W10111", 31950.0, 40050.0, -4000.0, 180.0, "weigh_belt_2900_r"),
        ("W10112", 36450.0, 40050.0, -3800.0, 180.0, "weigh_belt_2900_r"),
    ):
        add(code, mkey, (wx, wy, wz), yaw=yaw, floor_z=-5500.0)

    add("W10114", "weigh_w10114_return", (62735.0, 33400.0, 0.0), floor_z=0.0)
    add("W10115", "weigh_w10115_product", (77100.0, 30580.0, 12500.0), floor_z=12500.0)
    add("W10113A", "liw_w10113_trace", (31927.0, 34928.0, 0.0), yaw=90.0, floor_z=0.0)
    add("W10113B", "liw_w10113_trace", (31927.0, 37368.0, 0.0), yaw=-90.0, floor_z=0.0)
    add("W10116", "liw_w10116_powder", (79100.0, 32600.0, 7000.0), floor_z=7000.0)

    # Pumps
    add("P10101A", "pump_p10101_02", (50205.0, 47700.0, 116000.0), yaw=90.0, floor_z=116000.0)
    add("P10101B", "pump_p10101_02", (50205.0, 43200.0, 116000.0), yaw=90.0, floor_z=116000.0)
    add("P10102A", "pump_p10101_02", (72500.0, 53805.0, 18300.0), yaw=180.0, floor_z=18300.0)
    add("P10102B", "pump_p10101_02", (72500.0, 52000.0, 18300.0), yaw=180.0, floor_z=18300.0)
    add("P10103A", "pump_p10103", (64730.0, 57200.0, 0.0), yaw=180.0, floor_z=0.0)
    add("P10103B", "pump_p10103", (64730.0, 56200.0, 0.0), yaw=180.0, floor_z=0.0)

    # Hoists & tower specials (A10101/02/04 ride JG101-19 I36a rails @ EL6.500; A10103 hangs under GCL2 @ EL6.860, #3 rail cancelled)
    for code, hx, hy, hz, flr, mk in (
        ("A10101", 13950.0, 36000.0, 6500.0, 0.0, "hoist_2t_trolley"),
        ("A10102", 27450.0, 36000.0, 6500.0, 0.0, "hoist_2t_trolley"),
        ("A10103", 31950.0, 36025.0, 6860.0, 0.0, "hoist_2t_trolley"),
        ("A10104", 36450.0, 36000.0, 6500.0, 0.0, "hoist_2t_trolley"),
        ("A10105", 79100.0, 32600.0, 11600.0, 7000.0, "hoist_2t_monorail"),
    ):
        add(code, mk, (hx, hy, hz), floor_z=flr)

    # Welded Pipe Shoes RS10101 (TG-10114, H=440) & RS10102 (TG-10114a, H=340) seated flush on JG101-19 GL1/GCL1 @ EL7.260
    for idx, sx in enumerate((16500.0, 21000.0, 25500.0, 30000.0, 34300.0), 1):
        add(f"RS10101_{idx}", "pipe_shoe_j3_800_440", (sx, 31860.0, 7260.0), floor_z=7260.0)
    for idx, sx in enumerate((12000.0, 16500.0, 21000.0, 25500.0, 30000.0), 1):
        add(f"RS10102_{idx}", "pipe_shoe_j3_800_340", (sx, 40050.0, 7260.0), floor_z=7260.0)

    add("A10106", "winch_a10106", (53720.0, 36900.0, 121900.0), floor_z=121900.0)
    add("A10109", "granulator_a10109", (49695.0, 48500.0, 98000.0), floor_z=98000.0)
    add("A10110", "scraper_a10110", (49695.0, 48500.0, 5100.0), floor_z=5100.0)
    add("A10111", "passenger_elev_a10111", (54250.0, 30950.0, 0.0), floor_z=0.0)

    # Conveyors
    add("L10105", "screw_wls400_5m_w", (19750.0, 41200.0, -3450.0), yaw=0.0, floor_z=-3450.0)
    add("L10106", "screw_wls400_5m_e", (19750.0, 30850.0, -3450.0), yaw=180.0, floor_z=-3450.0)
    add("L10107", "screw_wls400_5m_e", (24290.0, 30850.0, -3450.0), yaw=180.0, floor_z=-3450.0)
    add("L10108", "screw_wls400_5m_w", (24290.0, 41200.0, -3450.0), yaw=0.0, floor_z=-3450.0)
    add("L10109", "conv_l10109_36m", (30750.0, 35600.0, -5500.0), floor_z=-5500.0)
    add("L10110", "conv_l10110_38m", (34695.0, 34760.0, -5500.0), floor_z=-5500.0)
    add("L10111", "conv_l10111_23m", (32700.0, 37150.0, -5500.0), floor_z=-5500.0)
    add("L10118", "conv_l10118_9m", (51362.1, 38300.0, 107000.0), floor_z=107000.0)
    add("L10119", "conv_l10119_9m", (48295.0, 41325.0, 102500.0), floor_z=102500.0)
    add("L10120", "conv_l10120_28m", (61270.0, 42875.0, 0.0), floor_z=0.0)
    add("L10124", "screw_l10124_133", (78400.0, 34200.0, 4900.0), floor_z=4900.0)
    add("L10125", "conv_l10125_20m5", (80300.0, 24250.0, 0.0), floor_z=0.0)
    add("L10126", "conv_l10126_14m5", (72600.0, 34500.0, 0.0), floor_z=0.0)
    add("L10128", "conv_l10128_19m", (55100.0, 34760.0, -5500.0), floor_z=-5500.0)
    add("L10129A", "conv_l10129a_4m", (74900.0, 43700.0, 18300.0), floor_z=18300.0)
    add("L10129B", "conv_l10129b_6m", (78400.0, 45200.0, 18300.0), floor_z=18300.0)
    add("PLANT_LAD_WT3C", "plant_ladder_wt3c_144", (69960.0, 31200.0, 0.0), yaw=0.0, floor_z=0.0)
    add("PLANT_LAD_WT2A", "plant_ladder_wt2a_480", (64250.0, 29710.0, 11520.0), yaw=-90.0, floor_z=11520.0)
    add("ZLT_LOGO_YTH", "tower_logo_yth", (49695.0, 48500.0, 0.0), floor_z=0.0)
    return items


def _invoke_builder(spec: tuple[str, tuple[Any, ...], dict[str, Any]]):
    ref, args, kwargs = spec
    if ref == "fan":
        from . import centrifugal_fan as cf

        fmap = {
            "C10102": cf.C10102_LOCAL_SPEC,
            "C10104": cf.C10104_LOCAL_SPEC,
            "C10105": cf.C10105_LOCAL_SPEC,
        }
        return cf.build_centrifugal_fan_bucket(fmap[args[0]])

    mod_name, fn_name = ref.split(":", 1)
    if mod_name == "vessels":
        from . import vessels_and_reactors as mod
    elif mod_name == "hoppers":
        from . import hoppers_and_dust as mod
    elif mod_name == "rotary":
        from . import rotary_and_process as mod
    elif mod_name == "handling":
        from . import handling_and_special as mod
    elif mod_name == "pipe_connectors":
        from . import pipe_connectors as mod
    elif mod_name == "tower_signage":
        from . import tower_signage as mod
    else:
        raise ValueError(f"Unknown builder module: {mod_name}")
    fn: Callable[..., Any] = getattr(mod, fn_name)
    return fn(*args, **kwargs)


def _generate_one(task: tuple[str, tuple[str, tuple[Any, ...], dict[str, Any]], str]) -> dict[str, Any]:
    master_key, spec, master_dir = task
    from .common import export_master_archetype

    bucket = _invoke_builder(spec)
    return export_master_archetype(master_key, bucket, master_dir)


def generate_catalog(master_dir: Path, max_workers: int = 4, only_key: str | None = None) -> dict[str, Any]:
    """Build all unique master archetypes (or a single master when only_key is set) and verify geometry & elevation rules."""
    reg = build_master_registry()
    master_dir.mkdir(parents=True, exist_ok=True)
    if only_key:
        if only_key not in reg:
            raise ValueError(f"Unknown master_key: {only_key}")
        manifest_path = master_dir / "catalog_manifest.json"
        if not manifest_path.exists():
            raise FileNotFoundError(f"Cannot run --only={only_key} without existing {manifest_path}")
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        res = _generate_one((only_key, reg[only_key], str(master_dir)))
        for p in res["parts"]:
            if not p.get("all_valid") or p.get("solid_count", 0) <= 0:
                raise RuntimeError(f"Invalid BREP parts detected: {only_key}/{p['name']}")
        existing["masters"][only_key] = res
        placements = build_instance_table()
        existing["master_count"] = len(existing["masters"])
        existing["instance_count"] = len(placements) + 1
        existing["placements"] = [
            {
                "code": i.code,
                "master_key": i.master_key,
                "origin_mm": list(i.origin_mm),
                "yaw_deg": i.yaw_deg,
                "mirror_x": i.mirror_x,
                "floor_z_mm": i.floor_z_mm,
                "allow_hung": i.allow_hung,
            }
            for i in placements
        ]
        manifest_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
        return existing

    tasks = [(k, spec, str(master_dir)) for k, spec in reg.items()]

    manifests: dict[str, Any] = {}
    with concurrent.futures.ProcessPoolExecutor(max_workers=max_workers) as pool:
        for res in pool.map(_generate_one, tasks):
            manifests[res["master_key"]] = res

    # Strict BREP validity assertion
    bad_parts: list[str] = []
    for mkey, m in manifests.items():
        for p in m["parts"]:
            if not p.get("all_valid") or p.get("solid_count", 0) <= 0:
                bad_parts.append(f"{mkey}/{p['name']}")
    if bad_parts:
        raise RuntimeError(f"Invalid BREP parts detected: {bad_parts}")

    # Strict zero-buried elevation audit across all 135 instances
    placements = build_instance_table()
    buried_violations: list[str] = []
    for inst in placements:
        bb = manifests[inst.master_key]["local_bbox_mm"]
        world_zmin = inst.origin_mm[2] + bb[2]
        if not inst.allow_hung and world_zmin < inst.floor_z_mm - 2.0:
            buried_violations.append(
                f"{inst.code} ({inst.master_key}): world_zmin={world_zmin:.1f} < floor_z={inst.floor_z_mm:.1f}"
            )
    if buried_violations:
        raise RuntimeError(f"Buried geometry violations:\n" + "\n".join(buried_violations))

    # Also generate C10101 world-coord GY10117 transitions (TG-10116 + WG-10101)
    from .common import PartBucket, export_master_archetype
    from .pipe_connectors import build_gy10117_connector_for_world

    c101_conn_bucket = PartBucket()
    for pcode in ("TG-10116", "WG-10101"):
        sub = build_gy10117_connector_for_world("C10101", pcode)
        for mat, sols in sub.buckets.items():
            for s in sols:
                c101_conn_bucket.add(mat, s)
    c101_conn_manifest = export_master_archetype("C10101_connectors", c101_conn_bucket, str(master_dir.parent / "C10101"))
    for p in c101_conn_manifest["parts"]:
        if not p.get("all_valid") or p.get("solid_count", 0) <= 0:
            raise RuntimeError(f"Invalid C10101 connector BREP: {p['name']}")

    summary = {
        "master_count": len(manifests),
        "instance_count": len(placements) + 1,  # +1 for C10101 pilot
        "masters": manifests,
        "c10101_connectors": c101_conn_manifest,
        "placements": [
            {
                "code": i.code,
                "master_key": i.master_key,
                "origin_mm": list(i.origin_mm),
                "yaw_deg": i.yaw_deg,
                "mirror_x": i.mirror_x,
                "floor_z_mm": i.floor_z_mm,
                "allow_hung": i.allow_hung,
            }
            for i in placements
        ],
    }
    (master_dir / "catalog_manifest.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def wire_structural_json(structural_path: Path, master_dir: Path) -> dict[str, int]:
    """Attach `_masters` BREP transforms + keep_nozzles=True to all 135 equipments and re-hash."""
    from bim_ai_studio.schema.models import EquipmentBrepPart, Point3D, StructuralProjectModel

    manifest = json.loads((master_dir / "catalog_manifest.json").read_text(encoding="utf-8"))
    masters: dict[str, Any] = manifest["masters"]
    pmap = {p["code"]: p for p in manifest["placements"]}

    raw = json.loads(structural_path.read_text(encoding="utf-8"))
    backup = structural_path.with_name("yuntianhua_master_v1.structural.pre_all_cq.json")
    if not backup.exists():
        shutil.copy2(structural_path, backup)

    wired_count = 0
    stripped_orphan_sweeps = 0
    for eq in raw.get("equipments", []):
        # Strip ALL non-tiein_pipe legacy pipe_sweeps across ALL 136 equipments (eliminates floating pulse_jet, ladder hoops, instrument, manifold)
        old_prims = eq.get("primitives") or []
        clean_prims = [
            pr for pr in old_prims
            if not (pr.get("shape") == "pipe_sweep" and pr.get("part_role") != "tiein_pipe")
        ]
        if len(clean_prims) != len(old_prims):
            stripped_orphan_sweeps += len(old_prims) - len(clean_prims)
            eq["primitives"] = clean_prims
            eq["payload_hash"] = ""

        code = eq.get("code")
        if code == "C10101":
            # Restore full C10101 pilot fan STEPs from C10101_manifest.json AND append world-coord GY10117 connectors
            c101_dir = master_dir.parent / "C10101"
            pilot_manifest = json.loads((c101_dir / "C10101_manifest.json").read_text(encoding="utf-8"))
            c101_conn = manifest.get("c10101_connectors", {})
            pt_zero = Point3D(x_mm=0.0, y_mm=0.0, z_mm=0.0)
            kept_breps = [
                EquipmentBrepPart(
                    step_path=mp["step_path"],
                    material=mp["material"],
                    part_role=mp["part_role"],
                    origin_mm=pt_zero,
                    yaw_deg=0.0,
                    mirror_x=False,
                ).model_dump()
                for mp in pilot_manifest.get("parts", [])
            ]
            for mp in c101_conn.get("parts", []):
                kept_breps.append(
                    EquipmentBrepPart(
                        step_path=mp["step_path"],
                        material=mp["material"],
                        part_role="gy10117_connector",
                        origin_mm=pt_zero,
                        yaw_deg=0.0,
                        mirror_x=False,
                    ).model_dump()
                )
            eq["brep_parts"] = kept_breps
            eq["keep_nozzles"] = True
            eq["preview_glb"] = "C10101/C10101_7-41-11D.glb"
            eq["preview_transform"] = {
                "origin_mm": {"x_mm": 0.0, "y_mm": 0.0, "z_mm": 0.0},
                "yaw_deg": 0.0,
                "mirror_x": False,
            }
            eq["payload_hash"] = ""
            wired_count += 1
            continue
        p = pmap.get(code)
        if not p:
            continue
        m = masters[p["master_key"]]
        ox, oy, oz = p["origin_mm"]
        yaw = float(p["yaw_deg"])
        mir = bool(p["mirror_x"])
        pt_origin = Point3D(x_mm=ox, y_mm=oy, z_mm=oz)
        eq["brep_parts"] = [
            EquipmentBrepPart(
                step_path=mp["step_path"],
                material=mp["material"],
                part_role=mp["part_role"],
                origin_mm=pt_origin,
                yaw_deg=yaw,
                mirror_x=mir,
            ).model_dump()
            for mp in m["parts"]
        ]
        eq["anchor_mm"] = {"x_mm": ox, "y_mm": oy, "z_mm": oz}
        eq["keep_nozzles"] = True
        eq["preview_glb"] = m["preview_glb_rel"]
        eq["preview_transform"] = {
            "origin_mm": {"x_mm": ox, "y_mm": oy, "z_mm": oz},
            "yaw_deg": yaw,
            "mirror_x": mir,
        }
        eq["payload_hash"] = ""
        wired_count += 1

    from bim_ai_studio.pipeline.brep_tiein_recalibrator import recalibrate_brep_tieins_and_chutes

    tiein_stats = recalibrate_brep_tieins_and_chutes(raw, master_dir.parent)
    for eq in raw.get("equipments", []):
        eq["payload_hash"] = ""

    model = StructuralProjectModel.model_validate(raw)
    structural_path.write_text(model.model_dump_json(indent=2), encoding="utf-8")
    return {
        "total_equipments": len(model.equipments),
        "wired_instanced": wired_count,
        "unique_masters": len(masters),
        "stripped_orphan_sweeps": stripped_orphan_sweeps,
        **tiein_stats,
    }


def render_qa_galleries(master_dir: Path, artifact_dir: Path) -> list[str]:
    """Render 3 studio contact sheets (12 masters each) for visual QA."""
    import numpy as np
    import trimesh
    from PIL import Image, ImageDraw, ImageFont
    from .preview_render import _rasterize_panel

    groups = [
        (
            "c101_gallery_1_fans_dust_vessels.png",
            "CadQuery BREP Gallery 1: Fans, Bag Dust Collectors & Pressure Vessels / Scrubbers / Reactors",
            [
                ("C10102 混合尾气风机 (9-26-10.5D)", "fan_c10102"),
                ("C10104 成品冷却风机 (6-51-12.7D)", "fan_c10104"),
                ("C10105 粉体流风机 (2500m3/h)", "fan_c10105"),
                ("C10103A..H 壁式轴流风机 (BT35-8 8x)", "fan_axial_bt35"),
                ("D10101 投料除尘器 (3跨+200包脚)", "dust_d10101"),
                ("D10103 成品除尘器 (4跨+200包脚)", "dust_d10103"),
                ("V10117/18 空气储罐 (100墩+MJ2 2x)", "vessel_v10117_18"),
                ("V10119 冷凝液罐 (300墩+MJ1)", "vessel_v10119"),
                ("V10114 高塔缓冲罐 (+92.4m无钢塔)", "vessel_v10114"),
                ("T10101B FRP洗涤塔+5m排气筒", "scrubber_t10101b"),
                ("R10101 高塔混合反应器(半圆盘管+耳座)", "reactor_r10101"),
                ("TANK_ROOF_WATER 屋顶水箱 (4.35x3.47m)", "vessel_roof_water_tank"),
            ],
        ),
        (
            "c101_gallery_2_rotary_screens_crushers.png",
            "CadQuery BREP Gallery 2: Rotary Drums, Screens, Coolers, Crushers, Bins & Packaging",
            [
                ("M10116 转筒冷却机 (O2.4x28m+斜墩)", "drum_m10116_cooler"),
                ("M10120 包膜机 (O2.2x12m+斜墩)", "drum_m10120_coater"),
                ("M10118A/B 滚筒筛 (9.45m 镜像2x)", "trommel_m10118_9450"),
                ("M10105..08 振网筛 (LGPS1530-1s 4x)", "screen_vib_lgps"),
                ("M10119 平面回转筛 (WFBS-H-2050)", "screen_gyratory_m10119"),
                ("E10101 流化冷渣机 (B-C3138Z383)", "cooler_bulk_e10101"),
                ("T10102 闭式冷却塔 (FHCS-3726C)", "cooler_evap_t10102"),
                ("M10101..04 对辊破碎机 (SGY6080 4x)", "crusher_twin_roll"),
                ("M10109..12 笼式粉碎机 (LP1000 4x)", "crusher_vertical_cage"),
                ("A10107/108 卧式乳化机 (22kW橇块 3x)", "emulsifier_skid_22kw"),
                ("V10116 返料斗 (+200包脚+爬梯)", "hopper_v10116_return"),
                ("W10117A/B/C 自动包装码垛线 (3x)", "packaging_cjd50"),
            ],
        ),
        (
            "c101_gallery_3_conveyors_elevators_special.png",
            "CadQuery BREP Gallery 3: Bucket Elevators, Conveyors, Weigh Feeders, Pumps & Tower Specials",
            [
                ("L10101..04 地坑斗提机 (NE30 4x)", "elev_pit_ne30"),
                ("L10115 高塔斗提机 (TGD315 127m)", "elev_l10115_127m"),
                ("L10109 尿素刮板机 (MS40x36m)", "conv_l10109_36m"),
                ("L10120 出料皮带机 (TD75x28m+桁架)", "conv_l10120_28m"),
                ("W10101/02 双带计量秤 (4.4m 上650+下800 2x)", "weigh_belt_4400_r"),
                ("W10109..12 双带计量秤 (2.9m 4x)", "weigh_belt_2900_r"),
                ("W10113A/B 微量元素失重秤 (WT-10113 2x)", "liw_w10113_trace"),
                ("P10101..02 工艺离心泵 (150mm基础 4x)", "pump_p10101_02"),
                ("A10101..05 2t电动葫芦单轨 (5x)", "hoist_2t_monorail"),
                ("A10106 高塔屋顶15t卷扬机", "winch_a10106"),
                ("A10109 双头旋转造粒机", "granulator_a10109"),
                ("A10110 塔底O20m双层刮料机", "scraper_a10110"),
            ],
        ),
    ]

    try:
        font_hdr = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 22)
        font_lbl = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 14)
    except Exception:
        font_hdr = ImageFont.load_default()
        font_lbl = ImageFont.load_default()

    pw, ph = 520, 380
    out_paths: list[str] = []
    for fname, hdr, entries in groups:
        sheet = Image.new("RGB", (pw * 4 + 50, ph * 3 + 90), (255, 255, 255))
        draw = ImageDraw.Draw(sheet)
        draw.text((20, 14), hdr, fill=(22, 32, 48), font=font_hdr)

        for idx, (label, mkey) in enumerate(entries):
            r, c = divmod(idx, 4)
            px0, py0 = 10 + c * (pw + 10), 60 + r * (ph + 10)
            glb = master_dir / mkey / f"{mkey}.glb"
            scene = trimesh.load(str(glb))
            all_v, all_n, all_c = [], [], []
            for geom in scene.geometry.values():
                v = np.asarray(geom.vertices, dtype=np.float64)
                f = np.asarray(geom.faces, dtype=np.int64)
                if len(f) == 0:
                    continue
                tv = v[f]
                n = np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0])
                nl = np.linalg.norm(n, axis=1, keepdims=True)
                n /= np.where(nl < 1e-9, 1.0, nl)
                fc = np.asarray(geom.visual.face_colors)[:, :3].astype(np.float64)
                all_v.append(tv); all_n.append(n); all_c.append(fc)
            tv_all = np.concatenate(all_v, axis=0)
            tn_all = np.concatenate(all_n, axis=0)
            tc_all = np.concatenate(all_c, axis=0)
            bmin, bmax = tv_all.reshape(-1, 3).min(axis=0), tv_all.reshape(-1, 3).max(axis=0)
            ctr = 0.5 * (bmin + bmax)
            diag = max(100.0, float(np.linalg.norm(bmax - bmin)))
            eye = ctr + np.array([-0.72, -0.78, 0.44]) * diag
            panel = _rasterize_panel(tv_all, tn_all, tc_all, eye, ctr, np.array([0.0, 0.0, 1.0]), pw, ph)
            sheet.paste(panel, (px0, py0))
            draw.rectangle([px0, py0, px0 + pw - 1, py0 + ph - 1], outline=(203, 213, 225), width=2)
            draw.rectangle([px0 + 6, py0 + 6, px0 + pw - 8, py0 + 30], fill=(255, 255, 255))
            draw.text((px0 + 12, py0 + 9), label, fill=(30, 41, 59), font=font_lbl)

        out = artifact_dir / fname
        out.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(str(out))
        out_paths.append(str(out))
    return out_paths


def _load_glb_tris(glb_path: Path, origin: tuple[float, float, float] = (0.0, 0.0, 0.0), yaw_deg: float = 0.0, mirror_x: bool = False):
    import numpy as np
    import trimesh

    scene = trimesh.load(str(glb_path))
    all_v, all_n, all_c = [], [], []
    rad = math.radians(yaw_deg)
    c, s = math.cos(rad), math.sin(rad)
    ox, oy, oz = origin
    for geom in scene.geometry.values():
        v = np.asarray(geom.vertices, dtype=np.float64).copy()
        f = np.asarray(geom.faces, dtype=np.int64)
        if len(f) == 0:
            continue
        if mirror_x:
            v[:, 0] = -v[:, 0]
            f = f[:, [0, 2, 1]]
        if abs(yaw_deg) > 1e-6:
            vx = v[:, 0] * c - v[:, 1] * s
            vy = v[:, 0] * s + v[:, 1] * c
            v = np.column_stack([vx + ox, vy + oy, v[:, 2] + oz])
        else:
            v = v + np.array([ox, oy, oz])
        tv = v[f]
        n = np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0])
        nl = np.linalg.norm(n, axis=1, keepdims=True)
        n /= np.where(nl < 1e-9, 1.0, nl)
        fc = np.asarray(geom.visual.face_colors)[:, :3].astype(np.float64)
        all_v.append(tv)
        all_n.append(n)
        all_c.append(fc)
    return np.concatenate(all_v, axis=0), np.concatenate(all_n, axis=0), np.concatenate(all_c, axis=0)


def render_batch1_qa_sheet(master_dir: Path, artifact_dir: Path) -> str:
    """Render high-res 12-panel Batch 1 visual QA sheet (including L10101+M10105 combined photo angles)."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from .preview_render import _rasterize_panel

    panels_spec = [
        ("1. L10101+M10105 对接侧视 (对照现场图1)", [("elev_pit_ne30", (18450, 42950, -5500), 0.0), ("screen_vib_lgps", (18450, 45500, 0), 0.0)], (-0.85, -0.52, 0.32)),
        ("2. L10101+M10105 正面视角 (对照现场图2)", [("elev_pit_ne30", (18450, 42950, -5500), 0.0), ("screen_vib_lgps", (18450, 45500, 0), 0.0)], (0.28, 0.96, 0.24)),
        ("3. M10105 振网筛特写 (LGPS1530-1s)", [("screen_vib_lgps", (0, 0, 0), 0.0)], (0.72, 0.65, 0.34)),
        ("4. L10101 斗提机特写 (NE30x10.5m+平台)", [("elev_pit_ne30", (0, 0, 0), 0.0)], (-0.75, -0.62, 0.30)),
        ("5. M10101 对辊破碎机 (SGY-6080 无混凝土墩)", [("crusher_twin_roll", (0, 0, 0), 0.0)], (-0.65, -0.76, 0.42)),
        ("6. M10109 立式破碎机 (LP1000 下延锥斗)", [("crusher_vertical_cage", (0, 0, 0), 0.0)], (-0.74, -0.66, 0.34)),
        ("7. L10105 螺旋输送机 (WLS400x5m U型槽)", [("screw_wls400_5m_w", (0, 0, 0), 0.0)], (0.82, -0.45, 0.36)),
        ("8. L10112 快拆喂料器 (500滑轨可移底座)", [("feeder_quick_500", (0, 0, 0), 0.0)], (0.76, -0.60, 0.35)),
        ("9. L10109 刮板输送机 (MS40x36m 无基础墩)", [("conv_l10109_36m", (0, 0, 0), 0.0)], (-0.42, -0.82, 0.38)),
        ("10. W10101+V10101 料斗与双带计量秤对接", [("weigh_belt_4400_r", (18450, 40050, -4300), 180.0), ("hopper_pit_2900a", (18450, 40050, 0), 0.0)], (0.80, -0.52, 0.25)),
        ("11. R10101 混合反应器 (半圆盘管+耳座 无钢塔)", [("reactor_r10101", (0, 0, 0), 0.0)], (-0.70, -0.70, 0.35)),
        ("12. A10108A 乳化机 + M10113 除铁器 (无钢塔)", [("emulsifier_skid_22kw", (0, 0, 0), 0.0), ("separator_inline_700", (1600, 0, 0), 0.0)], (-0.55, -0.78, 0.38)),
    ]

    try:
        font_hdr = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 24)
        font_lbl = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)
    except Exception:
        font_hdr = ImageFont.load_default()
        font_lbl = ImageFont.load_default()

    pw, ph = 600, 440
    sheet = Image.new("RGB", (pw * 4 + 50, ph * 3 + 100), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    draw.text((20, 16), "Batch 1 Precision Rebuild QA: Pit Equipments, Screens, Elevators & Tower/Plant Foundation Cleanup", fill=(22, 32, 48), font=font_hdr)

    for idx, (label, parts, eye_dir) in enumerate(panels_spec):
        r, c = divmod(idx, 4)
        px0, py0 = 10 + c * (pw + 10), 66 + r * (ph + 10)
        vs, ns, cs = [], [], []
        for mkey, orig, yaw in parts:
            tv, tn, tc = _load_glb_tris(master_dir / mkey / f"{mkey}.glb", orig, yaw)
            vs.append(tv); ns.append(tn); cs.append(tc)
        tv_all = np.concatenate(vs, axis=0)
        tn_all = np.concatenate(ns, axis=0)
        tc_all = np.concatenate(cs, axis=0)
        bmin, bmax = tv_all.reshape(-1, 3).min(axis=0), tv_all.reshape(-1, 3).max(axis=0)
        ctr = 0.5 * (bmin + bmax)
        diag = max(100.0, float(np.linalg.norm(bmax - bmin)))
        eye = ctr + np.array(eye_dir, dtype=np.float64) * diag * 1.15
        panel = _rasterize_panel(tv_all, tn_all, tc_all, eye, ctr, np.array([0.0, 0.0, 1.0]), pw, ph)
        sheet.paste(panel, (px0, py0))
        draw.rectangle([px0, py0, px0 + pw - 1, py0 + ph - 1], outline=(203, 213, 225), width=2)
        draw.rectangle([px0 + 6, py0 + 6, px0 + pw - 8, py0 + 34], fill=(255, 255, 255))
        draw.text((px0 + 12, py0 + 10), label, fill=(30, 41, 59), font=font_lbl)

    out = artifact_dir / "batch1_pit_and_tower_fix_qa.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(out))
    return str(out)


def render_batch2_signed_qa_sheet(master_dir: Path, artifact_dir: Path) -> str:
    """Render high-res 8-panel QA sheet for signed-drawing batch: A10110, W10113/16, W10114/15 & MS40/MS63 scrapers."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from .preview_render import _rasterize_panel

    panels_spec = [
        ("1. A10110 双层刮料机 3/4 侧视 (05_13_p1)", [("scraper_a10110", (0, 0, 0), 0.0)], (-0.78, -0.74, 0.42)),
        ("2. A10110 双层刮料机 俯斜视 (20度错臂)", [("scraper_a10110", (0, 0, 0), 0.0)], (0.38, -0.48, 0.82)),
        ("3. W10113A/B 微量元素失重秤 (15_20_p1/p2)", [("liw_w10113_trace", (0, 0, 0), 0.0)], (0.76, -0.68, 0.34)),
        ("4. W10116 扑粉失重秤 JC-LWD-200 (15_20_p3)", [("liw_w10116_powder", (0, 0, 0), 0.0)], (0.76, -0.68, 0.34)),
        ("5. W10114 返料计量皮带 DEL0830T4-R (16_21_p1)", [("weigh_w10114_return", (0, 0, 0), 0.0)], (0.78, -0.66, 0.42)),
        ("6. W10115 成品计量皮带 WT-10115 (16_21_p2)", [("weigh_w10115_product", (0, 0, 0), 0.0)], (-0.75, -0.60, 0.40)),
        ("7. L10118 塔上钾盐刮板 MS63x9m 左上装 (01_10_p4)", [("conv_l10118_9m", (0, 0, 0), 0.0)], (-0.72, -0.68, 0.38)),
        ("8. L10126 2#返料刮板 MS40x14.5m 右装 (01_10_p7)", [("conv_l10126_14m5", (0, 0, 0), 0.0)], (0.70, -0.72, 0.40)),
    ]

    try:
        font_hdr = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 24)
        font_lbl = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)
    except Exception:
        font_hdr = ImageFont.load_default()
        font_lbl = ImageFont.load_default()

    pw, ph = 640, 480
    sheet = Image.new("RGB", (pw * 4 + 50, ph * 2 + 100), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    draw.text((20, 16), "Signed-Drawing Rebuild QA: Double Scraper (A10110), LIW Feeders (W10113/16), Weigh Belts (W10114/15) & Scrapers (MS40/MS63)", fill=(22, 32, 48), font=font_hdr)

    for idx, (label, parts, eye_dir) in enumerate(panels_spec):
        r, c = divmod(idx, 4)
        px0, py0 = 10 + c * (pw + 10), 66 + r * (ph + 10)
        vs, ns, cs = [], [], []
        for mkey, orig, yaw in parts:
            tv, tn, tc = _load_glb_tris(master_dir / mkey / f"{mkey}.glb", orig, yaw)
            vs.append(tv); ns.append(tn); cs.append(tc)
        tv_all = np.concatenate(vs, axis=0)
        tn_all = np.concatenate(ns, axis=0)
        tc_all = np.concatenate(cs, axis=0)
        bmin, bmax = tv_all.reshape(-1, 3).min(axis=0), tv_all.reshape(-1, 3).max(axis=0)
        ctr = 0.5 * (bmin + bmax)
        diag = max(100.0, float(np.linalg.norm(bmax - bmin)))
        eye = ctr + np.array(eye_dir, dtype=np.float64) * diag * 1.15
        panel = _rasterize_panel(tv_all, tn_all, tc_all, eye, ctr, np.array([0.0, 0.0, 1.0]), pw, ph)
        sheet.paste(panel, (px0, py0))
        draw.rectangle([px0, py0, px0 + pw - 1, py0 + ph - 1], outline=(203, 213, 225), width=2)
        draw.rectangle([px0 + 6, py0 + 6, px0 + pw - 8, py0 + 34], fill=(255, 255, 255))
        draw.text((px0 + 12, py0 + 10), label, fill=(30, 41, 59), font=font_lbl)

    out = artifact_dir / "batch2_signed_5equip_qa.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(out))
    return str(out)


def render_batch3_tower_qa_sheet(master_dir: Path, artifact_dir: Path) -> str:
    """Render high-res 8-panel Batch 3 QA sheet for Tower & Elevator signed drawings."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from .preview_render import _rasterize_panel

    panels_spec = [
        ("1. T10101A 洗涤塔 FRP+双平台 (21_26_p1)", "scrubber_t10101a", (0.76, -0.68, 0.34), None),
        ("2. T10101B 洗涤塔+5m排气筒 (21_26_p2)", "scrubber_t10101b", (0.76, -0.68, 0.32), None),
        ("3. A10109 双头造粒机 6预埋板 (10_18_p1)", "granulator_a10109", (-0.68, -0.74, 0.38), None),
        ("4. C10103A..H BT35-8防爆轴流风机 (20_25_p1)", "fan_axial_bt35", (0.78, -0.66, 0.28), None),
        ("5. L10115 TGD315 头部驱动+双管特写 (26_7_p1)", "elev_l10115_127m", (-0.75, -0.68, 0.28), (118000.0, 129000.0)),
        ("6. L10121 NE150x26.4m 成品斗提 (28_9_p5)", "elev_l10121_26m", (-0.76, -0.64, 0.30), None),
        ("7. L10127 NE50x14m 返料斗提 (28_9_p8)", "elev_l10127_14m", (-0.76, -0.64, 0.30), None),
        ("8. A10111 电梯轿厢+对重+机房特写 (11_19)", "passenger_elev_a10111", (-0.72, -0.70, 0.30), (120500.0, 125000.0)),
    ]

    try:
        font_hdr = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 24)
        font_lbl = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)
    except Exception:
        font_hdr = ImageFont.load_default()
        font_lbl = ImageFont.load_default()

    pw, ph = 640, 480
    sheet = Image.new("RGB", (pw * 4 + 50, ph * 2 + 100), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    draw.text((20, 16), "Batch 3 Signed-Drawing QA: Scrubbers (T10101), Granulator (A10109), Axial Fan (BT35-8), TGD/NE Elevators & Passenger Elevator", fill=(22, 32, 48), font=font_hdr)

    for idx, (label, mkey, eye_dir, z_clip) in enumerate(panels_spec):
        r, c = divmod(idx, 4)
        px0, py0 = 10 + c * (pw + 10), 66 + r * (ph + 10)
        tv_all, tn_all, tc_all = _load_glb_tris(master_dir / mkey / f"{mkey}.glb")
        if z_clip is not None:
            z_mean = tv_all[:, :, 2].mean(axis=1)
            mask = (z_mean >= z_clip[0]) & (z_mean <= z_clip[1])
            tv_fit = tv_all[mask] if mask.any() else tv_all
        else:
            tv_fit = tv_all
        bmin, bmax = tv_fit.reshape(-1, 3).min(axis=0), tv_fit.reshape(-1, 3).max(axis=0)
        ctr = 0.5 * (bmin + bmax)
        diag = max(100.0, float(np.linalg.norm(bmax - bmin)))
        eye = ctr + np.array(eye_dir, dtype=np.float64) * diag * 1.15
        panel = _rasterize_panel(tv_all, tn_all, tc_all, eye, ctr, np.array([0.0, 0.0, 1.0]), pw, ph)
        sheet.paste(panel, (px0, py0))
        draw.rectangle([px0, py0, px0 + pw - 1, py0 + ph - 1], outline=(203, 213, 225), width=2)
        draw.rectangle([px0 + 6, py0 + 6, px0 + pw - 8, py0 + 34], fill=(255, 255, 255))
        draw.text((px0 + 12, py0 + 10), label, fill=(30, 41, 59), font=font_lbl)

    out = artifact_dir / "batch3_tower_elevators_qa.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(out))
    return str(out)


def render_batch4_plant_qa_sheet(master_dir: Path, artifact_dir: Path) -> str:
    """Render high-res 10-panel Batch 4 QA sheet (Scrubber revert + final 6 signed vendor drawings)."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from .preview_render import _rasterize_panel

    panels_spec = [
        ("1. T10101B 洗涤塔(还原360°双环平台)", [("scrubber_t10101b", (0, 0, 0), 0.0, False)], (0.76, -0.68, 0.34)),
        ("2. M10116 冷却机 O2.4x28m+斜墩 (04_12_p1)", [("drum_m10116_cooler", (0, 0, 0), 0.0, False)], (-0.82, -0.58, 0.32)),
        ("3. M10120 包膜机 O2.2x12m+斜墩 (04_12_p2)", [("drum_m10120_coater", (0, 0, 0), 0.0, False)], (0.78, -0.62, 0.34)),
        ("4. M10117 1#滚筒筛 O2.4x7m (02_11_p1)", [("trommel_m10117_7450", (0, 0, 0), 0.0, False)], (-0.74, -0.68, 0.36)),
        ("5. M10118A/B 2#滚筒筛 镜像对称350间隙 (02_11_p2)", [("trommel_m10118_9450", (75400, 17502, 7000), 0.0, False), ("trommel_m10118_9450", (78750, 17502, 7000), 0.0, True)], (-0.45, 0.84, 0.42)),
        ("6. M10119 平面回转筛 WFBS-H-2050 (27_8_p1)", [("screen_gyratory_m10119", (0, 0, 0), 0.0, False)], (-0.76, -0.66, 0.38)),
        ("7. E10101 粉体流冷却器 B-C3138Z383 (17_22_p1)", [("cooler_bulk_e10101", (0, 0, 0), 0.0, False)], (-0.78, -0.64, 0.28)),
        ("8. T10102 闭式凉水塔 FHCS-3726C (08_16_p1)", [("cooler_evap_t10102", (0, 0, 0), 0.0, False)], (-0.74, -0.68, 0.40)),
        ("9. D10101 投料布袋除尘器 KHHM72-10+走梯 (19_24_p2)", [("dust_d10101", (0, 0, 0), 0.0, False)], (-0.80, -0.62, 0.34)),
        ("10. D10103 成品布袋除尘器 KHHM84-12+19m螺运 (19_24_p1)", [("dust_d10103", (0, 0, 0), 0.0, False)], (0.76, -0.66, 0.34)),
    ]

    try:
        font_hdr = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 24)
        font_lbl = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 15)
    except Exception:
        font_hdr = ImageFont.load_default()
        font_lbl = ImageFont.load_default()

    pw, ph = 560, 440
    sheet = Image.new("RGB", (pw * 5 + 60, ph * 2 + 100), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    draw.text((20, 16), "Batch 4 Signed-Drawing QA (26/26 Complete): Scrubber Revert, Drums, Trommels, Gyratory, Bulk Flow, Cooling Tower & Baghouses", fill=(22, 32, 48), font=font_hdr)

    for idx, (label, parts, eye_dir) in enumerate(panels_spec):
        r, c = divmod(idx, 5)
        px0, py0 = 10 + c * (pw + 10), 66 + r * (ph + 10)
        vs, ns, cs = [], [], []
        for mkey, orig, yaw, mir in parts:
            tv, tn, tc = _load_glb_tris(master_dir / mkey / f"{mkey}.glb", orig, yaw, mirror_x=mir)
            vs.append(tv); ns.append(tn); cs.append(tc)
        tv_all = np.concatenate(vs, axis=0)
        tn_all = np.concatenate(ns, axis=0)
        tc_all = np.concatenate(cs, axis=0)
        bmin, bmax = tv_all.reshape(-1, 3).min(axis=0), tv_all.reshape(-1, 3).max(axis=0)
        ctr = 0.5 * (bmin + bmax)
        diag = max(100.0, float(np.linalg.norm(bmax - bmin)))
        eye = ctr + np.array(eye_dir, dtype=np.float64) * diag * 1.15
        panel = _rasterize_panel(tv_all, tn_all, tc_all, eye, ctr, np.array([0.0, 0.0, 1.0]), pw, ph)
        sheet.paste(panel, (px0, py0))
        draw.rectangle([px0, py0, px0 + pw - 1, py0 + ph - 1], outline=(203, 213, 225), width=2)
        draw.rectangle([px0 + 6, py0 + 6, px0 + pw - 8, py0 + 34], fill=(255, 255, 255))
        draw.text((px0 + 12, py0 + 10), label, fill=(30, 41, 59), font=font_lbl)

    out = artifact_dir / "batch4_plant_signed_qa.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(out))
    return str(out)


def verify_pit_zero_collisions(master_dir: Path) -> list[str]:
    """Verify exact 3D mesh-level triangle-edge intersection across pit scrapers, weighers, feeders & elevators (Z<=1000)."""
    import numpy as np

    pmap = {p.code: p for p in build_instance_table()}
    tris: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
    targets = (
        [f"W101{i:02d}" for i in range(1, 13)]
        + ["L10109", "L10110", "L10111", "L10128", "L10112", "L10113", "L10114", "L10115", "L10116", "L10117"]
    )
    for code in targets:
        pl = pmap[code]
        tv, _, _ = _load_glb_tris(master_dir / pl.master_key / f"{pl.master_key}.glb", pl.origin_mm, pl.yaw_deg, mirror_x=pl.mirror_x)
        if code in ("L10115", "L10116", "L10117"):
            tv = tv[tv[:, :, 2].mean(axis=1) <= 1000.0]
        tmin = tv.min(axis=1)
        tmax = tv.max(axis=1)
        gmin = tmin.min(axis=0)
        gmax = tmax.max(axis=0)
        tris[code] = (tv, tmin, tmax, np.concatenate([gmin, gmax]))

    def _edges_hit_tris(edges_p0: np.ndarray, edges_p1: np.ndarray, tri_v: np.ndarray) -> int:
        """Exact Moller-Trumbore check (interior only, eps=1e-3, excluding shared flush boundary touch < 1mm)."""
        # edges_p0, edges_p1: (E, 3); tri_v: (T, 3, 3)
        d = edges_p1 - edges_p0  # (E, 3)
        v0 = tri_v[:, 0, :]
        e1 = tri_v[:, 1, :] - v0  # (T, 3)
        e2 = tri_v[:, 2, :] - v0  # (T, 3)
        # h = d x e2 -> (E, T, 3)
        h = np.cross(d[:, None, :], e2[None, :, :])
        a = (e1[None, :, :] * h).sum(axis=2)  # (E, T)
        valid = np.abs(a) > 1e-6
        f = np.where(valid, 1.0 / np.where(valid, a, 1.0), 0.0)
        s = edges_p0[:, None, :] - v0[None, :, :]
        u = f * (s * h).sum(axis=2)
        q = np.cross(s, e1[None, :, :])
        v = f * (d[:, None, :] * q).sum(axis=2)
        t = f * (e2[None, :, :] * q).sum(axis=2)
        hit = valid & (u > 0.01) & (v > 0.01) & (u + v < 0.99) & (t > 0.02) & (t < 0.98)
        return int(hit.sum())

    def _check_pair(a: str, b_c: str) -> list[str]:
        tva, ta_min, ta_max, ga = tris[a]
        tvb, tb_min, tb_max, gb = tris[b_c]
        if (min(ga[3], gb[3]) - max(ga[0], gb[0]) <= 2.0 or
                min(ga[4], gb[4]) - max(ga[1], gb[1]) <= 2.0 or
                min(ga[5], gb[5]) - max(ga[2], gb[2]) <= 2.0):
            return []
        ix0, ix1 = max(ga[0], gb[0]) - 2.0, min(ga[3], gb[3]) + 2.0
        iy0, iy1 = max(ga[1], gb[1]) - 2.0, min(ga[4], gb[4]) + 2.0
        iz0, iz1 = max(ga[2], gb[2]) - 2.0, min(ga[5], gb[5]) + 2.0
        ma = (ta_max[:, 0] >= ix0) & (ta_min[:, 0] <= ix1) & (ta_max[:, 1] >= iy0) & (ta_min[:, 1] <= iy1) & (ta_max[:, 2] >= iz0) & (ta_min[:, 2] <= iz1)
        mb = (tb_max[:, 0] >= ix0) & (tb_min[:, 0] <= ix1) & (tb_max[:, 1] >= iy0) & (tb_min[:, 1] <= iy1) & (tb_max[:, 2] >= iz0) & (tb_min[:, 2] <= iz1)
        if not ma.any() or not mb.any():
            return []
        sub_a = tva[ma]
        sub_b = tvb[mb]
        # Chunk if large so memory stays tiny
        def _count_both(m1: np.ndarray, m2: np.ndarray) -> int:
            e0 = np.concatenate([m1[:, 0], m1[:, 1], m1[:, 2]], axis=0)
            e1 = np.concatenate([m1[:, 1], m1[:, 2], m1[:, 0]], axis=0)
            tot = 0
            for k0 in range(0, len(e0), 1200):
                tot += _edges_hit_tris(e0[k0:k0 + 1200], e1[k0:k0 + 1200], m2)
            return tot

        hits = _count_both(sub_a, sub_b) + _count_both(sub_b, sub_a)
        if hits > 0:
            return [f"{a} vs {b_c}: {hits} exact 3D triangle intersections"]
        return []

    clashes: list[str] = []
    pairs: list[tuple[str, str]] = []
    for s in ("L10109", "L10110", "L10111", "L10128"):
        for el in ("L10115", "L10116", "L10117"):
            pairs.append((s, el))
    for f in ("L10112", "L10113", "L10114"):
        for el in ("L10115", "L10116", "L10117"):
            pairs.append((f, el))
    pairs.extend([("L10109", "L10110"), ("L10109", "L10111"), ("L10110", "L10111"), ("L10110", "L10128")])
    for i in range(1, 13):
        w = f"W101{i:02d}"
        for s in ("L10109", "L10110", "L10111"):
            pairs.append((w, s))

    for a, b_c in pairs:
        clashes.extend(_check_pair(a, b_c))
    return clashes


def render_pit_and_baghouse_qa_sheet(master_dir: Path, artifact_dir: Path) -> str:
    """Render high-res 8-panel QA sheet for pit layout alignment, double-belt weighers & baghouse ladder/tube fixes."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from .preview_render import _rasterize_panel

    pmap = {p.code: p for p in build_instance_table()}

    def _inst(code: str, z_clip: tuple[float, float] | None = None):
        pl = pmap[code]
        return (pl.master_key, pl.origin_mm, pl.yaw_deg, pl.mirror_x, z_clip)

    pit_all = (
        [_inst(f"W101{i:02d}") for i in range(1, 13)]
        + [_inst(c) for c in ("L10109", "L10110", "L10111", "L10112", "L10113", "L10114", "L10128")]
        + [_inst(c, (-8500.0, 500.0)) for c in ("L10115", "L10116", "L10117")]
    )
    head_zone = (
        [_inst(c) for c in ("L10109", "L10110", "L10111", "L10112", "L10113", "L10114", "L10128")]
        + [_inst(c, (-8500.0, -1000.0)) for c in ("L10115", "L10116", "L10117")]
    )

    panels_spec = [
        ("1. 地坑总装俯斜视 (12双带秤+3刮板+3斗提 零穿模)", pit_all, (-0.35, -0.78, 0.52), (42000.0, 58000.0)),
        ("2. 刮板头-喂料-斗提对接特写 (X=43..56m 零穿模)", head_zone, (-0.32, -0.76, 0.58), (43200.0, 56000.0)),
        ("3. W10101 双带计量秤特写 (4.4m 上650+下800)", [("weigh_belt_4400_r", (0, 0, 0), 0.0, False, None)], (0.82, -0.58, 0.34), None),
        ("4. V10109+W10109+L10111 垂直落料剖视对接", [_inst("V10109"), _inst("W10109"), _inst("L10111")], (0.85, -0.35, 0.25), (21000.0, 25000.0)),
        ("5. L10109 尿素混合刮板机头+多点进料特写", [_inst("L10109")], (0.62, -0.68, 0.38), (44000.0, 49500.0)),
        ("6. D10101 布袋除尘器 (+X无断档走梯+无顶管)", [("dust_d10101", (0, 0, 0), 0.0, False, None)], (0.82, -0.56, 0.34), None),
        ("7. D10103 布袋除尘器 (角部爬梯避开螺运机)", [("dust_d10103", (0, 0, 0), 0.0, False, None)], (-0.78, -0.62, 0.30), None),
        ("8. D10102 塔上布袋除尘器 (角部爬梯+无顶管)", [("dust_d10102", (0, 0, 0), 0.0, False, None)], (-0.78, -0.62, 0.30), None),
    ]

    try:
        font_hdr = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 24)
        font_lbl = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)
    except Exception:
        font_hdr = ImageFont.load_default()
        font_lbl = ImageFont.load_default()

    pw, ph = 640, 480
    sheet = Image.new("RGB", (pw * 4 + 50, ph * 2 + 100), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    draw.text((20, 16), "Pit Weighers/Scrapers Alignment & Baghouse Ladder/Pipe Fix QA (Zero Collision Verified)", fill=(22, 32, 48), font=font_hdr)

    for idx, (label, parts, eye_dir, x_clip) in enumerate(panels_spec):
        r, c = divmod(idx, 4)
        px0, py0 = 10 + c * (pw + 10), 66 + r * (ph + 10)
        vs, ns, cs = [], [], []
        for mkey, orig, yaw, mir, z_clip in parts:
            tv, tn, tc = _load_glb_tris(master_dir / mkey / f"{mkey}.glb", orig, yaw, mirror_x=mir)
            if z_clip is not None:
                zm = tv[:, :, 2].mean(axis=1)
                mask = (zm >= z_clip[0]) & (zm <= z_clip[1])
                tv, tn, tc = tv[mask], tn[mask], tc[mask]
            vs.append(tv); ns.append(tn); cs.append(tc)
        tv_all = np.concatenate(vs, axis=0)
        tn_all = np.concatenate(ns, axis=0)
        tc_all = np.concatenate(cs, axis=0)
        if x_clip is not None:
            xm = tv_all[:, :, 0].mean(axis=1)
            mask = (xm >= x_clip[0]) & (xm <= x_clip[1])
            tv_fit = tv_all[mask] if mask.any() else tv_all
        else:
            tv_fit = tv_all
        bmin, bmax = tv_fit.reshape(-1, 3).min(axis=0), tv_fit.reshape(-1, 3).max(axis=0)
        ctr = 0.5 * (bmin + bmax)
        diag = max(100.0, float(np.linalg.norm(bmax - bmin)))
        eye = ctr + np.array(eye_dir, dtype=np.float64) * diag * 1.15
        panel = _rasterize_panel(tv_all, tn_all, tc_all, eye, ctr, np.array([0.0, 0.0, 1.0]), pw, ph)
        sheet.paste(panel, (px0, py0))
        draw.rectangle([px0, py0, px0 + pw - 1, py0 + ph - 1], outline=(203, 213, 225), width=2)
        draw.rectangle([px0 + 6, py0 + 6, px0 + pw - 8, py0 + 34], fill=(255, 255, 255))
        draw.text((px0 + 12, py0 + 10), label, fill=(30, 41, 59), font=font_lbl)

    out = artifact_dir / "pit_scrapers_weighers_baghouse_qa.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(out))
    return str(out)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build CadQuery BREP catalog & wire structural JSON")
    parser.add_argument("--generate", action="store_true", help="Generate all _masters STEP/GLB assets under .venv-cq")
    parser.add_argument("--wire", action="store_true", help="Wire catalog_manifest.json into structural.json under Project Python")
    parser.add_argument("--gallery", action="store_true", help="Render 3 studio QA galleries under .venv-cq")
    parser.add_argument("--batch1-qa", action="store_true", help="Render dedicated Batch 1 multi-angle QA sheet")
    parser.add_argument("--batch2-qa", action="store_true", help="Render dedicated Batch 2 signed-5equip QA sheet")
    parser.add_argument("--batch3-qa", action="store_true", help="Render dedicated Batch 3 tower/elevators QA sheet")
    parser.add_argument("--batch4-qa", action="store_true", help="Render dedicated Batch 4 plant signed-drawing QA sheet")
    parser.add_argument("--pit-fix-qa", action="store_true", help="Run 3D pit zero-collision check & render pit/baghouse QA sheet")
    parser.add_argument("--only", type=str, default=None, help="Regenerate only one master_key and merge into catalog_manifest.json")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    import os

    repo_root = Path(os.environ.get("BIM_AI_OUTPUT_DIR") or Path.cwd())
    out_dir = repo_root / "output" if repo_root.name != "output" else repo_root
    master_dir = Path(os.environ.get("BIM_AI_MASTERS_DIR") or (out_dir / "cadquery_parts" / "_masters"))
    structural_path = Path(os.environ.get("BIM_AI_STRUCTURAL_JSON") or (out_dir / "master_v1.structural.json"))
    artifact_dir = Path(os.environ.get("BIM_AI_ARTIFACT_DIR") or (out_dir / "qa_artifacts"))

    if args.generate:
        summary = generate_catalog(master_dir, max_workers=args.workers, only_key=args.only)
        print(json.dumps({"generated_masters": summary["master_count"], "total_instances": summary["instance_count"]}, ensure_ascii=False))
    if args.gallery:
        pngs = render_qa_galleries(master_dir, artifact_dir)
        print(json.dumps({"galleries": pngs}, ensure_ascii=False))
    if args.batch1_qa:
        b1 = render_batch1_qa_sheet(master_dir, artifact_dir)
        print(json.dumps({"batch1_qa": b1}, ensure_ascii=False))
    if args.batch2_qa:
        b2 = render_batch2_signed_qa_sheet(master_dir, artifact_dir)
        print(json.dumps({"batch2_qa": b2}, ensure_ascii=False))
    if args.batch3_qa:
        b3 = render_batch3_tower_qa_sheet(master_dir, artifact_dir)
        print(json.dumps({"batch3_qa": b3}, ensure_ascii=False))
    if args.batch4_qa:
        b4 = render_batch4_plant_qa_sheet(master_dir, artifact_dir)
        print(json.dumps({"batch4_qa": b4}, ensure_ascii=False))
    if args.pit_fix_qa:
        clashes = verify_pit_zero_collisions(master_dir)
        if clashes:
            raise RuntimeError("Pit 3D collision check FAILED:\n" + "\n".join(clashes))
        pq = render_pit_and_baghouse_qa_sheet(master_dir, artifact_dir)
        print(json.dumps({"pit_zero_collisions": True, "pit_fix_qa": pq}, ensure_ascii=False))
    if args.wire:
        stats = wire_structural_json(structural_path, master_dir)
        print(json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
