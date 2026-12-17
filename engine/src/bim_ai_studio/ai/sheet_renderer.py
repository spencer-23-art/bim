from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

from bim_ai_studio.schema.models import StructuralProjectModel


def render_review_sheet_png(
    model: StructuralProjectModel,
    output_png_path: str | Path,
    *,
    dpi: int = 160,
) -> Path:
    """Render deterministic CAD-extracted grids/columns/beams + unconfirmed items for semantic review only.

    Note: This image is strictly for human/VLM semantic auditing (e.g. reading ambiguous tags).
    Geometry coordinates are NEVER back-derived from pixels (Principle #4).
    """
    out = Path(output_png_path).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    fig, ax = plt.subplots(figsize=(12, 9), dpi=dpi)
    ax.set_aspect("equal", adjustable="datalim")
    ax.set_facecolor("#11161f")
    fig.patch.set_facecolor("#11161f")

    for g in model.grids:
        ax.plot(
            [g.start_mm.x_mm, g.end_mm.x_mm],
            [g.start_mm.y_mm, g.end_mm.y_mm],
            linestyle="--",
            linewidth=0.8,
            color="#ff5e5b",
            alpha=0.65,
        )
        ax.text(
            g.start_mm.x_mm,
            g.start_mm.y_mm,
            f" {g.name}",
            color="#ff9b99",
            fontsize=7,
        )

    for col in model.columns:
        w = col.section.width_mm or 400.0
        d = col.section.depth_mm or 400.0
        color = "#4cc9f0" if col.source.confirmation_status == "confirmed" else "#f77f00"
        rect = Rectangle(
            (col.center_mm.x_mm - w / 2.0, col.center_mm.y_mm - d / 2.0),
            w,
            d,
            linewidth=1.1,
            edgecolor=color,
            facecolor=color,
            alpha=0.55,
        )
        ax.add_patch(rect)
        ax.text(
            col.center_mm.x_mm,
            col.center_mm.y_mm,
            col.code,
            color="#ffffff",
            fontsize=6.5,
            ha="center",
            va="center",
        )

    for bm in model.beams:
        is_ok = bm.source.confirmation_status == "confirmed"
        color = "#80ed99" if is_ok else "#ffd166"
        ls = "-" if is_ok else ":"
        ax.plot(
            [bm.start_mm.x_mm, bm.end_mm.x_mm],
            [bm.start_mm.y_mm, bm.end_mm.y_mm],
            linestyle=ls,
            linewidth=2.0 if is_ok else 1.5,
            color=color,
        )
        mx = (bm.start_mm.x_mm + bm.end_mm.x_mm) / 2.0
        my = (bm.start_mm.y_mm + bm.end_mm.y_mm) / 2.0
        lbl = f"{bm.code} {bm.section.type_suffix}" if bm.section.is_dimensioned else f"{bm.code} [?]"
        ax.text(mx, my, lbl, color=color, fontsize=6, ha="center", va="bottom")

    title = model.selected_sheet.title if model.selected_sheet else model.project_id
    ax.set_title(f"BIM AI Studio Review: {title}", color="#e5e9f0", fontsize=10)
    ax.tick_params(colors="#94a3b8", labelsize=7)
    for spine in ax.spines.values():
        spine.set_color("#334155")

    plt.tight_layout()
    fig.savefig(str(out), dpi=dpi)
    plt.close(fig)
    return out
