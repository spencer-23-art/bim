#!/usr/bin/env python3
"""Pure-Python streaming DXF inspector for huge (100MB+) industrial drawings.

Avoids ezdxf.readfile() MemoryError by scanning DXF tag-value pairs sequentially.
Extracts layers, color-3 (green) process chute candidates, block names, and
tag/section text coordinates.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


def inspect_dxf_stream(dxf_path: Path, tags_regex: str) -> dict:
    pattern = re.compile(tags_regex)
    section_re = re.compile(r"^[A-Z]-\s*[A-Z]|剖视|EL[-+]?\d+\.\d+|±0\.000")

    entity_counts: Counter[str] = Counter()
    layer_counts: Counter[str] = Counter()
    green_layers: Counter[str] = Counter()
    block_counts: Counter[str] = Counter()
    matched_tags: list[dict] = []
    section_labels: list[dict] = []

    in_entities = False
    expect_section_name = False
    etype: str | None = None
    layer = "0"
    col = 256
    x0: float | None = None
    y0: float | None = None
    txt = ""
    bname = ""

    def flush() -> None:
        nonlocal etype, layer, col, x0, y0, txt, bname
        if not etype:
            return
        entity_counts[etype] += 1
        layer_counts[layer] += 1
        if col == 3 and etype in ("LINE", "LWPOLYLINE", "POLYLINE", "SPLINE", "ARC"):
            green_layers[layer] += 1
        if etype == "INSERT" and bname:
            block_counts[bname] += 1
        if etype in ("TEXT", "MTEXT") and txt and x0 is not None and y0 is not None:
            clean = re.sub(r"\{\\[^;]*;|\\[A-Za-z][^;]*;|\{|\}", "", txt).strip()
            if pattern.search(clean):
                matched_tags.append({"text": clean[:80], "x": round(x0, 1), "y": round(y0, 1), "layer": layer, "col": col})
            elif section_re.search(clean):
                section_labels.append({"text": clean[:60], "x": round(x0, 1), "y": round(y0, 1), "layer": layer})
        etype = None
        layer = "0"
        col = 256
        x0 = None
        y0 = None
        txt = ""
        bname = ""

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
                    expect_section_name = True
                elif v == "ENDSEC":
                    in_entities = False
                    expect_section_name = False
                elif in_entities:
                    etype = v
                continue

            if expect_section_name and c == "2":
                in_entities = (v == "ENTITIES")
                expect_section_name = False
                continue

            if not in_entities or not etype:
                continue

            if c == "8":
                layer = v
            elif c == "62":
                try:
                    col = int(v)
                except ValueError:
                    pass
            elif c == "2" and etype == "INSERT" and not bname:
                bname = v
            elif c == "10" and x0 is None:
                try:
                    x0 = float(v)
                except ValueError:
                    pass
            elif c == "20" and y0 is None:
                try:
                    y0 = float(v)
                except ValueError:
                    pass
            elif c in ("1", "3") and etype in ("TEXT", "MTEXT"):
                txt += v

    flush()

    by_tag: dict[str, list[dict]] = defaultdict(list)
    for item in matched_tags:
        for m in pattern.findall(item["text"]):
            key = m if isinstance(m, str) else m[0]
            by_tag[key].append({"x": item["x"], "y": item["y"], "layer": item["layer"], "text": item["text"]})

    return {
        "dxf_path": str(dxf_path),
        "size_mb": round(dxf_path.stat().st_size / (1024 * 1024), 2),
        "entity_counts": dict(entity_counts.most_common()),
        "top_layers": dict(layer_counts.most_common(30)),
        "green_col3_entity_layers": dict(green_layers.most_common(25)),
        "top_blocks": dict(block_counts.most_common(30)),
        "unique_matched_tags": sorted(by_tag.keys()),
        "tag_locations": dict(sorted(by_tag.items())),
        "section_and_elevation_labels": section_labels[:250],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Streaming DXF inspector (zero MemoryError on 200MB+ DXF).")
    parser.add_argument("dxf", type=Path, help="Input ASCII DXF file")
    parser.add_argument("--tags-regex", default=r"\b[A-Z]{1,3}[-_]?\d{3,5}[A-Z]?\b", help="Universal regex for equipment tags (e.g. P-101A, DR-201, M10116)")
    parser.add_argument("--out", type=Path, default=None, help="Optional JSON output path")
    args = parser.parse_args()

    res = inspect_dxf_stream(args.dxf.resolve(), args.tags_regex)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {
        "size_mb": res["size_mb"],
        "entity_counts": res["entity_counts"],
        "green_col3_entity_layers": res["green_col3_entity_layers"],
        "unique_matched_tags_count": len(res["unique_matched_tags"]),
        "unique_matched_tags": res["unique_matched_tags"][:60],
        "section_labels_sample": res["section_and_elevation_labels"][:20],
        "out_json": str(args.out) if args.out else None,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
