"""SQLite 持久化存储层（项目、DAG 步骤状态与 PlotSpec）。"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from genekin.ai.providers import get_provider_preset, infer_protocol, mask_api_key
from genekin.contracts.ai import (
    AIProviderConfig,
    AISettingsPublicView,
    AISettingsStored,
    AISettingsUpdateRequest,
    SavedProviderProfile,
    SavedProviderPublicView,
)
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

                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
        # 收紧本地 SQLite 文件权限，保护持久化 AI Key 不被同机其他用户读取
        try:
            if os.name != "nt" and self.db_path.exists():
                os.chmod(self.db_path, 0o600)
        except OSError:
            pass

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

    def delete_project(self, project_id: str) -> bool:
        """从工作区数据库移除项目及其步骤/图表配置记录（安全保留磁盘缓存目录不强制删档）。"""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM projects WHERE project_id = ?", (project_id,))
            conn.execute("DELETE FROM step_runs WHERE project_id = ?", (project_id,))
            conn.execute("DELETE FROM plot_specs WHERE project_id = ?", (project_id,))
            return cur.rowcount > 0

    def get_ai_settings_stored(self) -> AISettingsStored:
        """读取持久化全局 AI 设置（包含各供应商已保存凭据，仅供后端内部调用）。"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM app_settings WHERE key = 'ai_settings'"
            ).fetchone()
        if row is None:
            return AISettingsStored()
        try:
            return AISettingsStored.model_validate_json(row["payload_json"])
        except Exception:  # noqa: BLE001
            return AISettingsStored()

    def save_ai_settings_stored(self, settings: AISettingsStored) -> AISettingsStored:
        """持久化全局 AI 设置至 SQLite。"""
        now = datetime.now(timezone.utc)
        settings.updated_at = now
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO app_settings (key, payload_json, updated_at)
                VALUES ('ai_settings', ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    payload_json=excluded.payload_json,
                    updated_at=excluded.updated_at
                """,
                (settings.model_dump_json(), now.isoformat()),
            )
        return settings

    def update_ai_settings(self, patch: AISettingsUpdateRequest) -> AISettingsStored:
        """合并更新全局 AI 设置与各供应商凭据（未传 api_key 时保留已有密钥）。"""
        current = self.get_ai_settings_stored()
        if patch.active_provider is not None and patch.active_provider.strip():
            current.active_provider = patch.active_provider.strip().lower()
        if patch.temperature is not None:
            current.temperature = patch.temperature
        if patch.privacy_policy is not None:
            current.privacy_policy = patch.privacy_policy

        for raw_pid, p_patch in patch.providers.items():
            pid = raw_pid.strip().lower()
            if not pid:
                continue
            preset = get_provider_preset(pid)
            existing = current.providers.get(pid)
            base_url = (
                p_patch.base_url.strip()
                if p_patch.base_url is not None
                else (existing.base_url if existing and existing.base_url else (preset.base_url if preset else ""))
            )
            model = (
                p_patch.model.strip()
                if p_patch.model is not None
                else (existing.model if existing and existing.model else (preset.default_model if preset else ""))
            )
            protocol = infer_protocol(
                pid,
                base_url,
                p_patch.protocol if p_patch.protocol is not None else (existing.protocol if existing else None),
            )
            if p_patch.clear_api_key:
                api_key = ""
            elif p_patch.api_key is not None and p_patch.api_key.strip():
                api_key = p_patch.api_key.strip()
            else:
                api_key = existing.api_key if existing else ""

            current.providers[pid] = SavedProviderProfile(
                provider_name=pid,
                protocol=protocol,
                base_url=base_url,
                model=model,
                api_key=api_key,
            )

        return self.save_ai_settings_stored(current)

    def get_ai_settings_public(self) -> AISettingsPublicView:
        """构建返回给前端的安全配置视图（对 API Key 脱敏掩码）。"""
        stored = self.get_ai_settings_stored()
        public_profiles: dict[str, SavedProviderPublicView] = {}
        for pid, prof in stored.providers.items():
            public_profiles[pid] = SavedProviderPublicView(
                provider_name=pid,
                protocol=infer_protocol(pid, prof.base_url, prof.protocol),
                base_url=prof.base_url,
                model=prof.model,
                has_api_key=bool(prof.api_key.strip()),
                masked_api_key=mask_api_key(prof.api_key),
            )

        active_id = stored.active_provider
        active_prof = stored.providers.get(active_id)
        preset = get_provider_preset(active_id)
        active_url = (active_prof.base_url if active_prof and active_prof.base_url else (preset.base_url if preset else ""))
        active_model = (active_prof.model if active_prof and active_prof.model else (preset.default_model if preset else ""))
        active_protocol = infer_protocol(
            active_id,
            active_url,
            active_prof.protocol if active_prof else None,
        )
        is_local = (preset is not None and not preset.requires_api_key) or (
            "127.0.0.1" in active_url or "localhost" in active_url
        )
        configured = bool((active_prof and active_prof.api_key.strip()) or (active_prof is not None and is_local))
        return AISettingsPublicView(
            active_provider=active_id,
            temperature=stored.temperature,
            privacy_policy=stored.privacy_policy,
            configured=configured,
            active_model=active_model,
            active_base_url=active_url,
            active_protocol=active_protocol,
            providers=public_profiles,
            updated_at=stored.updated_at,
        )

    def resolve_effective_provider(
        self,
        override: AIProviderConfig | None = None,
    ) -> AIProviderConfig | None:
        """优先合并本次请求参数与持久化设置，实现“设置一次，后续自动复用”。"""
        stored = self.get_ai_settings_stored()
        if override is not None:
            pid = override.provider_name.strip().lower()
            saved_prof = stored.providers.get(pid)
            preset = get_provider_preset(pid)
            api_key = override.api_key.strip() or (saved_prof.api_key.strip() if saved_prof else "")
            base_url = (
                override.base_url.strip()
                or (saved_prof.base_url if saved_prof else "")
                or (preset.base_url if preset else "")
            )
            model = (
                override.model.strip()
                or (saved_prof.model if saved_prof else "")
                or (preset.default_model if preset else "")
            )
            protocol = infer_protocol(
                pid,
                base_url,
                override.protocol or (saved_prof.protocol if saved_prof else None),
            )
            return AIProviderConfig(
                provider_name=pid,
                protocol=protocol,
                base_url=base_url,
                model=model,
                api_key=api_key,
                temperature=override.temperature,
                privacy_policy=override.privacy_policy,
            )

        active_id = stored.active_provider.strip().lower()
        saved_prof = stored.providers.get(active_id)
        if saved_prof is None:
            return None
        preset = get_provider_preset(active_id)
        base_url = saved_prof.base_url.strip() or (preset.base_url if preset else "")
        model = saved_prof.model.strip() or (preset.default_model if preset else "")
        protocol = infer_protocol(active_id, base_url, saved_prof.protocol)
        is_local = (preset is not None and not preset.requires_api_key) or (
            "127.0.0.1" in base_url or "localhost" in base_url
        )
        if not saved_prof.api_key.strip() and not is_local:
            return None
        return AIProviderConfig(
            provider_name=active_id,
            protocol=protocol,
            base_url=base_url,
            model=model,
            api_key=saved_prof.api_key.strip(),
            temperature=stored.temperature,
            privacy_policy=stored.privacy_policy,
        )
