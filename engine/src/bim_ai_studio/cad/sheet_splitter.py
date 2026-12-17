from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Literal

from bim_ai_studio.cad.dxf_parser import (
    AxisBubbleEntity,
    CircleEntity,
    DxfLineEntity,
    DxfPolyEntity,
    DxfTextEntity,
    FrameCandidate,
    ParsedDxfDocument,
)
from bim_ai_studio.schema.models import BoundingBox2D, SheetMetadata


@dataclass(slots=True)
class SheetSlice:
    metadata: SheetMetadata
    lines: list[DxfLineEntity] = field(default_factory=list)
    polylines: list[DxfPolyEntity] = field(default_factory=list)
    circles: list[CircleEntity] = field(default_factory=list)
    texts: list[DxfTextEntity] = field(default_factory=list)
    axis_bubbles: list[AxisBubbleEntity] = field(default_factory=list)


def _bbox_iou(a: BoundingBox2D, b: BoundingBox2D) -> float:
    ix0 = max(a.min_x, b.min_x)
    iy0 = max(a.min_y, b.min_y)
    ix1 = min(a.max_x, b.max_x)
    iy1 = min(a.max_y, b.max_y)
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    union = a.width * a.height + b.width * b.height - inter
    return inter / union if union > 0 else 0.0


def _dedupe_frames(frames: list[FrameCandidate]) -> list[FrameCandidate]:
    """Merge overlapping duplicate titleblock frames (e.g. A0+0.5E图框 & yct-* at identical coords)."""
    kept: list[FrameCandidate] = []
    for cand in frames:
        merged = False
        for existing in kept:
            if _bbox_iou(existing.bbox, cand.bbox) > 0.85:
                # Prefer descriptive block name (non-yct or with explicit scale hint)
                if cand.scale_hint and not existing.scale_hint:
                    existing.scale_hint = cand.scale_hint
                if existing.block_name.startswith("yct-") and not cand.block_name.startswith("yct-"):
                    existing.block_name = cand.block_name
                merged = True
                break
        if not merged:
            kept.append(cand)
    kept.sort(key=lambda f: (-round(f.bbox.min_y, -3), f.bbox.min_x))
    return kept


def classify_sheet_type(
    title: str,
    texts: list[DxfTextEntity],
) -> Literal[
    "beam_plan",
    "foundation_beam_plan",
    "column_plan",
    "foundation_plan",
    "steel_frame_plan",
    "general_notes",
    "detail",
    "unknown",
]:
    joined = f"{title} " + " ".join(t.text for t in texts[:60])
    if "总说明" in title or "设计说明" in title:
        return "general_notes"
    if "基础梁" in title or ("挡墙" in title and "梁" in title):
        return "foundation_beam_plan"
    if "梁" in title and ("平面" in title or "配筋" in title or "模板" in title):
        return "beam_plan"
    if "柱" in title and ("平面" in title or "配筋" in title or "布置" in title):
        return "column_plan"
    if "基础" in title and "平面" in title:
        return "foundation_plan"
    if any(k in title for k in ("钢平台", "刚架", "檩条", "支撑", "框架平面")):
        return "steel_frame_plan"
    if "详图" in title or "节点" in title or "材料表" in title:
        return "detail"
    if re.search(r"(W?KL|L\d+)\(\d+\)", joined):
        return "beam_plan"
    return "unknown"


def _extract_sheet_title_and_no(
    texts: list[DxfTextEntity],
    bbox: BoundingBox2D,
) -> tuple[str, list[str], str, str]:
    title = ""
    drawing_no = ""
    scale = ""

    title_cands: list[tuple[float, str]] = []
    for t in texts:
        txt = t.text.strip()
        if not txt:
            continue
        if not drawing_no and re.match(r"^[A-Z]{1,4}\d{4,}[A-Z0-9-]*-\d{1,3}$", txt):
            drawing_no = txt
        if not scale and re.match(r"^1\s*:\s*\d{1,4}$", txt):
            scale = txt.replace(" ", "")
        if len(txt) <= 40 and re.search(r"(平面布置图|配筋平面图|梁配筋|平面图|模板图|设计说明|总说明|详图)", txt):
            # Prefer bottom-right titleblock and main plan titles over sub-detail callouts
            in_titleblock = t.x > bbox.min_x + bbox.width * 0.70 and t.y < bbox.min_y + bbox.height * 0.20
            is_plan = bool(re.search(r"(平面布置图|配筋平面图|梁配筋|设计说明|总说明)", txt))
            is_subdetail = "包角" in txt or "节点" in txt or ("详图" in txt and not is_plan)
            score = t.height + (1500.0 if in_titleblock else 0.0) + (800.0 if is_plan else 0.0) - (400.0 if is_subdetail else 0.0)
            if "图" in txt or "说明" in txt:
                if len(txt) >= 4:
                    title_cands.append((score, txt))

    ordered: list[str] = []
    if title_cands:
        title_cands.sort(key=lambda item: -item[0])
        for _, cand in title_cands:
            if cand not in ordered:
                ordered.append(cand)
        title = ordered[0]
    return title, ordered[:10], drawing_no, scale


