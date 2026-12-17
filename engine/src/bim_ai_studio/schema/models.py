from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slug_token(value: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "_", value.strip())
    return cleaned.strip("_") or "item"


def make_business_id(project_id: str, kind: str, canonical_key: str) -> str:
    """Generate a deterministic, human-readable + collision-safe business ID."""
    digest = hashlib.sha256(f"{project_id}|{kind}|{canonical_key}".encode("utf-8")).hexdigest()[:12]
    prefix = {
        "level": "lvl",
        "grid": "grd",
        "column": "col",
        "beam": "bm",
        "wall": "wal",
        "slab": "slb",
        "foundation": "fnd",
        "equipment": "eqp",
    }.get(kind, kind[:4])
    return f"{prefix}_{_slug_token(project_id)[:16]}_{digest}"


def compute_payload_hash(payload: dict[str, Any]) -> str:
    """Compute canonical SHA-256 prefix for idempotent duplicate-execution protection."""
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


class Point2D(BaseModel):
    x_mm: float
    y_mm: float


class Point3D(BaseModel):
    x_mm: float
    y_mm: float
    z_mm: float = 0.0


class Point3D(BaseModel):
    x_mm: float
    y_mm: float
    z_mm: float = 0.0


class BoundingBox2D(BaseModel):
    min_x: float
    min_y: float
    max_x: float
    max_y: float

    @property
    def width(self) -> float:
        return max(0.0, self.max_x - self.min_x)

    @property
    def height(self) -> float:
        return max(0.0, self.max_y - self.min_y)

    @property
    def center(self) -> Point2D:
        return Point2D(x_mm=(self.min_x + self.max_x) / 2.0, y_mm=(self.min_y + self.max_y) / 2.0)


class SourceRef(BaseModel):
    file: str
    sheet_id: str = ""
    sheet_title: str = ""
    dxf_handles: list[str] = Field(default_factory=list)
    layer: str = ""
    raw_text: str = ""
    method: str = "deterministic"
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    confirmation_status: Literal["confirmed", "unconfirmed", "rejected"] = "confirmed"


class SectionSpec(BaseModel):
    shape: Literal[
        "rectangular",
        "circular",
        "h_steel",
        "pipe_steel",
        "angle_steel",
        "double_angle_steel",
        "channel_steel",
        "double_channel_steel",
        "unknown",
    ]
    width_mm: float | None = None
    depth_mm: float | None = None
    diameter_mm: float | None = None
    web_thickness_mm: float | None = None
    flange_thickness_mm: float | None = None
    raw_text: str = ""

    @property
    def is_dimensioned(self) -> bool:
        if self.shape == "rectangular":
            return (self.width_mm or 0.0) > 0.0 and (self.depth_mm or 0.0) > 0.0
        if self.shape in ("circular", "pipe_steel"):
            return (self.diameter_mm or 0.0) > 0.0
        if self.shape == "h_steel":
            return (
                (self.width_mm or 0.0) > 0.0
                and (self.depth_mm or 0.0) > 0.0
                and (self.web_thickness_mm or 0.0) > 0.0
                and (self.flange_thickness_mm or 0.0) > 0.0
            )
        if self.shape in ("angle_steel", "double_angle_steel", "channel_steel", "double_channel_steel"):
            return (self.width_mm or 0.0) > 0.0 and (self.depth_mm or 0.0) > 0.0
        return False

    @property
    def type_suffix(self) -> str:
        if self.shape == "rectangular" and self.is_dimensioned:
            return f"{int(round(self.width_mm or 0))}x{int(round(self.depth_mm or 0))}"
        if self.shape == "circular" and self.is_dimensioned:
            return f"D{int(round(self.diameter_mm or 0))}"
        if self.shape == "pipe_steel" and self.is_dimensioned:
            return f"P{int(round(self.diameter_mm or 0))}x{int(round(self.web_thickness_mm or 5))}"
        if self.shape == "angle_steel" and self.is_dimensioned:
            return f"L{int(round(self.depth_mm or 0))}x{int(round(self.width_mm or 0))}x{int(round(self.web_thickness_mm or 6))}"
        if self.shape == "double_angle_steel" and self.is_dimensioned:
            return f"2L{int(round(self.depth_mm or 0))}x{int(round(self.width_mm or 0))}x{int(round(self.web_thickness_mm or 8))}"
        if self.shape == "channel_steel" and self.is_dimensioned:
            return f"C{int(round(self.depth_mm or 0))}x{int(round(self.width_mm or 0))}x{int(round(self.web_thickness_mm or 3))}"
        if self.shape == "double_channel_steel" and self.is_dimensioned:
            return f"2C{int(round(self.depth_mm or 0))}x{int(round(self.width_mm or 0))}x{int(round(self.web_thickness_mm or 3))}"
        if self.shape == "h_steel" and self.is_dimensioned:
            return (
                f"H{int(round(self.depth_mm or 0))}x{int(round(self.width_mm or 0))}"
                f"x{int(round(self.web_thickness_mm or 0))}x{int(round(self.flange_thickness_mm or 0))}"
            )
        return "UNKNOWN"


