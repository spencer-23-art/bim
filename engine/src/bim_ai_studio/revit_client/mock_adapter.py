from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any
import uuid

from bim_ai_studio.schema.models import StructuralProjectModel


class MockRevitAdapter:
    """Deterministic in-memory Revit engine simulator mirroring BimAiStudio.RevitEngine RPC behavior.

    Enforces idempotent payload_hash duplicate protection, in-place updates, run_id rollback,
    model inspection readback, and RVT snapshot persistence for offline/CI verification.
    """

    mode_name = "mock_revit_engine"

    def __init__(self, revit_version: str = "2027 (Mock)") -> None:
        self.revit_version = revit_version
        self.document_title = "MockStructuralProject"
        self.document_path = ""
        self._next_id = 100001
        self._elements: dict[str, dict[str, Any]] = {}
        self._last_model: StructuralProjectModel | None = None

    def _alloc_ids(self) -> tuple[str, str]:
        self._next_id += 1
        return str(self._next_id), str(uuid.uuid4())

    def health(self) -> dict[str, Any]:
        counts = {"levels": 0, "grids": 0, "columns": 0, "beams": 0, "walls": 0, "slabs": 0, "foundations": 0, "stairs": 0, "railings": 0, "equipments": 0}
        for rec in self._elements.values():
            k = rec["element_kind"] + "s"
            if k in counts:
                counts[k] += 1
        return {
            "status": "ok",
            "revit_version": self.revit_version,
            "document_title": self.document_title,
            "document_path": self.document_path,
            "element_counts": counts,
        }

    def apply_batch(
        self,
        model: StructuralProjectModel,
        *,
        run_id: str,
        atomic: bool = False,
    ) -> dict[str, Any]:
        safe = model.confirmed_only_copy()
        self._last_model = safe
        snapshot = copy.deepcopy(self._elements) if atomic else None
        results: list[dict[str, Any]] = []
        warnings: list[str] = []

        level_names: set[str] = {
            rec["code"] for rec in self._elements.values() if rec["element_kind"] == "level"
        }

        for lvl in safe.levels:
            level_names.add(lvl.name)
            res = self._upsert_record(
                business_id=lvl.business_id,
                kind="level",
                code=lvl.name,
                payload_hash=lvl.payload_hash,
                run_id=run_id,
                data={"elevation_mm": lvl.elevation_mm},
            )
            results.append(res)

        for grd in safe.grids:
            res = self._upsert_record(
                business_id=grd.business_id,
                kind="grid",
                code=grd.name,
                payload_hash=grd.payload_hash,
                run_id=run_id,
                data={
                    "start_mm": grd.start_mm.model_dump(),
                    "end_mm": grd.end_mm.model_dump(),
                },
            )
            results.append(res)

        for col in safe.columns:
            if col.base_level not in level_names or col.top_level not in level_names:
                results.append(
                    {
                        "business_id": col.business_id,
                        "element_kind": "column",
                        "status": "failed",
                        "revit_element_id": None,
                        "revit_unique_id": None,
                        "payload_hash": col.payload_hash,
                        "message": f"Missing level {col.base_level} or {col.top_level}",
                    }
                )
                continue
            is_steel = col.section.shape == "h_steel"
            res = self._upsert_record(
                business_id=col.business_id,
                kind="column",
                code=col.code,
                payload_hash=col.payload_hash,
                run_id=run_id,
                data={
                    "center_mm": col.center_mm.model_dump(),
                    "width_mm": col.section.width_mm,
                    "depth_mm": col.section.depth_mm,
                    "family_name": "M_WWF-Welded Wide Flange-Column" if is_steel else "M_Concrete-Rectangular-Column",
                    "type_name": (
                        f"BimAI_Steel_Col_{col.section.type_suffix}"
                        if is_steel
                        else f"BimAI_RC_Col_{col.section.type_suffix}"
                    ),
                },
            )
            results.append(res)

        for bm in safe.beams:
            if bm.reference_level not in level_names:
                results.append(
                    {
                        "business_id": bm.business_id,
                        "element_kind": "beam",
                        "status": "failed",
                        "revit_element_id": None,
                        "revit_unique_id": None,
                        "payload_hash": bm.payload_hash,
                        "message": f"Missing reference level {bm.reference_level}",
                    }
                )
                continue
            res = self._upsert_record(
                business_id=bm.business_id,
                kind="beam",
                code=bm.code,
                payload_hash=bm.payload_hash,
                run_id=run_id,
                data={
                    "start_mm": bm.start_mm.model_dump(),
                    "end_mm": bm.end_mm.model_dump(),
                    "width_mm": bm.section.width_mm,
                    "depth_mm": bm.section.depth_mm,
                    "family_name": "M_Concrete-Rectangular Beam",
                    "type_name": f"BimAI_RC_Beam_{bm.section.type_suffix}",
                },
            )
            results.append(res)

        for wal in safe.walls:
            if wal.base_level not in level_names or wal.top_level not in level_names:
                results.append(
                    {
                        "business_id": wal.business_id,
                        "element_kind": "wall",
                        "status": "failed",
                        "revit_element_id": None,
                        "revit_unique_id": None,
                        "payload_hash": wal.payload_hash,
                        "message": f"Missing level {wal.base_level} or {wal.top_level}",
                    }
                )
                continue
            results.append(
                self._upsert_record(
                    business_id=wal.business_id,
                    kind="wall",
                    code=wal.code,
                    payload_hash=wal.payload_hash,
                    run_id=run_id,
                    data={
                        "start_mm": wal.start_mm.model_dump(),
                        "end_mm": wal.end_mm.model_dump(),
                        "thickness_mm": wal.thickness_mm,
                        "family_name": "Basic Wall",
                        "type_name": f"BimAI_RC_Wall_{int(round(wal.thickness_mm))}",
                    },
                )
            )

        for slb in safe.slabs:
            if slb.reference_level not in level_names:
                results.append(
                    {
                        "business_id": slb.business_id,
                        "element_kind": "slab",
                        "status": "failed",
                        "revit_element_id": None,
                        "revit_unique_id": None,
                        "payload_hash": slb.payload_hash,
                        "message": f"Missing reference level {slb.reference_level}",
                    }
                )
                continue
            results.append(
                self._upsert_record(
                    business_id=slb.business_id,
                    kind="slab",
                    code=slb.code,
                    payload_hash=slb.payload_hash,
                    run_id=run_id,
                    data={
                        "thickness_mm": slb.thickness_mm,
                        "family_name": "Floor",
                        "type_name": f"BimAI_RC_Slab_{int(round(slb.thickness_mm))}",
                    },
                )
            )

        for fnd in safe.foundations:
            if fnd.level_name not in level_names:
                results.append(
                    {
                        "business_id": fnd.business_id,
                        "element_kind": "foundation",
                        "status": "failed",
                        "revit_element_id": None,
                        "revit_unique_id": None,
                        "payload_hash": fnd.payload_hash,
                        "message": f"Missing level {fnd.level_name}",
                    }
                )
                continue
            results.append(
                self._upsert_record(
                    business_id=fnd.business_id,
                    kind="foundation",
                    code=fnd.code,
                    payload_hash=fnd.payload_hash,
                    run_id=run_id,
                    data={
                        "center_mm": fnd.center_mm.model_dump(),
                        "width_mm": fnd.width_mm,
                        "length_mm": fnd.length_mm,
                        "thickness_mm": fnd.thickness_mm,
                        "family_name": "M_Footing-Rectangular",
                        "type_name": f"BimAI_RC_Footing_{int(round(fnd.width_mm))}x{int(round(fnd.length_mm))}x{int(round(fnd.thickness_mm))}",
                    },
                )
            )

        for st in safe.stairs:
            if st.base_level not in level_names:
                results.append({"business_id": st.business_id, "element_kind": "stair", "status": "failed", "revit_element_id": None, "revit_unique_id": None, "payload_hash": st.payload_hash, "message": f"Missing level {st.base_level}"})
                continue
            results.append(
                self._upsert_record(
                    business_id=st.business_id,
                    kind="stair",
                    code=st.code,
                    payload_hash=st.payload_hash,
                    run_id=run_id,
                    data={"rise_mm": st.rise_mm, "width_mm": st.width_mm, "step_count": st.step_count, "family_name": "DirectShape", "type_name": "BimAI_Stair"},
                )
            )

        for rl in safe.railings:
            results.append(
                self._upsert_record(
                    business_id=rl.business_id,
                    kind="railing",
                    code=rl.code,
                    payload_hash=rl.payload_hash,
                    run_id=run_id,
                    data={"height_mm": rl.height_mm, "family_name": "DirectShape", "type_name": "BimAI_Railing"},
                )
            )

        for eq in safe.equipments:
            results.append(
                self._upsert_record(
                    business_id=eq.business_id,
                    kind="equipment",
                    code=eq.code,
                    payload_hash=eq.payload_hash,
                    run_id=run_id,
                    data={
                        "center_mm": {"x_mm": eq.anchor_mm.x_mm, "y_mm": eq.anchor_mm.y_mm},
                        "family_name": "DirectShape",
                        "type_name": f"BimAI_Equip_{eq.equipment_type}",
                    },
                )
            )

        has_failure = any(r["status"] == "failed" for r in results)
        if atomic and has_failure and snapshot is not None:
            self._elements = snapshot
            return {
                "success": False,
                "run_id": run_id,
                "results": results,
                "warnings": warnings,
                "error": "Atomic batch rolled back due to element failures.",
            }

        return {
            "success": not has_failure,
            "run_id": run_id,
            "results": results,
            "warnings": warnings,
            "error": None,
        }

    def _upsert_record(
        self,
        *,
        business_id: str,
        kind: str,
        code: str,
        payload_hash: str,
        run_id: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        existing = self._elements.get(business_id)
        if existing is not None:
            if existing["payload_hash"] == payload_hash:
                return {
                    "business_id": business_id,
                    "element_kind": kind,
                    "status": "skipped",
                    "revit_element_id": existing["revit_element_id"],
                    "revit_unique_id": existing["revit_unique_id"],
                    "payload_hash": payload_hash,
                    "message": "",
                }
            existing.update(
                {
                    "code": code,
                    "payload_hash": payload_hash,
                    "last_run_id": run_id,
                    **data,
                }
            )
            return {
                "business_id": business_id,
                "element_kind": kind,
                "status": "updated",
                "revit_element_id": existing["revit_element_id"],
                "revit_unique_id": existing["revit_unique_id"],
                "payload_hash": payload_hash,
                "message": "",
            }

        eid, uid = self._alloc_ids()
        self._elements[business_id] = {
            "business_id": business_id,
            "element_kind": kind,
            "code": code,
            "revit_element_id": eid,
            "revit_unique_id": uid,
            "payload_hash": payload_hash,
            "last_run_id": run_id,
            **data,
        }
        return {
            "business_id": business_id,
            "element_kind": kind,
            "status": "created",
            "revit_element_id": eid,
            "revit_unique_id": uid,
            "payload_hash": payload_hash,
            "message": "",
        }

    def delete_elements(self, business_ids: list[str]) -> dict[str, Any]:
        deleted = []
        missing = []
        for bid in business_ids:
            if bid in self._elements:
                del self._elements[bid]
                deleted.append(bid)
            else:
                missing.append(bid)
        return {"deleted_count": len(deleted), "deleted_ids": deleted, "missing_ids": missing}

    def rollback_run(self, run_id: str) -> dict[str, Any]:
        targets = [bid for bid, rec in self._elements.items() if rec.get("last_run_id") == run_id]
        for bid in targets:
            del self._elements[bid]
        return {"run_id": run_id, "rolled_back_count": len(targets), "deleted_ids": targets}

    def inspect_model(self) -> dict[str, Any]:
        return {
            "document_title": self.document_title,
            "document_path": self.document_path,
            "elements": list(self._elements.values()),
        }

    def save_document(self, file_path: str, *, overwrite: bool = True) -> dict[str, Any]:
        target = Path(file_path).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        # Do not write fake .rvt binary claiming to be real Revit format; write explicit .mock.rvt.json sidecar
        snapshot_path = target.with_suffix(target.suffix + ".mock_snapshot.json")
        snapshot_path.write_text(
            json.dumps(self.inspect_model(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self.document_path = str(snapshot_path)
        return {
            "status": "success",
            "operation": "mock_save_snapshot",
            "file_path": str(snapshot_path),
            "note": "Saved via MockRevitAdapter; run with --adapter native against Revit 2027 to emit binary .rvt.",
        }

    def new_document(
        self,
        output_rvt_path: str,
        *,
        template_path: str | None = None,
        overwrite: bool = True,
    ) -> dict[str, Any]:
        self._elements.clear()
        self.document_title = Path(output_rvt_path).stem
        self.document_path = str(Path(output_rvt_path).resolve())
        return {
            "status": "success",
            "template_path": template_path or "MockTemplate.rte",
            "document_title": self.document_title,
            "document_path": self.document_path,
        }

    def activate_3d_view(self) -> dict[str, Any]:
        return {
            "status": "success",
            "active_view": "BIM_AI_3D",
            "detail_level": "Fine",
            "display_style": "ShadingWithEdges",
        }

    def export_ifc(
        self,
        output_ifc_path: str,
        *,
        ifc_version: str = "IFC4",
        overwrite: bool = True,
    ) -> dict[str, Any]:
        from bim_ai_studio.ifc.exporter import export_structural_model_to_ifc4

        model = self._last_model or StructuralProjectModel(
            project_id=self.document_title or "mock_project",
            source_dxf="mock.dxf",
        )
        return export_structural_model_to_ifc4(model, output_ifc_path)
