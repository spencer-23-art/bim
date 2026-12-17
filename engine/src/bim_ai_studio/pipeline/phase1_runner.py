from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Literal
import uuid

from bim_ai_studio.ai.semantic_recognizer import SemanticProvider
from bim_ai_studio.cad.converter import convert_dwg_to_dxf
from bim_ai_studio.config import StudioConfig
from bim_ai_studio.geometry.level_extractor import load_levels_file
from bim_ai_studio.geometry.model_builder import extract_structural_project_model
from bim_ai_studio.revit_client.adapter import RevitAdapter, resolve_revit_adapter
from bim_ai_studio.schema.models import (
    ConsistencyReport,
    ModelingError,
    StructuralProjectModel,
    ValidationReport,
)
from bim_ai_studio.storage.state_db import StateDB
from bim_ai_studio.validation.validator import validate_structural_model
from bim_ai_studio.verification.consistency import render_consistency_markdown, verify_cad_bim_consistency


@dataclass(slots=True)
class Phase1Result:
    run_id: str
    adapter_mode: str
    dxf_path: str
    model: StructuralProjectModel
    validation: ValidationReport
    apply_response: dict[str, Any]
    consistency: ConsistencyReport
    save_response: dict[str, Any]
    output_dir: Path


def run_phase1_pipeline(
    input_cad_path: str | Path,
    levels_json_path: str | Path,
    *,
    project_id: str,
    output_dir: str | Path,
    sheet_id: str | None = None,
    title_keyword: str | None = None,
    model_version: str = "v1",
    run_id: str | None = None,
    adapter_mode: Literal["auto", "native", "mock"] = "auto",
    adapter: RevitAdapter | None = None,
    semantic_provider: SemanticProvider | None = None,
    atomic: bool = False,
    config: StudioConfig | None = None,
) -> Phase1Result:
    """Execute full Phase 1 chain: DWG -> DXF -> Parse -> AI Review -> JSON -> Validate -> Revit -> Verify -> Save."""
    cfg = config or StudioConfig()
    out_dir = Path(output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    rid = run_id or f"run_{uuid.uuid4().hex[:10]}"

    db = StateDB(out_dir / "state.db")
    src = Path(input_cad_path).resolve()
    db.upsert_project(project_id, project_id, source_dwg=str(src) if src.suffix.lower() == ".dwg" else "", version=model_version)
    db.start_run(rid, project_id, sheet_id=sheet_id or "", stage="cad_convert", model_version=model_version)

    # Step 1: DWG -> DXF (or use DXF directly)
    source_dwg = ""
    if src.suffix.lower() == ".dwg":
        source_dwg = str(src)
        conv = convert_dwg_to_dxf(src, config=cfg)
        if not conv.success:
            db.update_run(rid, "cad_convert", "failed", {"error": conv.message})
            raise RuntimeError(f"DWG conversion failed: {conv.message}")
        dxf_path = Path(conv.output_dxf)
    elif src.suffix.lower() == ".dxf":
        dxf_path = src
    else:
        raise ValueError(f"Unsupported CAD file extension: {src.suffix}")

    db.update_run(rid, "cad_parse_extract", "running", {"dxf_path": str(dxf_path)})

    # Step 2: Parse + Rules + Geometry + AI Semantic Review
    levels_spec = load_levels_file(levels_json_path)
    model = extract_structural_project_model(
        dxf_path,
        levels_spec,
        project_id=project_id,
        model_version=model_version,
        source_dwg=source_dwg,
        sheet_id=sheet_id,
        title_keyword=title_keyword,
        semantic_provider=semantic_provider,
        review_dir=out_dir / "review",
    )

    model_json_path = out_dir / f"{project_id}_{model_version}.structural.json"
    model_json_path.write_text(model.model_dump_json(indent=2), encoding="utf-8")

    # Step 3: Validation Gate (Principle #6)
    validation = validate_structural_model(model)
    (out_dir / f"{project_id}_{model_version}.validation.json").write_text(
        validation.model_dump_json(indent=2),
        encoding="utf-8",
    )
    if not validation.is_valid:
        db.update_run(rid, "validation", "failed", {"errors": [e.model_dump() for e in validation.errors]})
        raise ValueError(f"Validation failed with {len(validation.errors)} errors: {validation.errors[0].message}")

    # Step 4: Revit Modeling via Adapter (Supports resume checkpointing & duplicate protection)
    revit = adapter or resolve_revit_adapter(adapter_mode, config=cfg)
    db.update_run(rid, "revit_modeling", "running", {"adapter": revit.mode_name})

    apply_resp = revit.apply_batch(model, run_id=rid, atomic=atomic)
    modeling_errors: list[ModelingError] = []
    for item in apply_resp.get("results", []):
        db.upsert_mapping(
            project_id=project_id,
            business_id=item["business_id"],
            element_kind=item["element_kind"],
            revit_element_id=item.get("revit_element_id"),
            revit_unique_id=item.get("revit_unique_id"),
            payload_hash=item.get("payload_hash", ""),
            last_run_id=rid,
            status=item["status"],
        )
        if item["status"] == "failed":
            err = ModelingError(
                business_id=item["business_id"],
                element_kind=item["element_kind"],
                error_code="REVIT_APPLY_FAILED",
                message=item.get("message", "Unknown Revit error"),
            )
            modeling_errors.append(err)
            db.record_modeling_error(rid, err.business_id, err.element_kind, err.error_code, err.message)

    (out_dir / f"{project_id}_{model_version}.apply_result.json").write_text(
        json.dumps(apply_resp, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Step 5: CAD <-> BIM Consistency Check
    inspected = revit.inspect_model()
    consistency = verify_cad_bim_consistency(model, inspected, modeling_errors=modeling_errors, config=cfg)
    (out_dir / f"{project_id}_{model_version}.consistency.json").write_text(
        consistency.model_dump_json(indent=2),
        encoding="utf-8",
    )
    (out_dir / f"{project_id}_{model_version}.report.md").write_text(
        render_consistency_markdown(model, consistency),
        encoding="utf-8",
    )

    # Step 6: Save RVT Document
    target_rvt = out_dir / f"{project_id}_{model_version}.rvt"
    save_resp = revit.save_document(str(target_rvt), overwrite=True)

    final_status = "completed" if consistency.passed and not modeling_errors else "completed_with_warnings"
    db.update_run(
        rid,
        "completed",
        final_status,
        {
            "model_json": str(model_json_path),
            "save": save_resp,
            "consistency_passed": consistency.passed,
        },
    )

    return Phase1Result(
        run_id=rid,
        adapter_mode=revit.mode_name,
        dxf_path=str(dxf_path),
        model=model,
        validation=validation,
        apply_response=apply_resp,
        consistency=consistency,
        save_response=save_resp,
        output_dir=out_dir,
    )
