"""Offline vectorized studio renderer for CadQuery GLB/meshes (zero OpenGL dependency)."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image, ImageDraw, ImageFont


def _look_at(eye: np.ndarray, target: np.ndarray, up: np.ndarray) -> np.ndarray:
    f = target - eye
    f = f / np.linalg.norm(f)
    s = np.cross(f, up)
    if np.linalg.norm(s) < 1e-8:
        up = np.array([0.0, 1.0, 0.0])
        s = np.cross(f, up)
    s = s / np.linalg.norm(s)
    u = np.cross(s, f)
    m = np.eye(4, dtype=np.float64)
    m[0, :3] = s
    m[1, :3] = u
    m[2, :3] = -f
    m[:3, 3] = -m[:3, :3] @ eye
    return m


def _rasterize_panel(
    tris_v: np.ndarray,
    tris_n: np.ndarray,
    tris_c: np.ndarray,
    eye: np.ndarray,
    target: np.ndarray,
    up: np.ndarray,
    width: int,
    height: int,
    bg_rgb: tuple[int, int, int] = (242, 245, 249),
) -> Image.Image:
    """Orthographic studio rasterizer with vectorized per-tile scanline Z-buffer + Phong shading."""
    vm = _look_at(eye, target, up)
    rot = vm[:3, :3]
    trans = vm[:3, 3]

    # Transform all triangle vertices to camera space (X right, Y up, -Z forward)
    v_cam = (tris_v @ rot.T) + trans
    n_cam = tris_n @ rot.T

    # Orthographic bounds from all vertices
    xs = v_cam[:, :, 0]
    ys = v_cam[:, :, 1]
    zs = v_cam[:, :, 2]

    xmin, xmax = float(xs.min()), float(xs.max())
    ymin, ymax = float(ys.min()), float(ys.max())
    span_x = max(1e-3, xmax - xmin)
    span_y = max(1e-3, ymax - ymin)
    pad = 0.08
    scale = min((width * (1.0 - 2 * pad)) / span_x, (height * (1.0 - 2 * pad)) / span_y)
    cx = 0.5 * (xmin + xmax)
    cy = 0.5 * (ymin + ymax)

    px = (v_cam[:, :, 0] - cx) * scale + 0.5 * width
    py = 0.5 * height - (v_cam[:, :, 1] - cy) * scale
    pz = v_cam[:, :, 2]  # larger Z = closer to camera (camera looks down -Z)

    # Lighting in camera space (key light upper-left-front, fill right, ambient)
    l1 = np.array([-0.48, 0.62, 0.62], dtype=np.float64)
    l1 /= np.linalg.norm(l1)
    l2 = np.array([0.55, -0.25, 0.78], dtype=np.float64)
    l2 /= np.linalg.norm(l2)
    h1 = l1 + np.array([0.0, 0.0, 1.0])
    h1 /= np.linalg.norm(h1)

    # Ensure normal faces the camera (nz >= 0) without double-inverting
    n_use = np.where(n_cam[:, 2:3] >= 0.0, n_cam, -n_cam)
    ndotl1 = np.clip(n_use @ l1, 0.0, 1.0)
    ndotl2 = np.clip(n_use @ l2, 0.0, 1.0)
    spec = np.power(np.clip(n_use @ h1, 0.0, 1.0), 28.0) * 0.25

    intensity = 0.30 + 0.58 * ndotl1 + 0.22 * ndotl2
    tri_rgb = np.clip(tris_c * intensity[:, None] + spec[:, None] * 255.0, 0.0, 255.0).astype(np.uint8)

    zbuf = np.full((height, width), -1e18, dtype=np.float64)
    cbuf = np.empty((height, width, 3), dtype=np.uint8)
    cbuf[:, :] = bg_rgb

    # Sort back-to-front or rasterize bounding boxes vectorized
    x0 = px[:, 0]; y0 = py[:, 0]; z0 = pz[:, 0]
    x1 = px[:, 1]; y1 = py[:, 1]; z1 = pz[:, 1]
    x2 = px[:, 2]; y2 = py[:, 2]; z2 = pz[:, 2]

    area = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
    valid = np.abs(area) > 0.15

    bx0 = np.clip(np.floor(np.minimum(x0, np.minimum(x1, x2))).astype(np.int32), 0, width - 1)
    bx1 = np.clip(np.ceil(np.maximum(x0, np.maximum(x1, x2))).astype(np.int32), 0, width - 1)
    by0 = np.clip(np.floor(np.minimum(y0, np.minimum(y1, y2))).astype(np.int32), 0, height - 1)
    by1 = np.clip(np.ceil(np.maximum(y0, np.maximum(y1, y2))).astype(np.int32), 0, height - 1)

    for idx in np.flatnonzero(valid):
        ix0, ix1 = int(bx0[idx]), int(bx1[idx])
        iy0, iy1 = int(by0[idx]), int(by1[idx])
        if ix1 < ix0 or iy1 < iy0:
            continue
        inv_a = 1.0 / area[idx]
        xs_g = np.arange(ix0, ix1 + 1, dtype=np.float64)[None, :] + 0.5
        ys_g = np.arange(iy0, iy1 + 1, dtype=np.float64)[:, None] + 0.5

        w0 = ((x1[idx] - xs_g) * (y2[idx] - ys_g) - (y1[idx] - ys_g) * (x2[idx] - xs_g)) * inv_a
        w1 = ((x2[idx] - xs_g) * (y0[idx] - ys_g) - (y2[idx] - ys_g) * (x0[idx] - xs_g)) * inv_a
        w2 = 1.0 - w0 - w1

        mask = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        if not mask.any():
            continue
        zz = w0 * z0[idx] + w1 * z1[idx] + w2 * z2[idx]
        sub_z = zbuf[iy0 : iy1 + 1, ix0 : ix1 + 1]
        hit = mask & (zz > sub_z)
        if hit.any():
            sub_z[hit] = zz[hit]
            sub_c = cbuf[iy0 : iy1 + 1, ix0 : ix1 + 1]
            sub_c[hit] = tri_rgb[idx]

    # Crisp subtle depth-edge darkening for CAD silhouette readability
    z_fg = np.where(zbuf > -1e17, zbuf, np.nan)
    dz_x = np.abs(np.diff(z_fg, axis=1, prepend=z_fg[:, :1]))
    dz_y = np.abs(np.diff(z_fg, axis=0, prepend=z_fg[:1, :]))
    edge_mask = np.nan_to_num(dz_x, nan=0.0) + np.nan_to_num(dz_y, nan=0.0) > 18.0
    cbuf[edge_mask] = (cbuf[edge_mask].astype(np.float32) * 0.55).astype(np.uint8)

    return Image.fromarray(cbuf, mode="RGB")


def render_glb_sheet(glb_path: str | Path, out_png: str | Path) -> Path:
    scene = trimesh.load(str(glb_path))
    all_v = []
    all_n = []
    all_c = []
    for _, geom in scene.geometry.items():
        v = np.asarray(geom.vertices, dtype=np.float64)
        f = np.asarray(geom.faces, dtype=np.int64)
        if len(f) == 0:
            continue
        tv = v[f]
        e1 = tv[:, 1] - tv[:, 0]
        e2 = tv[:, 2] - tv[:, 0]
        n = np.cross(e1, e2)
        nlen = np.linalg.norm(n, axis=1, keepdims=True)
        nlen = np.where(nlen < 1e-9, 1.0, nlen)
        n /= nlen
        fc = np.asarray(geom.visual.face_colors)[:, :3].astype(np.float64)
        all_v.append(tv)
        all_n.append(n)
        all_c.append(fc)

    tris_v = np.concatenate(all_v, axis=0)
    tris_n = np.concatenate(all_n, axis=0)
    tris_c = np.concatenate(all_c, axis=0)

    bmin = tris_v.reshape(-1, 3).min(axis=0)
    bmax = tris_v.reshape(-1, 3).max(axis=0)
    ctr = 0.5 * (bmin + bmax)
    diag = float(np.linalg.norm(bmax - bmin))

    views = [
        ("3/4 Front-Inlet ISO (TG-10116 & Volute)", ctr + np.array([-0.68, -0.78, 0.42]) * diag, np.array([0, 0, 1.0])),
        ("3/4 Rear-Motor ISO (Y4-90kW & Guard)", ctr + np.array([0.75, 0.72, 0.44]) * diag, np.array([0, 0, 1.0])),
        ("Front Elevation (Looking +Y: 869 / 884 / 1110 / 400)", ctr + np.array([0.0, -1.2, 0.0]) * diag, np.array([0, 0, 1.0])),
        ("Side Elevation (Looking +X: 450 / 2636 / 2900)", ctr + np.array([-1.2, 0.0, 0.0]) * diag, np.array([0, 0, 1.0])),
    ]

    pw, ph = 1080, 740
    sheet = Image.new("RGB", (pw * 2 + 30, ph * 2 + 80), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    try:
        font_hdr = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 22)
        font_lbl = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)
    except Exception:
        font_hdr = ImageFont.load_default()
        font_lbl = ImageFont.load_default()

    draw.text(
        (20, 12),
        "CadQuery BREP Pilot: C10101 投料除尘风机 (7-41-11D / Y4-90kW / 右旋90°)  |  mm级实体装配",
        fill=(22, 32, 48),
        font=font_hdr,
    )

    positions = [(10, 52), (pw + 20, 52), (10, ph + 62), (pw + 20, ph + 62)]
    for (title, eye, up), (px0, py0) in zip(views, positions):
        panel = _rasterize_panel(tris_v, tris_n, tris_c, eye, ctr, up, pw, ph)
        sheet.paste(panel, (px0, py0))
        draw.rectangle([px0, py0, px0 + pw - 1, py0 + ph - 1], outline=(203, 213, 225), width=2)
        draw.rectangle([px0 + 8, py0 + 8, px0 + 490, py0 + 36], fill=(255, 255, 255))
        draw.text((px0 + 16, py0 + 11), title, fill=(30, 41, 59), font=font_lbl)

    out_path = Path(out_png)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(out_path))
    return out_path
