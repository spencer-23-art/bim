from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any, Literal, Protocol

import httpx
from pydantic import BaseModel, Field

from bim_ai_studio.ai.sheet_renderer import render_review_sheet_png
from bim_ai_studio.schema.models import (
    RecognitionFailure,
    StructuralProjectModel,
)


class SemanticAnnotationPatch(BaseModel):
    business_id: str
    corrected_code: str | None = None
    material: str | None = None
    notes: str = ""
    confirmation_status: Literal["confirmed", "unconfirmed", "rejected"] | None = None


class SemanticPatch(BaseModel):
    provider: str
    sheet_category_hint: str | None = None
    annotations: list[SemanticAnnotationPatch] = Field(default_factory=list)
    anomaly_notes: list[str] = Field(default_factory=list)
    review_packet_path: str | None = None
    review_image_path: str | None = None


class SemanticProvider(Protocol):
    def review(
        self,
        model: StructuralProjectModel,
        *,
        review_dir: Path | None = None,
    ) -> SemanticPatch:
        ...


class DeterministicRuleReviewProvider:
    """Offline/CI semantic reviewer: verifies naming consistency and flags unconfirmed items without inventing dimensions."""

    def review(
        self,
        model: StructuralProjectModel,
        *,
        review_dir: Path | None = None,
    ) -> SemanticPatch:
        anomalies: list[str] = []
        if model.unconfirmed_items:
            anomalies.append(
                f"{len(model.unconfirmed_items)} structural items lack confirmed section/level and remain blocked from Revit submission."
            )
        if not model.grids:
            anomalies.append("No structural grids detected in selected sheet.")
        if not model.columns and not model.beams:
            anomalies.append("No structural columns or beams detected in selected sheet.")

        img_path: str | None = None
        if review_dir is not None:
            png = render_review_sheet_png(model, review_dir / f"{model.project_id}_review.png")
            img_path = str(png)

        return SemanticPatch(
            provider="deterministic_rule_review",
            sheet_category_hint=model.selected_sheet.sheet_type if model.selected_sheet else None,
            annotations=[],
            anomaly_notes=anomalies,
            review_image_path=img_path,
        )


class SkillHandoffProvider:
    """Generates a structured review packet + PNG slice for Codex/Skill adjudication, and applies any existing semantic_patch.json."""

    def review(
        self,
        model: StructuralProjectModel,
        *,
        review_dir: Path | None = None,
    ) -> SemanticPatch:
        target_dir = (review_dir or Path.cwd() / "output" / "review").resolve()
        target_dir.mkdir(parents=True, exist_ok=True)
        png_path = render_review_sheet_png(model, target_dir / f"{model.project_id}_review.png")
        packet_path = target_dir / f"{model.project_id}_review_packet.json"
        patch_input_path = target_dir / f"{model.project_id}_semantic_patch.json"

        packet = {
            "project_id": model.project_id,
            "sheet": model.selected_sheet.model_dump() if model.selected_sheet else None,
            "counts": {
                "levels": len(model.levels),
                "grids": len(model.grids),
                "columns": len(model.columns),
                "beams": len(model.beams),
                "unconfirmed_items": len(model.unconfirmed_items),
            },
            "unconfirmed_items": [u.model_dump() for u in model.unconfirmed_items],
            "review_image": str(png_path),
            "instructions": (
                "You may provide corrected_code, material, or notes in semantic_patch.json. "
                "Geometric coordinates and unconfirmed dimensions may NEVER be fabricated."
            ),
        }
        packet_path.write_text(json.dumps(packet, ensure_ascii=False, indent=2), encoding="utf-8")

        annotations: list[SemanticAnnotationPatch] = []
        anomalies: list[str] = []
        if patch_input_path.exists():
            raw = json.loads(patch_input_path.read_text(encoding="utf-8"))
            for item in raw.get("annotations", []):
                annotations.append(SemanticAnnotationPatch(**item))
            anomalies.extend(raw.get("anomaly_notes", []))

        return SemanticPatch(
            provider="skill_handoff",
            sheet_category_hint=model.selected_sheet.sheet_type if model.selected_sheet else None,
            annotations=annotations,
            anomaly_notes=anomalies,
            review_packet_path=str(packet_path),
            review_image_path=str(png_path),
        )


