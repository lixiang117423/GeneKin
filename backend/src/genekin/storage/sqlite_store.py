"""SQLite 持久化存储层（项目、DAG 步骤状态与 PlotSpec）。"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from genekin.contracts.pipeline import StepId, StepRunRecord, StepStatus
from genekin.contracts.plot import PlotSpec
from genekin.contracts.workspace import ProjectMetadata, ProjectSummary


class SQLiteStore:
    """轻量单文件 SQLite 存储，零外部 ORM 依赖。"""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    project_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    species_name TEXT NOT NULL,
                    family_name TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    workspace_dir TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS step_runs (
                    project_id TEXT NOT NULL,
                    step_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    cache_key TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (project_id, step_id),
                    FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS plot_specs (
                    project_id TEXT NOT NULL,
                    figure_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (project_id, figure_id),
                    FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE
                );
                """
            )

    def save_project(self, project: ProjectMetadata) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO projects (
                    project_id, name, species_name, family_name, mode,
                    workspace_dir, payload_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id) DO UPDATE SET
                    name=excluded.name,
                    species_name=excluded.species_name,
                    family_name=excluded.family_name,
                    mode=excluded.mode,
                    payload_json=excluded.payload_json,
                    updated_at=excluded.updated_at
                """,
                (
                    project.project_id,
                    project.name,
                    project.species_name,
                    project.family_name,
                    project.mode.value,
                    project.workspace_dir,
                    project.model_dump_json(),
                    project.created_at.isoformat(),
                    now,
                ),
            )

    def get_project(self, project_id: str) -> ProjectMetadata | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM projects WHERE project_id = ?",
                (project_id,),
            ).fetchone()
        if row is None:
            return None
        return ProjectMetadata.model_validate_json(row["payload_json"])

    def list_projects(self) -> list[ProjectSummary]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT p.project_id, p.name, p.species_name, p.family_name, p.mode, p.updated_at,
                       COALESCE(SUM(CASE WHEN s.status = 'completed' THEN 1 ELSE 0 END), 0) AS completed_steps
                FROM projects p
                LEFT JOIN step_runs s ON p.project_id = s.project_id
                GROUP BY p.project_id
                ORDER BY p.updated_at DESC
                """
            ).fetchall()
        return [
            ProjectSummary(
                project_id=r["project_id"],
                name=r["name"],
                species_name=r["species_name"],
                family_name=r["family_name"],
                mode=r["mode"],
                completed_steps=int(r["completed_steps"]),
                total_steps=len(StepId),
                updated_at=datetime.fromisoformat(r["updated_at"]),
            )
            for r in rows
        ]

    def save_step_run(self, project_id: str, record: StepRunRecord) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO step_runs (project_id, step_id, status, cache_key, payload_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id, step_id) DO UPDATE SET
                    status=excluded.status,
                    cache_key=excluded.cache_key,
                    payload_json=excluded.payload_json,
                    updated_at=excluded.updated_at
                """,
                (
                    project_id,
                    record.step_id.value,
                    record.status.value,
                    record.cache_key,
                    record.model_dump_json(),
                    now,
                ),
            )
            conn.execute(
                "UPDATE projects SET updated_at = ? WHERE project_id = ?",
                (now, project_id),
            )

    def get_step_runs(self, project_id: str) -> dict[StepId, StepRunRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT step_id, payload_json FROM step_runs WHERE project_id = ?",
                (project_id,),
            ).fetchall()
        result: dict[StepId, StepRunRecord] = {}
        for row in rows:
            step = StepId(row["step_id"])
            result[step] = StepRunRecord.model_validate_json(row["payload_json"])
        for step in StepId:
            if step not in result:
                result[step] = StepRunRecord(step_id=step, status=StepStatus.PENDING)
        return result

    def save_plot_spec(self, project_id: str, spec: PlotSpec) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO plot_specs (project_id, figure_id, payload_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(project_id, figure_id) DO UPDATE SET
                    payload_json=excluded.payload_json,
                    updated_at=excluded.updated_at
                """,
                (project_id, spec.figure_id, spec.model_dump_json(), now),
            )

    def list_plot_specs(self, project_id: str) -> list[PlotSpec]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM plot_specs WHERE project_id = ? ORDER BY figure_id ASC",
                (project_id,),
            ).fetchall()
        return [PlotSpec.model_validate_json(r["payload_json"]) for r in rows]

    def get_plot_spec(self, project_id: str, figure_id: str) -> PlotSpec | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM plot_specs WHERE project_id = ? AND figure_id = ?",
                (project_id, figure_id),
            ).fetchone()
        if row is None:
            return None
        return PlotSpec.model_validate_json(row["payload_json"])

    def update_plot_spec_patch(self, project_id: str, figure_id: str, patch: dict) -> PlotSpec | None:
        current = self.get_plot_spec(project_id, figure_id)
        if current is None:
            return None
        merged = json.loads(current.model_dump_json())
        for key, value in patch.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key].update(value)
            else:
                merged[key] = value
        updated = PlotSpec.model_validate(merged)
        self.save_plot_spec(project_id, updated)
        return updated
