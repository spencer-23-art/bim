from __future__ import annotations

from typing import Any

import httpx

from bim_ai_studio.schema.models import StructuralProjectModel


class NativeRevitBridgeAdapter:
    """HTTP JSON-RPC client for C# BimAiStudio.RevitEngine running inside Revit 2026/2027."""

    mode_name = "native_revit_bridge"

    def __init__(self, base_url: str = "http://127.0.0.1:48890", timeout_sec: float = 120.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_sec = timeout_sec
        self._client = httpx.Client(trust_env=False, timeout=self.timeout_sec)

    def health(self) -> dict[str, Any]:
        resp = self._client.get(f"{self.base_url}/health", timeout=5.0)
        resp.raise_for_status()
        return resp.json()

    def apply_batch(
        self,
        model: StructuralProjectModel,
        *,
        run_id: str,
        atomic: bool = False,
    ) -> dict[str, Any]:
        safe_model = model.confirmed_only_copy()
        payload = {
            "project_id": safe_model.project_id,
            "run_id": run_id,
            "atomic": atomic,
            "levels": [lvl.model_dump() for lvl in safe_model.levels],
            "grids": [g.model_dump() for g in safe_model.grids],
            "columns": [c.model_dump() for c in safe_model.columns],
            "beams": [b.model_dump() for b in safe_model.beams],
            "walls": [w.model_dump() for w in safe_model.walls],
            "slabs": [s.model_dump() for s in safe_model.slabs],
            "foundations": [f.model_dump() for f in safe_model.foundations],
            "stairs": [st.model_dump() for st in safe_model.stairs],
            "railings": [rl.model_dump() for rl in safe_model.railings],
            "equipments": [eq.model_dump() for eq in safe_model.equipments],
        }
        resp = self._client.post(f"{self.base_url}/apply_batch", json=payload)
        resp.raise_for_status()
        return resp.json()

    def delete_elements(self, business_ids: list[str]) -> dict[str, Any]:
        resp = self._client.post(
            f"{self.base_url}/delete_elements",
            json={"business_ids": business_ids},
        )
        resp.raise_for_status()
        return resp.json()

    def rollback_run(self, run_id: str) -> dict[str, Any]:
        resp = self._client.post(
            f"{self.base_url}/rollback_run",
            json={"run_id": run_id},
        )
        resp.raise_for_status()
        return resp.json()

    def inspect_model(self) -> dict[str, Any]:
        resp = self._client.get(f"{self.base_url}/inspect_model")
        resp.raise_for_status()
        return resp.json()

    def save_document(self, file_path: str, *, overwrite: bool = True) -> dict[str, Any]:
        resp = self._client.post(
            f"{self.base_url}/save_document",
            json={"file_path": file_path, "overwrite": overwrite},
        )
        resp.raise_for_status()
        return resp.json()

    def new_document(
        self,
        output_rvt_path: str,
        *,
        template_path: str | None = None,
        overwrite: bool = True,
    ) -> dict[str, Any]:
        resp = self._client.post(
            f"{self.base_url}/new_document",
            json={
                "template_path": template_path,
                "output_rvt_path": output_rvt_path,
                "overwrite": overwrite,
            },
        )
        resp.raise_for_status()
        return resp.json()

    def open_document(self, file_path: str) -> dict[str, Any]:
        resp = self._client.post(
            f"{self.base_url}/open_document",
            json={"file_path": file_path},
        )
        resp.raise_for_status()
        return resp.json()

    def link_coordination_model(
        self,
        file_path: str,
        *,
        hide_categories: list[str] | None = None,
        hide_category_prefixes: list[str] | None = None,
        offset_mm: list[float] | None = None,
        rotation_deg: float = 0.0,
        preserve_colors: bool = True,
    ) -> dict[str, Any]:
        resp = self._client.post(
            f"{self.base_url}/link_coordination_model",
            json={
                "file_path": file_path,
                "hide_categories": hide_categories or [],
                "hide_category_prefixes": hide_category_prefixes or [],
                "offset_mm": offset_mm,
                "rotation_deg": rotation_deg,
                "preserve_colors": preserve_colors,
            },
        )
        resp.raise_for_status()
        return resp.json()

    def inspect_coordination_models(self) -> dict[str, Any]:
        resp = self._client.get(f"{self.base_url}/inspect_coordination_models")
        resp.raise_for_status()
        return resp.json()

    def activate_3d_view(self) -> dict[str, Any]:
        resp = self._client.post(f"{self.base_url}/activate_3d_view", json={})
        resp.raise_for_status()
        return resp.json()

    def export_ifc(
        self,
        output_ifc_path: str,
        *,
        ifc_version: str = "IFC4",
        overwrite: bool = True,
    ) -> dict[str, Any]:
        resp = self._client.post(
            f"{self.base_url}/export_ifc",
            json={
                "output_ifc_path": output_ifc_path,
                "ifc_version": ifc_version,
                "overwrite": overwrite,
            },
        )
        resp.raise_for_status()
        return resp.json()
