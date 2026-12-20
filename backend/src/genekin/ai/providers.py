"""多供应商 AI 预设目录与协议路由定义（前后端共享单一真相源）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ProviderProtocol = Literal["openai_compatible", "anthropic", "gemini"]


class AIProviderPreset(BaseModel):
    """单个 AI 供应商的默认端点、推荐模型与协议元数据。"""

    provider_id: str
    display_name: str
    display_name_zh: str
    category: Literal["china", "global", "local", "custom"]
    protocol: ProviderProtocol = "openai_compatible"
    base_url: str
    default_model: str
    recommended_models: list[str] = Field(default_factory=list)
    requires_api_key: bool = True
    key_placeholder: str = "sk-..."
    docs_hint: str = ""


AI_PROVIDER_PRESETS: tuple[AIProviderPreset, ...] = (
    AIProviderPreset(
        provider_id="deepseek",
        display_name="DeepSeek",
        display_name_zh="DeepSeek (深度求索)",
        category="china",
        protocol="openai_compatible",
        base_url="https://api.deepseek.com/v1",
        default_model="deepseek-flash",
        recommended_models=["deepseek-flash", "deepseek-v4-pro", "deepseek-v4-flash", "deepseek-chat", "deepseek-reasoner"],
        key_placeholder="sk-...",
    ),
    AIProviderPreset(
        provider_id="qwen",
        display_name="Qwen (Alibaba DashScope)",
        display_name_zh="通义千问 (阿里云百炼)",
        category="china",
        protocol="openai_compatible",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        default_model="qwen4-35b-a3b",
        recommended_models=["qwen4-35b-a3b", "qwen3.8-omni-flash", "qwen3.5-27b", "qwen-plus", "qwen-max"],
        key_placeholder="sk-...",
    ),
    AIProviderPreset(
        provider_id="zhipu",
        display_name="Zhipu GLM",
        display_name_zh="智谱清言 (GLM)",
        category="china",
        protocol="openai_compatible",
        base_url="https://open.bigmodel.cn/api/paas/v4",
        default_model="glm-5.4",
        recommended_models=["glm-5.4", "glm-5.3", "glm-5.3-flash", "glm-5.2", "glm-4.7"],
        key_placeholder="...",
    ),
    AIProviderPreset(
        provider_id="moonshot",
        display_name="Moonshot (Kimi)",
        display_name_zh="月之暗面 (Kimi)",
        category="china",
        protocol="openai_compatible",
        base_url="https://api.moonshot.cn/v1",
        default_model="kimi-k3.1-pro",
        recommended_models=["kimi-k3.1-pro", "kimi-k3.1-pro-highspeed", "kimi-k3", "kimi-k2.7-code"],
        key_placeholder="sk-...",
    ),
    AIProviderPreset(
        provider_id="doubao",
        display_name="Volcengine Ark (Doubao)",
        display_name_zh="字节豆包 (火山方舟)",
        category="china",
        protocol="openai_compatible",
        base_url="https://ark.cn-beijing.volces.com/api/v3",
        default_model="doubao-seed-2-2-turbo-261215",
        recommended_models=["doubao-seed-2-2-turbo-261215", "deepseek-v4-1-flash-261214", "glm-5-4-261123"],
        key_placeholder="...",
    ),
    AIProviderPreset(
        provider_id="siliconflow",
        display_name="SiliconFlow",
        display_name_zh="硅基流动 (SiliconFlow)",
        category="china",
        protocol="openai_compatible",
        base_url="https://api.siliconflow.cn/v1",
        default_model="deepseek-ai/DeepSeek-V4.1-Flash",
        recommended_models=[
            "deepseek-ai/DeepSeek-V4.1-Flash",
            "zai-org/GLM-5.3",
            "Qwen/Qwen3.8-27B",
        ],
        key_placeholder="sk-...",
    ),
    AIProviderPreset(
        provider_id="minimax",
        display_name="MiniMax",
        display_name_zh="MiniMax",
        category="china",
        protocol="openai_compatible",
        base_url="https://api.minimax.io/v1",
        default_model="MiniMax-M4",
        recommended_models=["MiniMax-M4", "MiniMax-M4-Highspeed", "MiniMax-M3.1-Flash"],
        key_placeholder="eyJ...",
    ),
    AIProviderPreset(
        provider_id="openai",
        display_name="OpenAI",
        display_name_zh="OpenAI (GPT)",
        category="global",
        protocol="openai_compatible",
        base_url="https://api.openai.com/v1",
        default_model="gpt-6.3-astra",
        recommended_models=["gpt-6.3-astra", "gpt-6.2-astra", "gpt-6-luna", "gpt-5.4", "gpt-4.1-mini"],
        key_placeholder="sk-...",
    ),
    AIProviderPreset(
        provider_id="anthropic",
        display_name="Anthropic (Claude)",
        display_name_zh="Anthropic (Claude)",
        category="global",
        protocol="anthropic",
        base_url="https://api.anthropic.com/v1",
        default_model="claude-sonnet-5-5",
        recommended_models=[
            "claude-sonnet-5-5",
            "claude-opus-5-5",
            "claude-haiku-5-5",
            "claude-sonnet-4-5",
        ],
        key_placeholder="sk-ant-...",
    ),
    AIProviderPreset(
        provider_id="gemini",
        display_name="Google Gemini",
        display_name_zh="Google Gemini",
        category="global",
        protocol="openai_compatible",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        default_model="gemini-helium",
        recommended_models=["gemini-helium", "gemini-4-neon", "gemini-4-hydrogen", "gemini-3.6-flash", "gemini-2.5-flash"],
        key_placeholder="AIza...",
    ),
    AIProviderPreset(
        provider_id="openrouter",
        display_name="OpenRouter",
        display_name_zh="OpenRouter (聚合网关)",
        category="global",
        protocol="openai_compatible",
        base_url="https://openrouter.ai/api/v1",
        default_model="google/gemini-helium",
        recommended_models=[
            "google/gemini-helium",
            "anthropic/claude-sonnet-5-5",
            "openai/gpt-6.3-astra",
            "deepseek/deepseek-v4-pro",
        ],
        key_placeholder="sk-or-...",
    ),
    AIProviderPreset(
        provider_id="groq",
        display_name="Groq",
        display_name_zh="Groq (高速推理)",
        category="global",
        protocol="openai_compatible",
        base_url="https://api.groq.com/openai/v1",
        default_model="qwen/qwen3.8-27b",
        recommended_models=["qwen/qwen3.8-27b", "openai/gpt-oss-120b", "llama-3.3-70b-versatile"],
        key_placeholder="gsk_...",
    ),
    AIProviderPreset(
        provider_id="xai",
        display_name="xAI (Grok)",
        display_name_zh="xAI (Grok)",
        category="global",
        protocol="openai_compatible",
        base_url="https://api.x.ai/v1",
        default_model="grok-4.7",
        recommended_models=["grok-4.7", "grok-4.6", "grok-4.5"],
        key_placeholder="xai-...",
    ),
    AIProviderPreset(
        provider_id="magpie",
        display_name="Magpie Local Gateway",
        display_name_zh="Magpie 本地网关",
        category="local",
        protocol="openai_compatible",
        base_url="http://127.0.0.1:3425/v1",
        default_model="",
        recommended_models=[],
        requires_api_key=False,
        key_placeholder="(默认留空；若开启网关鉴权则填 Gateway Key)",
    ),
    AIProviderPreset(
        provider_id="ollama",
        display_name="Ollama / LM Studio (Local)",
        display_name_zh="本地 Ollama / LM Studio",
        category="local",
        protocol="openai_compatible",
        base_url="http://127.0.0.1:11434/v1",
        default_model="qwen2.5:14b",
        recommended_models=["qwen2.5:14b", "deepseek-r1:14b", "llama3.1:8b"],
        requires_api_key=False,
        key_placeholder="(本地模型可留空)",
    ),
    AIProviderPreset(
        provider_id="custom",
        display_name="Custom OpenAI / Relay API",
        display_name_zh="自定义兼容接口 / 中转站",
        category="custom",
        protocol="openai_compatible",
        base_url="https://api.openai.com/v1",
        default_model="gpt-4o-mini",
        recommended_models=[],
        requires_api_key=True,
        key_placeholder="sk-...",
    ),
)

PROVIDER_PRESET_MAP: dict[str, AIProviderPreset] = {
    preset.provider_id: preset for preset in AI_PROVIDER_PRESETS
}


def list_provider_presets() -> list[AIProviderPreset]:
    """返回全部内置 AI 供应商预设列表。"""
    return list(AI_PROVIDER_PRESETS)


def get_provider_preset(provider_id: str) -> AIProviderPreset | None:
    """按 ID 查询内置 AI 供应商预设。"""
    return PROVIDER_PRESET_MAP.get(provider_id.strip().lower())


def infer_protocol(provider_name: str, base_url: str, explicit_protocol: str | None = None) -> ProviderProtocol:
    """结合显式声明、供应商 ID 与端点 URL 自动推断真实调用协议。"""
    if explicit_protocol in ("openai_compatible", "anthropic", "gemini"):
        return explicit_protocol  # type: ignore[return-value]
    low_name = provider_name.strip().lower()
    low_url = base_url.strip().lower()
    if low_name == "anthropic" or "api.anthropic.com" in low_url:
        return "anthropic"
    if ("generativelanguage.googleapis.com" in low_url and "/openai" not in low_url) or (
        low_name == "gemini" and "/openai" not in low_url and low_url
    ):
        return "gemini"
    preset = get_provider_preset(low_name)
    if preset is not None:
        return preset.protocol
    return "openai_compatible"


def mask_api_key(api_key: str) -> str:
    """返回脱敏后的密钥预览（供 UI 展示已保存状态，不回显完整明文）。"""
    clean = api_key.strip()
    if not clean:
        return ""
    if len(clean) <= 8:
        return f"{clean[:2]}***{clean[-2:]}" if len(clean) >= 4 else "****"
    return f"{clean[:4]}...{clean[-4:]}"
