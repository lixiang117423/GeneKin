"""Magpie 风格 AI 模型发现、过滤、规范命名与 models.dev 目录缓存引擎。

核心机制参考 Magpie (`internal/catalog` & `internal/provider`)：
1. 多候选 URL 探测（自动剥离 /chat/completions 等路径、区分带/不带版本号、配对 Google AI Studio 原生 /v1beta/models）。
2. 双鉴权头兼容与单头降级（Bearer / x-api-key + anthropic-version / x-goog-api-key）与自动分页（after_id / pageToken）。
3. 严格区分调用 ID (`id`) 与展示名 (`name`)，自动剥离 Google `models/` 前缀，过滤非文本对话模型（embed/tts/image/video/audio/whisper 等）。
4. 异步拉取并本地缓存 `https://models.dev/api.json`（24h TTL，离线静默降级），用于补全规范展示名、按发布日期优先排序及未填 Key 时的最新目录展示。
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import httpx

from genekin.contracts.ai import AIModelOption

MODELS_DEV_URL = "https://models.dev/api.json"
MODELS_DEV_TTL_SEC = 24 * 3600

# GeneKin provider_id -> models.dev 供应商键（按优先级排列）
PROVIDER_TO_MODELS_DEV: dict[str, tuple[str, ...]] = {
    "deepseek": ("deepseek",),
    "qwen": ("alibaba-cn", "alibaba"),
    "zhipu": ("zhipuai", "zhipuai-coding-plan"),
    "moonshot": ("moonshotai-cn", "moonshotai"),
    "doubao": ("volcengine",),
    "siliconflow": ("siliconflow-cn", "siliconflow"),
    "minimax": ("minimax-cn", "minimax"),
    "openai": ("openai",),
    "anthropic": ("anthropic",),
    "gemini": ("google",),
    "openrouter": ("openrouter",),
    "groq": ("groq",),
    "xai": ("xai",),
}

# 参考 Magpie catalog.textModel：过滤非文本对话类模型
_NON_CHAT_SUBSTRINGS: tuple[str, ...] = (
    "embed",
    "rerank",
    "-tts",
    "tts-",
    "speech",
    "transcribe",
    "transcription",
    "whisper",
    "dall-e",
    "sora",
    "flux",
    "sdxl",
    "wanx",
    "wan2",
    "cogview",
    "hidream",
    "imagine",
    "moderation",
    "realtime",
    "-audio",
    "audio-",
    "-live",
    "robotics",
    "computer-use",
    "deep-research",
    "-batch",
    "imagen",
    "veo-",
    "nano-banana",
    "image-preview",
    "image-gen",
    "-image",
    "-video",
    "video-",
    "babbage",
    "davinci",
    "text-similarity",
    "text-search",
    "code-search",
)

_NON_CHAT_EXACT: frozenset[str] = frozenset({"aqa", "tts-1", "tts-1-hd", "whisper-1"})

_VERSION_SUFFIX_RE = re.compile(r"/v\d+(?:alpha\d*|beta\d*)?$", re.IGNORECASE)
_TRAILING_ENDPOINT_RE = re.compile(
    r"/(?:chat/completions|completions|messages|responses|models|embeddings)$",
    re.IGNORECASE,
)

# 进程级缓存（避免频繁读磁盘与重复网络请求）
_CACHE_DIR: Path | None = None
_CATALOG_MEM: dict[str, Any] | None = None
_CATALOG_MEM_AT: float = 0.0
_LAST_FETCH_FAIL_AT: float = 0.0


def set_catalog_cache_dir(cache_dir: Path) -> None:
    """设置 models.dev 本地缓存目录（通常为 <data_dir>/cache）。"""
    global _CACHE_DIR
    _CACHE_DIR = cache_dir


def _get_cache_file() -> Path:
    base = _CACHE_DIR or (Path.home() / ".genekin" / "cache")
    return base / "models_dev.json"


def normalize_model_id(raw_id: str) -> str:
    """清洗模型调用 ID：去除空白与 Google 风格的 `models/` 前缀。"""
    mid = raw_id.strip()
    if mid.startswith("models/"):
        mid = mid[len("models/") :].strip()
    return mid


def bare_model_id(model_id: str) -> str:
    """提取不含供应商前缀的裸模型 ID（用于模糊匹配 models.dev 元数据）。"""
    clean = normalize_model_id(model_id).lower()
    if "/" in clean:
        clean = clean.rsplit("/", 1)[-1]
    return clean


def is_text_chat_model(model_id: str) -> bool:
    """判断模型 ID 是否为常规文本对话模型（对齐 Magpie catalog.textModel）。"""
    low = normalize_model_id(model_id).lower()
    if not low:
        return False
    bare = bare_model_id(low)
    if bare in _NON_CHAT_EXACT or low in _NON_CHAT_EXACT:
        return False
    return not any(token in low for token in _NON_CHAT_SUBSTRINGS)


def _load_disk_catalog() -> tuple[dict[str, Any] | None, float]:
    path = _get_cache_file()
    if not path.is_file():
        return None, 0.0
    try:
        mtime = path.stat().st_mtime
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return raw, mtime
    except Exception:  # noqa: BLE001
        return None, 0.0
    return None, 0.0


def _save_disk_catalog(data: dict[str, Any]) -> None:
    path = _get_cache_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    except Exception:  # noqa: BLE001
        pass


async def load_models_dev_catalog(*, allow_network: bool = True) -> dict[str, Any]:
    """获取 models.dev 目录（内存 -> 本地 24h 缓存 -> 远程拉取，失败静默降级）。"""
    global _CATALOG_MEM, _CATALOG_MEM_AT, _LAST_FETCH_FAIL_AT
    now = time.time()

    if _CATALOG_MEM is not None and (now - _CATALOG_MEM_AT) < MODELS_DEV_TTL_SEC:
        return _CATALOG_MEM

    disk_data, disk_mtime = _load_disk_catalog()
    if disk_data is not None and (now - disk_mtime) < MODELS_DEV_TTL_SEC:
        _CATALOG_MEM = disk_data
        _CATALOG_MEM_AT = disk_mtime
        return disk_data

    # 远程拉取（失败后 5 分钟内不反复重试，避免拖慢界面）
    if allow_network and (now - _LAST_FETCH_FAIL_AT) > 300:
        try:
            async with httpx.AsyncClient(timeout=6.0, follow_redirects=True) as client:
                resp = await client.get(
                    MODELS_DEV_URL,
                    headers={"Accept": "application/json", "User-Agent": "GeneKin"},
                )
                resp.raise_for_status()
                fetched = resp.json()
                if isinstance(fetched, dict) and fetched:
                    _CATALOG_MEM = fetched
                    _CATALOG_MEM_AT = now
                    _save_disk_catalog(fetched)
                    return fetched
        except Exception:  # noqa: BLE001
            _LAST_FETCH_FAIL_AT = now

    if disk_data is not None:
        _CATALOG_MEM = disk_data
        _CATALOG_MEM_AT = disk_mtime
        return disk_data
    return {}


def _is_models_dev_text_entry(model_id: str, meta: dict[str, Any]) -> bool:
    modalities = meta.get("modalities")
    if isinstance(modalities, dict):
        outputs = modalities.get("output")
        if isinstance(outputs, list) and outputs and "text" not in outputs:
            return False
    return is_text_chat_model(model_id)


def build_catalog_index(
    catalog: dict[str, Any],
    provider_id: str,
) -> dict[str, tuple[str, str]]:
    """为指定供应商构建 `normalized_id -> (display_name, release_date)` 查找索引。"""
    index: dict[str, tuple[str, str]] = {}
    if not catalog:
        return index

    preferred_keys = PROVIDER_TO_MODELS_DEV.get(provider_id.lower(), ())
    # 先遍历全局目录作兜底，再用本供应商目录覆盖，保证精准命中优先
    ordered_providers: list[dict[str, Any]] = []
    for k, v in catalog.items():
        if k not in preferred_keys and isinstance(v, dict):
            ordered_providers.append(v)
    for k in reversed(preferred_keys):
        v = catalog.get(k)
        if isinstance(v, dict):
            ordered_providers.append(v)

    for prov in ordered_providers:
        models = prov.get("models")
        if not isinstance(models, dict):
            continue
        for raw_id, meta in models.items():
            if not isinstance(meta, dict):
                continue
            name = str(meta.get("name") or "").strip()
            rel = str(meta.get("release_date") or "").strip()
            if not name and not rel:
                continue
            norm = normalize_model_id(str(raw_id)).lower()
            bare = bare_model_id(str(raw_id))
            index[norm] = (name, rel)
            if bare and bare not in index:
                index[bare] = (name, rel)
    return index


def get_catalog_models_for_provider(
    catalog: dict[str, Any],
    provider_id: str,
    *,
    limit: int = 40,
) -> list[AIModelOption]:
    """从 models.dev 目录提取该供应商最新的文本对话模型列表（按发布日期倒序）。"""
    if not catalog:
        return []
    keys = PROVIDER_TO_MODELS_DEV.get(provider_id.lower(), ())
    merged: dict[str, AIModelOption] = {}
    for key in keys:
        prov = catalog.get(key)
        if not isinstance(prov, dict):
            continue
        models = prov.get("models")
        if not isinstance(models, dict):
            continue
        for raw_id, meta in models.items():
            if not isinstance(meta, dict):
                continue
            mid = normalize_model_id(str(raw_id))
            if not mid or mid in merged:
                continue
            if not _is_models_dev_text_entry(mid, meta):
                continue
            name = str(meta.get("name") or mid).strip()
            rel = str(meta.get("release_date") or "").strip()
            merged[mid] = AIModelOption(id=mid, name=name, release_date=rel)

    items = list(merged.values())

    def catalog_sort_key(m: AIModelOption) -> tuple[str, int, str]:
        inv_date = "".join(chr(255 - ord(ch)) for ch in (m.release_date or "0000-00-00"))
        # 同发布日期下，更短、不含斜杠/实验后缀的标准模型名排前面
        penalty = (1 if "/" in m.id else 0) + (1 if any(t in m.id.lower() for t in ("-exp", "-healthcare", "-legal", "-preview")) else 0)
        return (inv_date, penalty, m.id.lower())

    items.sort(key=catalog_sort_key)
    return items[:limit]


def clean_base_url(base_url: str) -> str:
    """剥离用户误粘贴的尾部具体接口路径（如 /chat/completions、/messages、/models）。"""
    url = base_url.strip().rstrip("/")
    while True:
        updated = _TRAILING_ENDPOINT_RE.sub("", url).rstrip("/")
        if updated == url:
            break
        url = updated
    return url


def is_versioned_url(url: str) -> bool:
    """判断 URL 末尾是否已包含 API 版本段（/v1、/v1beta、/v3、/v4 等）。"""
    return bool(_VERSION_SUFFIX_RE.search(url.rstrip("/")))


def build_model_list_candidates(
    base_url: str,
    protocol: str,
    provider_id: str,
) -> list[tuple[str, str]]:
    """构造 Magpie 风格的候选模型拉取端点列表，每项为 `(url, mode)`。

    mode 取值: `"gemini_native" | "anthropic" | "openai" | "ollama"`
    """
    cleaned = clean_base_url(base_url)
    if not cleaned:
        return []

    low = cleaned.lower()
    candidates: list[tuple[str, str]] = []

    def add(url: str, mode: str) -> None:
        pair = (url, mode)
        if pair not in candidates:
            candidates.append(pair)

    # 1. Google AI Studio：即便用户使用 /v1beta/openai，也优先配对原生 /v1beta/models
    if "generativelanguage.googleapis.com" in low or protocol == "gemini":
        gemini_root = re.sub(r"/openai/?$", "", cleaned, flags=re.IGNORECASE).rstrip("/")
        if not is_versioned_url(gemini_root) and "generativelanguage.googleapis.com" in low:
            gemini_root = f"{gemini_root}/v1beta"
        add(f"{gemini_root}/models?pageSize=1000", "gemini_native")
        if "/openai" in low:
            add(f"{cleaned}/models", "openai")
        return candidates

    # 2. Anthropic 原生协议或 /anthropic 兼容端点
    if protocol == "anthropic" or low.endswith("/anthropic") or "api.anthropic.com" in low:
        if is_versioned_url(cleaned):
            add(f"{cleaned}/models?limit=1000", "anthropic")
        else:
            add(f"{cleaned}/v1/models?limit=1000", "anthropic")
            add(f"{cleaned}/models?limit=1000", "anthropic")
        return candidates

    # 3. OpenAI 兼容 / 中转站 / 本地网关（Magpie / Ollama / LM Studio / vLLM）
    if is_versioned_url(cleaned) or low.endswith("/openai"):
        add(f"{cleaned}/models", "openai")
        if not is_versioned_url(cleaned):
            add(f"{cleaned}/v1/models", "openai")
    else:
        # 未带版本号（例如 https://api.deepseek.com 或 http://127.0.0.1:3425）：先试 /v1/models 再试 /models
        add(f"{cleaned}/v1/models", "openai")
        add(f"{cleaned}/models", "openai")

    # 本地端口追加 Ollama 原生 /api/tags 兜底
    if provider_id == "ollama" or "127.0.0.1" in low or "localhost" in low:
        ollama_root = re.sub(r"/v\d+/?$", "", cleaned, flags=re.IGNORECASE).rstrip("/")
        add(f"{ollama_root}/api/tags", "ollama")

    return candidates


def enrich_and_sort_models(
    raw_items: list[AIModelOption],
    *,
    recommended: list[str],
    catalog_index: dict[str, tuple[str, str]],
    filter_non_chat: bool = True,
) -> list[AIModelOption]:
    """去重、按 Magpie 规则过滤非文本模型、补全 models.dev 规范显示名并按发布日期/推荐度排序。"""
    dedup: dict[str, AIModelOption] = {}
    for item in raw_items:
        mid = normalize_model_id(item.id)
        if not mid:
            continue
        if mid in dedup:
            # 保留更有信息量的展示名/日期
            existing = dedup[mid]
            if (not existing.name or existing.name == mid) and item.name and item.name != mid:
                existing.name = item.name
            if not existing.release_date and item.release_date:
                existing.release_date = item.release_date
            continue

        # 查 models.dev 补全官方规范名与发布日期
        cat_name, cat_rel = catalog_index.get(mid.lower()) or catalog_index.get(bare_model_id(mid)) or ("", "")
        display_name = item.name.strip()
        if not display_name or display_name.lower() == mid.lower():
            display_name = cat_name or mid
        release_date = item.release_date.strip() or cat_rel
        dedup[mid] = AIModelOption(id=mid, name=display_name, release_date=release_date)

    items = list(dedup.values())
    if filter_non_chat:
        chat_only = [m for m in items if is_text_chat_model(m.id)]
        if chat_only:
            items = chat_only

    rec_rank = {normalize_model_id(m).lower(): idx for idx, m in enumerate(recommended)}

    def sort_key(m: AIModelOption) -> tuple[int, str, int, str]:
        # 1. 有 models.dev 真实发布日期的优先按最新日期倒序（高版本新模型自动置顶）
        # 2. 同日或无日期时，推荐列表置前，其余按字母序
        has_date = 0 if m.release_date else 1
        # 用字符反序实现日期降序排列
        inv_date = "".join(chr(255 - ord(ch)) for ch in (m.release_date or "0000-00-00"))
        r_rank = rec_rank.get(m.id.lower(), 10_000)
        return (has_date, inv_date, r_rank, m.id.lower())

    items.sort(key=sort_key)
    return items
