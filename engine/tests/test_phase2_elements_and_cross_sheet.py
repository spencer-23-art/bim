from __future__ import annotations

import ezdxf

from bim_ai_studio.geometry.model_builder import extract_structural_project_model
from bim_ai_studio.revit_client.mock_adapter import MockRevitAdapter
from bim_ai_studio.validation.validator import validate_structural_model
from bim_ai_studio.verification.consistency import verify_cad_bim_consistency
from bim_ai_studio.verification.cross_sheet import cross_check_structural_models, render_cross_sheet_markdown


def test_phase2_walls_slabs_foundations_and_unconfirmed_blocking(tmp_path):
    doc = ezdxf.new("R2018")
    for layer in ("AXIS", "COLUMN", "BEAM", "WALL", "0", "TEXT"):
        if layer not in doc.layers:
            doc.layers.add(layer)
    msp = doc.modelspace()
    msp.add_line((0, -500), (0, 6500), dxfattribs={"layer": "AXIS"})
    msp.add_line((6000, -500), (6000, 6500), dxfattribs={"layer": "AXIS"})
    msp.add_line((-500, 0), (6500, 0), dxfattribs={"layer": "AXIS"})
    msp.add_line((-500, 6000), (6500, 6000), dxfattribs={"layer": "AXIS"})

    # Column at (0, 0) 400x400 KZ1
    msp.add_lwpolyline([(-200, -200), (200, -200), (200, 200), (-200, 200)], close=True, dxfattribs={"layer": "COLUMN"})
    msp.add_text("KZ1", dxfattribs={"layer": "TEXT", "height": 250, "insert": (250, 250)})

    # Pad footing 2000x2000 centered at (0, 0) tagged DJ1
    msp.add_lwpolyline([(-1000, -1000), (1000, -1000), (1000, 1000), (-1000, 1000)], close=True, dxfattribs={"layer": "0"})
    msp.add_text("DJ1", dxfattribs={"layer": "TEXT", "height": 250, "insert": (1100, 1100)})

    # Paired 250mm wall along y=6000 from x=0..6000
    msp.add_line((0, 5875), (6000, 5875), dxfattribs={"layer": "WALL"})
    msp.add_line((0, 6125), (6000, 6125), dxfattribs={"layer": "WALL"})

    dxf_path = tmp_path / "phase2.dxf"
    doc.saveas(str(dxf_path))

    # Case A: Confirmed foundation thickness + confirmed slab
    levels_confirmed = {
        "levels": [
            {"name": "-1.500", "elevation_mm": -1500.0, "confirmed": True},
            {"name": "±0.000", "elevation_mm": 0.0, "confirmed": True},
        ],
        "column_base_level": "-1.500",
        "column_top_level": "±0.000",
        "beam_reference_level": "±0.000",
        "wall_base_level": "-1.500",
        "wall_top_level": "±0.000",
        "foundation_level": "-1.500",
        "foundation_schedule": {"DJ1": {"thickness_mm": 500.0}},
        "slabs": [{"code": "LB1", "thickness_mm": 120.0, "reference_level": "±0.000", "use_grid_envelope": True}],
    }
    model = extract_structural_project_model(
        dxf_path,
        levels_confirmed,
        project_id="p2_test",
        include_walls=True,
        include_foundations=True,
    )
    assert len(model.walls) == 1
    assert model.walls[0].thickness_mm == 250.0
    assert model.walls[0].source.confirmation_status == "confirmed"
    assert len(model.slabs) == 1
    assert model.slabs[0].thickness_mm == 120.0
    assert model.slabs[0].source.confirmation_status == "confirmed"
    assert len(model.foundations) == 1
    assert model.foundations[0].thickness_mm == 500.0
    assert model.foundations[0].source.confirmation_status == "confirmed"

    val = validate_structural_model(model)
    assert val.is_valid
    assert val.confirmed_counts["walls"] == 1
    assert val.confirmed_counts["slabs"] == 1
    assert val.confirmed_counts["foundations"] == 1

    mock = MockRevitAdapter()
    r1 = mock.apply_batch(model, run_id="r1")
    r2 = mock.apply_batch(model, run_id="r2")
    assert all(item["status"] == "created" for item in r1["results"])
    assert all(item["status"] == "skipped" for item in r2["results"])
    view_res = mock.activate_3d_view()
    assert view_res["status"] == "success"

    report = verify_cad_bim_consistency(model, mock.inspect_model())
    assert report.passed
    assert report.max_coord_delta_mm == 0.0
    assert report.max_dim_delta_mm == 0.0

    # Case B: Principle #6 - foundation without schedule thickness must be blocked as unconfirmed
    levels_no_fdn_thick = dict(levels_confirmed)
    levels_no_fdn_thick.pop("foundation_schedule")
    model_unc = extract_structural_project_model(
        dxf_path,
        levels_no_fdn_thick,
        project_id="p2_unc",
        include_foundations=True,
    )
    assert len(model_unc.foundations) == 1
    assert model_unc.foundations[0].source.confirmation_status == "unconfirmed"
    val_unc = validate_structural_model(model_unc)
    assert val_unc.blocked_unconfirmed_counts["foundations"] == 1
    assert len(model_unc.confirmed_only_copy().foundations) == 0


def test_cross_check_structural_models_detects_shift_and_match(tmp_path):
    def _make_dxf(name: str, col_dx: float = 0.0):
        doc = ezdxf.new("R2018")
        for layer in ("AXIS", "COLUMN", "TEXT"):
            doc.layers.add(layer)
        msp = doc.modelspace()
        msp.add_line((0, -500), (0, 6500), dxfattribs={"layer": "AXIS"})
        msp.add_line((-500, 0), (6500, 0), dxfattribs={"layer": "AXIS"})
        msp.add_text("1", dxfattribs={"layer": "TEXT", "height": 250, "insert": (0, -900)})
        msp.add_text("A", dxfattribs={"layer": "TEXT", "height": 250, "insert": (-900, 0)})
        msp.add_lwpolyline(
            [(-200 + col_dx, -200), (200 + col_dx, -200), (200 + col_dx, 200), (-200 + col_dx, 200)],
            close=True,
            dxfattribs={"layer": "COLUMN"},
        )
        msp.add_text("KZ1", dxfattribs={"layer": "TEXT", "height": 250, "insert": (250 + col_dx, 250)})
        p = tmp_path / name
        doc.saveas(str(p))
        return p

    levels = {
        "levels": [{"name": "±0.000", "elevation_mm": 0.0, "confirmed": True}],
        "column_base_level": "±0.000",
        "column_top_level": "±0.000",
        "beam_reference_level": "±0.000",
    }
    m1 = extract_structural_project_model(_make_dxf("s1.dxf", 0.0), levels, project_id="cs")
    m2_ok = extract_structural_project_model(_make_dxf("s2.dxf", 0.0), levels, project_id="cs")
    rep_ok = cross_check_structural_models(m1, m2_ok)
    assert rep_ok.passed
    assert rep_ok.matched_columns == 1
    assert "**Passed**: `True`" in render_cross_sheet_markdown(rep_ok)

    m2_shift = extract_structural_project_model(_make_dxf("s3.dxf", 120.0), levels, project_id="cs")
    rep_shift = cross_check_structural_models(m1, m2_shift)
    assert any(d.category == "column_shift" for d in rep_shift.discrepancies)
