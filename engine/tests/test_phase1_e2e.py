from pathlib import Path

from bim_ai_studio.config import StudioConfig
from bim_ai_studio.pipeline.phase1_runner import run_phase1_pipeline
from bim_ai_studio.revit_client.mock_adapter import MockRevitAdapter


def test_golden_e2e_idempotency_update_and_rollback(golden_frame_dxf, golden_levels_json, tmp_path):
    mock = MockRevitAdapter()

    # 1. First run -> creates 2 levels + 7 grids + 12 columns + 16 confirmed beams = 37 elements
    res1 = run_phase1_pipeline(
        golden_frame_dxf,
        golden_levels_json,
        project_id="e2e_golden",
        output_dir=tmp_path / "run1",
        run_id="run_001",
        adapter=mock,
    )
    assert res1.consistency.passed is True
    assert res1.consistency.matched_counts == {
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
    assert all(r["status"] == "created" for r in res1.apply_response["results"])
    assert Path(res1.save_response["file_path"]).exists()
    assert (tmp_path / "run1" / "e2e_golden_v1.report.md").exists()

    # 2. Second identical run -> 100% skipped (duplicate execution protection)
    res2 = run_phase1_pipeline(
        golden_frame_dxf,
        golden_levels_json,
        project_id="e2e_golden",
        output_dir=tmp_path / "run2",
        run_id="run_002",
        adapter=mock,
    )
    assert all(r["status"] == "skipped" for r in res2.apply_response["results"])

    # 3. Incremental update: modify 1 beam section -> only 1 updated, rest skipped
    modified = res1.model.model_copy(deep=True)
    for idx, bm in enumerate(modified.beams):
        if bm.source.confirmation_status == "confirmed":
            new_sec = bm.section.model_copy(update={"depth_mm": 750.0})
            modified.beams[idx] = bm.model_copy(update={"section": new_sec, "payload_hash": ""})
            break
    upd_resp = mock.apply_batch(modified, run_id="run_003")
    statuses = [r["status"] for r in upd_resp["results"]]
    assert statuses.count("updated") == 1
    assert statuses.count("skipped") == 36

    # 4. Rollback run_003 deletes only the element touched by run_003
    rb = mock.rollback_run("run_003")
    assert rb["rolled_back_count"] == 1
    assert mock.health()["element_counts"]["beams"] == 15


def test_real_yuntianhua_plant_and_pit_e2e(tmp_path):
    cfg = StudioConfig(cache_dir=tmp_path / "cache")
    examples = cfg.project_root / "examples" / "yuntianhua_mvp"

    # Main Plant Sheet #07: 挡墙及基础梁平面布置图
    plant_dwg = (
        cfg.drawings_dir
        / "8.14青海云天化国际化肥有限公司年产30万吨高塔复合肥项目-生产车间厂房结构施工图（调整厂房局部高度）(1).dwg"
    )
    assert plant_dwg.exists()
    mock_plant = MockRevitAdapter()
    plant_res = run_phase1_pipeline(
        plant_dwg,
        examples / "plant_sheet07_levels.json",
        project_id="yth_plant_s07",
        output_dir=tmp_path / "yth_plant",
        title_keyword="挡墙及基础梁平面布置图",
        adapter=mock_plant,
        config=cfg,
    )
    assert plant_res.model.selected_sheet is not None
    assert "挡墙及基础梁平面布置图" in plant_res.model.selected_sheet.title
    assert len(plant_res.model.grids) >= 15
    assert len(plant_res.model.columns) >= 40
    assert plant_res.consistency.passed is True
    # Principle #6: unlabeled beams on Sheet #07 must be flagged in unconfirmed_items rather than guessed
    assert plant_res.validation.blocked_unconfirmed_counts["beams"] >= 1

    # Feeding Pit Sheet #12: 投料地坑0.000m梁配筋平面图 (nested yichutu block + 22G101 beams)
    pit_dwg = (
        cfg.drawings_dir
        / "塔下厂房-投料地坑-线上二次图审 -20260821--改无面层-地坑埋件及钢平台-补筛子及管洞-增加失重称-及V10116钢平台.dwg"
    )
    assert pit_dwg.exists()
    mock_pit = MockRevitAdapter()
    pit_res = run_phase1_pipeline(
        pit_dwg,
        examples / "pit_sheet12_levels.json",
        project_id="yth_pit_s12",
        output_dir=tmp_path / "yth_pit",
        title_keyword="投料地坑0.000m梁配筋平面图",
        adapter=mock_pit,
        config=cfg,
    )
    assert pit_res.model.selected_sheet is not None
    assert "梁配筋平面图" in pit_res.model.selected_sheet.title
    assert len(pit_res.model.columns) >= 15
    assert pit_res.consistency.passed is True
