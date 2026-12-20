"""契约 4：AI 零幻觉证据上下文（Grounded Context）、多供应商持久化配置、问答与隐私网关协议。"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field


class PrivacyPolicy(StrEnum):
    """发往外部 LLM 的数据脱敏级别。"""

    STRICT_SUMMARY = "strict_summary"  # 默认：仅发送统计摘要与重命名基因编号，绝不发送任何原始序列
    STANDARD_METADATA = "standard_metadata"  # 允许发送基因注释描述，依然禁止发送原始 DNA/蛋白序列


class AIProviderConfig(BaseModel):
    """多供应商统一 AI 调用配置（支持 OpenAI 兼容 / Anthropic 原生 / Google Gemini）。"""

    provider_name: str = Field(
        default="deepseek",
        description="deepseek | qwen | zhipu | moonshot | doubao | siliconflow | minimax | openai | anthropic | gemini | openrouter | groq | xai | ollama | custom",
    )
    protocol: Literal["openai_compatible", "anthropic", "gemini"] = Field(
        default="openai_compatible",
        description="底层调用协议：openai_compatible | anthropic | gemini",
    )
    base_url: str = Field(default="https://api.deepseek.com/v1")
    model: str = Field(default="deepseek-flash")
    api_key: str = Field(default="", description="运行时密钥，严禁写入项目导出包与日志")
    temperature: float = Field(default=0.2, ge=0.0, le=1.5)
    privacy_policy: PrivacyPolicy = PrivacyPolicy.STRICT_SUMMARY


class SavedProviderProfile(BaseModel):
    """单个供应商持久化到本地设置数据库的独立凭据与端点配置。"""

    provider_name: str
    protocol: Literal["openai_compatible", "anthropic", "gemini"] = "openai_compatible"
    base_url: str = ""
    model: str = ""
    api_key: str = ""


class SavedProviderPublicView(BaseModel):
    """返给前端的安全视图（仅返回脱敏掩码与是否已存状态，避免明文常驻状态栏）。"""

    provider_name: str
    protocol: Literal["openai_compatible", "anthropic", "gemini"] = "openai_compatible"
    base_url: str = ""
    model: str = ""
    has_api_key: bool = False
    masked_api_key: str = ""


class AISettingsStored(BaseModel):
    """存储在 ~/.genekin/genekin.sqlite3 中的全局 AI 设置（一次保存、跨会话复用）。"""

    active_provider: str = "deepseek"
    temperature: float = Field(default=0.2, ge=0.0, le=1.5)
    privacy_policy: PrivacyPolicy = PrivacyPolicy.STRICT_SUMMARY
    providers: dict[str, SavedProviderProfile] = Field(default_factory=dict)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AISettingsPublicView(BaseModel):
    """GET /settings/ai 返回的安全视图。"""

    active_provider: str = "deepseek"
    temperature: float = 0.2
    privacy_policy: PrivacyPolicy = PrivacyPolicy.STRICT_SUMMARY
    configured: bool = False
    active_model: str = "deepseek-flash"
    active_base_url: str = "https://api.deepseek.com/v1"
    active_protocol: Literal["openai_compatible", "anthropic", "gemini"] = "openai_compatible"
    providers: dict[str, SavedProviderPublicView] = Field(default_factory=dict)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ProviderProfilePatch(BaseModel):
    """更新单个供应商时的增量字段（api_key 为 None 表示保留原已保存密钥；空字符串且 clear_api_key=True 才清除）。"""

    protocol: Literal["openai_compatible", "anthropic", "gemini"] | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None
    clear_api_key: bool = False


class AISettingsUpdateRequest(BaseModel):
    """PUT /settings/ai 更新持久化全局 AI 设置请求体。"""

    active_provider: str | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=1.5)
    privacy_policy: PrivacyPolicy | None = None
    providers: dict[str, ProviderProfilePatch] = Field(default_factory=dict)


class AITestConnectionRequest(BaseModel):
    """测试当前或待保存 AI 供应商连通性的请求体。"""

    provider_name: str
    protocol: Literal["openai_compatible", "anthropic", "gemini"] | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None  # 若留空则自动读取该供应商已保存密钥


class AITestConnectionResponse(BaseModel):
    """AI 连通性测试结果。"""

    ok: bool
    provider_name: str
    protocol: str
    model: str
    latency_ms: int
    message: str
    reply_preview: str = ""


class AIModelListRequest(BaseModel):
    """自动拉取指定供应商可用模型列表的请求体。"""

    provider_name: str
    protocol: Literal["openai_compatible", "anthropic", "gemini"] | None = None
    base_url: str | None = None
    api_key: str | None = None  # 若留空则自动读取该供应商已保存密钥


class AIModelOption(BaseModel):
    """单个可用模型的调用 ID 与规范展示名称（严格分离，避免展示名污染调用 ID）。"""

    id: str
    name: str = ""
    release_date: str = ""


class AIModelListResponse(BaseModel):
    """自动获取的模型列表响应（支持实时 API、models.dev 目录同步与内置预设回退）。"""

    ok: bool
    provider_name: str
    protocol: str
    source: Literal["live_api", "catalog_sync", "preset_fallback"]
    models: list[str] = Field(default_factory=list)
    model_items: list[AIModelOption] = Field(default_factory=list)
    default_model: str = ""
    message: str = ""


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


class AIChatMessage(BaseModel):
    """多轮科研问答单条历史消息。"""

    role: Literal["user", "assistant"]
    content: str


class AIChatRequest(BaseModel):
    """基于本项目真实分析结果的自然语言多轮问答请求体。"""

    question: str = Field(min_length=1, max_length=4000)
    scope: str = Field(default="global")
    language: str = Field(default="zh", pattern="^(zh|en)$")
    history: list[AIChatMessage] = Field(default_factory=list)
    provider: AIProviderConfig | None = None


class AIChatResponse(BaseModel):
    """基于分析结果的零幻觉问答响应。"""

    answer: str
    mode: Literal["live_llm", "local_grounded_qa"]
    provider_used: str = ""
    model_used: str = ""
    citations: list[EvidenceCitation] = Field(default_factory=list)
    matched_genes: list[dict[str, Any]] = Field(default_factory=list)
    suggested_questions: list[str] = Field(default_factory=list)
    tool_actions: list[dict[str, Any]] = Field(default_factory=list)
    warning: str | None = None
