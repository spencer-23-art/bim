from __future__ import annotations

import json
from pathlib import Path

import ezdxf
import pytest


@pytest.fixture()
def golden_frame_dxf(tmp_path: Path) -> Path:
    """Create a deterministic Chinese industrial concrete frame structural DXF fixture.

    Contains:
    - 1 titleblock frame (120000 x 80000) with offset CAD origin (100000, 200000)
    - 4x3 non-uniform grid: 1,2,3,4 (X spans: 6000, 7500, 6000) x A,B,C (Y spans: 7200, 7200)
    - 12 rectangular concrete columns (500x500 KZ1 on outer axes, 600x600 KZ2 on inner axes)
    - 17 beams along grid spans (16 with explicit 22G101 tags, 1 intentionally missing section to test Principle #6)
    """
    doc = ezdxf.new("R2018")
    for layer in ("AXIS", "COLUMN", "BEAM", "TEXT", "PUB_TEXT"):
        if layer not in doc.layers:
            doc.layers.add(layer)

    # Axis bubble block with ATTRIB
    blk_ax = doc.blocks.new(name="_AXISO")
    blk_ax.add_circle((0, 0), radius=400)
    blk_ax.add_attdef("AXIS_NO", insert=(0, 0), dxfattribs={"height": 300})

    # Titleblock frame block
    blk_frame = doc.blocks.new(name="yct-1189-841-118900-84100-100-0.0")
    blk_frame.add_lwpolyline([(0, 0), (118900, 0), (118900, 84100), (0, 84100)], close=True)

    msp = doc.modelspace()
    ox, oy = 100000.0, 200000.0
    msp.add_blockref("yct-1189-841-118900-84100-100-0.0", (ox - 12000.0, oy - 12000.0))
    msp.add_text("主厂房二层梁柱结构平面布置图", dxfattribs={"layer": "PUB_TEXT", "height": 700, "insert": (ox + 5000.0, oy - 6000.0)})
    msp.add_text("1:100", dxfattribs={"layer": "PUB_TEXT", "height": 350, "insert": (ox + 16000.0, oy - 6000.0)})

    x_coords = [0.0, 6000.0, 13500.0, 19500.0]
    x_labels = ["1", "2", "3", "4"]
    y_coords = [0.0, 7200.0, 14400.0]
    y_labels = ["A", "B", "C"]

    for x, lbl in zip(x_coords, x_labels):
        msp.add_line((ox + x, oy - 2000.0), (ox + x, oy + 16400.0), dxfattribs={"layer": "AXIS"})
        ref = msp.add_blockref("_AXISO", (ox + x, oy - 2600.0), dxfattribs={"layer": "AXIS"})
        ref.add_auto_attribs({"AXIS_NO": lbl})

    for y, lbl in zip(y_coords, y_labels):
        msp.add_line((ox - 2000.0, oy + y), (ox + 21500.0, oy + y), dxfattribs={"layer": "AXIS"})
        ref = msp.add_blockref("_AXISO", (ox - 2600.0, oy + y), dxfattribs={"layer": "AXIS"})
        ref.add_auto_attribs({"AXIS_NO": lbl})

    # 12 columns
    for ix, x in enumerate(x_coords):
        for iy, y in enumerate(y_coords):
            is_inner = (0 < ix < 3) and (iy == 1)
            w, d = (600.0, 600.0) if is_inner else (500.0, 500.0)
            code = "KZ2" if is_inner else "KZ1"
            cx, cy = ox + x, oy + y
            pts = [
                (cx - w / 2, cy - d / 2),
                (cx + w / 2, cy - d / 2),
                (cx + w / 2, cy + d / 2),
                (cx - w / 2, cy + d / 2),
            ]
            msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "COLUMN"})
            msp.add_text(code, dxfattribs={"layer": "TEXT", "height": 280, "insert": (cx + 350.0, cy + 350.0)})

    # Horizontal continuous beam lines along A, B, C (3 x 3 spans = 9 spans)
    for iy, y in enumerate(y_coords):
        msp.add_line((ox + x_coords[0], oy + y), (ox + x_coords[-1], oy + y), dxfattribs={"layer": "BEAM"})
        # Put 22G101 tag near each span midpoint; leave the last span on axis C (ix=2, iy=2) untagged!
        for ix in range(len(x_coords) - 1):
            mx = ox + (x_coords[ix] + x_coords[ix + 1]) / 2.0
            my = oy + y + 250.0
            if ix == 2 and iy == 2:
                # Intentionally missing section (only code) to verify Principle #6
                msp.add_text("KL9", dxfattribs={"layer": "TEXT", "height": 250, "insert": (mx, my)})
            else:
                msp.add_text(
                    f"KL{iy + 1}(3) 300x600",
                    dxfattribs={"layer": "TEXT", "height": 250, "insert": (mx, my)},
                )

    # Vertical beam lines along 1,2,3,4 (4 x 2 spans = 8 spans)
    for ix, x in enumerate(x_coords):
        msp.add_line((ox + x, oy + y_coords[0]), (ox + x, oy + y_coords[-1]), dxfattribs={"layer": "BEAM"})
        for iy in range(len(y_coords) - 1):
            mx = ox + x + 250.0
            my = oy + (y_coords[iy] + y_coords[iy + 1]) / 2.0
            msp.add_text(
                f"L{ix + 1}(2) 250x500",
                dxfattribs={"layer": "TEXT", "height": 250, "insert": (mx, my), "rotation": 90.0},
            )

    dxf_out = tmp_path / "golden_industrial_frame.dxf"
    doc.saveas(str(dxf_out))
    return dxf_out


@pytest.fixture()
def golden_levels_json(tmp_path: Path) -> Path:
    data = {
        "levels": [
            {"name": "±0.000", "elevation_mm": 0.0, "confirmed": True},
            {"name": "4.800", "elevation_mm": 4800.0, "confirmed": True},
        ],
        "column_base_level": "±0.000",
        "column_top_level": "4.800",
        "beam_reference_level": "4.800",
    }
    p = tmp_path / "golden_levels.json"
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return p
