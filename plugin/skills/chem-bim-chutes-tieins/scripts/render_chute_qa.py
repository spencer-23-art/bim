#!/usr/bin/env python3
"""Multi-angle QA renderer (Grey Equipments + Green Chutes) for visual clash verification.

Run under `.venv-cq/Scripts/python.exe`.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image, ImageDraw, ImageFont


def _parse_pos(obj) -> np.ndarray:
    if isinstance(obj, (list, tuple)):
        return np.array(obj[:3], dtype=float)
    return np.array([
        float(obj.get("x", obj.get("x_mm", 0.0))),
        float(obj.get("y", obj.get("y_mm", 0.0))),
        float(obj.get("z", obj.get("z_mm", 0.0))),
    ], dtype=float)


def _load_tris(eq: dict, cq_dir: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    pt = eq.get("preview_transform") or {}
    org = _parse_pos(pt.get("origin_mm") or eq.get("anchor_mm") or eq.get("position_mm") or [0, 0, 0])
    yaw = float(pt.get("yaw_deg", 0.0))
    mx = bool(pt.get("mirror_x", False))
    rel = str(eq["preview_glb"]).replace("\\", "/")
    if rel.startswith("cadquery_parts/"):
        rel = rel[len("cadquery_parts/"):]
    scene = trimesh.load(str(cq_dir / rel))
    geoms = list(scene.geometry.values()) if isinstance(scene, trimesh.Scene) else [scene]
    tvs, tns, tcs = [], [], []
    rad = math.radians(yaw)
    c, s = math.cos(rad), math.sin(rad)
    is_chute = str(eq["code"]).startswith("CHUTE_")
    base_rgb = np.array([46, 204, 113], dtype=np.uint8) if is_chute else np.array([176, 188, 204], dtype=np.uint8)

    for g in geoms:
        v = g.vertices.copy()
        if mx:
            v[:, 0] = -v[:, 0]
        x, y = v[:, 0].copy(), v[:, 1].copy()
        v[:, 0] = x * c - y * s + org[0]
        v[:, 1] = x * s + y * c + org[1]
        v[:, 2] += org[2]
        tv = v[g.faces]
        n = np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0])
        nl = np.linalg.norm(n, axis=1, keepdims=True)
        n = np.where(nl > 1e-8, n / np.maximum(nl, 1e-8), np.array([0.0, 0.0, 1.0]))
        tvs.append(tv)
        tns.append(n)
        tcs.append(np.tile(base_rgb, (len(g.faces), 1)))
    return np.concatenate(tvs), np.concatenate(tns), np.concatenate(tcs)


def _rasterize(tv: np.ndarray, tn: np.ndarray, tc: np.ndarray, eye: np.ndarray, ctr: np.ndarray, pw: int, ph: int, focus_bounds: tuple[np.ndarray, np.ndarray] | None = None) -> Image.Image:
    fwd = ctr - eye
    fwd = fwd / max(1e-9, float(np.linalg.norm(fwd)))
    up = np.array([0.0, 0.0, 1.0])
    right = np.cross(fwd, up)
    if np.linalg.norm(right) < 1e-6:
        right = np.array([1.0, 0.0, 0.0])
    right = right / np.linalg.norm(right)
    cam_up = np.cross(right, fwd)

    pts = tv.reshape(-1, 3) - eye
    px, py, pz = pts @ right, pts @ cam_up, pts @ fwd
    if focus_bounds is not None:
        b0, b1 = focus_bounds
        corners = np.array([[x, y, z] for x in (b0[0], b1[0]) for y in (b0[1], b1[1]) for z in (b0[2], b1[2])]) - eye
        fx, fy = corners @ right, corners @ cam_up
        span = max(200.0, float(max(fx.max() - fx.min(), fy.max() - fy.min())) * 1.15)
        cx, cy = 0.5 * (fx.min() + fx.max()), 0.5 * (fy.min() + fy.max())
    else:
        span = max(200.0, float(max(px.max() - px.min(), py.max() - py.min())) * 1.15)
        cx, cy = 0.5 * (px.min() + px.max()), 0.5 * (py.min() + py.max())
    scale = min(pw, ph) / span

    sx = ((px - cx) * scale + 0.5 * pw).reshape(-1, 3)
    sy = (0.5 * ph - (py - cy) * scale).reshape(-1, 3)
    sz = pz.reshape(-1, 3).mean(axis=1)
    order = np.argsort(-sz)

    light = np.array([0.42, -0.36, 0.83])
    light /= np.linalg.norm(light)
    shade = np.clip(0.38 + 0.62 * np.abs(tn @ light), 0.25, 1.0)

    img = Image.new("RGB", (pw, ph), (246, 248, 252))
    draw = ImageDraw.Draw(img)
    for i in order:
        poly = [(float(sx[i, 0]), float(sy[i, 0])), (float(sx[i, 1]), float(sy[i, 1])), (float(sx[i, 2]), float(sy[i, 2]))]
        sv = float(shade[i])
        draw.polygon(poly, fill=(int(tc[i, 0] * sv), int(tc[i, 1] * sv), int(tc[i, 2] * sv)))
    return img


def main() -> None:
    parser = argparse.ArgumentParser(description="Render grey-equipment + green-chute multi-panel QA image.")
    parser.add_argument("--structural-json", type=Path, required=True)
    parser.add_argument("--cq-dir", type=Path, default=None)
    parser.add_argument("--groups-json", type=Path, required=True, help="JSON list of {title, codes, eye_dir, focus_chutes?}")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    s_path = args.structural_json.resolve()
    cq_dir = args.cq_dir.resolve() if args.cq_dir else (s_path.parent / "cadquery_parts")
    raw = json.loads(s_path.read_text(encoding="utf-8"))
    eqs = {e["code"]: e for e in raw.get("equipments", [])}
    groups = json.loads(args.groups_json.read_text(encoding="utf-8"))

    cols = min(3, max(1, len(groups)))
    rows = math.ceil(len(groups) / cols)
    pw, ph = 700, 500
    sheet = Image.new("RGB", (cols * (pw + 10) + 10, rows * (ph + 10) + 60), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    try:
        font_hdr = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 20)
        font_lbl = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 14)
    except Exception:
        font_hdr = ImageFont.load_default()
        font_lbl = ImageFont.load_default()

    draw.text((16, 14), "Process Chute & Equipment Clash-Fix QA (Green = Chutes, Grey = Equipments)", fill=(15, 23, 42), font=font_hdr)
    for idx, g in enumerate(groups):
        r, c = divmod(idx, cols)
        x0, y0 = 10 + c * (pw + 10), 54 + r * (ph + 10)
        codes = [cd for cd in g["codes"] if cd in eqs and eqs[cd].get("preview_glb")]
        vs, ns, cs = zip(*(_load_tris(eqs[cd], cq_dir) for cd in codes))
        tv_all, tn_all, tc_all = np.concatenate(vs), np.concatenate(ns), np.concatenate(cs)

        focus = None
        if g.get("focus_chutes"):
            ch_vs = [vs[k] for k, cd in enumerate(codes) if cd.startswith("CHUTE_")]
            if ch_vs:
                cv = np.concatenate(ch_vs).reshape(-1, 3)
                focus = (cv.min(axis=0) - 2200.0, cv.max(axis=0) + 2200.0)
        bmin, bmax = focus if focus is not None else (tv_all.reshape(-1, 3).min(axis=0), tv_all.reshape(-1, 3).max(axis=0))
        ctr = 0.5 * (bmin + bmax)
        diag = max(100.0, float(np.linalg.norm(bmax - bmin)))
        eye = ctr + np.array(g.get("eye_dir", [0.7, -0.7, 0.35]), dtype=float) * diag * 1.15
        panel = _rasterize(tv_all, tn_all, tc_all, eye, ctr, pw, ph, focus_bounds=focus)
        sheet.paste(panel, (x0, y0))
        draw.rectangle([x0, y0, x0 + pw - 1, y0 + ph - 1], outline=(203, 213, 225), width=2)
        draw.rectangle([x0 + 6, y0 + 6, x0 + pw - 8, y0 + 32], fill=(255, 255, 255))
        draw.text((x0 + 10, y0 + 9), g["title"], fill=(30, 41, 59), font=font_lbl)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(args.out.resolve()))
    print(f"Saved QA sheet: {args.out.resolve()}")


if __name__ == "__main__":
    main()