class RevitElementMapping(BaseModel):
    revit_element_id: str | None = None
    revit_unique_id: str | None = None
    family_name: str | None = None
    type_name: str | None = None
    sync_status: Literal["pending", "created", "updated", "skipped", "deleted", "failed"] = "pending"
    last_run_id: str | None = None


class LevelElement(BaseModel):
    business_id: str
    name: str
    elevation_mm: float
    source: SourceRef
    payload_hash: str = ""
    revit_mapping: RevitElementMapping = Field(default_factory=RevitElementMapping)

    @model_validator(mode="after")
    def _ensure_hash(self) -> "LevelElement":
        if not self.payload_hash:
            self.payload_hash = compute_payload_hash(
                {"name": self.name, "elevation_mm": round(self.elevation_mm, 3)}
            )
        return self


class GridElement(BaseModel):
    business_id: str
    name: str
    orientation: Literal["vertical", "horizontal", "angled"]
    start_mm: Point2D
    end_mm: Point2D
    source: SourceRef
    payload_hash: str = ""
    revit_mapping: RevitElementMapping = Field(default_factory=RevitElementMapping)

    @model_validator(mode="after")
    def _ensure_hash(self) -> "GridElement":
        if not self.payload_hash:
            self.payload_hash = compute_payload_hash(
                {
                    "name": self.name,
                    "start": [round(self.start_mm.x_mm, 2), round(self.start_mm.y_mm, 2)],
                    "end": [round(self.end_mm.x_mm, 2), round(self.end_mm.y_mm, 2)],
                }
            )
        return self


class ColumnElement(BaseModel):
    business_id: str
    code: str
    center_mm: Point2D
    section: SectionSpec
    rotation_deg: float = 0.0
    base_level: str
    top_level: str
    base_offset_mm: float = 0.0
    top_offset_mm: float = 0.0
    material: str = "C30"
    grid_intersection: str = ""
    source: SourceRef
    payload_hash: str = ""
    revit_mapping: RevitElementMapping = Field(default_factory=RevitElementMapping)

    @model_validator(mode="after")
    def _ensure_hash(self) -> "ColumnElement":
        if not self.payload_hash:
            self.payload_hash = compute_payload_hash(
                {
                    "code": self.code,
                    "center": [round(self.center_mm.x_mm, 2), round(self.center_mm.y_mm, 2)],
                    "section": self.section.model_dump(exclude={"raw_text"}),
                    "rotation_deg": round(self.rotation_deg, 3),
                    "base_level": self.base_level,
                    "top_level": self.top_level,
                    "base_offset_mm": round(self.base_offset_mm, 2),
                    "top_offset_mm": round(self.top_offset_mm, 2),
                    "material": self.material,
                }
            )
        return self


