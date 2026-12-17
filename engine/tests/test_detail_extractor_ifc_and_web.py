from __future__ import annotations

import ezdxf
from fastapi.testclient import TestClient

from bim_ai_studio.cad.converter import convert_dwg_to_dxf
from bim_ai_studio.cad.dxf_parser import parse_dxf
from bim_ai_studio.cad.sheet_splitter import split_sheets
from bim_ai_studio.config import StudioConfig
from bim_ai_studio.geometry.detail_extractor import extract_footing_schedule_from_dxf
from bim_ai_studio.geometry.level_extractor import load_levels_file
from bim_ai_studio.geometry.model_builder import extract_structural_project_model
from bim_ai_studio.ifc.exporter import export_structural_model_to_ifc4
from bim_ai_studio.ifc.verifier import render_ifc_verification_markdown, verify_ifc_against_model
from bim_ai_studio.web.app import create_app


def test_extract_footing_schedule_from_real_plant_dxf():
    cfg = StudioConfig()
    plant_dwg = (
        cfg.drawings_dir
        / "8.14青海云天化国际化肥有限公司年产30万吨高塔复合肥项目-生产车间厂房结构施工图（调整厂房局部高度）(1).dwg"
    )
    conv = convert_dwg_to_dxf(plant_dwg, config=cfg)
    assert conv.success
    parsed = parse_dxf(conv.output_dxf)
    sheets = split_sheets(parsed)
    sched = extract_footing_schedule_from_dxf(conv.output_dxf, sheets)
    for code in ("DJj01", "DJj02", "DJj03", "DJj07", "DJj08", "DJj09", "DJj10", "DJj11", "DJj12"):
        assert sched[code]["thickness_mm"] == 600.0
    assert sched["DJj06"]["thickness_mm"] == 700.0


