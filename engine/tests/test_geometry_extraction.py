from bim_ai_studio.geometry.level_extractor import load_levels_file
from bim_ai_studio.geometry.model_builder import extract_structural_project_model


def test_geometry_extraction_from_golden_dxf(golden_frame_dxf, golden_levels_json):
    model = extract_structural_project_model(
        golden_frame_dxf,
        load_levels_file(golden_levels_json),
        project_id="golden_geo",
    )

    assert model.cad_origin_offset_mm.x_mm == 100000.0
    assert model.cad_origin_offset_mm.y_mm == 200000.0
    assert len(model.levels) == 2
    assert len(model.grids) == 7

    grid_names = {g.name for g in model.grids}
    assert grid_names == {"1", "2", "3", "4", "A", "B", "C"}

    # 12 columns with exact measured sizes (10 x 500x500 KZ1, 2 x 600x600 KZ2)
    assert len(model.columns) == 12
    kz2 = [c for c in model.columns if c.code == "KZ2"]
    assert len(kz2) == 2
    assert all(c.section.width_mm == 600.0 and c.section.depth_mm == 600.0 for c in kz2)

    # 17 beam spans total: 16 confirmed with sections + 1 intentionally unconfirmed (KL9)
    assert len(model.beams) == 17
    confirmed_beams = [b for b in model.beams if b.source.confirmation_status == "confirmed"]
    unconfirmed_beams = [b for b in model.beams if b.source.confirmation_status == "unconfirmed"]
    assert len(confirmed_beams) == 16
    assert len(unconfirmed_beams) == 1
    assert unconfirmed_beams[0].code == "KL9"
    assert unconfirmed_beams[0].section.shape == "unknown"


def test_h_steel_16_vertex_column_extraction(tmp_path):
    import json
    import ezdxf

    doc = ezdxf.new("R2018")
    for layer in ("AXIS", "COLUMN", "TEXT"):
        if layer not in doc.layers:
            doc.layers.add(layer)
    msp = doc.modelspace()
    msp.add_line((0, -1000), (0, 1000), dxfattribs={"layer": "AXIS"})
    msp.add_line((-1000, 0), (1000, 0), dxfattribs={"layer": "AXIS"})

    # Exact 16-vertex H500x375x20x25 cross-section from real Yuntianhua Sheet #07
    pts = [
        (35.0, -225.0), (10.0, -200.0), (10.0, 200.0), (35.0, 225.0),
        (187.5, 225.0), (187.5, 250.0), (-187.5, 250.0), (-187.5, 225.0),
        (-35.0, 225.0), (-10.0, 200.0), (-10.0, -200.0), (-35.0, -225.0),
        (-187.5, -225.0), (-187.5, -250.0), (187.5, -250.0), (187.5, -225.0),
    ]
    msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "COLUMN"})
    msp.add_text("GZ1", dxfattribs={"layer": "TEXT", "height": 250, "insert": (300, 300)})
    dxf_path = tmp_path / "h_col.dxf"
    doc.saveas(str(dxf_path))

    levels = {
        "levels": [
            {"name": "-1.200", "elevation_mm": -1200.0, "confirmed": True},
            {"name": "+1.200", "elevation_mm": 1200.0, "confirmed": True},
        ],
        "column_base_level": "-1.200",
        "column_top_level": "+1.200",
        "beam_reference_level": "+1.200",
    }
    model = extract_structural_project_model(dxf_path, levels, project_id="h_steel_test")
    assert len(model.columns) == 1
    col = model.columns[0]
    assert col.code == "GZ1"
    assert col.material == "Q355B"
    assert col.section.shape == "h_steel"
    assert col.section.depth_mm == 500.0
    assert col.section.width_mm == 375.0
    assert col.section.web_thickness_mm == 20.0
    assert col.section.flange_thickness_mm == 25.0
    assert col.section.type_suffix == "H500x375x20x25"


def test_same_sheet_code_and_collinear_span_inheritance(tmp_path):
    import ezdxf

    doc = ezdxf.new("R2018")
    for layer in ("AXIS", "BEAM", "BEAM-JZ-H", "TEXT"):
        if layer not in doc.layers:
            doc.layers.add(layer)
    msp = doc.modelspace()
    msp.add_line((0, -500), (0, 10500), dxfattribs={"layer": "AXIS"})
    msp.add_line((12000, -500), (12000, 10500), dxfattribs={"layer": "AXIS"})
    msp.add_line((-500, 0), (12500, 0), dxfattribs={"layer": "AXIS"})
    msp.add_line((-500, 6000), (12500, 6000), dxfattribs={"layer": "AXIS"})

    # Span 1 & 2 on y=0: L1(2) with explicit 300x600 on span 1, code-only L1(2) on span 2 (different beam y=3000? Let's test both!)
    # Beam A at y=0: span 1 (0..4000) tagged with L1(2) 300x600; span 2 (4000..8000) collinear without tag -> collinear_span_inheritance
    # Beam B at y=6000: span 1 (0..5000) tagged ONLY "L1(2)" via BEAM-JZ-H leader -> same_sheet_code_inheritance
    # Unattached short splice noise (<1200mm) -> filtered out!
    msp.add_line((0, -150), (4000, -150), dxfattribs={"layer": "BEAM"})
    msp.add_line((0, 150), (4000, 150), dxfattribs={"layer": "BEAM"})
    msp.add_text("L1(2) 300x600", dxfattribs={"layer": "TEXT", "height": 250, "insert": (1500, 300)})

    # Collinear span 2 (gap 200mm, no tag)
    msp.add_line((4200, -150), (8200, -150), dxfattribs={"layer": "BEAM"})
    msp.add_line((4200, 150), (8200, 150), dxfattribs={"layer": "BEAM"})

    # Beam B at y=6000: code-only tag linked via BEAM-JZ-H leader
    msp.add_line((0, 5850), (5000, 5850), dxfattribs={"layer": "BEAM"})
    msp.add_line((0, 6150), (5000, 6150), dxfattribs={"layer": "BEAM"})
    msp.add_line((2500, 6000), (2500, 7200), dxfattribs={"layer": "BEAM-JZ-H"})
    msp.add_text("L1(2)", dxfattribs={"layer": "TEXT", "height": 250, "insert": (2550, 7250)})

    # Short unattached splice line (< 1200mm) at far corner -> should be filtered out
    msp.add_line((10000, 9000), (10800, 9000), dxfattribs={"layer": "BEAM"})

    dxf_path = tmp_path / "cont_beams.dxf"
    doc.saveas(str(dxf_path))

    levels = {
        "levels": [{"name": "±0.000", "elevation_mm": 0.0, "confirmed": True}],
        "column_base_level": "±0.000",
        "column_top_level": "±0.000",
        "beam_reference_level": "±0.000",
    }
    model = extract_structural_project_model(dxf_path, levels, project_id="cont_test")
    assert len(model.beams) == 3
    confirmed = [b for b in model.beams if b.source.confirmation_status == "confirmed"]
    assert len(confirmed) == 3
    assert all(b.section.width_mm == 300.0 and b.section.depth_mm == 600.0 for b in confirmed)
    methods = {b.source.method for b in confirmed}
    assert "collinear_span_inheritance" in methods
    assert "same_sheet_code_inheritance" in methods