class BeamElement(BaseModel):
    business_id: str
    code: str
    start_mm: Point2D
    end_mm: Point2D
    section: SectionSpec
    reference_level: str
    z_offset_mm: float = 0.0
    end_z_offset_mm: float | None = None
    span_index: int = 1
    span_count: int = 1
    material: str = "C30"
    start_support_id: str | None = None
    end_support_id: str | None = None
    source: SourceRef
    payload_hash: str = ""
    revit_mapping: RevitElementMapping = Field(default_factory=RevitElementMapping)

    @model_validator(mode="after")
    def _ensure_hash(self) -> "BeamElement":
        if not self.payload_hash:
            self.payload_hash = compute_payload_hash(
                {
                    "code": self.code,
                    "start": [round(self.start_mm.x_mm, 2), round(self.start_mm.y_mm, 2)],
                    "end": [round(self.end_mm.x_mm, 2), round(self.end_mm.y_mm, 2)],
                    "section": self.section.model_dump(exclude={"raw_text"}),
                    "reference_level": self.reference_level,
                    "z_offset_mm": round(self.z_offset_mm, 2),
                    "end_z_offset_mm": round(self.end_z_offset_mm, 2) if self.end_z_offset_mm is not None else None,
                    "material": self.material,
                }
            )
        return self


class WallOpening(BaseModel):
    code: str
    offset_from_start_mm: float
    width_mm: float
    sill_height_mm: float = 0.0
    height_mm: float


class WallElement(BaseModel):
    business_id: str
    code: str
    start_mm: Point2D
    end_mm: Point2D
    arc_mid_mm: Point2D | None = None
    thickness_mm: float
    base_level: str
    top_level: str
    base_offset_mm: float = 0.0
    top_offset_mm: float = 0.0
    end_top_offset_mm: float | None = None
    openings: list[WallOpening] = Field(default_factory=list)
    structural: bool = True
    material: str = "C30"
    source: SourceRef
    payload_hash: str = ""
    revit_mapping: RevitElementMapping = Field(default_factory=RevitElementMapping)

    @model_validator(mode="after")
    def _ensure_hash(self) -> "WallElement":
        if not self.payload_hash:
            self.payload_hash = compute_payload_hash(
                {
                    "code": self.code,
                    "start": [round(self.start_mm.x_mm, 2), round(self.start_mm.y_mm, 2)],
                    "end": [round(self.end_mm.x_mm, 2), round(self.end_mm.y_mm, 2)],
                    "arc_mid": [round(self.arc_mid_mm.x_mm, 2), round(self.arc_mid_mm.y_mm, 2)] if self.arc_mid_mm else None,
                    "thickness_mm": round(self.thickness_mm, 2),
                    "base_level": self.base_level,
                    "top_level": self.top_level,
                    "base_offset_mm": round(self.base_offset_mm, 2),
                    "top_offset_mm": round(self.top_offset_mm, 2),
                    "end_top_offset_mm": round(self.end_top_offset_mm, 2) if self.end_top_offset_mm is not None else None,
                    "openings": [
                        {
                            "code": o.code,
                            "offset": round(o.offset_from_start_mm, 2),
                            "w": round(o.width_mm, 2),
                            "sill": round(o.sill_height_mm, 2),
                            "h": round(o.height_mm, 2),
                        }
                        for o in self.openings
                    ],
                    "material": self.material,
                }
            )
        return self


class SlabElement(BaseModel):
    business_id: str
    code: str
    boundary_mm: list[Point2D]
    opening_loops_mm: list[list[Point2D]] = Field(default_factory=list)
    thickness_mm: float
    reference_level: str
    z_offset_mm: float = 0.0
    slope_start_mm: Point2D | None = None
    slope_end_mm: Point2D | None = None
    slope_ratio: float | None = None
    conical_slope_drop_mm: float | None = None
    material: str = "C30"
    source: SourceRef
    payload_hash: str = ""
    revit_mapping: RevitElementMapping = Field(default_factory=RevitElementMapping)

    @model_validator(mode="after")
    def _ensure_hash(self) -> "SlabElement":
        if not self.payload_hash:
            self.payload_hash = compute_payload_hash(
                {
                    "code": self.code,
                    "boundary": [[round(p.x_mm, 2), round(p.y_mm, 2)] for p in self.boundary_mm],
                    "opening_loops": [
                        [[round(p.x_mm, 2), round(p.y_mm, 2)] for p in loop]
                        for loop in self.opening_loops_mm
                    ],
                    "thickness_mm": round(self.thickness_mm, 2),
                    "reference_level": self.reference_level,
                    "z_offset_mm": round(self.z_offset_mm, 2),
                    "slope_start": [round(self.slope_start_mm.x_mm, 2), round(self.slope_start_mm.y_mm, 2)] if self.slope_start_mm else None,
                    "slope_end": [round(self.slope_end_mm.x_mm, 2), round(self.slope_end_mm.y_mm, 2)] if self.slope_end_mm else None,
                    "slope_ratio": round(self.slope_ratio, 6) if self.slope_ratio is not None else None,
                    "conical_slope_drop_mm": round(self.conical_slope_drop_mm, 2) if self.conical_slope_drop_mm is not None else None,
                    "material": self.material,
                }
            )
        return self