class OpenAICompatibleVLMProvider:
    """Multimodal VLM semantic reviewer (never computes or overrides geometric coordinates)."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        model_name: str | None = None,
        timeout_sec: float = 45.0,
    ) -> None:
        self.api_key = api_key or os.environ.get("BIM_AI_API_KEY") or os.environ.get("OPENAI_API_KEY", "")
        self.base_url = (base_url or os.environ.get("BIM_AI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
        self.model_name = model_name or os.environ.get("BIM_AI_MODEL", "gpt-4o-mini")
        self.timeout_sec = timeout_sec

    def review(
        self,
        model: StructuralProjectModel,
        *,
        review_dir: Path | None = None,
    ) -> SemanticPatch:
        if not self.api_key:
            return DeterministicRuleReviewProvider().review(model, review_dir=review_dir)

        target_dir = (review_dir or Path.cwd() / "output" / "review").resolve()
        target_dir.mkdir(parents=True, exist_ok=True)
        png_path = render_review_sheet_png(model, target_dir / f"{model.project_id}_review.png")
        b64 = base64.b64encode(png_path.read_bytes()).decode("ascii")

        prompt = (
            "Review this CAD-derived structural schematic and summary JSON. "
            "ONLY return JSON with keys: sheet_category_hint, anomaly_notes (list of strings), "
            "annotations (list of {business_id, corrected_code, material, notes}). "
            "NEVER invent geometric coordinates or unprinted section dimensions."
        )
        summary = {
            "sheet_title": model.selected_sheet.title if model.selected_sheet else "",
            "grid_count": len(model.grids),
            "column_count": len(model.columns),
            "beam_count": len(model.beams),
            "unconfirmed_codes": [u.code for u in model.unconfirmed_items[:20]],
        }
        payload = {
            "model": self.model_name,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": f"{prompt}\nSummary:\n{json.dumps(summary, ensure_ascii=False)}"},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    ],
                }
            ],
            "temperature": 0.0,
        }
        try:
            resp = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload,
                timeout=self.timeout_sec,
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            anns = [SemanticAnnotationPatch(**a) for a in parsed.get("annotations", [])]
            return SemanticPatch(
                provider=f"vlm:{self.model_name}",
                sheet_category_hint=parsed.get("sheet_category_hint"),
                annotations=anns,
                anomaly_notes=[str(x) for x in parsed.get("anomaly_notes", [])],
                review_image_path=str(png_path),
            )
        except Exception as exc:
            fallback = DeterministicRuleReviewProvider().review(model, review_dir=review_dir)
            fallback.anomaly_notes.append(f"VLM review skipped ({exc}); fell back to deterministic rules.")
            return fallback


def run_semantic_review(
    model: StructuralProjectModel,
    *,
    provider: SemanticProvider | None = None,
    review_dir: Path | None = None,
) -> tuple[StructuralProjectModel, SemanticPatch]:
    """Apply safe semantic annotations without ever modifying coordinates or inventing unconfirmed dimensions."""
    prov = provider or DeterministicRuleReviewProvider()
    patch = prov.review(model, review_dir=review_dir)

    ann_map = {a.business_id: a for a in patch.annotations}
    updated_cols = []
    for col in model.columns:
        ann = ann_map.get(col.business_id)
        if ann:
            updates: dict[str, Any] = {}
            if ann.corrected_code:
                updates["code"] = ann.corrected_code
            if ann.material:
                updates["material"] = ann.material
            # Never auto-confirm a column lacking valid dimensions or levels
            if ann.confirmation_status == "rejected":
                updates["source"] = col.source.model_copy(update={"confirmation_status": "rejected", "method": patch.provider})
            col = col.model_copy(update=updates)
        updated_cols.append(col)

    updated_beams = []
    for bm in model.beams:
        ann = ann_map.get(bm.business_id)
        if ann:
            updates = {}
            if ann.corrected_code:
                updates["code"] = ann.corrected_code
            if ann.material:
                updates["material"] = ann.material
            if ann.confirmation_status == "rejected":
                updates["source"] = bm.source.model_copy(update={"confirmation_status": "rejected", "method": patch.provider})
            bm = bm.model_copy(update=updates)
        updated_beams.append(bm)

    failures = list(model.recognition_failures)
    for idx, note in enumerate(patch.anomaly_notes, 1):
        failures.append(
            RecognitionFailure(
                failure_id=f"semantic_note_{idx}",
                stage="ai_semantic_review",
                element_kind="sheet",
                message=note,
            )
        )

    out_model = model.model_copy(
        update={
            "columns": updated_cols,
            "beams": updated_beams,
            "recognition_failures": failures,
            "metadata": {
                **model.metadata,
                "semantic_review": {
                    "provider": patch.provider,
                    "review_packet_path": patch.review_packet_path,
                    "review_image_path": patch.review_image_path,
                    "anomaly_count": len(patch.anomaly_notes),
                },
            },
        }
    )
    return out_model, patch