def _in_bbox(x: float, y: float, bbox: BoundingBox2D, margin: float = 200.0) -> bool:
    return (bbox.min_x - margin) <= x <= (bbox.max_x + margin) and (bbox.min_y - margin) <= y <= (bbox.max_y + margin)


def split_sheets(parsed: ParsedDxfDocument) -> list[SheetSlice]:
    """Split a multi-sheet DXF modelspace into deduplicated per-sheet slices."""
    frames = _dedupe_frames(parsed.frames)

    if not frames:
        # Single-sheet fallback when drawing has no explicit titleblock INSERT
        xs = [l.x1 for l in parsed.lines] + [l.x2 for l in parsed.lines] + [p[0] for pl in parsed.polylines for p in pl.points]
        ys = [l.y1 for l in parsed.lines] + [l.y2 for l in parsed.lines] + [p[1] for pl in parsed.polylines for p in pl.points]
        bbox = BoundingBox2D(
            min_x=min(xs) if xs else 0.0,
            min_y=min(ys) if ys else 0.0,
            max_x=max(xs) if xs else 10000.0,
            max_y=max(ys) if ys else 10000.0,
        )
        title, cand_titles, dno, scale = _extract_sheet_title_and_no(parsed.texts, bbox)
        stype = classify_sheet_type(title, parsed.texts)
        meta = SheetMetadata(
            sheet_id="S01",
            frame_block="AUTO_BBOX",
            drawing_no=dno,
            title=title or "Untitled Sheet",
            candidate_titles=cand_titles,
            scale=scale,
            sheet_type=stype,
            bbox=bbox,
            entity_count=len(parsed.lines) + len(parsed.polylines) + len(parsed.texts),
        )
        return [
            SheetSlice(
                metadata=meta,
                lines=list(parsed.lines),
                polylines=list(parsed.polylines),
                circles=list(parsed.circles),
                texts=list(parsed.texts),
                axis_bubbles=list(parsed.axis_bubbles),
            )
        ]

    slices: list[SheetSlice] = []
    for idx, frame in enumerate(frames, 1):
        bbox = frame.bbox
        s_lines = [ln for ln in parsed.lines if _in_bbox(*ln.center, bbox)]
        s_polys = [pl for pl in parsed.polylines if _in_bbox(*pl.center, bbox)]
        s_circs = [c for c in parsed.circles if _in_bbox(c.cx, c.cy, bbox)]
        s_texts = [t for t in parsed.texts if _in_bbox(t.x, t.y, bbox)]
        s_bubbles = [b for b in parsed.axis_bubbles if _in_bbox(b.x, b.y, bbox)]
        title, cand_titles, dno, scale = _extract_sheet_title_and_no(s_texts, bbox)
        stype = classify_sheet_type(title, s_texts)
        meta = SheetMetadata(
            sheet_id=f"S{idx:02d}",
            frame_block=frame.block_name,
            drawing_no=dno,
            title=title or f"Sheet {idx:02d}",
            candidate_titles=cand_titles,
            scale=scale or frame.scale_hint,
            sheet_type=stype,
            bbox=bbox,
            entity_count=len(s_lines) + len(s_polys) + len(s_circs) + len(s_texts),
        )
        slices.append(
            SheetSlice(
                metadata=meta,
                lines=s_lines,
                polylines=s_polys,
                circles=s_circs,
                texts=s_texts,
                axis_bubbles=s_bubbles,
            )
        )
    return slices