class FoundationElement(BaseModel):
    business_id: str
    code: str
    center_mm: Point2D
    width_mm: float
    length_mm: float
    thickness_mm: float
    level_name: str
    elevation_offset_mm: float = 0.0
    rotation_deg: float = 0.0
    material: str = "C30"
    column_code: str = ""
    source: SourceRef
    payload_hash: str = ""
    revit_mapping: RevitElementMapping = Field(default_factory=RevitElementMapping)

    @model_validator(mode="after")
    def _ensure_hash(self) -> "FoundationElement":
        if not self.payload_hash:
            self.payload_hash = compute_payload_hash(
                {
                    "code": self.code,
                    "center": [round(self.center_mm.x_mm, 2), round(self.center_mm.y_mm, 2)],
                    "width_mm": round(self.width_mm, 2),
                    "length_mm": round(self.length_mm, 2),
                    "thickness_mm": round(self.thickness_mm, 2),
                    "level_name": self.level_name,
                    "elevation_offset_mm": round(self.elevation_offset_mm, 2),
                    "rotation_deg": round(self.rotation_deg, 2),
                }
            )
        return self


class StairFlightElement(BaseModel):
    business_id: str
    code: str
    start_mm: Point2D
    end_mm: Point2D
    width_mm: float = 1100.0
    base_level: str
    base_offset_mm: float = 0.0
    rise_mm: float
    step_count: int = 10
    waist_thickness_mm: float = 150.0
    material: str = "STAIR_C30"
    source: SourceRef
    payload_hash: str = ""
    revit_mapping: RevitElementMapping = Field(default_factory=RevitElementMapping)

    @model_validator(mode="after")
    def _ensure_hash(self) -> "StairFlightElement":
        if not self.payload_hash:
            self.payload_hash = compute_payload_hash(
                {
                    "code": self.code,
                    "start": [round(self.start_mm.x_mm, 2), round(self.start_mm.y_mm, 2)],
                    "end": [round(self.end_mm.x_mm, 2), round(self.end_mm.y_mm, 2)],
                    "width_mm": round(self.width_mm, 2),
                    "base_level": self.base_level,
                    "base_offset_mm": round(self.base_offset_mm, 2),
                    "rise_mm": round(self.rise_mm, 2),
                    "step_count": int(self.step_count),
                    "waist_thickness_mm": round(self.waist_thickness_mm, 2),
                    "material": self.material,
                }
            )
        return self


class RailingElement(BaseModel):
    business_id: str
    code: str
    points_3d_mm: list[Point3D]
    height_mm: float = 1100.0
    material: str = "RAILING_STEEL"
    source: SourceRef
    payload_hash: str = ""
    revit_mapping: RevitElementMapping = Field(default_factory=RevitElementMapping)

    @model_validator(mode="after")
    def _ensure_hash(self) -> "RailingElement":
        if not self.payload_hash:
            self.payload_hash = compute_payload_hash(
                {
                    "code": self.code,
                    "points_3d": [[round(p.x_mm, 2), round(p.y_mm, 2), round(p.z_mm, 2)] for p in self.points_3d_mm],
                    "height_mm": round(self.height_mm, 2),
                    "material": self.material,
                }
            )
        return self


