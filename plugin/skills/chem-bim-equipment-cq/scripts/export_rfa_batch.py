#!/usr/bin/env python3
"""Batch-export CadQuery BRep masters to Revit .rfa library with zero-proxy and backup cleanup."""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path


def _add_engine_to_syspath() -> None:
    plugin_root = Path(__file__).resolve().parents[3]
    cfg_file = plugin_root / "platform_root.json"
    if cfg_file.exists():
        cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
        eng_src = Path(cfg["engine_src"])
    else:
        eng_src = Path(os.environ.get("BIM_AI_ENGINE_ROOT") or (plugin_root.parent / "engine")) / "src"
    if str(eng_src) not in sys.path:
        sys.path.insert(0, str(eng_src))


def main() -> None:
    _add_engine_to_syspath()
    from bim_ai_studio.cadquery_models.export_rfa_library import (
        DEFAULT_C10101_MANIFEST,
        DEFAULT_LIBRARY_ROOT,
        build_export_items,
        cleanup_backup_rfas,
        export_via_revit,
        write_library_index,
    )

    parser = argparse.ArgumentParser(description="Export CadQuery BRep masters to Revit .rfa library safely.")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_LIBRARY_ROOT)
    parser.add_argument("--masters-dir", type=Path, required=True)
    parser.add_argument("--structural-json", type=Path, required=True)
    parser.add_argument("--c10101-manifest", type=Path, default=DEFAULT_C10101_MANIFEST)
    parser.add_argument("--base-url", type=str, default="http://127.0.0.1:48890")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--only", type=str, default="")
    parser.add_argument("--no-overwrite", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    only = {k.strip() for k in args.only.split(",") if k.strip()} or None
    items = build_export_items(
        args.out_dir.resolve(),
        master_dir=args.masters_dir.resolve(),
        structural_path=args.structural_json.resolve(),
        c10101_manifest_path=args.c10101_manifest.resolve(),
        only_keys=only,
    )

    if args.dry_run:
        cats: dict[str, int] = defaultdict(int)
        for it in items:
            cats[it["category_group"]] += 1
        print(json.dumps({"total_families": len(items), "categories": dict(sorted(cats.items()))}, ensure_ascii=False, indent=2))
        return

    resps = export_via_revit(
        items,
        base_url=args.base_url,
        overwrite=not args.no_overwrite,
        batch_size=args.batch_size,
    )
    write_library_index(args.out_dir.resolve(), items, resps)
    removed = cleanup_backup_rfas(args.out_dir.resolve())
    print(json.dumps({
        "total_exported": sum(r.get("exported_count", 0) for r in resps),
        "total_failed": sum(r.get("failed_count", 0) for r in resps),
        "cleaned_backups": len(removed),
        "out_dir": str(args.out_dir.resolve()),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
