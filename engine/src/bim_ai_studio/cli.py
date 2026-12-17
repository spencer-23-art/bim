from __future__ import annotations

import argparse
import json
from pathlib import Path

from bim_ai_studio.cad.converter import convert_dwg_to_dxf
from bim_ai_studio.cad.dxf_parser import parse_dxf
from bim_ai_studio.cad.sheet_splitter import split_sheets
from bim_ai_studio.pipeline.phase1_runner import run_phase1_pipeline


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bim-ai", description="BIM AI Studio CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_conv = sub.add_parser("convert", help="Convert DWG to DXF via AutoCAD Core Console")
    p_conv.add_argument("dwg", help="Input DWG path")
    p_conv.add_argument("-o", "--output", default=None, help="Output DXF path")

    p_sheets = sub.add_parser("list-sheets", help="List detected sheets in a DXF file")
    p_sheets.add_argument("dxf", help="Input DXF path")

    p_run = sub.add_parser("run-phase1", help="Run complete Phase 1 CAD -> BIM pipeline")
    p_run.add_argument("cad", help="Input DWG or DXF file")
    p_run.add_argument("--levels", required=True, help="Explicit elevation JSON file")
    p_run.add_argument("--project-id", required=True, help="Project identifier")
    p_run.add_argument("--output-dir", required=True, help="Output directory")
    p_run.add_argument("--sheet-id", default=None, help="Target sheet ID (e.g. S07)")
    p_run.add_argument("--title", default=None, help="Target sheet title substring")
    p_run.add_argument("--adapter", choices=["auto", "native", "mock"], default="auto")

    p_ifc = sub.add_parser("export-ifc", help="Export structural model JSON to IFC4 and verify")
    p_ifc.add_argument("model_json", help="Input *.structural.json path")
    p_ifc.add_argument("-o", "--output", required=True, help="Output .ifc file path")

    p_srv = sub.add_parser("serve", help="Start BIM AI Studio web workbench (FastAPI + Vue 3 + Three.js)")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8088)

    args = parser.parse_args(argv)
    if args.command == "convert":
        res = convert_dwg_to_dxf(args.dwg, args.output)
        print(json.dumps(res.__dict__, ensure_ascii=False, indent=2))
        return 0 if res.success else 1

    if args.command == "list-sheets":
        parsed = parse_dxf(args.dxf)
        sheets = split_sheets(parsed)
        print(json.dumps([s.metadata.model_dump() for s in sheets], ensure_ascii=False, indent=2))
        return 0

    if args.command == "run-phase1":
        res = run_phase1_pipeline(
            args.cad,
            args.levels,
            project_id=args.project_id,
            output_dir=args.output_dir,
            sheet_id=args.sheet_id,
            title_keyword=args.title,
            adapter_mode=args.adapter,
        )
        print(
            json.dumps(
                {
                    "run_id": res.run_id,
                    "adapter": res.adapter_mode,
                    "confirmed_counts": res.validation.confirmed_counts,
                    "blocked_unconfirmed": res.validation.blocked_unconfirmed_counts,
                    "consistency_passed": res.consistency.passed,
                    "output_dir": str(res.output_dir),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if res.consistency.passed else 2

    if args.command == "export-ifc":
        from bim_ai_studio.ifc.exporter import export_structural_model_to_ifc4
        from bim_ai_studio.ifc.verifier import verify_ifc_against_model
        from bim_ai_studio.schema.models import StructuralProjectModel

        model = StructuralProjectModel.model_validate_json(Path(args.model_json).read_text(encoding="utf-8"))
        exp = export_structural_model_to_ifc4(model, args.output)
        rep = verify_ifc_against_model(args.output, model)
        print(json.dumps({"export": exp, "verification": rep.model_dump()}, ensure_ascii=False, indent=2))
        return 0 if rep.passed else 2

    if args.command == "serve":
        import uvicorn
        from bim_ai_studio.web.app import create_app

        uvicorn.run(create_app(), host=args.host, port=args.port)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