class EquipmentPrimitive(BaseModel):
    shape: Literal["box", "cylinder", "frustum", "rect_frustum", "dome", "prism_extrusion", "pipe_sweep"]
    part_role: str = "body"
    material: str = ""
    center_mm: Point3D | None = None
    size_x_mm: float | None = None
    size_y_mm: float | None = None
    size_z_mm: float | None = None
    top_size_x_mm: float | None = None
    top_size_y_mm: float | None = None
    yaw_deg: float = 0.0
    pitch_deg: float = 0.0
    start_mm: Point3D | None = None
    end_mm: Point3D | None = None
    radius_mm: float | None = None
    radius_end_mm: float | None = None
    height_mm: float | None = None
    axis_z: float = 1.0
    base_points_mm: list[Point2D] = Field(default_factory=list)
    z_bottom_mm: float | None = None
    z_top_mm: float | None = None
    path_points_mm: list[Point3D] = Field(default_factory=list)
    bend_radius_mm: float | None = None


class EquipmentBrepPart(BaseModel):
    step_path: str
    material: str = ""
    part_role: str = "body"
    origin_mm: Point3D | None = None
    yaw_deg: float = 0.0
    mirror_x: bool = False


class EquipmentNozzle(BaseModel):
    tag: str
    dn_mm: float
    position_mm: Point3D
    direction: tuple[float, float, float]
    length_mm: float = 180.0
    connected_pipe: str = ""


class EquipmentElement(BaseModel):
    business_id: str
    code: str
    name: str
    equipment_type: str
    zone: Literal["pit", "plant", "tower", "reused_frame"]
    spec: str = ""
    material: str = "EQUIP_SS304"
    anchor_mm: Point3D
    primitives: list[EquipmentPrimitive] = Field(default_factory=list)
    nozzles: list[EquipmentNozzle] = Field(default_factory=list)
    brep_parts: list[EquipmentBrepPart] = Field(default_factory=list)
    keep_nozzles: bool = False
    preview_glb: str = ""
    preview_transform: dict[str, Any] | None = None
    source: SourceRef
    payload_hash: str = ""
    revit_mapping: RevitElementMapping = Field(default_factory=RevitElementMapping)

    @model_validator(mode="after")
    def _ensure_hash(self) -> "EquipmentElement":
        if not self.payload_hash:
            payload = {
                "code": self.code,
                "name": self.name,
                "equipment_type": self.equipment_type,
                "material": self.material,
                "anchor_mm": [
                    round(self.anchor_mm.x_mm, 2),
                    round(self.anchor_mm.y_mm, 2),
                    round(self.anchor_mm.z_mm, 2),
                ],
                "primitives": [p.model_dump() for p in self.primitives],
                "nozzles": [n.model_dump() for n in self.nozzles],
            }
            if self.brep_parts:
                payload["brep_parts"] = [b.model_dump() for b in self.brep_parts]
                if self.keep_nozzles:
                    payload["keep_nozzles"] = True
            self.payload_hash = compute_payload_hash(payload)
        return self


class SheetMetadata(BaseModel):
    sheet_id: str
    frame_block: str
    drawing_no: str = ""
    title: str = ""
    candidate_titles: list[str] = Field(default_factory=list)
    scale: str = ""
    sheet_type: Literal[
        "beam_plan",
        "foundation_beam_plan",
        "column_plan",
        "foundation_plan",
        "steel_frame_plan",
        "general_notes",
        "detail",
        "unknown",
    ] = "unknown"
    bbox: BoundingBox2D
    entity_count: int = 0


class UnconfirmedItem(BaseModel):
    business_id: str
    element_kind: Literal["level", "grid", "column", "beam", "wall", "slab", "foundation"]
    code: str = ""
    reason: str
    missing_fields: list[str] = Field(default_factory=list)
    geometry_hint: dict[str, Any] = Field(default_factory=dict)
    source: SourceRef


class RecognitionFailure(BaseModel):
    failure_id: str
    stage: str
    element_kind: str
    message: str
    dxf_handles: list[str] = Field(default_factory=list)
    raw_text: str = ""
    location_mm: Point2D | None = None


class ModelingError(BaseModel):
    business_id: str
    element_kind: str
    error_code: str
    message: str
    fatal: bool = False


class ValidationIssue(BaseModel):
    severity: Literal["error", "warning"]
    code: str
    business_id: str | None = None
    element_kind: str | None = None
    message: str


