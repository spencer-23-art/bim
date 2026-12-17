from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Iterator

import ezdxf

from bim_ai_studio.cad.text_normalize import normalize_cad_text
from bim_ai_studio.rules.cn_structural import load_structural_rules
from bim_ai_studio.schema.models import BoundingBox2D


@dataclass(slots=True)
class DxfLineEntity:
    handle: str
    layer: str
    x1: float
    y1: float
    x2: float
    y2: float
    linetype: str = ""
    block_path: str = ""

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) / 2.0, (self.y1 + self.y2) / 2.0)


@dataclass(slots=True)
class DxfPolyEntity:
    handle: str
    layer: str
    points: list[tuple[float, float]]
    closed: bool
    block_path: str = ""

    @property
    def center(self) -> tuple[float, float]:
        if not self.points:
            return (0.0, 0.0)
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        return ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        return (min(xs), min(ys), max(xs), max(ys))


@dataclass(slots=True)
class CircleEntity:
    handle: str
    layer: str
    cx: float
    cy: float
    radius: float
    block_path: str = ""


@dataclass(slots=True)
class DxfTextEntity:
    handle: str
    layer: str
    x: float
    y: float
    text: str
    height: float
    rotation_deg: float = 0.0
    block_path: str = ""


@dataclass(slots=True)
class AxisBubbleEntity:
    handle: str
    block_name: str
    layer: str
    x: float
    y: float
    label: str


@dataclass(slots=True)
class FrameCandidate:
    handle: str
    block_name: str
    layer: str
    bbox: BoundingBox2D
    scale_hint: str = ""


@dataclass(slots=True)
class ParsedDxfDocument:
    file_path: str
    dxf_version: str
    encoding: str
    insunits: int
    frames: list[FrameCandidate] = field(default_factory=list)
    lines: list[DxfLineEntity] = field(default_factory=list)
    polylines: list[DxfPolyEntity] = field(default_factory=list)
    circles: list[CircleEntity] = field(default_factory=list)
    texts: list[DxfTextEntity] = field(default_factory=list)
    axis_bubbles: list[AxisBubbleEntity] = field(default_factory=list)
    layer_counts: dict[str, int] = field(default_factory=dict)


def _is_frame_block(name: str, prefixes: list[str]) -> bool:
    if name in ("*Model_Space", "*Paper_Space"):
        return False
    if "图框" in name or "图签" in name:
        return True
    for p in prefixes:
        if name.startswith(p) and ("-" in name or "图" in name or name == p):
            return True
    return False


def _compute_insert_bbox(doc: ezdxf.document.Drawing, insert_ent) -> BoundingBox2D | None:
    blk = doc.blocks.get(insert_ent.dxf.name)
    if blk is None:
        return None
    xs: list[float] = []
    ys: list[float] = []
    # Transform block geometry points safely via virtual_entities (top-level only for frame border)
    try:
        for ve in insert_ent.virtual_entities():
            vt = ve.dxftype()
            if vt == "LINE":
                xs.extend([float(ve.dxf.start.x), float(ve.dxf.end.x)])
                ys.extend([float(ve.dxf.start.y), float(ve.dxf.end.y)])
            elif vt == "LWPOLYLINE":
                for p in ve.get_points():
                    xs.append(float(p[0]))
                    ys.append(float(p[1]))
    except Exception:
        return None
    if not xs:
        return None
    return BoundingBox2D(min_x=min(xs), min_y=min(ys), max_x=max(xs), max_y=max(ys))


def _walk_entities(
    entity,
    *,
    frame_prefixes: list[str],
    axis_bubble_blocks: set[str],
    max_depth: int = 5,
    depth: int = 0,
    block_path: str = "",
) -> Iterator[tuple[object, str]]:
    t = entity.dxftype()
    if t == "INSERT":
        bn = entity.dxf.name
        if _is_frame_block(bn, frame_prefixes):
            return
        if bn in axis_bubble_blocks:
            return
        if depth >= max_depth:
            return
        sub_path = f"{block_path}/{bn}" if block_path else bn
        try:
            for ve in entity.virtual_entities():
                yield from _walk_entities(
                    ve,
                    frame_prefixes=frame_prefixes,
                    axis_bubble_blocks=axis_bubble_blocks,
                    max_depth=max_depth,
                    depth=depth + 1,
                    block_path=sub_path,
                )
        except Exception:
            return
    else:
        yield entity, block_path


