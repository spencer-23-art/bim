from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bim_ai_studio.cad.sheet_splitter import SheetSlice
from bim_ai_studio.rules.cn_structural import parse_elevation_text
from bim_ai_studio.schema.models import (
    LevelElement,
    RecognitionFailure,
    SourceRef,
    make_business_id,
)


def load_levels_file(levels_path: str | Path) -> dict[str, Any]:
    path = Path(levels_path).resolve()
    with path.open("r", encoding="utf-8") as fp:
        return json.load(fp)


def build_confirmed_levels(
    levels_spec: dict[str, Any],
    *,
    project_id: str,
    source_file: str,
    sheet: SheetSlice | None = None,
) -> tuple[list[LevelElement], dict[str, Any], list[RecognitionFailure]]:
    """Build confirmed LevelElements from explicit elevation input and cross-check CAD annotations."""
    raw_levels = levels_spec.get("levels", [])
    failures: list[RecognitionFailure] = []
    levels: list[LevelElement] = []

    cad_elevs_mm: set[float] = set()
    if sheet is not None:
        for t in sheet.texts:
            val = parse_elevation_text(t.text)
            if val is not None:
                cad_elevs_mm.add(val)

    for idx, item in enumerate(raw_levels, 1):
        name = str(item["name"]).strip()
        elev_mm = float(item["elevation_mm"])
        confirmed = bool(item.get("confirmed", True))
        bid = make_business_id(project_id, "level", f"{name}:{int(round(elev_mm))}")
        src = SourceRef(
            file=source_file,
            sheet_id=sheet.metadata.sheet_id if sheet else "",
            sheet_title=sheet.metadata.title if sheet else "",
            raw_text=f"{name} ({elev_mm / 1000.0:+.3f}m)",
            method="explicit_level_input",
            confidence=1.0 if confirmed else 0.0,
            confirmation_status="confirmed" if confirmed else "unconfirmed",
        )
        levels.append(LevelElement(business_id=bid, name=name, elevation_mm=elev_mm, source=src))

    if not levels:
        failures.append(
            RecognitionFailure(
                failure_id="missing_explicit_levels",
                stage="level_extraction",
                element_kind="level",
                message="No explicit elevation definitions were provided; levels cannot be inferred blindly.",
            )
        )

    defaults = {
        "column_base_level": levels_spec.get("column_base_level"),
        "column_top_level": levels_spec.get("column_top_level"),
        "beam_reference_level": levels_spec.get("beam_reference_level"),
        "schedule_sections": levels_spec.get("schedule_sections", {}),
        "cad_detected_elevations_mm": sorted(cad_elevs_mm),
    }
    return levels, defaults, failures
