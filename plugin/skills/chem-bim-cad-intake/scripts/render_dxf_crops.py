#!/usr/bin/env python3
"""Streaming DXF crop renderer for dark-background visual inspection.

Highlights color-3 (green) process chute entities so engineers/agents can
verify section elevations, slopes, and orientations visually via read_file.
"""
from __future__ import annotations

import argparse
import math
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def _find_tag_center(dxf_path: Path, tag: str) -> tuple[float, float] | None:
    in_entities = False
    expect_sec = False
    etype = None
    x0 = y0 = None
    txt = ""
    hits: list[tuple[float, float, str]] = []

    with dxf_path.open("r", encoding="utf-8", errors="ignore") as f:
        while True:
            c = f.readline()
            if not c:
                break
            v = f.readline()
            if not v:
                break
            c = c.strip()
            v = v.strip()
            if c == "0":
                if etype in ("TEXT", "MTEXT") and x0 is not None and y0 is not None and tag in txt:
                    hits.append((x0, y0, txt))
                if v == "SECTION":
                    expect_sec = True
                elif v == "ENDSEC":
                    in_entities = False
                    expect_sec = False
                elif in_entities:
                    etype = v
                else:
                    etype = None
                x0 = y0 = None
                txt = ""
                continue
            if expect_sec and c == "2":
                in_entities = (v == "ENTITIES")
                expect_sec = False
                continue
            if not in_entities or etype not in ("TEXT", "MTEXT"):
                continue
            if c == "10" and x0 is None:
                try:
                    x0 = float(v)
                except ValueError:
                    pass
            elif c == "20" and y0 is None:
                try:
                    y0 = float(v)
                except ValueError:
                    pass
            elif c in ("1", "3"):
                txt += v

    if not hits:
        return None
    # Prefer short exact label over long paragraph notes
    hits.sort(key=lambda h: len(h[2]))
    return hits[0][0], hits[0][1]


