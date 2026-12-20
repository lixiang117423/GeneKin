"""契约 4：AI 零幻觉证据上下文（Grounded Context）、隐私网关与工具调用协议。"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class PrivacyPolicy(StrEnum):
    """发往外部 LLM 的数据脱敏级别。"""

    STRICT_SUMMARY = "strict_summary"  # 默认：仅发送统计摘要与重命名基因编号，绝不发送任何原始序列
    STANDARD_METADATA = "standard_metadata"  # 允许发送基因注释描述，依然禁止发送原始 DNA/蛋白序列


class AIProviderConfig(BaseModel):
    """通用 OpenAI-Compatible 模型接入配置（兼容 DeepSeek / Qwen / OpenAI / 硅基流动 / Ollama /v1）。"""

    provider_name: str = Field(default="deepseek", description="deepseek | qwen | openai | siliconflow | ollama | custom")
    base_url: str = Field(default="https://api.deepseek.com/v1")
    model: str = Field(default="deepseek-chat")
    api_key: str = Field(default="", description="运行时密钥，不写入项目导出包与日志")
    temperature: float = Field(default=0.2, ge=0.0, le=1.5)
    privacy_policy: PrivacyPolicy = PrivacyPolicy.STRICT_SUMMARY


class EvidenceCitation(BaseModel):
    """每条 AI 结论绑定的真实结构化统计锚点。"""

    ref_id: str = Field(description="例如 M2.confirmed_count 或 M7.positive_selection_pairs")
    step_id: str
    label: str
    value: Any


class AIGroundedContext(BaseModel):
    """后端组装并喂给 AI 的确定性事实包（严禁包含原始核酸/蛋白序列）。"""

    project_id: str
    species_name: str
    family_name: str
    scope: str = Field(description="global 或具体模块/图表 ID，例如 M2 / fig1_composite")
    privacy_policy: PrivacyPolicy = PrivacyPolicy.STRICT_SUMMARY
    facts: dict[str, Any] = Field(default_factory=dict)
    citations: list[EvidenceCitation] = Field(default_factory=list)
    guardrail_warnings: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AIInterpretRequest(BaseModel):
    """前端触发单图/全局 AI 解读或自然语言问答的请求体。"""

    scope: str = Field(default="global")
    question: str = Field(default="", description="留空则执行该模块/图表的标准深度科研解读")
    language: str = Field(default="zh", description="zh | en")
    provider: AIProviderConfig | None = None


class AIInterpretResponse(BaseModel):
    """结构化 AI 解读响应。"""

    scope: str
    mode: str = Field(description="live_llm | offline_deterministic_fallback")
    summary: str
    key_findings: list[str] = Field(default_factory=list)
    candidate_genes: list[dict[str, Any]] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    citations: list[EvidenceCitation] = Field(default_factory=list)
    tool_actions: list[dict[str, Any]] = Field(default_factory=list)
