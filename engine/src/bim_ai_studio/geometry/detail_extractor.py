from __future__ import annotations

from pathlib import Path
import re
from typing import Any

import ezdxf

from bim_ai_studio.cad.sheet_splitter import SheetSlice


_DJJ_TAG_RE = re.compile(r"\b(DJ[a-zA-Z]?\d+)\b", re.I)


def extract_footing_schedule_from_dxf(
    dxf_path: str | Path,
    sheets: list[SheetSlice],
) -> dict[str, dict[str, Any]]:
    """Deterministically extract pad-footing step heights from CAD detail sections (e.g. S08/S09/S10).

    Inspects raw DXF modelspace vertical DIMENSION entities (with dimstyle dimlfac applied)
    in the 1-1 cross-section zone (-25000 < dy < -4000, |dx| < 8000) below each DJj tag on
    foundation detail sheets.
    """
    detail_sheets = [s for s in sheets if "基础详图" in s.metadata.title]
    if not detail_sheets:
        return {}

    edoc = ezdxf.readfile(str(dxf_path))
    msp = edoc.modelspace()
    v_dims: list[tuple[float, float, float]] = []
    for ent in msp:
        if ent.dxftype() != "DIMENSION":
            continue
        try:
            p = ent.dxf.text_midpoint if ent.dxf.hasattr("text_midpoint") else ent.dxf.defpoint
            p2 = ent.dxf.defpoint2
            p3 = ent.dxf.defpoint3
            if abs(float(p2.x) - float(p3.x)) >= 50.0:
                continue
            raw_dy = abs(float(p2.y) - float(p3.y))
            if raw_dy <= 10.0:
                continue
            ds = edoc.dimstyles.get(ent.dxf.dimstyle)
            lf = float(ds.dxf.dimlfac) if ds is not None and ds.dxf.hasattr("dimlfac") else 1.0
            val_mm = round(raw_dy * lf, 2)
            if 20.0 <= val_mm <= 5000.0:
                v_dims.append((float(p.x), float(p.y), val_mm))
        except Exception:
            continue

    if not v_dims:
        return {}

    schedule: dict[str, dict[str, Any]] = {}
    for sh in detail_sheets:
        for txt in sh.texts:
            m = _DJJ_TAG_RE.search(txt.text.strip())
            if not m:
                continue
            code = m.group(1)
            tx, ty = float(txt.x), float(txt.y)
            candidates = [
                (px, py, val)
                for px, py, val in v_dims
                if abs(px - tx) < 8000.0 and -25000.0 < (py - ty) < -4000.0
            ]
            if not candidates:
                continue

            # Cluster vertical dimensions by X coordinate (tolerance 50mm)
            candidates.sort(key=lambda item: item[0])
            clusters: list[list[tuple[float, float, float]]] = []
            for item in candidates:
                if not clusters or abs(item[0] - clusters[-1][0][0]) > 50.0:
                    clusters.append([item])
                else:
                    clusters[-1].append(item)

            # Pick leftmost cluster containing >= 2 concrete step dimensions in [200, 1500] mm
            for cluster in clusters:
                ordered = sorted(cluster, key=lambda item: item[1])
                step_vals = [val for _, _, val in ordered if 200.0 <= val <= 1500.0]
                if len(step_vals) < 2:
                    continue
                blinding_mm = 0.0
                if ordered and ordered[0][2] in (100.0, 150.0):
                    blinding_mm = ordered[0][2]
                thickness_mm = round(sum(step_vals), 2)
                schedule[code] = {
                    "thickness_mm": thickness_mm,
                    "steps_mm": step_vals,
                    "blinding_mm": blinding_mm,
                    "source_sheet": sh.metadata.sheet_id,
                }
                break

    return schedule
