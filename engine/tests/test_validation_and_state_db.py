from bim_ai_studio.geometry.level_extractor import load_levels_file
from bim_ai_studio.geometry.model_builder import extract_structural_project_model
from bim_ai_studio.storage.state_db import StateDB
from bim_ai_studio.validation.validator import validate_structural_model


def test_validator_blocks_unconfirmed_without_failing_confirmed(golden_frame_dxf, golden_levels_json):
    model = extract_structural_project_model(
        golden_frame_dxf,
        load_levels_file(golden_levels_json),
        project_id="val_test",
    )
    report = validate_structural_model(model)
    assert report.is_valid is True
    assert report.confirmed_counts == {
        "levels": 2,
        "grids": 7,
        "columns": 12,
        "beams": 16,
        "walls": 0,
        "slabs": 0,
        "foundations": 0,
        "stairs": 0,
        "railings": 0,
        "equipments": 0,
    }
    assert report.blocked_unconfirmed_counts["beams"] == 1

    # Confirmed-only copy strips KL9
    safe = model.confirmed_only_copy()
    assert len(safe.beams) == 16


def test_validator_rejects_confirmed_beam_missing_section(golden_frame_dxf, golden_levels_json):
    model = extract_structural_project_model(
        golden_frame_dxf,
        load_levels_file(golden_levels_json),
        project_id="val_err",
    )
    # Force-mark an un-dimensioned beam as confirmed -> validator must reject!
    bad_beams = []
    for bm in model.beams:
        if bm.code == "KL9":
            bm = bm.model_copy(update={"source": bm.source.model_copy(update={"confirmation_status": "confirmed"})})
        bad_beams.append(bm)
    bad_model = model.model_copy(update={"beams": bad_beams})
    report = validate_structural_model(bad_model)
    assert report.is_valid is False
    assert any(e.code == "MISSING_BEAM_SECTION" for e in report.errors)


def test_state_db_checkpoints_and_rollback(tmp_path):
    db = StateDB(tmp_path / "state.db")
    db.upsert_project("p1", "Project 1")
    db.start_run("run_1", "p1", sheet_id="S01")
    db.upsert_mapping("p1", "col_1", "column", "1001", "uid-1", "hash1", "run_1", "created")
    db.update_run("run_1", "completed", "completed", {"step": 5})

    run = db.get_run("run_1")
    assert run is not None and run["checkpoint"]["step"] == 5
    rolled = db.mark_run_rolled_back("run_1")
    assert rolled == ["col_1"]
    assert db.get_mappings("p1")["col_1"]["status"] == "deleted"