def render_crop(dxf_path: Path, bbox: tuple[float, float, float, float], out_png: Path, highlight_green: bool = True) -> dict:
    bx0, by0, bx1, by1 = bbox
    segs: list[tuple[float, float, float, float, int]] = []
    txts: list[tuple[float, float, str, int]] = []

    def in_box(x: float, y: float) -> bool:
        return bx0 <= x <= bx1 and by0 <= y <= by1

    in_entities = False
    expect_sec = False
    etype = None
    pts: list[list[float]] = []
    x0 = y0 = x1 = y1 = r = a0 = a1 = None
    col = 7
    txt = ""

    def flush() -> None:
        nonlocal pts, x0, y0, x1, y1, r, a0, a1, col, txt
        if etype == "LINE" and None not in (x0, y0, x1, y1):
            if in_box(x0, y0) or in_box(x1, y1):
                segs.append((x0, y0, x1, y1, col))
        elif etype == "LWPOLYLINE" and len(pts) >= 2:
            if any(in_box(px, py) for px, py in pts):
                for i in range(len(pts) - 1):
                    segs.append((pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], col))
        elif etype == "CIRCLE" and None not in (x0, y0, r):
            if in_box(x0 - r, y0 - r) or in_box(x0 + r, y0 + r) or in_box(x0, y0):
                n = 24
                for k in range(n):
                    t0, t1 = 2 * math.pi * k / n, 2 * math.pi * (k + 1) / n
                    segs.append((x0 + r * math.cos(t0), y0 + r * math.sin(t0), x0 + r * math.cos(t1), y0 + r * math.sin(t1), col))
        elif etype in ("TEXT", "MTEXT") and None not in (x0, y0) and txt:
            if in_box(x0, y0):
                clean = re.sub(r"\{\\[^;]*;|\\[A-Za-z][^;]*;|\{|\}", "", txt).strip()
                if clean:
                    txts.append((x0, y0, clean[:28], col))
        pts = []
        x0 = y0 = x1 = y1 = r = a0 = a1 = None
        col = 7
        txt = ""

    with dxf_path.open("r", encoding="utf-8", errors="ignore") as f:
        while True:
            c = f.readline()
            if not c:
                break
            v = f.readline()
            if not v:
                break
            c = c.strip()
            v = v.strip()
            if c == "0":
                flush()
                if v == "SECTION":
                    expect_sec = True
                elif v == "ENDSEC":
                    in_entities = False
                    expect_sec = False
                elif in_entities:
                    etype = v
                else:
                    etype = None
                continue
            if expect_sec and c == "2":
                in_entities = (v == "ENTITIES")
                expect_sec = False
                continue
            if not in_entities or not etype:
                continue
            if c == "62":
                try:
                    col = int(v)
                except ValueError:
                    pass
            elif etype == "LINE":
                try:
                    if c == "10": x0 = float(v)
                    elif c == "20": y0 = float(v)
                    elif c == "11": x1 = float(v)
                    elif c == "21": y1 = float(v)
                except ValueError:
                    pass
            elif etype == "LWPOLYLINE":
                try:
                    if c == "10": pts.append([float(v), 0.0])
                    elif c == "20" and pts: pts[-1][1] = float(v)
                except ValueError:
                    pass
            elif etype == "CIRCLE":
                try:
                    if c == "10": x0 = float(v)
                    elif c == "20": y0 = float(v)
                    elif c == "40": r = float(v)
                except ValueError:
                    pass
            elif etype in ("TEXT", "MTEXT"):
                if c == "10" and x0 is None:
                    try: x0 = float(v)
                    except ValueError: pass
                elif c == "20" and y0 is None:
                    try: y0 = float(v)
                    except ValueError: pass
                elif c in ("1", "3"):
                    txt += v
    flush()

    cmap = {1: "#ff5555", 2: "#ffee55", 3: "#33ff55", 4: "#44ffff", 5: "#5599ff", 6: "#ff66ff"}
    fig, ax = plt.subplots(figsize=(14, 10), facecolor="#11161c")
    ax.set_facecolor("#11161c")
    for sx0, sy0, sx1, sy1, cidx in segs:
        is_g = (cidx == 3)
        clr = "#33ff55" if (is_g and highlight_green) else cmap.get(cidx, "#8a9bb0")
        lw = 1.8 if (is_g and highlight_green) else 0.7
        ax.plot([sx0, sx1], [sy0, sy1], color=clr, lw=lw)
    for tx, ty, label, _ in txts[:120]:
        ax.text(tx, ty, label, color="#ffdd66", fontsize=7)
    ax.set_xlim(bx0, bx1)
    ax.set_ylim(by0, by1)
    ax.set_aspect("equal")
    ax.grid(True, color="#22303c", lw=0.4)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out_png), dpi=150, bbox_inches="tight", facecolor="#11161c")
    plt.close(fig)
    return {"out_png": str(out_png), "bbox": bbox, "segments": len(segs), "texts": len(txts)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Render high-res dark crop from DXF around a tag or bbox.")
    parser.add_argument("dxf", type=Path)
    parser.add_argument("--bbox", type=str, default=None, help="x0,y0,x1,y1")
    parser.add_argument("--tag", type=str, default=None, help="Center crop around first exact text tag")
    parser.add_argument("--pad", type=float, default=15000.0, help="Half-width/height around --tag in mm")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--no-highlight-green", action="store_true")
    args = parser.parse_args()

    dxf_path = args.dxf.resolve()
    if args.bbox:
        vals = [float(x.strip()) for x in args.bbox.split(",")]
        bbox = (vals[0], vals[1], vals[2], vals[3])
    elif args.tag:
        ctr = _find_tag_center(dxf_path, args.tag)
        if not ctr:
            raise SystemExit(f"Tag '{args.tag}' not found in {dxf_path}")
        bbox = (ctr[0] - args.pad, ctr[1] - args.pad, ctr[0] + args.pad, ctr[1] + args.pad)
    else:
        raise SystemExit("Must pass --bbox or --tag")

    res = render_crop(dxf_path, bbox, args.out.resolve(), highlight_green=not args.no_highlight_green)
    print(res)


if __name__ == "__main__":
    main()