def test_direct_ifc4_export_and_ifcopenshell_verification(tmp_path):
    doc = ezdxf.new("R2018")
    for layer in ("AXIS", "COLUMN", "BEAM", "WALL", "0", "TEXT"):
        if layer not in doc.layers:
            doc.layers.add(layer)
    msp = doc.modelspace()
    msp.add_line((0, -500), (0, 6500), dxfattribs={"layer": "AXIS"})
    msp.add_line((6000, -500), (6000, 6500), dxfattribs={"layer": "AXIS"})
    msp.add_line((-500, 0), (6500, 0), dxfattribs={"layer": "AXIS"})
    msp.add_line((-500, 6000), (6500, 6000), dxfattribs={"layer": "AXIS"})
    msp.add_text("1", dxfattribs={"layer": "TEXT", "height": 250, "insert": (0, -900)})
    msp.add_text("A", dxfattribs={"layer": "TEXT", "height": 250, "insert": (-900, 0)})

    # Column + footing at (0, 0)
    msp.add_lwpolyline([(-200, -200), (200, -200), (200, 200), (-200, 200)], close=True, dxfattribs={"layer": "COLUMN"})
    msp.add_text("KZ1", dxfattribs={"layer": "TEXT", "height": 250, "insert": (250, 250)})
    msp.add_lwpolyline([(-1000, -1000), (1000, -1000), (1000, 1000), (-1000, 1000)], close=True, dxfattribs={"layer": "0"})
    msp.add_text("DJ1", dxfattribs={"layer": "TEXT", "height": 250, "insert": (1100, 1100)})

    # Beam along y=0
    msp.add_line((0, -150), (6000, -150), dxfattribs={"layer": "BEAM"})
    msp.add_line((0, 150), (6000, 150), dxfattribs={"layer": "BEAM"})
    msp.add_text("KL1 300x600", dxfattribs={"layer": "TEXT", "height": 250, "insert": (2500, 300)})

    # Wall along y=6000
    msp.add_line((0, 5850), (6000, 5850), dxfattribs={"layer": "WALL"})
    msp.add_line((0, 6150), (6000, 6150), dxfattribs={"layer": "WALL"})

    dxf_path = tmp_path / "full.dxf"
    doc.saveas(str(dxf_path))

    spec = {
        "levels": [
            {"name": "-2.000", "elevation_mm": -2000.0, "confirmed": True},
            {"name": "±0.000", "elevation_mm": 0.0, "confirmed": True},
        ],
        "column_base_level": "-2.000",
        "column_top_level": "±0.000",
        "beam_reference_level": "±0.000",
        "wall_base_level": "-2.000",
        "wall_top_level": "±0.000",
        "foundation_level": "-2.000",
        "foundation_schedule": {"DJ1": {"thickness_mm": 600.0}},
        "slabs": [{"code": "LB1", "thickness_mm": 150.0, "reference_level": "-2.000", "use_grid_envelope": True}],
    }
    model = extract_structural_project_model(
        dxf_path,
        spec,
        project_id="ifc_full",
        include_walls=True,
        include_foundations=True,
    )
    ifc_path = tmp_path / "full.ifc"
    exp = export_structural_model_to_ifc4(model, ifc_path)
    assert exp["status"] == "success"
    assert exp["counts"] == {
        "levels": 2,
        "grids": 4,
        "columns": 1,
        "beams": 1,
        "walls": 1,
        "slabs": 1,
        "foundations": 1,
        "stairs": 0,
        "railings": 0,
        "equipments": 0,
    }

    rep = verify_ifc_against_model(ifc_path, model)
    assert rep.passed is True
    assert rep.schema_version == "IFC4"
    assert rep.elements_with_3d_representation == 5
    assert "**Passed**: `True`" in render_ifc_verification_markdown(rep)

    # Also test Revit-style IfcSlab(PredefinedType='BASESLAB') foundation mapping
    import ifcopenshell

    ifc_obj = ifcopenshell.open(str(ifc_path))
    ft = ifc_obj.by_type("IfcFooting")[0]
    bs = ifc_obj.create_entity(
        "IfcSlab",
        GlobalId=ifcopenshell.guid.new(),
        Name="独立基础:BimAI_RC_Footing_2000x2000x600",
        PredefinedType="BASESLAB",
        ObjectPlacement=ft.ObjectPlacement,
        Representation=ft.Representation,
    )
    ifc_obj.remove(ft)
    revit_style_ifc = tmp_path / "revit_baseslab.ifc"
    ifc_obj.write(str(revit_style_ifc))
    rep2 = verify_ifc_against_model(revit_style_ifc, model)
    assert rep2.passed is True
    assert rep2.actual_counts["slabs"] == 1
    assert rep2.actual_counts["foundations"] == 1


def test_fastapi_workbench_endpoints(golden_frame_dxf, golden_levels_json, tmp_path):
    model = extract_structural_project_model(
        golden_frame_dxf,
        load_levels_file(golden_levels_json),
        project_id="wb_demo",
    )
    out_dir = tmp_path / "output"
    proj_dir = out_dir / "wb_demo"
    proj_dir.mkdir(parents=True)
    (proj_dir / "wb_demo_v1.structural.json").write_text(model.model_dump_json(indent=2), encoding="utf-8")

    cfg = StudioConfig(output_dir=out_dir, revit_bridge_url="http://127.0.0.1:49999")
    client = TestClient(create_app(cfg))

    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "BIM AI Studio" in r_home.text

    r_proj = client.get("/api/projects")
    assert r_proj.status_code == 200
    items = r_proj.json()
    assert len(items) == 1
    assert items[0]["key"] == "wb_demo"

    r_model = client.get("/api/projects/wb_demo/model")
    assert r_model.status_code == 200
    assert len(r_model.json()["columns"]) == 12

    r_sum = client.get("/api/projects/wb_demo/summary")
    assert r_sum.status_code == 200

    r_health = client.get("/api/revit/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "offline"
