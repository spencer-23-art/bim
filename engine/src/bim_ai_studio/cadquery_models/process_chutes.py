"""Self-fabricated sheet-metal chutes, hoppers, diverters & transition hoods (铁皮斗/溜槽).

Generated directly from full-plant review of `工艺/云天化工艺施工图纸1016.dwg` (`gy1016.dxf`)
against exact CadQuery world port coordinates in `yuntianhua_master_v1.structural.json`.
All 25 assemblies export valid multi-material OpenCASCADE BRep `.step` + `.glb` masters.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import cadquery as cq
    from bim_ai_studio.cadquery_models.common import (
        PartBucket,
        box_at,
        box_z,
        cyl_pts,
        export_master_archetype,
        hex_bolt,
        rect_frustum,
    )
except ImportError:  # Allow metadata import (CHUTE_SPECS) from system Python without cadquery
    cq = None  # type: ignore[assignment]
    PartBucket = Any  # type: ignore[misc,assignment]


Station = tuple[float, float, float, float, float]  # (wx, wy, wz, sx, sy)


@dataclass(frozen=True)
class ChuteSpec:
    code: str
    master_key: str
    name: str
    spec: str
    zone: str
    origin_mm: tuple[float, float, float]
    sheet_ref: str


CHUTE_SPECS: tuple[ChuteSpec, ...] = (
    # A. Raw batching pit (7)
    ChuteSpec("CHUTE_M10105_M10109", "chute_m10105_m10109", "1#振网筛粗料至1#立破溜槽", "480x380->400x650 穿EL0.000斜溜槽", "pit", (18450.0, 38500.0, 0.0), "E-E剖视"),
    ChuteSpec("CHUTE_M10106_M10110", "chute_m10106_m10110", "2#振网筛粗料至2#立破溜槽", "480x380->400x650 穿EL0.000斜溜槽", "pit", (18450.0, 33410.0, 0.0), "E-E剖视"),
    ChuteSpec("CHUTE_M10107_M10111", "chute_m10107_m10111", "3#振网筛粗料至3#立破溜槽", "480x380->400x650 穿EL0.000斜溜槽", "pit", (22990.0, 33410.0, 0.0), "F-F剖视"),
    ChuteSpec("CHUTE_M10108_M10112", "chute_m10108_m10112", "4#振网筛粗料至4#立破溜槽", "480x380->400x650 穿EL0.000斜溜槽", "pit", (22990.0, 38500.0, 0.0), "F-F剖视"),
    ChuteSpec("CHUTE_L10109_L10112_L10115", "chute_l10109_l10112_l10115", "尿素混合刮板-喂料机-1#高塔斗提溜槽", "520x520 上下段穿-5.5m坑边溜槽", "pit", (48400.0, 35600.0, -5500.0), "C-C剖视"),
    ChuteSpec("CHUTE_L10110_L10113_L10116", "chute_l10110_l10113_l10116", "钾盐混合刮板-喂料机-2#高塔斗提溜槽", "520x520 上下段穿-5.5m坑边溜槽", "pit", (53345.0, 34760.0, -5500.0), "A-A剖视"),
    ChuteSpec("CHUTE_L10111_L10114_L10117", "chute_l10111_l10114_l10117", "磷铵混合刮板-喂料机-3#高塔斗提溜槽", "520x520 上下段穿-5.5m坑边溜槽", "pit", (43800.0, 37150.0, -5500.0), "B-B剖视"),
    # B. Tower base discharge & rotary cooler (3)
    ChuteSpec("CHUTE_A10110_L10120", "chute_a10110_l10120", "双层刮料机至出料皮带受料斗", "1100x1100->760x900 收缩受料斗", "plant", (49695.0, 48500.0, 0.0), "G-G剖视"),
    ChuteSpec("CHUTE_L10120_M10116", "chute_l10120_m10116", "出料皮带头部至冷却滚筒溜槽", "1120x1180头罩+760x760->580x580斜溜槽", "plant", (73100.0, 36550.0, 0.0), "G-G剖视"),
    ChuteSpec("CHUTE_M10116_L10121", "chute_m10116_l10121", "冷却滚筒出料至1#成品斗提地坑溜槽", "620x620->580x340 穿EL0.000下料斗", "plant", (74100.0, 8377.0, 0.0), "J-J/M-M剖视"),
    # C. Screening, bulk cooler, coating & product silos (12)
    ChuteSpec("CHUTE_L10121_M10117", "chute_l10121_m10117", "1#成品斗提头至1#滚筒筛溜槽", "580x420头罩->560x560 长斜溜槽", "plant", (75300.0, 8240.0, 12500.0), "J-J/M-M剖视"),
    ChuteSpec("CHUTE_M10117_M10118", "chute_m10117_m10118", "1#滚筒筛筛下漏斗及三通裤衩溜槽", "1460x3600大漏斗+电动三通+双裤衩至M10118A/B", "plant", (77100.0, 11800.0, 7000.0), "J-J/M-M剖视"),
    ChuteSpec("CHUTE_M10117_L10125", "chute_m10117_l10125", "1#滚筒筛粗料1500漏斗至1#返料刮板溜槽", "H=1500大漏斗+折线长溜槽穿EL7.000至L10125", "plant", (77100.0, 14738.0, 0.0), "N-N剖视"),
    ChuteSpec("CHUTE_M10118_L10125", "chute_m10118_l10125", "2#滚筒筛A/B筛下2350双漏斗至L10125溜槽", "H=2350双筛下漏斗+Y形合流至L10125", "plant", (77100.0, 14500.0, 0.0), "M-M剖视"),
    ChuteSpec("CHUTE_M10118_L10122", "chute_m10118_l10122", "2#滚筒筛A/B成品1800双漏斗至L10122溜槽", "H=1800双成品漏斗+对称V形合流至L10122靴", "plant", (77100.0, 21000.0, 0.0), "N-N剖视"),
    ChuteSpec("CHUTE_L10122_E10101", "chute_l10122_e10101", "2#成品斗提至1500x1500缓冲斗及E10101溜槽", "穿EL30.000折线溜槽+1500x1500缓冲仓+插板阀", "plant", (77100.0, 27500.0, 25300.0), "H-H/J-J剖视"),
    ChuteSpec("CHUTE_W10115_M10119", "chute_w10115_m10119", "成品计量皮带至成品筛进料溜槽", "1080x720->460x460 穿EL12.500斜溜槽", "plant", (77100.0, 34500.0, 7000.0), "H-H剖视"),
    ChuteSpec("CHUTE_M10119_M10120", "chute_m10119_m10120", "成品筛合格料至包膜机进料溜槽", "560x560->540x540 穿EL7.000斜溜槽", "plant", (77100.0, 31500.0, 5640.0), "H-H剖视"),
    ChuteSpec("CHUTE_W10116_L10124", "chute_w10116_l10124", "扑粉失重秤至扑粉螺旋进料溜槽", "240x240->500x500 穿EL7.000对接斗", "plant", (79560.0, 32600.0, 6020.0), "H-H剖视"),
    ChuteSpec("CHUTE_M10119_L10125", "chute_m10119_l10125", "成品筛返料绕包膜机至1#返料刮板溜槽", "440x440 东绕避让M10120/L10124折线溜槽", "plant", (77100.0, 33400.0, 1150.0), "L-L剖视"),
    ChuteSpec("CHUTE_M10120_L10123", "chute_m10120_l10123", "包膜机出料至3#成品斗提地坑溜槽", "620x620->600x340 穿EL0.000入-2.6m坑", "plant", (77550.0, 43003.0, 0.0), "H-H剖视"),
    ChuteSpec("CHUTE_L10123_L10129", "chute_l10123_l10129", "3#成品斗提三通分料及成品皮带至成品仓下料罩", "560x560三通分料+L10129A/B至V10115A/B/C导料罩", "plant", (76600.0, 46020.0, 19380.0), "H-H/EL18.300"),
    # D. Return-material recycle circuit (3)
    ChuteSpec("CHUTE_L10125_L10126_L10127", "chute_l10125_l10126_l10127", "1#/2#返料刮板转接及入返料斗提地坑溜槽", "刮板转接+460x460->360x520 穿EL0.000入-5.5m坑", "plant", (66500.0, 32800.0, 0.0), "A-A剖视/EL0.000"),
    ChuteSpec("CHUTE_L10127_V10116", "chute_l10127_v10116", "返料斗提头至返料料仓进料溜槽", "420x560->540x540 EL8.600斜溜槽", "plant", (64395.0, 32100.0, 5700.0), "A-A剖视"),
    ChuteSpec("CHUTE_V10116_W10114_L10128", "chute_v10116_w10114_l10128", "返料仓-返料皮带秤-3#返料刮板-混合刮板溜槽", "料仓插板阀+穿EL0.000溜槽+入L10110下料槽", "plant", (62735.0, 32350.0, 0.0), "A-A剖视"),
)


def _loc(st: Station, org: tuple[float, float, float]) -> Station:
    return (st[0] - org[0], st[1] - org[1], st[2] - org[2], st[3], st[4])


def _add_flange_collar(
    b: PartBucket,
    x: float,
    y: float,
    z: float,
    sx: float,
    sy: float,
    *,
    lip: float = 70.0,
    thick: float = 34.0,
    with_bolts: bool = True,
) -> None:
    fx, fy = sx + lip, sy + lip
    b.add("EQUIP_FLANGE", box_at(x, y, z, fx, fy, thick))
    if with_bolts:
        ox, oy = 0.5 * (sx + 0.5 * lip), 0.5 * (sy + 0.5 * lip)
        for bx in (-ox, ox):
            for by in (-oy, oy):
                b.add("EQUIP_BOLT", hex_bolt(x + bx, y + by, z - 0.5 * thick - 6.0, r=7.0, h=thick + 14.0))


def _add_stiffener_ring(b: PartBucket, x: float, y: float, z: float, sx: float, sy: float, rib: float = 75.0, thick: float = 38.0) -> None:
    b.add("EQUIP_FRAME", box_at(x, y, z, sx + rib, sy + rib, thick))


def _add_slide_gate(
    b: PartBucket,
    x: float,
    y: float,
    z: float,
    sx: float,
    sy: float,
    *,
    act_dir: tuple[float, float] = (1.0, 0.0),
) -> None:
    b.add("EQUIP_FRAME", box_at(x, y, z, sx + 120.0, sy + 120.0, 82.0))
    b.add("EQUIP_VALVE", box_at(x, y, z, sx + 150.0, sy + 60.0, 24.0))
    dx, dy = act_dir
    nrm = math.hypot(dx, dy) or 1.0
    ux, uy = dx / nrm, dy / nrm
    s0 = (x + ux * (0.5 * sx + 45.0), y + uy * (0.5 * sy + 45.0), z)
    s1 = (s0[0] + ux * 360.0, s0[1] + uy * 360.0, z)
    b.add("EQUIP_VALVE", cyl_pts(s0, s1, 34.0))
    b.add("EQUIP_FLANGE", box_at(s0[0] + ux * 95.0, s0[1] + uy * 95.0, z, 85.0, 85.0, 95.0))


def _add_diverter_valve(b: PartBucket, x: float, y: float, z: float, sx: float, sy: float, dir_x: float = 1.0) -> None:
    b.add("EQUIP_FRAME", box_at(x, y, z, sx + 90.0, sy + 90.0, 48.0))
    b.add("EQUIP_VALVE", box_at(x + dir_x * (0.5 * sx + 120.0), y, z, 220.0, 140.0, 140.0))
    b.add("EQUIP_FLANGE", cyl_pts((x + dir_x * 0.48 * sx, y, z), (x + dir_x * (0.5 * sx + 40.0), y, z), 38.0))


def _add_seg(b: PartBucket, a: Station, c: Station) -> None:
    """Create one solid sheet-metal segment between two local stations."""
    x0, y0, z0, sx0, sy0 = a
    x1, y1, z1, sx1, sy1 = c
    if abs(z1 - z0) >= 25.0:
        b.add("EQUIP_SS304", rect_frustum(x0, y0, z0, sx0, sy0, x1, y1, z1, sx1, sy1))
    else:
        mx, my, mz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
        dx, dy = x1 - x0, y1 - y0
        length = max(60.0, math.hypot(dx, dy))
        yaw = math.degrees(math.atan2(dy, dx))
        b.add("EQUIP_SS304", box_at(mx, my, mz, length, 0.5 * (sx0 + sx1), 0.5 * (sy0 + sy1), yaw_deg=yaw))


def _add_chute_chain(
    b: PartBucket,
    org: tuple[float, float, float],
    stations: list[Station],
    *,
    flange_ends: bool = True,
    flange_bends: bool = True,
    stiffener_segs: tuple[int, ...] = (),
    slab_zs: tuple[float, ...] = (),
) -> None:
    lpts = [_loc(s, org) for s in stations]
    for i in range(len(lpts) - 1):
        p0, p1 = lpts[i], lpts[i + 1]
        _add_seg(b, p0, p1)
        if i in stiffener_segs:
            _add_stiffener_ring(
                b,
                0.5 * (p0[0] + p1[0]),
                0.5 * (p0[1] + p1[1]),
                0.5 * (p0[2] + p1[2]),
                0.5 * (p0[3] + p1[3]),
                0.5 * (p0[4] + p1[4]),
            )
    for idx, p in enumerate(lpts):
        is_end = idx == 0 or idx == len(lpts) - 1
        if (is_end and flange_ends) or ((not is_end) and flange_bends):
            _add_flange_collar(b, p[0], p[1], p[2], p[3], p[4], with_bolts=is_end)
    for sz_world in slab_zs:
        sz = sz_world - org[2]
        for i in range(len(lpts) - 1):
            p0, p1 = lpts[i], lpts[i + 1]
            zmin, zmax = min(p0[2], p1[2]), max(p0[2], p1[2])
            if zmin < sz < zmax:
                t = (sz - p0[2]) / (p1[2] - p0[2])
                ix = p0[0] + t * (p1[0] - p0[0])
                iy = p0[1] + t * (p1[1] - p0[1])
                isx = p0[3] + t * (p1[3] - p0[3])
                isy = p0[4] + t * (p1[4] - p0[4])
                _add_flange_collar(b, ix, iy, sz, isx, isy, lip=140.0, thick=44.0, with_bolts=False)


def _add_head_hood(b: PartBucket, org: tuple[float, float, float], wx: float, wy: float, wz0: float, wz1: float, sx: float, sy: float) -> None:
    lx, ly = wx - org[0], wy - org[1]
    z0, z1 = wz0 - org[2], wz1 - org[2]
    b.add("EQUIP_SS304", box_z(lx, ly, z0, z1, sx, sy))
    _add_flange_collar(b, lx, ly, z0, sx, sy, lip=60.0, thick=32.0, with_bolts=True)
    _add_flange_collar(b, lx, ly, z1, sx, sy, lip=60.0, thick=32.0, with_bolts=False)


def _build_chute_bucket(code: str, org: tuple[float, float, float]) -> PartBucket:
    b = PartBucket()

    # A. Raw batching pit (7)
    if code == "CHUTE_M10105_M10109":
        _add_chute_chain(b, org, [(18450, 38500, -80, 480, 380), (18450, 38500, -280, 460, 380), (20370, 39200, -1620, 400, 650)], slab_zs=(-120.0,))
    elif code == "CHUTE_M10106_M10110":
        _add_chute_chain(b, org, [(18450, 33410, -80, 480, 380), (18450, 33410, -280, 460, 380), (20370, 33200, -1620, 400, 650)], slab_zs=(-120.0,))
    elif code == "CHUTE_M10107_M10111":
        _add_chute_chain(b, org, [(22990, 33410, -80, 480, 380), (22990, 33410, -280, 460, 380), (25170, 33200, -1620, 400, 650)], slab_zs=(-120.0,))
    elif code == "CHUTE_M10108_M10112":
        _add_chute_chain(b, org, [(22990, 38500, -80, 480, 380), (22990, 38500, -280, 460, 380), (25170, 39200, -1620, 400, 650)], slab_zs=(-120.0,))
    elif code == "CHUTE_L10109_L10112_L10115":
        _add_chute_chain(b, org, [(48750, 35600, -4220, 520, 500), (48400, 35600, -4680, 520, 520)])
        _add_chute_chain(b, org, [(48400, 35600, -5290, 520, 520), (48400, 35600, -5650, 480, 480), (49695, 35520, -7420, 540, 420)], slab_zs=(-5500.0,))
    elif code == "CHUTE_L10110_L10113_L10116":
        _add_chute_chain(b, org, [(53695, 34760, -4220, 520, 500), (53345, 34760, -4680, 520, 520)])
        _add_chute_chain(b, org, [(53345, 34760, -5290, 520, 520), (53345, 34760, -5650, 480, 480), (54795, 33600, -7420, 420, 540)], slab_zs=(-5500.0,))
    elif code == "CHUTE_L10111_L10114_L10117":
        _add_chute_chain(b, org, [(44200, 37150, -4220, 520, 500), (43800, 37150, -4680, 520, 520)])
        _add_chute_chain(b, org, [(43800, 37150, -5290, 520, 520), (43800, 37150, -5650, 480, 480), (44690, 36600, -7420, 420, 540)], slab_zs=(-5500.0,))

    # B. Tower base discharge & rotary cooler (3)
    elif code == "CHUTE_A10110_L10120":
        _add_chute_chain(
            b, org,
            [(49695, 48500, 2500, 1100, 1100), (49695, 48950, 1650, 760, 760), (49695, 49350, 960, 760, 900)],
            stiffener_segs=(0,),
        )
        _add_head_hood(b, org, 49695.0, 49350.0, 780.0, 980.0, 820.0, 980.0)
    elif code == "CHUTE_L10120_M10116":
        _add_head_hood(b, org, 72850.0, 36650.0, 5150.0, 6150.0, 1120.0, 1180.0)
        _add_chute_chain(b, org, [(73100, 36550, 5850, 760, 760), (74100, 36020, 5510, 580, 580)])
    elif code == "CHUTE_M10116_L10121":
        _add_chute_chain(
            b, org,
            [(74100, 8377, 420, 620, 620), (74100, 8377, -180, 560, 560), (75300, 8040, -2920, 580, 340)],
            slab_zs=(0.0,),
        )

    # C. Screening, bulk cooler, coating & product silos (12)
    elif code == "CHUTE_L10121_M10117":
        _add_head_hood(b, org, 75300.0, 8240.0, 20920.0, 21680.0, 580.0, 420.0)
        _add_chute_chain(
            b, org,
            [(75300, 8240, 21580, 540, 400), (75700, 8280, 20650, 500, 420), (76580, 8220, 15680, 560, 560)],
            slab_zs=(18300.0,),
        )
    elif code == "CHUTE_M10117_M10118":
        _add_chute_chain(
            b, org,
            [(77100, 11800, 12540, 1460, 3500), (77100, 11850, 11250, 720, 640)],
            stiffener_segs=(0,),
        )
        _add_head_hood(b, org, 77100.0, 11850.0, 10820.0, 11250.0, 760.0, 640.0)
        _add_diverter_valve(b, 77100.0 - org[0], 11850.0 - org[1], 11035.0 - org[2], 760.0, 640.0, dir_x=1.0)
        _add_chute_chain(b, org, [(76880, 11850, 10820, 460, 520), (74880, 12687, 10180, 560, 560)])
        _add_chute_chain(b, org, [(77320, 11850, 10820, 460, 520), (79270, 12687, 10180, 560, 560)])
    elif code == "CHUTE_M10117_L10125":
        _add_chute_chain(
            b, org,
            [
                (77100, 14738, 12540, 1460, 440),
                (78100, 14800, 12050, 520, 460),
                (80820, 14950, 10220, 420, 440),
                (80940, 15000, 7000, 420, 440),
                (80300, 15000, 820, 440, 440),
            ],
            stiffener_segs=(0,),
            slab_zs=(7000.0,),
        )
    elif code == "CHUTE_M10118_L10125":
        _add_chute_chain(
            b, org,
            [(75400, 14500, 7040, 1460, 2200), (76100, 14800, 4690, 480, 480), (80300, 17200, 1650, 460, 460)],
            stiffener_segs=(0,),
        )
        _add_chute_chain(
            b, org,
            [(78750, 14500, 7040, 1460, 2200), (78950, 14800, 4690, 480, 480), (80300, 17200, 1650, 460, 460)],
            stiffener_segs=(0,),
        )
        _add_chute_chain(b, org, [(80300, 17200, 1650, 520, 560), (80300, 17200, 820, 460, 480)])
    elif code == "CHUTE_M10118_L10122":
        _add_chute_chain(
            b, org,
            [(75400, 21000, 7040, 1460, 2200), (75400, 21200, 5240, 500, 500), (77100, 23200, 1850, 520, 480)],
            stiffener_segs=(0,),
        )
        _add_chute_chain(
            b, org,
            [(78750, 21000, 7040, 1460, 2200), (78750, 21200, 5240, 500, 500), (77100, 23200, 1850, 520, 480)],
            stiffener_segs=(0,),
        )
        _add_chute_chain(b, org, [(77100, 23200, 1850, 580, 520), (77100, 23791, 1080, 600, 340)])
    elif code == "CHUTE_L10122_E10101":
        _add_head_hood(b, org, 77100.0, 26080.0, 31020.0, 31620.0, 580.0, 520.0)
        _add_chute_chain(
            b, org,
            [(77100, 26080, 31020, 540, 460), (77100, 26780, 30080, 480, 460), (77100, 27500, 28100, 480, 480)],
            slab_zs=(30000.0,),
        )
        # 1500x1500 green surge hopper + triple stiffener rings + pyramid cone + manual slide gate + circular flange
        lx, ly = 77100.0 - org[0], 27500.0 - org[1]
        z_bot_box, z_top_box = 26900.0 - org[2], 28100.0 - org[2]
        b.add("EQUIP_SS304", box_z(lx, ly, z_bot_box, z_top_box, 1500.0, 1500.0))
        for zs in (z_bot_box, 0.5 * (z_bot_box + z_top_box), z_top_box):
            _add_stiffener_ring(b, lx, ly, zs, 1500.0, 1500.0, rib=110.0, thick=42.0)
        _add_chute_chain(
            b, org,
            [(77100, 27500, 26900, 1500, 1500), (77100, 27500, 26250, 440, 440), (77100, 27500, 25300, 420, 420)],
        )
        _add_slide_gate(b, lx, ly, 26100.0 - org[2], 460.0, 460.0, act_dir=(1.0, 0.0))
        b.add("EQUIP_FLANGE", cyl_pts((lx, ly, 25300.0 - org[2]), (lx, ly, 25345.0 - org[2]), 255.0))
    elif code == "CHUTE_W10115_M10119":
        _add_chute_chain(
            b, org,
            [(77100, 34500, 13020, 1080, 720), (77100, 34400, 12300, 520, 520), (77100, 33100, 8820, 460, 460)],
            slab_zs=(12500.0,),
        )
    elif code == "CHUTE_M10119_M10120":
        _add_chute_chain(
            b, org,
            [(77100, 31500, 7420, 560, 560), (77100, 31500, 6880, 480, 480), (77550, 32093, 5640, 540, 540)],
            slab_zs=(7000.0,),
        )
    elif code == "CHUTE_W10116_L10124":
        _add_chute_chain(
            b, org,
            [(79560, 32600, 7040, 240, 240), (79100, 32600, 6020, 500, 500)],
            slab_zs=(7000.0,),
        )
    elif code == "CHUTE_M10119_L10125":
        _add_chute_chain(
            b, org,
            [(77100, 33400, 7300, 440, 440), (77100, 33400, 6820, 420, 420), (80300, 33400, 5200, 420, 420), (80300, 33400, 1150, 440, 440)],
            slab_zs=(7000.0,),
        )
    elif code == "CHUTE_M10120_L10123":
        _add_chute_chain(
            b, org,
            [(77550, 43003, 420, 620, 620), (77550, 43003, -150, 540, 540), (76600, 43791, -1520, 600, 340)],
            slab_zs=(0.0,),
        )
    elif code == "CHUTE_L10123_L10129":
        _add_head_hood(b, org, 76600.0, 46020.0, 24380.0, 25120.0, 580.0, 440.0)
        _add_chute_chain(
            b, org,
            [(76600, 46020, 25020, 540, 400), (76600, 46150, 24380, 500, 420), (76600, 46200, 21100, 560, 560)],
            slab_zs=(22500.0,),
        )
        _add_head_hood(b, org, 76600.0, 46200.0, 20650.0, 21100.0, 620.0, 620.0)
        _add_diverter_valve(b, 76600.0 - org[0], 46200.0 - org[1], 20875.0 - org[2], 620.0, 620.0, dir_x=1.0)
        _add_chute_chain(b, org, [(76350, 46200, 20650, 420, 420), (75450, 46050, 20350, 440, 440), (75400, 44500, 19780, 480, 480)])
        _add_chute_chain(b, org, [(76750, 46250, 20650, 440, 440), (76850, 47600, 19780, 500, 500)])
        for sx_w, sy_w in ((73300.0, 42700.0), (76700.0, 48000.0), (80100.0, 42700.0)):
            _add_head_hood(b, org, sx_w, sy_w, 19380.0, 19820.0, 640.0, 640.0)

    # D. Return-material recycle circuit (3)
    elif code == "CHUTE_L10125_L10126_L10127":
        _add_chute_chain(b, org, [(80300, 34950, 700, 520, 520), (80310, 35140, 600, 500, 500)])
        _add_chute_chain(
            b, org,
            [(66840, 32850, 80, 480, 480), (66620, 32550, -320, 440, 440), (66220, 32100, -4420, 360, 520)],
            slab_zs=(0.0,),
        )
    elif code == "CHUTE_L10127_V10116":
        _add_head_hood(b, org, 64395.0, 32100.0, 7120.0, 7820.0, 420.0, 560.0)
        _add_chute_chain(
            b, org,
            [(64395, 32100, 7720, 380, 520), (64250, 32100, 7120, 400, 480), (62735, 32100, 5720, 540, 540)],
        )
    elif code == "CHUTE_V10116_W10114_L10128":
        _add_chute_chain(b, org, [(62735, 32100, 1620, 680, 540), (62735, 32350, 1380, 540, 540)])
        _add_slide_gate(b, 62735.0 - org[0], 32225.0 - org[1], 1500.0 - org[2], 560.0, 540.0, act_dir=(1.0, 0.0))
        _add_chute_chain(
            b, org,
            [(62735, 34960, 480, 560, 480), (62735, 34900, 0, 480, 480), (63100, 34760, -2800, 460, 460)],
            slab_zs=(0.0,),
        )
        _add_chute_chain(b, org, [(45600, 34760, -3000, 460, 460), (45600, 34760, -4050, 460, 460)])
    else:
        raise KeyError(f"Unknown chute code: {code}")

    return b


def export_process_chutes_masters(masters_dir: Path | str, only_codes: set[str] | None = None) -> dict[str, dict[str, Any]]:
    """Export all 25 self-fabricated process chute BRep master archetypes (.step + .glb)."""
    out_dir = Path(masters_dir)
    manifests: dict[str, dict[str, Any]] = {}
    for spec in CHUTE_SPECS:
        if only_codes and spec.code not in only_codes and spec.master_key not in only_codes:
            continue
        bucket = _build_chute_bucket(spec.code, spec.origin_mm)
        manifest = export_master_archetype(spec.master_key, bucket, out_dir)
        for p in manifest["parts"]:
            assert p["all_valid"] and p["solid_count"] > 0, f"Invalid CadQuery part in {spec.master_key}: {p}"
        manifests[spec.master_key] = manifest
        print(f"Exported {spec.code} ({spec.master_key}): parts={len(manifest['parts'])}, bbox={manifest['local_bbox_mm']}")
    return manifests


if __name__ == "__main__":
    import os

    default_masters = Path(os.environ.get("BIM_AI_MASTERS_DIR") or (Path.cwd() / "output" / "cadquery_parts" / "_masters"))
    export_process_chutes_masters(default_masters)
