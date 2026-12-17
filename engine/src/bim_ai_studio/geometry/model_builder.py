from __future__ import annotations

from pathlib import Path
from typing import Any

from bim_ai_studio.ai.semantic_recognizer import SemanticProvider, run_semantic_review
from bim_ai_studio.cad.dxf_parser import ParsedDxfDocument, parse_dxf
from bim_ai_studio.cad.sheet_splitter import SheetSlice, split_sheets
from bim_ai_studio.geometry.beam_detector import detect_beams
from bim_ai_studio.geometry.column_detector import detect_columns
from bim_ai_studio.geometry.foundation_detector import detect_foundations
from bim_ai_studio.geometry.grid_detector import detect_grids
from bim_ai_studio.geometry.level_extractor import build_confirmed_levels
from bim_ai_studio.geometry.slab_detector import build_slabs_from_spec
from bim_ai_studio.geometry.wall_detector import detect_walls
from bim_ai_studio.schema.models import StructuralProjectModel


def select_sheet(
    sheets: list[SheetSlice],
    *,
    sheet_id: str | None = None,
    title_keyword: str | None = None,
) -> SheetSlice:
    if not sheets:
        raise ValueError("No sheets found in DXF document.")
    if sheet_id:
        for s in sheets:
            if s.metadata.sheet_id.lower() == sheet_id.lower():
                return s
        raise ValueError(f"Sheet ID '{sheet_id}' not found. Available: {[s.metadata.sheet_id for s in sheets]}")
    if title_keyword:
        for s in sheets:
            if title_keyword in s.metadata.title or title_keyword in s.metadata.drawing_no:
                return s
        for s in sheets:
            if any(title_keyword in ct for ct in s.metadata.candidate_titles):
                return s
        raise ValueError(f"No sheet matching keyword '{title_keyword}'.")
    # Default: pick first beam_plan or foundation_beam_plan or largest entity count
    for pref in ("beam_plan", "foundation_beam_plan", "column_plan"):
        for s in sheets:
            if s.metadata.sheet_type == pref:
                return s
    return max(sheets, key=lambda s: s.metadata.entity_count)


def extract_structural_project_model(
    dxf_path: str | Path,
    levels_spec: dict[str, Any],
    *,
    project_id: str,
    model_version: str = "v1",
    source_dwg: str = "",
    sheet_id: str | None = None,
    title_keyword: str | None = None,
    semantic_provider: SemanticProvider | None = None,
    review_dir: Path | None = None,
    parsed_doc: ParsedDxfDocument | None = None,
    include_walls: bool = False,
    include_foundations: bool = False,
) -> StructuralProjectModel:
    """Build a complete standardized StructuralProjectModel from DXF + confirmed levels."""
    doc = parsed_doc or parse_dxf(dxf_path)
    sheets = split_sheets(doc)
    chosen = select_sheet(sheets, sheet_id=sheet_id, title_keyword=title_keyword)

    levels, defaults, lvl_failures = build_confirmed_levels(
        levels_spec,
        project_id=project_id,
        source_file=str(dxf_path),
        sheet=chosen,
    )
    grids, origin_offset, grid_failures = detect_grids(
        chosen,
        project_id=project_id,
        source_file=str(dxf_path),
    )
    columns, col_unconfirmed, col_failures = detect_columns(
        chosen,
        project_id=project_id,
        source_file=str(dxf_path),
        origin_offset=origin_offset,
        grids=grids,
        default_base_level=defaults.get("column_base_level"),
        default_top_level=defaults.get("column_top_level"),
        schedule_sections=defaults.get("schedule_sections"),
    )
    ref_lvl_name = defaults.get("beam_reference_level")
    ref_lvl_elev = next((l.elevation_mm for l in levels if l.name == ref_lvl_name), None)
    beams, beam_unconfirmed, beam_failures, topo_stats = detect_beams(
        chosen,
        project_id=project_id,
        source_file=str(dxf_path),
        origin_offset=origin_offset,
        columns=columns,
        default_reference_level=ref_lvl_name,
        reference_level_elevation_mm=ref_lvl_elev,
        schedule_sections=defaults.get("schedule_sections"),
    )

    extra_unconfirmed = []
    extra_failures = []
    walls = []
    if include_walls or levels_spec.get("include_walls"):
        walls, w_unc, w_fail = detect_walls(
            chosen,
            project_id=project_id,
            source_file=str(dxf_path),
            origin_offset=origin_offset,
            default_base_level=levels_spec.get("wall_base_level") or defaults.get("column_base_level"),
            default_top_level=levels_spec.get("wall_top_level") or defaults.get("beam_reference_level"),
            default_wall_thickness_mm=levels_spec.get("default_wall_thickness_mm"),
        )
        extra_unconfirmed.extend(w_unc)
        extra_failures.extend(w_fail)

    slabs = []
    if levels_spec.get("slabs"):
        slabs, s_unc, s_fail = build_slabs_from_spec(
            levels_spec["slabs"],
            project_id=project_id,
            source_file=str(dxf_path),
            sheet_id=chosen.metadata.sheet_id,
            sheet_title=chosen.metadata.title,
            grids=grids,
        )
        extra_unconfirmed.extend(s_unc)
        extra_failures.extend(s_fail)

    foundations = []
    if include_foundations or levels_spec.get("include_foundations"):
        f_lvl = levels_spec.get("foundation_level") or defaults.get("column_base_level")
        f_elev = next((l.elevation_mm for l in levels if l.name == f_lvl), None)
        foundations, f_unc, f_fail = detect_foundations(
            chosen,
            project_id=project_id,
            source_file=str(dxf_path),
            origin_offset=origin_offset,
            columns=columns,
            default_level_name=f_lvl,
            default_level_elev_mm=f_elev,
            foundation_schedule=levels_spec.get("foundation_schedule"),
        )
        extra_unconfirmed.extend(f_unc)
        extra_failures.extend(f_fail)

    model = StructuralProjectModel(
        project_id=project_id,
        model_version=model_version,
        source_dwg=source_dwg,
        source_dxf=str(Path(dxf_path).resolve()),
        selected_sheet=chosen.metadata,
        cad_origin_offset_mm=origin_offset,
        levels=levels,
        grids=grids,
        columns=columns,
        beams=beams,
        walls=walls,
        slabs=slabs,
        foundations=foundations,
        unconfirmed_items=col_unconfirmed + beam_unconfirmed + extra_unconfirmed,
        recognition_failures=lvl_failures + grid_failures + col_failures + beam_failures + extra_failures,
        metadata={
            "beam_topology": topo_stats,
            "cad_detected_elevations_mm": defaults.get("cad_detected_elevations_mm", []),
        },
    )

    reviewed_model, _ = run_semantic_review(
        model,
        provider=semantic_provider,
        review_dir=review_dir,
    )
    return reviewed_model
