from __future__ import annotations

import json
from pathlib import Path
from typing import Literal
import uuid

from mcp.server.fastmcp import FastMCP

from bim_ai_studio.cad.converter import convert_dwg_to_dxf
from bim_ai_studio.cad.dxf_parser import parse_dxf
from bim_ai_studio.cad.sheet_splitter import split_sheets
from bim_ai_studio.geometry.level_extractor import load_levels_file
from bim_ai_studio.geometry.model_builder import extract_structural_project_model
from bim_ai_studio.revit_client.adapter import resolve_revit_adapter
from bim_ai_studio.schema.models import ModelingError, StructuralProjectModel
from bim_ai_studio.validation.validator import validate_structural_model
from bim_ai_studio.verification.consistency import verify_cad_bim_consistency
from bim_ai_studio.verification.cross_sheet import cross_check_structural_models


def create_mcp_server() -> FastMCP:
    """Create the thin FastMCP control bridge.

    Principle #3: MCP contains zero geometry or Chinese drawing rule logic; it solely
    orchestrates domain services and RevitAdapter calls.
    """
    mcp = FastMCP("bim-ai-studio")

    @mcp.tool()
    def tool_convert_dwg_to_dxf(dwg_path: str, output_dxf_path: str | None = None) -> str:
        res = convert_dwg_to_dxf(dwg_path, output_dxf_path)
        return json.dumps(
            {
                "success": res.success,
                "source_dwg": res.source_dwg,
                "output_dxf": res.output_dxf,
                "cached": res.cached,
                "elapsed_sec": res.elapsed_sec,
                "message": res.message,
            },
            ensure_ascii=False,
        )

    @mcp.tool()
    def tool_list_cad_sheets(dxf_path: str) -> str:
        parsed = parse_dxf(dxf_path)
        sheets = split_sheets(parsed)
        return json.dumps([s.metadata.model_dump() for s in sheets], ensure_ascii=False)

    @mcp.tool()
    def tool_extract_structural_model(
        dxf_path: str,
        levels_json_path: str,
        output_model_json: str,
        project_id: str = "bim_project",
        sheet_id: str | None = None,
        title_keyword: str | None = None,
    ) -> str:
        levels_spec = load_levels_file(levels_json_path)
        model = extract_structural_project_model(
            dxf_path,
            levels_spec,
            project_id=project_id,
            sheet_id=sheet_id,
            title_keyword=title_keyword,
        )
        out = Path(output_model_json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(model.model_dump_json(indent=2), encoding="utf-8")
        return json.dumps(
            {
                "output_model_json": str(out.resolve()),
                "levels": len(model.levels),
                "grids": len(model.grids),
                "columns": len(model.columns),
                "beams": len(model.beams),
                "unconfirmed_items": len(model.unconfirmed_items),
            },
            ensure_ascii=False,
        )

    @mcp.tool()
    def tool_validate_structural_model(model_json_path: str) -> str:
        model = StructuralProjectModel.model_validate_json(Path(model_json_path).read_text(encoding="utf-8"))
        report = validate_structural_model(model)
        return report.model_dump_json(indent=2)

    @mcp.tool()
    def tool_revit_health(adapter_mode: Literal["auto", "native", "mock"] = "auto") -> str:
        adapter = resolve_revit_adapter(adapter_mode)
        return json.dumps({"adapter": adapter.mode_name, **adapter.health()}, ensure_ascii=False)

    @mcp.tool()
    def tool_revit_apply_model(
        model_json_path: str,
        run_id: str | None = None,
        atomic: bool = False,
        adapter_mode: Literal["auto", "native", "mock"] = "auto",
    ) -> str:
        model = StructuralProjectModel.model_validate_json(Path(model_json_path).read_text(encoding="utf-8"))
        val = validate_structural_model(model)
        if not val.is_valid:
            return json.dumps({"success": False, "validation": val.model_dump()}, ensure_ascii=False)
        adapter = resolve_revit_adapter(adapter_mode)
        rid = run_id or f"run_{uuid.uuid4().hex[:10]}"
        res = adapter.apply_batch(model, run_id=rid, atomic=atomic)
        return json.dumps(res, ensure_ascii=False)

    @mcp.tool()
    def tool_revit_rollback_run(run_id: str, adapter_mode: Literal["auto", "native", "mock"] = "auto") -> str:
        adapter = resolve_revit_adapter(adapter_mode)
        return json.dumps(adapter.rollback_run(run_id), ensure_ascii=False)

    @mcp.tool()
    def tool_verify_cad_bim_consistency(
        model_json_path: str,
        adapter_mode: Literal["auto", "native", "mock"] = "auto",
    ) -> str:
        model = StructuralProjectModel.model_validate_json(Path(model_json_path).read_text(encoding="utf-8"))
        adapter = resolve_revit_adapter(adapter_mode)
        inspected = adapter.inspect_model()
        report = verify_cad_bim_consistency(model, inspected, modeling_errors=[])
        return report.model_dump_json(indent=2)

    @mcp.tool()
    def tool_revit_save_document(
        output_rvt_path: str,
        overwrite: bool = True,
        adapter_mode: Literal["auto", "native", "mock"] = "auto",
    ) -> str:
        adapter = resolve_revit_adapter(adapter_mode)
        return json.dumps(adapter.save_document(output_rvt_path, overwrite=overwrite), ensure_ascii=False)

    @mcp.tool()
    def tool_revit_new_document(
        output_rvt_path: str,
        template_path: str | None = None,
        overwrite: bool = True,
        adapter_mode: Literal["auto", "native", "mock"] = "auto",
    ) -> str:
        adapter = resolve_revit_adapter(adapter_mode)
        return json.dumps(
            adapter.new_document(output_rvt_path, template_path=template_path, overwrite=overwrite),
            ensure_ascii=False,
        )

    @mcp.tool()
    def tool_revit_activate_3d_view(adapter_mode: Literal["auto", "native", "mock"] = "auto") -> str:
        adapter = resolve_revit_adapter(adapter_mode)
        return json.dumps(adapter.activate_3d_view(), ensure_ascii=False)

    @mcp.tool()
    def tool_cross_check_sheets(model_a_json_path: str, model_b_json_path: str, coord_tol_mm: float = 50.0) -> str:
        ma = StructuralProjectModel.model_validate_json(Path(model_a_json_path).read_text(encoding="utf-8"))
        mb = StructuralProjectModel.model_validate_json(Path(model_b_json_path).read_text(encoding="utf-8"))
        rep = cross_check_structural_models(ma, mb, coord_tol_mm=coord_tol_mm)
        return rep.model_dump_json(indent=2)

    @mcp.tool()
    def tool_revit_export_ifc(
        output_ifc_path: str,
        ifc_version: str = "IFC4",
        overwrite: bool = True,
        adapter_mode: Literal["auto", "native", "mock"] = "auto",
    ) -> str:
        adapter = resolve_revit_adapter(adapter_mode)
        return json.dumps(
            adapter.export_ifc(output_ifc_path, ifc_version=ifc_version, overwrite=overwrite),
            ensure_ascii=False,
        )

    @mcp.tool()
    def tool_verify_ifc_model(ifc_path: str, model_json_path: str) -> str:
        from bim_ai_studio.ifc.verifier import verify_ifc_against_model

        model = StructuralProjectModel.model_validate_json(Path(model_json_path).read_text(encoding="utf-8"))
        rep = verify_ifc_against_model(ifc_path, model)
        return rep.model_dump_json(indent=2)

    return mcp


def main() -> None:
    mcp = create_mcp_server()
    mcp.run()


if __name__ == "__main__":
    main()
