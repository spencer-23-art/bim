from __future__ import annotations

from typing import Any, Literal, Protocol

from bim_ai_studio.config import StudioConfig
from bim_ai_studio.schema.models import StructuralProjectModel


class RevitAdapter(Protocol):
    mode_name: str

    def health(self) -> dict[str, Any]:
        ...

    def apply_batch(
        self,
        model: StructuralProjectModel,
        *,
        run_id: str,
        atomic: bool = False,
    ) -> dict[str, Any]:
        ...

    def delete_elements(self, business_ids: list[str]) -> dict[str, Any]:
        ...

    def rollback_run(self, run_id: str) -> dict[str, Any]:
        ...

    def inspect_model(self) -> dict[str, Any]:
        ...

    def save_document(self, file_path: str, *, overwrite: bool = True) -> dict[str, Any]:
        ...

    def new_document(
        self,
        output_rvt_path: str,
        *,
        template_path: str | None = None,
        overwrite: bool = True,
    ) -> dict[str, Any]:
        ...

    def activate_3d_view(self) -> dict[str, Any]:
        ...

    def export_ifc(
        self,
        output_ifc_path: str,
        *,
        ifc_version: str = "IFC4",
        overwrite: bool = True,
    ) -> dict[str, Any]:
        ...


def resolve_revit_adapter(
    mode: Literal["auto", "native", "mock"] = "auto",
    *,
    config: StudioConfig | None = None,
    mock_instance: RevitAdapter | None = None,
) -> RevitAdapter:
    from .mock_adapter import MockRevitAdapter
    from .native_bridge import NativeRevitBridgeAdapter

    cfg = config or StudioConfig()
    if mode == "mock":
        return mock_instance or MockRevitAdapter()

    native = NativeRevitBridgeAdapter(base_url=cfg.revit_bridge_url)
    if mode == "native":
        return native

    # Auto mode: use native Revit bridge when reachable, otherwise fall back cleanly to deterministic mock
    try:
        info = native.health()
        if info.get("status") == "ok":
            return native
    except Exception:
        pass
    return mock_instance or MockRevitAdapter()
