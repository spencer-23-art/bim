from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from bim_ai_studio.config import StudioConfig
from bim_ai_studio.revit_client.native_bridge import NativeRevitBridgeAdapter


class ExportIfcBody(BaseModel):
    output_ifc_path: str
    ifc_version: str = "IFC4"


def _latest_file(folder: Path, pattern: str) -> Path | None:
    files = sorted(folder.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None


def _read_json(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def create_app(config: StudioConfig | None = None) -> FastAPI:
    """Create the BIM AI Studio FastAPI workbench backend."""
    cfg = config or StudioConfig()
    app = FastAPI(title="BIM AI Studio Workbench", version="0.3.0")
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    static_index = Path(__file__).resolve().parent / "static" / "index.html"

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        if not static_index.exists():
            raise HTTPException(status_code=404, detail="Workbench UI not found.")
        return HTMLResponse(static_index.read_text(encoding="utf-8"))

    @app.get("/api/projects")
    def list_projects() -> list[dict[str, Any]]:
        if not cfg.output_dir.exists():
            return []
        items: list[dict[str, Any]] = []
        for sub in sorted(cfg.output_dir.iterdir()):
            if not sub.is_dir():
                continue
            model_file = _latest_file(sub, "*.structural.json")
            summary_file = sub / "live_summary.json"
            if model_file is None and not summary_file.exists():
                continue
            model_data = _read_json(model_file) or {}
            summary_data = _read_json(summary_file) or {}
            cons_data = _read_json(_latest_file(sub, "*.consistency.json")) or {}
            cross_file = _latest_file(sub, "cross_sheet_*.json")
            ifc_report_file = _latest_file(sub, "*.ifc_report.json")
            items.append(
                {
                    "key": sub.name,
                    "project_id": model_data.get("project_id", sub.name),
                    "title": (model_data.get("selected_sheet") or {}).get("title") or sub.name,
                    "drawing_no": (model_data.get("selected_sheet") or {}).get("drawing_no", ""),
                    "rvt_files": [p.name for p in sorted(sub.glob("*.rvt"))],
                    "ifc_files": [p.name for p in sorted(sub.glob("*.ifc"))],
                    "has_cross_sheet": cross_file is not None,
                    "has_ifc_report": ifc_report_file is not None,
                    "confirmed_counts": summary_data.get("confirmed_counts")
                    or cons_data.get("expected_counts")
                    or {},
                    "blocked_unconfirmed": summary_data.get("blocked_unconfirmed") or {},
                    "consistency_passed": cons_data.get("passed", summary_data.get("consistency_passed")),
                }
            )
        return items

    @app.get("/api/projects/{key}/model")
    def get_project_model(key: str) -> dict[str, Any]:
        folder = (cfg.output_dir / key).resolve()
        if not folder.is_dir() or folder.parent != cfg.output_dir.resolve():
            raise HTTPException(status_code=404, detail=f"Project '{key}' not found.")
        model_file = _latest_file(folder, "*.structural.json")
        data = _read_json(model_file)
        if data is None:
            raise HTTPException(status_code=404, detail=f"No structural.json found in '{key}'.")
        return data

    @app.get("/api/projects/{key}/summary")
    def get_project_summary(key: str) -> dict[str, Any]:
        folder = (cfg.output_dir / key).resolve()
        if not folder.is_dir() or folder.parent != cfg.output_dir.resolve():
            raise HTTPException(status_code=404, detail=f"Project '{key}' not found.")
        return {
            "key": key,
            "live_summary": _read_json(folder / "live_summary.json"),
            "consistency": _read_json(_latest_file(folder, "*.consistency.json")),
            "cross_sheet": _read_json(_latest_file(folder, "cross_sheet_*.json")),
            "ifc_report": _read_json(_latest_file(folder, "*.ifc_report.json")),
        }

    @app.get("/api/projects/{key}/nwd_piping_meta")
    def get_nwd_piping_meta(key: str) -> dict[str, Any]:
        folder = (cfg.output_dir / key).resolve()
        if not folder.is_dir() or folder.parent != cfg.output_dir.resolve():
            raise HTTPException(status_code=404, detail=f"Project '{key}' not found.")
        data = _read_json(folder / "nwd_piping_meta.json")
        if data is None:
            return {"available": False, "batches": []}
        return data

    @app.get("/api/projects/{key}/nwd_piping_bin")
    def get_nwd_piping_bin(key: str) -> FileResponse:
        folder = (cfg.output_dir / key).resolve()
        if not folder.is_dir() or folder.parent != cfg.output_dir.resolve():
            raise HTTPException(status_code=404, detail=f"Project '{key}' not found.")
        bin_path = folder / "nwd_piping_mesh.bin"
        if not bin_path.exists():
            raise HTTPException(status_code=404, detail=f"No nwd_piping_mesh.bin in '{key}'.")
        return FileResponse(bin_path, media_type="application/octet-stream")

    @app.get("/api/projects/{key}/cadquery/{subpath:path}")
    def get_cadquery_asset(key: str, subpath: str) -> FileResponse:
        folder = (cfg.output_dir / key).resolve()
        if not folder.is_dir() or folder.parent != cfg.output_dir.resolve():
            raise HTTPException(status_code=404, detail=f"Project '{key}' not found.")
        cq_root = (folder / "cadquery_parts").resolve()
        asset = (cq_root / subpath).resolve()
        if not asset.is_relative_to(cq_root) or not asset.is_file():
            raise HTTPException(status_code=404, detail=f"CadQuery asset '{subpath}' not found.")
        media = "model/gltf-binary" if asset.suffix.lower() == ".glb" else "application/octet-stream"
        return FileResponse(asset, media_type=media)

    @app.get("/api/revit/health")
    def revit_health() -> dict[str, Any]:
        bridge = NativeRevitBridgeAdapter(base_url=cfg.revit_bridge_url)
        try:
            return bridge.health()
        except Exception as exc:
            return {"status": "offline", "error": str(exc)}

    @app.post("/api/revit/activate_3d_view")
    def revit_activate_3d_view() -> dict[str, Any]:
        bridge = NativeRevitBridgeAdapter(base_url=cfg.revit_bridge_url)
        try:
            return bridge.activate_3d_view()
        except Exception as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/api/revit/export_ifc")
    def revit_export_ifc(body: ExportIfcBody) -> dict[str, Any]:
        bridge = NativeRevitBridgeAdapter(base_url=cfg.revit_bridge_url)
        try:
            return bridge.export_ifc(body.output_ifc_path, ifc_version=body.ifc_version, overwrite=True)
        except Exception as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    return app
