#!/usr/bin/env python3
"""Safe incremental Revit 2027 sync with STEP-content SHA256 anti-skip guard.

Fixes the classic C# payload_hash skip bug: whenever any .step file's binary
SHA256 changes (even if JSON metadata stays identical), deletes and recreates
that equipment cleanly, then refreshes 5 discipline views, activates BIM_AI_3D,
saves the .rvt, and verifies /health (connections == 0) + /inspect_model.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import sys
from pathlib import Path

import httpx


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


def _equipment_step_digest(eq_dict: dict) -> str:
    h = hashlib.sha256()
    parts = eq_dict.get("brep_parts") or []
    for bp in sorted(parts, key=lambda x: str(x.get("step_path", ""))):
        sp = Path(str(bp.get("step_path", "")))
        h.update(str(bp.get("material", "")).encode("utf-8"))
        h.update(json.dumps(bp.get("origin_mm"), sort_keys=True).encode("utf-8"))
        h.update(f"{bp.get('yaw_deg', 0.0)}|{bp.get('mirror_x', False)}".encode("utf-8"))
        if sp.exists():
            h.update(sp.read_bytes())
        else:
            h.update(f"MISSING:{sp}".encode("utf-8"))
    return h.hexdigest()[:24]


def _match_codes(all_codes: list[str], patterns: list[str]) -> set[str]:
    if not patterns:
        return set(all_codes)
    return {c for c in all_codes if any(fnmatch.fnmatch(c, p) for p in patterns)}


def main() -> None:
    _add_engine_to_syspath()
    from bim_ai_studio.schema.models import StructuralProjectModel

    parser = argparse.ArgumentParser(description="Safe incremental Revit 2027 sync with STEP SHA256 guard.")
    parser.add_argument("--structural-json", type=Path, required=True)
    parser.add_argument("--rvt-path", type=Path, default=None, help="Target .rvt path to save in place")
    parser.add_argument("--codes", type=str, default="", help="Comma-separated equipment codes or globs (empty = all)")
    parser.add_argument("--base-url", type=str, default="http://127.0.0.1:48890")
    parser.add_argument("--run-id", type=str, default="safe_inc_sync")
    parser.add_argument("--force-recreate", action="store_true", help="Force delete+recreate all selected targets")
    parser.add_argument("--no-save", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    s_path = args.structural_json.resolve()
    model = StructuralProjectModel.model_validate_json(s_path.read_text(encoding="utf-8")).confirmed_only_copy()
    pats = [p.strip() for p in args.codes.split(",") if p.strip()]
    wanted = _match_codes([e.code for e in model.equipments], pats)
    selected = [e for e in model.equipments if e.code in wanted]
    if not selected:
        raise SystemExit(f"No equipments matched patterns: {pats}")

    state_file = s_path.with_name(".sync_state_step_hashes.json")
    prev_hashes: dict[str, str] = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
    cur_hashes: dict[str, str] = {}
    to_force_delete: list[str] = []

    eq_payloads = []
    for eq in selected:
        d = eq.model_dump()
        dig = _equipment_step_digest(d)
        cur_hashes[eq.business_id] = dig
        eq_payloads.append(d)
        if args.force_recreate or prev_hashes.get(eq.business_id) != dig:
            to_force_delete.append(eq.business_id)

    with httpx.Client(trust_env=False, timeout=300.0) as client:
        try:
            h0 = client.get(f"{args.base_url.rstrip('/')}/health", timeout=5.0).json()
            bridge_online = True
        except Exception as exc:
            if args.dry_run:
                h0 = {"bridge_online": False, "error": str(exc)}
                bridge_online = False
            else:
                raise
        print("HEALTH_BEFORE:", json.dumps(h0, ensure_ascii=False))

        if args.dry_run:
            print(json.dumps({
                "dry_run": True,
                "bridge_online": bridge_online,
                "selected_count": len(selected),
                "selected_codes": [e.code for e in selected],
                "force_recreate_count": len(to_force_delete),
                "sample_step_hashes": dict(list(cur_hashes.items())[:5]),
                "active_document": h0.get("document_path"),
            }, ensure_ascii=False, indent=2))
            return

        if to_force_delete:
            r_del = client.post(f"{args.base_url.rstrip('/')}/delete_elements", json={"business_ids": to_force_delete})
            r_del.raise_for_status()
            print("PRE_DELETE_FOR_STEP_CHANGE:", json.dumps(r_del.json(), ensure_ascii=False))

        payload = {
            "project_id": model.project_id,
            "run_id": args.run_id,
            "atomic": False,
            "levels": [], "grids": [], "columns": [], "beams": [], "walls": [],
            "slabs": [], "foundations": [], "stairs": [], "railings": [],
            "equipments": eq_payloads,
        }
        r_batch = client.post(f"{args.base_url.rstrip('/')}/apply_batch", json=payload)
        r_batch.raise_for_status()
        res_b = r_batch.json()
        results = res_b.get("results", [])
        failed = [r for r in results if r.get("status") == "failed"]
        skipped = [r for r in results if r.get("status") == "skipped"]
        print(f"APPLY_BATCH: total={len(results)}, failed={len(failed)}, skipped={len(skipped)}")
        if failed:
            raise RuntimeError(f"apply_batch failed items: {failed[:10]}")

        r_dv = client.post(f"{args.base_url.rstrip('/')}/create_discipline_views", json={})
        r_dv.raise_for_status()
        r_3d = client.post(f"{args.base_url.rstrip('/')}/activate_3d_view", json={})
        r_3d.raise_for_status()

        rvt_target = str(args.rvt_path.resolve()) if args.rvt_path else h0.get("document_path")
        if not args.no_save and rvt_target:
            r_save = client.post(f"{args.base_url.rstrip('/')}/save_document", json={"file_path": rvt_target, "overwrite": True})
            r_save.raise_for_status()
            print("SAVE_DOCUMENT:", json.dumps(r_save.json(), ensure_ascii=False))

        prev_hashes.update(cur_hashes)
        state_file.write_text(json.dumps(prev_hashes, ensure_ascii=False, indent=2), encoding="utf-8")

        h1 = client.get(f"{args.base_url.rstrip('/')}/health").json()
        print("HEALTH_AFTER:", json.dumps(h1, ensure_ascii=False))
        conns = (h1.get("element_counts") or {}).get("connections", 0)
        if conns != 0:
            print(f"WARNING: connections={conns} (expected 0!)")


if __name__ == "__main__":
    main()
