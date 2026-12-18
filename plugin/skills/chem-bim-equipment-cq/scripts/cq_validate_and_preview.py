#!/usr/bin/env python3
"""Validate OpenCASCADE BRep masters (.step + .glb) and render multi-angle QA sheet.

Runs directly under main Python (trimesh + numpy + pillow, zero CadQuery needed).
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image, ImageDraw, ImageFont


def _rasterize_simple(tv: np.ndarray, tn: np.ndarray, tc: np.ndarray, eye: np.ndarray, ctr: np.ndarray, pw: int, ph: int) -> Image.Image:
    fwd = ctr - eye
    fwd = fwd / max(1e-9, float(np.linalg.norm(fwd)))
    up = np.array([0.0, 0.0, 1.0])
    right = np.cross(fwd, up)
    if np.linalg.norm(right) < 1e-6:
        right = np.array([1.0, 0.0, 0.0])
    right = right / np.linalg.norm(right)
    cam_up = np.cross(right, fwd)

    pts = tv.reshape(-1, 3) - eye
    px = pts @ right
    py = pts @ cam_up
    pz = pts @ fwd
    w = max(100.0, float(max(px.max() - px.min(), py.max() - py.min())) * 1.15)
    cx, cy = 0.5 * (px.min() + px.max()), 0.5 * (py.min() + py.max())
    scale = min(pw, ph) / w

    sx = ((px - cx) * scale + 0.5 * pw).reshape(-1, 3)
    sy = (0.5 * ph - (py - cy) * scale).reshape(-1, 3)
    sz = pz.reshape(-1, 3).mean(axis=1)

    order = np.argsort(-sz)
    light = np.array([0.45, -0.35, 0.82])
    light /= np.linalg.norm(light)
    shade = np.clip(0.42 + 0.58 * np.abs(tn @ light), 0.25, 1.0)

    img = Image.new("RGB", (pw, ph), (244, 247, 250))
    draw = ImageDraw.Draw(img)
    for i in order:
        poly = [(float(sx[i, 0]), float(sy[i, 0])), (float(sx[i, 1]), float(sy[i, 1])), (float(sx[i, 2]), float(sy[i, 2]))]
        s_val = float(shade[i])
        r, g, b = int(tc[i, 0] * s_val), int(tc[i, 1] * s_val), int(tc[i, 2] * s_val)
        draw.polygon(poly, fill=(min(255, r), min(255, g), min(255, b)))
    return img


def validate_and_render(masters_dir: Path, only: set[str] | None, out_png: Path | None) -> dict:
    manifests = sorted(masters_dir.glob("*/*_manifest.json"))
    checked = []
    panels = []

    for mp in manifests:
        mkey = mp.parent.name
        if only and mkey not in only:
            continue
        data = json.loads(mp.read_text(encoding="utf-8"))
        parts = data.get("parts", [])
        bad = [p["name"] for p in parts if not p.get("all_valid") or p.get("solid_count", 0) <= 0]
        missing_step = [p["step_path"] for p in parts if not (masters_dir / mkey / Path(p["step_path"]).name).exists() and not Path(p["step_path"]).exists()]
        bbox = data.get("local_bbox_mm")
        checked.append({
            "master_key": mkey,
            "parts": len(parts),
            "invalid_parts": bad,
            "missing_step": missing_step,
            "local_bbox_mm": bbox,
        })
        if bad or missing_step:
            raise RuntimeError(f"Master validation failed for {mkey}: bad={bad}, missing_step={missing_step}")

        if out_png is not None:
            glb_rel = data.get("combined_glb")
            gp = (masters_dir.parent / glb_rel) if glb_rel and (masters_dir.parent / glb_rel).exists() else (mp.parent / f"{mkey}.glb")
            if gp.exists():
                scene = trimesh.load(str(gp))
                geoms = list(scene.geometry.values()) if isinstance(scene, trimesh.Scene) else [scene]
                tvs, tns, tcs = [], [], []
                for g in geoms:
                    tv = g.vertices[g.faces]
                    n = np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0])
                    nl = np.linalg.norm(n, axis=1, keepdims=True)
                    n = np.where(nl > 1e-8, n / np.maximum(nl, 1e-8), np.array([0.0, 0.0, 1.0]))
                    tvs.append(tv)
                    tns.append(n)
                    tcs.append(np.tile(np.array([150, 175, 200], dtype=np.uint8), (len(g.faces), 1)))
                panels.append((mkey, np.concatenate(tvs), np.concatenate(tns), np.concatenate(tcs)))

    if out_png is not None and panels:
        cols = min(4, len(panels))
        rows = math.ceil(len(panels) / cols)
        pw, ph = 520, 400
        sheet = Image.new("RGB", (cols * (pw + 10) + 10, rows * (ph + 10) + 50), (255, 255, 255))
        draw = ImageDraw.Draw(sheet)
        font = ImageFont.load_default()
        draw.text((14, 12), f"OpenCASCADE BRep Masters QA ({len(panels)} items)", fill=(15, 23, 42), font=font)
        for idx, (mkey, tv, tn, tc) in enumerate(panels):
            r, c = divmod(idx, cols)
            x0, y0 = 10 + c * (pw + 10), 40 + r * (ph + 10)
            bmin, bmax = tv.reshape(-1, 3).min(axis=0), tv.reshape(-1, 3).max(axis=0)
            ctr = 0.5 * (bmin + bmax)
            diag = max(100.0, float(np.linalg.norm(bmax - bmin)))
            eye = ctr + np.array([0.75, -0.68, 0.36]) * diag * 1.2
            pimg = _rasterize_simple(tv, tn, tc, eye, ctr, pw, ph)
            sheet.paste(pimg, (x0, y0))
            draw.rectangle([x0, y0, x0 + pw - 1, y0 + ph - 1], outline=(203, 213, 225), width=2)
            draw.text((x0 + 8, y0 + 8), mkey, fill=(15, 23, 42), font=font)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(str(out_png))

    return {"checked_count": len(checked), "all_valid": True, "out_png": str(out_png) if out_png else None, "items": checked}


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate CadQuery BRep masters & render QA sheet.")
    parser.add_argument("--masters-dir", type=Path, required=True)
    parser.add_argument("--only", type=str, default="", help="Comma-separated master_keys")
    parser.add_argument("--out-png", type=Path, default=None)
    args = parser.parse_args()

    only = {k.strip() for k in args.only.split(",") if k.strip()} or None
    res = validate_and_render(args.masters_dir.resolve(), only, args.out_png.resolve() if args.out_png else None)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