def parse_dxf(dxf_path: str | Path, *, max_block_depth: int = 5) -> ParsedDxfDocument:
    """Parse a DXF file into normalized WCS entities with recursive block expansion."""
    path = Path(dxf_path).resolve()
    doc = ezdxf.readfile(str(path))
    msp = doc.modelspace()
    rules = load_structural_rules()
    frame_prefixes: list[str] = rules["layer_conventions"]["frame_block_prefixes"]
    axis_bubble_blocks = set(rules["layer_conventions"]["axis_bubble_blocks"])

    parsed = ParsedDxfDocument(
        file_path=str(path),
        dxf_version=str(doc.dxfversion),
        encoding=str(doc.encoding or "utf-8"),
        insunits=int(doc.header.get("$INSUNITS", 0) or 0),
    )

    for ent in msp:
        etype = ent.dxftype()
        if etype == "INSERT":
            bn = ent.dxf.name
            if _is_frame_block(bn, frame_prefixes):
                bbox = _compute_insert_bbox(doc, ent)
                if bbox and bbox.width >= 5000.0 and bbox.height >= 4000.0:
                    m = re.match(r"yct-\d+-\d+-\d+-\d+-(\d+)", bn)
                    scale_hint = f"1:{m.group(1)}" if m else ""
                    parsed.frames.append(
                        FrameCandidate(
                            handle=str(ent.dxf.handle),
                            block_name=bn,
                            layer=str(ent.dxf.layer),
                            bbox=bbox,
                            scale_hint=scale_hint,
                        )
                    )
                continue

            if bn in axis_bubble_blocks or "axno" in bn.lower():
                attrs = [normalize_cad_text(a.dxf.text) for a in getattr(ent, "attribs", [])]
                label = next((a for a in attrs if a), "")
                if label:
                    parsed.axis_bubbles.append(
                        AxisBubbleEntity(
                            handle=str(ent.dxf.handle),
                            block_name=bn,
                            layer=str(ent.dxf.layer),
                            x=float(ent.dxf.insert.x),
                            y=float(ent.dxf.insert.y),
                            label=label,
                        )
                    )
                continue

        # Expand non-frame blocks recursively BEFORE spatial filtering so large base-map blocks
        # (like `yichutu` whose insertion point lies outside the sheet bbox) are never dropped.
        for ve, bpath in _walk_entities(
            ent,
            frame_prefixes=frame_prefixes,
            axis_bubble_blocks=axis_bubble_blocks,
            max_depth=max_block_depth,
        ):
            vt = ve.dxftype()
            layer = str(ve.dxf.layer)
            parsed.layer_counts[layer] = parsed.layer_counts.get(layer, 0) + 1
            handle = str(getattr(ve.dxf, "handle", getattr(ent.dxf, "handle", "")))

            if vt == "LINE":
                s, e = ve.dxf.start, ve.dxf.end
                parsed.lines.append(
                    DxfLineEntity(
                        handle=handle,
                        layer=layer,
                        x1=float(s.x),
                        y1=float(s.y),
                        x2=float(e.x),
                        y2=float(e.y),
                        linetype=str(getattr(ve.dxf, "linetype", "")),
                        block_path=bpath,
                    )
                )
            elif vt == "LWPOLYLINE":
                pts = [(float(p[0]), float(p[1])) for p in ve.get_points()]
                if len(pts) >= 2:
                    parsed.polylines.append(
                        DxfPolyEntity(
                            handle=handle,
                            layer=layer,
                            points=pts,
                            closed=bool(ve.closed),
                            block_path=bpath,
                        )
                    )
            elif vt == "POLYLINE":
                try:
                    pts = [(float(v.dxf.location.x), float(v.dxf.location.y)) for v in ve.vertices]
                    if len(pts) >= 2:
                        parsed.polylines.append(
                            DxfPolyEntity(
                                handle=handle,
                                layer=layer,
                                points=pts,
                                closed=bool(ve.is_closed),
                                block_path=bpath,
                            )
                        )
                except Exception:
                    pass
            elif vt == "CIRCLE":
                c = ve.dxf.center
                parsed.circles.append(
                    CircleEntity(
                        handle=handle,
                        layer=layer,
                        cx=float(c.x),
                        cy=float(c.y),
                        radius=float(ve.dxf.radius),
                        block_path=bpath,
                    )
                )
            elif vt == "TEXT":
                txt = normalize_cad_text(ve.dxf.text)
                if txt:
                    parsed.texts.append(
                        DxfTextEntity(
                            handle=handle,
                            layer=layer,
                            x=float(ve.dxf.insert.x),
                            y=float(ve.dxf.insert.y),
                            text=txt,
                            height=float(getattr(ve.dxf, "height", 0.0) or 0.0),
                            rotation_deg=float(getattr(ve.dxf, "rotation", 0.0) or 0.0),
                            block_path=bpath,
                        )
                    )
            elif vt == "MTEXT":
                try:
                    raw = ve.plain_text()
                except Exception:
                    raw = ve.text
                txt = normalize_cad_text(raw)
                if txt:
                    parsed.texts.append(
                        DxfTextEntity(
                            handle=handle,
                            layer=layer,
                            x=float(ve.dxf.insert.x),
                            y=float(ve.dxf.insert.y),
                            text=txt,
                            height=float(getattr(ve.dxf, "char_height", 0.0) or 0.0),
                            rotation_deg=0.0,
                            block_path=bpath,
                        )
                    )

    return parsed
