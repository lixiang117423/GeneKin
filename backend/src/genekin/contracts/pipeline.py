"""契约 2：DAG 流水线步骤、7 道质控护栏与实时事件模型。"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class StepId(StrEnum):
    """基因家族单基因组标准 9 大模块标识。"""

    M1_CLEAN = "M1"
    M2_IDENTIFY = "M2"
    M3_PROPERTIES = "M3"
    M4_PHYLOGENY = "M4"
    M5_STRUCTURE = "M5"
    M6_SYNTENY = "M6"
    M7_SELECTION = "M7"
    M8_PROMOTER = "M8"
    M9_EXPRESSION = "M9"


class StepStatus(StrEnum):
    """DAG 节点执行状态。"""

    PENDING = "pending"
    RUNNING = "running"
    NEEDS_REVIEW = "needs_review"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class GuardrailLevel(StrEnum):
    """质控护栏告警级别。"""

    PASS = "pass"
    WARN = "warn"
    BLOCK = "block"


class GuardrailReport(BaseModel):
    """单条自动化质控护栏结果。"""

    guardrail_id: str = Field(description="例如 G1..G7")
    title: str
    level: GuardrailLevel
    summary: str
    metrics: dict[str, Any] = Field(default_factory=dict)
    actionable_hint: str = ""


class StepSpec(BaseModel):
    """静态步骤定义。"""

    step_id: StepId
    title: str
    title_en: str
    description: str
    depends_on: list[StepId] = Field(default_factory=list)
    guardrails: list[str] = Field(default_factory=list)
    optional: bool = False


class StepRunRecord(BaseModel):
    """某个项目下单个步骤的持久化运行状态。"""

    step_id: StepId
    status: StepStatus = StepStatus.PENDING
    cache_key: str = ""
    params: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_sec: float | None = None
    artifacts: list[str] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)
    guardrails: list[GuardrailReport] = Field(default_factory=list)
    error_message: str | None = None


class DAGRunStatus(BaseModel):
    """项目完整 DAG 执行视图。"""

    project_id: str
    overall_status: StepStatus
    steps: list[StepRunRecord]


class PipelineEvent(BaseModel):
    """通过 WebSocket 实时推送给前端的事件帧。"""

    event_type: str = Field(description="step_started / step_log / step_guardrail / step_completed / step_failed / dag_finished")
    project_id: str
    step_id: StepId | None = None
    message: str
    payload: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
