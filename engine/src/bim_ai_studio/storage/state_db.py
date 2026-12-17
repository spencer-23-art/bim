from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class StateDB:
    """SQLite persistence for versions, runs, resume checkpoints, element mappings, and modeling errors."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    project_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    source_dwg TEXT NOT NULL DEFAULT '',
                    current_version TEXT NOT NULL DEFAULT 'v1',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    sheet_id TEXT NOT NULL DEFAULT '',
                    stage TEXT NOT NULL,
                    status TEXT NOT NULL,
                    model_version TEXT NOT NULL DEFAULT 'v1',
                    checkpoint_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS element_mappings (
                    project_id TEXT NOT NULL,
                    business_id TEXT NOT NULL,
                    element_kind TEXT NOT NULL,
                    revit_element_id TEXT,
                    revit_unique_id TEXT,
                    payload_hash TEXT NOT NULL,
                    last_run_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (project_id, business_id)
                );

                CREATE TABLE IF NOT EXISTS modeling_errors (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    business_id TEXT NOT NULL,
                    element_kind TEXT NOT NULL,
                    error_code TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def upsert_project(self, project_id: str, name: str, source_dwg: str = "", version: str = "v1") -> None:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO projects (project_id, name, source_dwg, current_version, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(project_id) DO UPDATE SET
                    name = excluded.name,
                    source_dwg = CASE WHEN excluded.source_dwg != '' THEN excluded.source_dwg ELSE projects.source_dwg END,
                    current_version = excluded.current_version,
                    updated_at = excluded.updated_at
                """,
                (project_id, name, source_dwg, version, now),
            )

    def start_run(
        self,
        run_id: str,
        project_id: str,
        sheet_id: str = "",
        stage: str = "initialized",
        model_version: str = "v1",
    ) -> None:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO runs
                (run_id, project_id, sheet_id, stage, status, model_version, checkpoint_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'running', ?, '{}', ?, ?)
                """,
                (run_id, project_id, sheet_id, stage, model_version, now, now),
            )

    def update_run(
        self,
        run_id: str,
        stage: str,
        status: str,
        checkpoint: dict[str, Any] | None = None,
    ) -> None:
        now = _utc_now()
        with self._connect() as conn:
            if checkpoint is not None:
                conn.execute(
                    "UPDATE runs SET stage = ?, status = ?, checkpoint_json = ?, updated_at = ? WHERE run_id = ?",
                    (stage, status, json.dumps(checkpoint, ensure_ascii=False), now, run_id),
                )
            else:
                conn.execute(
                    "UPDATE runs SET stage = ?, status = ?, updated_at = ? WHERE run_id = ?",
                    (stage, status, now, run_id),
                )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if not row:
                return None
            out = dict(row)
            out["checkpoint"] = json.loads(out.pop("checkpoint_json") or "{}")
            return out

    def upsert_mapping(
        self,
        project_id: str,
        business_id: str,
        element_kind: str,
        revit_element_id: str | None,
        revit_unique_id: str | None,
        payload_hash: str,
        last_run_id: str,
        status: str,
    ) -> None:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO element_mappings
                (project_id, business_id, element_kind, revit_element_id, revit_unique_id, payload_hash, last_run_id, status, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id, business_id) DO UPDATE SET
                    revit_element_id = COALESCE(excluded.revit_element_id, element_mappings.revit_element_id),
                    revit_unique_id = COALESCE(excluded.revit_unique_id, element_mappings.revit_unique_id),
                    payload_hash = excluded.payload_hash,
                    last_run_id = excluded.last_run_id,
                    status = excluded.status,
                    updated_at = excluded.updated_at
                """,
                (
                    project_id,
                    business_id,
                    element_kind,
                    revit_element_id,
                    revit_unique_id,
                    payload_hash,
                    last_run_id,
                    status,
                    now,
                ),
            )

    def get_mappings(self, project_id: str) -> dict[str, dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM element_mappings WHERE project_id = ?",
                (project_id,),
            ).fetchall()
            return {r["business_id"]: dict(r) for r in rows}

    def mark_run_rolled_back(self, run_id: str) -> list[str]:
        now = _utc_now()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT business_id FROM element_mappings WHERE last_run_id = ? AND status != 'deleted'",
                (run_id,),
            ).fetchall()
            bids = [r["business_id"] for r in rows]
            conn.execute(
                "UPDATE element_mappings SET status = 'deleted', updated_at = ? WHERE last_run_id = ?",
                (now, run_id),
            )
            conn.execute(
                "UPDATE runs SET stage = 'rolled_back', status = 'rolled_back', updated_at = ? WHERE run_id = ?",
                (now, run_id),
            )
            return bids

    def record_modeling_error(
        self,
        run_id: str,
        business_id: str,
        element_kind: str,
        error_code: str,
        message: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO modeling_errors (run_id, business_id, element_kind, error_code, message, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (run_id, business_id, element_kind, error_code, message, _utc_now()),
            )

    def get_modeling_errors(self, run_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM modeling_errors WHERE run_id = ?", (run_id,)).fetchall()
            return [dict(r) for r in rows]
