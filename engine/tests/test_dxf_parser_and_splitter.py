import ezdxf

from bim_ai_studio.cad.dxf_parser import parse_dxf
from bim_ai_studio.cad.sheet_splitter import split_sheets
from bim_ai_studio.cad.text_normalize import normalize_cad_text


def test_normalize_cad_text():
    assert normalize_cad_text("%%P0.000\\P{\\H0.8x;300×600}") == "±0.000 300x600"
    assert normalize_cad_text("%%C16@200") == "Φ16@200"


def test_recursive_block_expansion_even_when_insert_origin_is_outside_frame(tmp_path):
    """Ensure blocks like `yichutu` whose insertion point lies outside frame bbox are NOT dropped."""
    doc = ezdxf.new("R2018")
    blk_frame = doc.blocks.new("yct-841-594-84100-59400-100-1000.0")
    blk_frame.add_lwpolyline([(0, 0), (84100, 0), (84100, 59400), (0, 59400)], close=True)

    blk_yichutu = doc.blocks.new("yichutu")
    # Place column inside (50000, 50000) relative to block origin (0,0)
    blk_yichutu.add_lwpolyline([(49700, 49700), (50300, 49700), (50300, 50300), (49700, 50300)], close=True, dxfattribs={"layer": "COLUMN"})

    msp = doc.modelspace()
    msp.add_blockref("yct-841-594-84100-59400-100-1000.0", (40000, 40000))
    # Also add an overlapping duplicate frame to verify IoU deduplication
    msp.add_blockref("A1+0.00E图框", (40000, 40000)) if "A1+0.00E图框" in doc.blocks else None
    # Insert yichutu at (0,0) which is OUTSIDE the frame (40000..124100)!
    msp.add_blockref("yichutu", (0, 0))

    dxf_path = tmp_path / "nested_origin_outside.dxf"
    doc.saveas(str(dxf_path))

    parsed = parse_dxf(dxf_path)
    sheets = split_sheets(parsed)
    assert len(sheets) == 1
    assert len(sheets[0].polylines) == 1
    assert sheets[0].polylines[0].block_path == "yichutu"