class ValidationReport(BaseModel):
    is_valid: bool
    confirmed_counts: dict[str, int]
    blocked_unconfirmed_counts: dict[str, int]
    errors: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[ValidationIssue] = Field(default_factory=list)


class ConsistencyIssue(BaseModel):
    severity: Literal["error", "warning"]
    business_id: str
    element_kind: str
    code: str
    metric: str
    expected: Any = None
    actual: Any = None
    delta_mm: float | None = None
    message: str


class ConsistencyReport(BaseModel):
    passed: bool
    checked_at: str = Field(default_factory=utc_now_iso)
    expected_counts: dict[str, int]
    actual_counts: dict[str, int]
    matched_counts: dict[str, int]
    max_coord_delta_mm: float = 0.0
    max_dim_delta_mm: float = 0.0
    issues: list[ConsistencyIssue] = Field(default_factory=list)
    recognition_failures: list[RecognitionFailure] = Field(default_factory=list)
    modeling_errors: list[ModelingError] = Field(default_factory=list)


class CrossSheetDiscrepancy(BaseModel):
    severity: Literal["error", "warning", "info"]
    category: Literal["grid_mismatch", "column_missing", "column_shift", "section_mismatch", "level_mismatch"]
    code: str
    message: str
    delta_mm: float | None = None
    sheet_a_ref: str = ""
    sheet_b_ref: str = ""


class CrossSheetReport(BaseModel):
    passed: bool
    checked_at: str = Field(default_factory=utc_now_iso)
    sheet_a_title: str
    sheet_b_title: str
    grid_alignment_summary: dict[str, Any] = Field(default_factory=dict)
    matched_columns: int = 0
    max_column_shift_mm: float = 0.0
    discrepancies: list[CrossSheetDiscrepancy] = Field(default_factory=list)


class StructuralProjectModel(BaseModel):
    schema_version: str = "1.0.0"
    project_id: str
    model_version: str = "v1"
    created_at: str = Field(default_factory=utc_now_iso)
    source_dwg: str = ""
    source_dxf: str = ""
    selected_sheet: SheetMetadata | None = None
    cad_origin_offset_mm: Point2D = Field(default_factory=lambda: Point2D(x_mm=0.0, y_mm=0.0))
    levels: list[LevelElement] = Field(default_factory=list)
    grids: list[GridElement] = Field(default_factory=list)
    columns: list[ColumnElement] = Field(default_factory=list)
    beams: list[BeamElement] = Field(default_factory=list)
    walls: list[WallElement] = Field(default_factory=list)
    slabs: list[SlabElement] = Field(default_factory=list)
    foundations: list[FoundationElement] = Field(default_factory=list)
    stairs: list[StairFlightElement] = Field(default_factory=list)
    railings: list[RailingElement] = Field(default_factory=list)
    equipments: list[EquipmentElement] = Field(default_factory=list)
    unconfirmed_items: list[UnconfirmedItem] = Field(default_factory=list)
    recognition_failures: list[RecognitionFailure] = Field(default_factory=list)
    modeling_errors: list[ModelingError] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    def confirmed_only_copy(self) -> "StructuralProjectModel":
        """Return a model containing only elements explicitly confirmed for Revit submission."""
        return self.model_copy(
            update={
                "levels": [e for e in self.levels if e.source.confirmation_status == "confirmed"],
                "grids": [e for e in self.grids if e.source.confirmation_status == "confirmed"],
                "columns": [e for e in self.columns if e.source.confirmation_status == "confirmed"],
                "beams": [e for e in self.beams if e.source.confirmation_status == "confirmed"],
                "walls": [e for e in self.walls if e.source.confirmation_status == "confirmed"],
                "slabs": [e for e in self.slabs if e.source.confirmation_status == "confirmed"],
                "foundations": [e for e in self.foundations if e.source.confirmation_status == "confirmed"],
                "stairs": [e for e in self.stairs if e.source.confirmation_status == "confirmed"],
                "railings": [e for e in self.railings if e.source.confirmation_status == "confirmed"],
                "equipments": [e for e in self.equipments if e.source.confirmation_status == "confirmed"],
            }
        )
