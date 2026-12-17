#!/usr/bin/env python3
"""Dense triangle-interior surface collision audit (pure numpy, zero rtree dependency).

Samples interior points across every triangle face (default spacing=150mm) so
long frustum chutes cutting mid-span through another equipment are never missed.
Run under `.venv-cq/Scripts/python.exe`.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import math
from pathlib import Path

import numpy as np
import trimesh


def _parse_pos(obj) -> np.ndarray:
    if isinstance(obj, (list, tuple)):
        return np.array(obj[:3], dtype=float)
    return np.array([
        float(obj.get("x", obj.get("x_mm", 0.0))),
        float(obj.get("y", obj.get("y_mm", 0.0))),
        float(obj.get("z", obj.get("z_mm", 0.0))),
    ], dtype=float)


def _resolve_glb(eq: dict, cq_dir: Path) -> Path | None:
    rel = eq.get("preview_glb")
    if not rel:
        return None
    rel_clean = str(rel).replace("\\", "/")
    if rel_clean.startswith("cadquery_parts/"):
        rel_clean = rel_clean[len("cadquery_parts/"):]
    p = cq_dir / rel_clean
    return p if p.exists() else None


def load_world_mesh(eq: dict, cq_dir: Path) -> trimesh.Trimesh | None:
    gp = _resolve_glb(eq, cq_dir)
    if gp is None:
        return None
    pt = eq.get("preview_transform") or {}
    org = _parse_pos(pt.get("origin_mm") or eq.get("anchor_mm") or eq.get("position_mm") or [0, 0, 0])
    yaw = float(pt.get("yaw_deg", 0.0))
    mx = bool(pt.get("mirror_x", False))
    scene = trimesh.load(str(gp))
    m = scene.to_geometry() if isinstance(scene, trimesh.Scene) else scene
    v = m.vertices.copy()
    if mx:
        v[:, 0] = -v[:, 0]
    rad = math.radians(yaw)
    c, s = math.cos(rad), math.sin(rad)
    x, y = v[:, 0].copy(), v[:, 1].copy()
    v[:, 0] = x * c - y * s + org[0]
    v[:, 1] = x * s + y * c + org[1]
    v[:, 2] = v[:, 2] + org[2]
    m.vertices = v
    return m


def sample_tris(mesh: trimesh.Trimesh, spacing: float = 150.0, max_div: int = 16) -> np.ndarray:
    tris = mesh.vertices[mesh.faces]
    pts = [tris.reshape(-1, 3)]
    for t in tris:
        e1, e2 = t[1] - t[0], t[2] - t[0]
        n = max(1, int(max(np.linalg.norm(e1), np.linalg.norm(e2)) / spacing))
        if n > 1:
            n = min(n, max_div)
            for i in range(1, n):
                for j in range(1, n - i + 1):
                    pts.append((t[0] + (i / n) * e1 + (j / n) * e2).reshape(1, 3))
    return np.vstack(pts)


def is_inside_mesh(pts: np.ndarray, mesh: trimesh.Trimesh) -> np.ndarray:
    """Exact pure-numpy Moller-Trumbore odd-even raycast (no rtree required)."""
    tris = mesh.vertices[mesh.faces]
    v0, v1, v2 = tris[:, 0], tris[:, 1], tris[:, 2]
    e1, e2 = v1 - v0, v2 - v0
    dvec = np.array([1.0, 0.00137, 0.00219])
    h = np.cross(dvec, e2)
    a = np.einsum("ij,ij->i", e1, h)
    valid = np.abs(a) > 1e-8
    v0, e1, e2, h, a = v0[valid], e1[valid], e2[valid], h[valid], a[valid]
    f = 1.0 / a
    tri_ymin = np.minimum(np.minimum(v0[:, 1], v0[:, 1] + e1[:, 1]), v0[:, 1] + e2[:, 1])
    tri_ymax = np.maximum(np.maximum(v0[:, 1], v0[:, 1] + e1[:, 1]), v0[:, 1] + e2[:, 1])
    tri_zmin = np.minimum(np.minimum(v0[:, 2], v0[:, 2] + e1[:, 2]), v0[:, 2] + e2[:, 2])
    tri_zmax = np.maximum(np.maximum(v0[:, 2], v0[:, 2] + e1[:, 2]), v0[:, 2] + e2[:, 2])
    out = np.zeros(len(pts), dtype=bool)
    for k, p in enumerate(pts):
        m = (p[1] >= tri_ymin - 15) & (p[1] <= tri_ymax + 15) & (p[2] >= tri_zmin - 15) & (p[2] <= tri_zmax + 15)
        if not np.any(m):
            continue
        s = p - v0[m]
        u = f[m] * np.einsum("ij,ij->i", s, h[m])
        ok = (u >= 0.0) & (u <= 1.0)
        if not np.any(ok):
            continue
        q = np.cross(s[ok], e1[m][ok])
        v = f[m][ok] * np.einsum("j,ij->i", dvec, q)
        ok2 = (v >= 0.0) & (u[ok] + v <= 1.0)
        if not np.any(ok2):
            continue
        t = f[m][ok][ok2] * np.einsum("ij,ij->i", e2[m][ok][ok2], q[ok2])
        out[k] = (np.sum(t > 1e-4) % 2) == 1
    return out


def _match_targets(all_codes: list[str], patterns: list[str]) -> list[str]:
    if not patterns:
        return all_codes
    out = []
    for c in all_codes:
        if any(fnmatch.fnmatch(c, pat) for pat in patterns):
            out.append(c)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="150mm dense triangle-surface collision audit across equipments.")
    parser.add_argument("--structural-json", type=Path, required=True)
    parser.add_argument("--cq-dir", type=Path, default=None, help="Defaults to <structural_json.parent>/cadquery_parts")
    parser.add_argument("--targets", type=str, default="CHUTE_*", help="Comma-separated code patterns, e.g. CHUTE_*,L10126,L10127")
    parser.add_argument("--spacing", type=float, default=150.0, help="Triangle interior sampling spacing in mm")
    parser.add_argument("--out-json", type=Path, default=None)
    args = parser.parse_args()

    s_path = args.structural_json.resolve()
    cq_dir = args.cq_dir.resolve() if args.cq_dir else (s_path.parent / "cadquery_parts")
    raw = json.loads(s_path.read_text(encoding="utf-8"))
    eqs = {e["code"]: e for e in raw.get("equipments", [])}

    meshes: dict[str, trimesh.Trimesh] = {}
    for code, eq in eqs.items():
        m = load_world_mesh(eq, cq_dir)
        if m is not None and len(m.faces) > 0:
            meshes[code] = m

    pats = [p.strip() for p in args.targets.split(",") if p.strip()]
    targets = _match_targets(sorted(meshes.keys()), pats)
    findings = []

    for cA in targets:
        mA = meshes[cA]
        bA = mA.bounds
        ptsA = sample_tris(mA, spacing=args.spacing)
        for cB, mB in meshes.items():
            if cA == cB:
                continue
            bB = mB.bounds
            if np.any(bA[1] < bB[0]) or np.any(bB[1] < bA[0]):
                continue
            cand = ptsA[np.all((ptsA >= bB[0]) & (ptsA <= bB[1]), axis=1)]
            if len(cand) == 0:
                continue
            hits = cand[is_inside_mesh(cand, mB)]
            if len(hits) > 0:
                findings.append({
                    "source": cA,
                    "target": cB,
                    "hit_points": int(len(hits)),
                    "x_mm": [round(float(hits[:, 0].min()), 1), round(float(hits[:, 0].max()), 1)],
                    "y_mm": [round(float(hits[:, 1].min()), 1), round(float(hits[:, 1].max()), 1)],
                    "z_mm": [round(float(hits[:, 2].min()), 1), round(float(hits[:, 2].max()), 1)],
                })

    report = {
        "structural_json": str(s_path),
        "spacing_mm": args.spacing,
        "meshes_loaded": len(meshes),
        "targets_checked": targets,
        "overlap_pairs_count": len(findings),
        "overlaps": findings,
    }
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
