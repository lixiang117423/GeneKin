"""OpenAI-Compatible AI 客户端、隐私脱敏护栏与离线确定性回退解读器。"""

from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx

from genekin.ai.catalog import (
    build_catalog_index,
    build_model_list_candidates,
    enrich_and_sort_models,
    get_catalog_models_for_provider,
    load_models_dev_catalog,
    normalize_model_id,
)
from genekin.ai.providers import get_provider_preset, infer_protocol
from genekin.contracts.ai import (
    AIGroundedContext,
    AIInterpretRequest,
    AIInterpretResponse,
    AIModelListResponse,
    AIModelOption,
    AIProviderConfig,
    AITestConnectionResponse,
    EvidenceCitation,
    PrivacyPolicy,
)
from genekin.contracts.pipeline import StepId, StepRunRecord, StepStatus
from genekin.contracts.workspace import ProjectMetadata

# 匹配疑似泄露的连续核酸或氨基酸长序列（>=45 字符纯碱基/氨基酸无空格）
_RAW_SEQ_PATTERN = re.compile(r"\b[ACDEFGHIKLMNPQRSTVWYacgtuACGTU]{45,}\b")


class AIPrivacyViolationError(ValueError):
    """检测到待外发上下文中包含原始核酸或蛋白序列时抛出。"""


def assert_no_raw_sequences(payload: Any) -> None:
    """递归检查 JSON 负载，严禁原始生物序列进入外部 LLM 请求。"""
    serialized = json.dumps(payload, ensure_ascii=False)
    if _RAW_SEQ_PATTERN.search(serialized):
        raise AIPrivacyViolationError(
            "Privacy guardrail blocked outbound AI payload: raw biological sequence detected."
        )


def assemble_grounded_context(
    project: ProjectMetadata,
    steps: dict[StepId, StepRunRecord],
    scope: str = "global",
    privacy_policy: PrivacyPolicy = PrivacyPolicy.STRICT_SUMMARY,
) -> AIGroundedContext:
    """从各模块真实落盘摘要组装可溯源的 AIGroundedContext。"""
    facts: dict[str, Any] = {
        "species_name": project.species_name,
        "family_name": project.family_name,
        "pfam_ids": project.pfam_ids,
        "completed_steps": [],
    }
    citations: list[EvidenceCitation] = []
    warnings: list[str] = []

    for step_id, record in steps.items():
        if record.status != StepStatus.COMPLETED:
            continue
        facts["completed_steps"].append(step_id.value)
        clean_summary = {
            k: v
            for k, v in record.summary.items()
            if k
            not in (
                "table_preview",
                "cleaned_fasta",
                "id_map_path",
                "confirmed_faa",
                "rooted_newick_path",
                "composite_data_path",
                "synteny_pairs_path",
                "synteny_plot_data_path",
                "kaks_plot_data_path",
                "promoter_plot_data_path",
                "expression_plot_data_path",
            )
        }
        facts[step_id.value] = clean_summary

        for guardrail in record.guardrails:
            if guardrail.level != "pass":
                warnings.append(f"[{guardrail.guardrail_id}] {guardrail.summary}")

        if step_id == StepId.M1_CLEAN and "canonical_sequences" in record.summary:
            citations.append(
                EvidenceCitation(
                    ref_id="M1.canonical_sequences",
                    step_id="M1",
                    label="单基因规范去冗余序列数",
                    value=record.summary["canonical_sequences"],
                )
            )
        if step_id == StepId.M2_IDENTIFY and "confirmed_count" in record.summary:
            citations.append(
                EvidenceCitation(
                    ref_id="M2.confirmed_count",
                    step_id="M2",
                    label="结构域确权成员数",
                    value=record.summary["confirmed_count"],
                )
            )
            citations.append(
                EvidenceCitation(
                    ref_id="M2.multi_domain_count",
                    step_id="M2",
                    label="双/多结构域成员数",
                    value=record.summary.get("multi_domain_count", 0),
                )
            )
        if step_id == StepId.M3_PROPERTIES and record.summary.get("protein_count"):
            citations.append(
                EvidenceCitation(
                    ref_id="M3.length_range",
                    step_id="M3",
                    label="蛋白长度区间 (aa)",
                    value=f"{record.summary['length_aa_min']}–{record.summary['length_aa_max']} (中位数 {record.summary['length_aa_median']})",
                )
            )
            citations.append(
                EvidenceCitation(
                    ref_id="M3.pi_mean",
                    step_id="M3",
                    label="平均等电点 (pI)",
                    value=record.summary["pi_mean"],
                )
            )
        if step_id == StepId.M4_PHYLOGENY and "tree_engine" in record.summary:
            citations.append(
                EvidenceCitation(
                    ref_id="M4.high_support_nodes_pct",
                    step_id="M4",
                    label="高支持率节点占比 (>=70)",
                    value=f"{record.summary.get('high_support_nodes_pct', 0)}%",
                )
            )
        if step_id == StepId.M5_STRUCTURE and "matched_gene_structures" in record.summary:
            citations.append(
                EvidenceCitation(
                    ref_id="M5.exon_range",
                    step_id="M5",
                    label="外显子数区间",
                    value=f"{record.summary.get('min_exons', 0)}–{record.summary.get('max_exons', 0)}",
                )
            )
        if step_id == StepId.M6_SYNTENY and "dominant_duplication_mode" in record.summary:
            citations.append(
                EvidenceCitation(
                    ref_id="M6.dominant_mode",
                    step_id="M6",
                    label="主导复制模式",
                    value=record.summary["dominant_duplication_mode"],
                )
            )
        if step_id == StepId.M7_SELECTION and record.summary.get("cds_available"):
            citations.append(
                EvidenceCitation(
                    ref_id="M7.kaks_median",
                    step_id="M7",
                    label="有效 Ka/Ks 中位数",
                    value=record.summary.get("kaks_median"),
                )
            )
        if step_id == StepId.M8_PROMOTER and record.summary.get("promoter_available"):
            citations.append(
                EvidenceCitation(
                    ref_id="M8.promoter_gc",
                    step_id="M8",
                    label="启动子实测 GC%",
                    value=f"{record.summary.get('gc_content_pct', 0)}%",
                )
            )
        if step_id == StepId.M9_EXPRESSION and record.summary.get("expression_available"):
            citations.append(
                EvidenceCitation(
                    ref_id="M9.paralog_pairs",
                    step_id="M9",
                    label="旁系表达分类对数",
                    value=record.summary.get("evaluated_paralog_pairs", 0),
                )
            )

    # 若该项目已运行 V2 泛基因组分析，自动将泛家族真实统计并入零幻觉上下文
    from pathlib import Path

    pan_summary_path = Path(project.workspace_dir) / "cache" / "V2_pangenome" / "pangenome_summary.json"
    if pan_summary_path.is_file():
        pan_data = json.loads(pan_summary_path.read_text(encoding="utf-8"))
        facts["V2_pangenome"] = {
            k: v for k, v in pan_data.items() if k not in ("matrix_tsv_path", "plot_data_path")
        }
        citations.append(
            EvidenceCitation(
                ref_id="V2.pangenome_accessions",
                step_id="V2",
                label="泛基因组品系数",
                value=pan_data.get("n_accessions", 0),
            )
        )
        citations.append(
            EvidenceCitation(
                ref_id="V2.heaps_alpha",
                step_id="V2",
                label="Heaps 开放度 α",
                value=pan_data.get("heaps_alpha", 0),
            )
        )

    assert_no_raw_sequences(facts)
    return AIGroundedContext(
        project_id=project.project_id,
        species_name=project.species_name,
        family_name=project.family_name,
        scope=scope,
        privacy_policy=privacy_policy,
        facts=facts,
        citations=citations,
        guardrail_warnings=warnings,
    )


def _strip_thinking_tags(raw_text: str) -> str:
    """剥离推理模型输出的 <think>...</think>（含被截断的未闭合 <think> 块）。"""
    text = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL)
    # 若上游在思考块内被 max_tokens 截断导致缺少 </think>，去掉尾部残留思考前缀
    if "<think>" in text:
        before, _, _after = text.partition("<think>")
        text = before
    return text.strip()


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    """容错解析模型返回的 JSON（自动剥离 <think> 推理块与 ```json 代码围栏）。"""
    text = _strip_thinking_tags(raw_text)
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(text[start : end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("LLM response did not contain a valid JSON object.")


def provider_has_credentials(provider: AIProviderConfig | None) -> bool:
    """判断给定 AIProviderConfig 是否具备可发起实时调用的凭据或本地端点。"""
    if provider is None:
        return False
    if provider.api_key.strip():
        return True
    low_url = provider.base_url.strip().lower()
    return (
        provider.provider_name.strip().lower() in ("ollama", "magpie")
        or "localhost" in low_url
        or "127.0.0.1" in low_url
    )


class OpenAICompatibleClient:
    """多协议统一 LLM 客户端（OpenAI 兼容 / Anthropic 原生 / Google Gemini 原生）。"""

    def __init__(self, config: AIProviderConfig) -> None:
        self.config = config
        self.protocol = infer_protocol(config.provider_name, config.base_url, config.protocol)

    async def chat_text(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        *,
        expect_json: bool = False,
        timeout: float = 60.0,
    ) -> str:
        """发送多轮消息并返回纯文本响应，发送前强制执行原始生物序列隐私护栏。"""
        assert_no_raw_sequences({"system": system_prompt, "messages": messages})
        if self.protocol == "anthropic":
            return await self._call_anthropic(system_prompt, messages, timeout=timeout)
        if self.protocol == "gemini":
            return await self._call_gemini_native(system_prompt, messages, expect_json=expect_json, timeout=timeout)
        return await self._call_openai_compatible(system_prompt, messages, expect_json=expect_json, timeout=timeout)

    async def _call_openai_compatible(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        *,
        expect_json: bool,
        timeout: float,
    ) -> str:
        base = self.config.base_url.rstrip("/")
        endpoint = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self.config.api_key.strip():
            headers["Authorization"] = f"Bearer {self.config.api_key.strip()}"
        if "openrouter.ai" in base.lower():
            headers["HTTP-Referer"] = "https://genekin.local"
            headers["X-Title"] = "GeneKin"

        full_messages = [{"role": "system", "content": system_prompt}, *messages]
        body: dict[str, Any] = {
            "model": self.config.model,
            "messages": full_messages,
        }
        # 部分推理模型（o1/o3/o4/deepseek-reasoner）不支持 temperature 或 json_object
        low_model = self.config.model.lower()
        if not any(tag in low_model for tag in ("o1-", "o3-", "o4-", "reasoner")):
            body["temperature"] = self.config.temperature
        if expect_json and "reasoner" not in low_model:
            body["response_format"] = {"type": "json_object"}

        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(endpoint, headers=headers, json=body)
            if resp.status_code == 400 and "response_format" in body:
                body.pop("response_format", None)
                resp = await client.post(endpoint, headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()
        msg = data["choices"][0].get("message") or {}
        content = msg.get("content")
        if content is None:
            return ""
        if isinstance(content, list):
            content = "".join(
                str(part.get("text", ""))
                for part in content
                if isinstance(part, dict) and part.get("type", "text") == "text"
            )
        return str(content)

    async def _call_anthropic(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        *,
        timeout: float,
    ) -> str:
        base = self.config.base_url.rstrip("/")
        endpoint = base if base.endswith("/messages") else f"{base}/messages"
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.config.api_key.strip(),
            "anthropic-version": "2023-06-01",
        }
        body: dict[str, Any] = {
            "model": self.config.model,
            "max_tokens": 2048,
            "temperature": min(1.0, self.config.temperature),
            "system": system_prompt,
            "messages": [
                {"role": m["role"], "content": m["content"]}
                for m in messages
                if m.get("role") in ("user", "assistant")
            ],
        }
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(endpoint, headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()
        blocks = data.get("content", [])
        return "".join(
            str(b.get("text", ""))
            for b in blocks
            if isinstance(b, dict) and b.get("type") == "text"
        )

    async def _call_gemini_native(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        *,
        expect_json: bool,
        timeout: float,
    ) -> str:
        base = self.config.base_url.rstrip("/")
        model_id = self.config.model.strip()
        if model_id.startswith("models/"):
            model_id = model_id[len("models/") :]
        endpoint = f"{base}/models/{model_id}:generateContent"
        params = {"key": self.config.api_key.strip()} if self.config.api_key.strip() else {}
        contents = [
            {
                "role": "model" if m.get("role") == "assistant" else "user",
                "parts": [{"text": m.get("content", "")}],
            }
            for m in messages
        ]
        gen_cfg: dict[str, Any] = {"temperature": self.config.temperature}
        if expect_json:
            gen_cfg["responseMimeType"] = "application/json"
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": gen_cfg,
        }
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(endpoint, params=params, json=body)
            resp.raise_for_status()
            data = resp.json()
        candidates = data.get("candidates", [])
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts", [])
        return "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict))

    async def chat_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        messages = [{"role": "user", "content": user_prompt}]
        raw = await self.chat_text(system_prompt, messages, expect_json=True)
        try:
            return _extract_json_object(raw)
        except ValueError:
            # 部分思考型模型（如 deepseek-flash / reasoner）在强制 json_object 下可能偶发空输出或截断，自动降级重发一次
            raw_retry = await self.chat_text(system_prompt, messages, expect_json=False)
            return _extract_json_object(raw_retry)


async def test_provider_connection(provider: AIProviderConfig) -> AITestConnectionResponse:
    """发送极简无数据探活请求验证供应商 Base URL、模型名与 API Key 是否可用。"""
    t0 = time.perf_counter()
    protocol = infer_protocol(provider.provider_name, provider.base_url, provider.protocol)
    if not provider_has_credentials(provider):
        return AITestConnectionResponse(
            ok=False,
            provider_name=provider.provider_name,
            protocol=protocol,
            model=provider.model,
            latency_ms=0,
            message="未填写 API Key（本地 Ollama 除外）。",
        )
    try:
        client = OpenAICompatibleClient(provider)
        reply = await client.chat_text(
            "You are a connectivity test assistant. Reply with 'OK' in one word.",
            [{"role": "user", "content": "ping"}],
            expect_json=False,
            timeout=20.0,
        )
        latency_ms = int((time.perf_counter() - t0) * 1000)
        preview = reply.strip()[:80]
        return AITestConnectionResponse(
            ok=True,
            provider_name=provider.provider_name,
            protocol=protocol,
            model=provider.model,
            latency_ms=latency_ms,
            message="连接成功",
            reply_preview=preview,
        )
    except httpx.HTTPStatusError as exc:
        latency_ms = int((time.perf_counter() - t0) * 1000)
        detail = exc.response.text[:180].strip() if exc.response is not None else str(exc)
        return AITestConnectionResponse(
            ok=False,
            provider_name=provider.provider_name,
            protocol=protocol,
            model=provider.model,
            latency_ms=latency_ms,
            message=f"HTTP {exc.response.status_code}: {detail}",
        )
    except Exception as exc:  # noqa: BLE001
        latency_ms = int((time.perf_counter() - t0) * 1000)
        return AITestConnectionResponse(
            ok=False,
            provider_name=provider.provider_name,
            protocol=protocol,
            model=provider.model,
            latency_ms=latency_ms,
            message=str(exc)[:220],
        )


def _extract_model_option(item: Any) -> AIModelOption | None:
    """从单条 /models JSON 对象中分离提取真实调用 ID 与展示名（对齐 Magpie fetchPage）。"""
    if isinstance(item, str):
        mid = normalize_model_id(item)
        return AIModelOption(id=mid, name=mid) if mid else None
    if not isinstance(item, dict):
        return None
    raw_id = item.get("id") or item.get("model") or item.get("name") or ""
    mid = normalize_model_id(str(raw_id))
    if not mid:
        return None
    # 展示名优先取显式 display_name / displayName，其次在 id 存在时取 name
    raw_name = (
        item.get("display_name")
        or item.get("displayName")
        or (item.get("name") if item.get("id") else "")
        or ""
    )
    name = str(raw_name).strip()
    if name.startswith("models/"):
        name = name[len("models/") :].strip()
    return AIModelOption(id=mid, name=name or mid)


def _append_query_param(url: str, key: str, value: str) -> str:
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}{key}={value}"


async def _fetch_gemini_native_models(
    client: httpx.AsyncClient,
    url: str,
    api_key: str,
) -> list[AIModelOption]:
    """参考 Magpie catalog.FetchGemini：使用 x-goog-api-key 与 pageToken 分页拉取 Gemini 模型。"""
    headers = {"Accept": "application/json", "User-Agent": "GeneKin"}
    if api_key:
        headers["x-goog-api-key"] = api_key

    collected: list[AIModelOption] = []
    next_token = ""
    for _ in range(10):
        page_url = _append_query_param(url, "pageToken", next_token) if next_token else url
        resp = await client.get(page_url, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict):
            break
        for item in data.get("models") or []:
            if not isinstance(item, dict):
                continue
            methods = item.get("supportedGenerationMethods") or []
            if methods and "generateContent" not in methods:
                continue
            mid = normalize_model_id(str(item.get("name") or item.get("id") or ""))
            if not mid:
                continue
            disp = str(item.get("displayName") or item.get("display_name") or "").strip() or mid
            collected.append(AIModelOption(id=mid, name=disp))
        token = str(data.get("nextPageToken") or "").strip()
        if not token or token == next_token:
            break
        next_token = token
    return collected


async def _fetch_paged_models(
    client: httpx.AsyncClient,
    url: str,
    mode: str,
    api_key: str,
    base_url: str,
) -> list[AIModelOption]:
    """参考 Magpie catalog.Paged / fetchPage：双鉴权头兼容、自动降级与 has_more/last_id 分页。"""
    base_headers = {"Accept": "application/json", "User-Agent": "GeneKin"}
    if "openrouter.ai" in base_url.lower():
        base_headers["HTTP-Referer"] = "https://genekin.local"
        base_headers["X-Title"] = "GeneKin"

    if mode == "anthropic":
        header_attempts: list[dict[str, str]] = [
            {
                **base_headers,
                **({"x-api-key": api_key} if api_key else {}),
                "anthropic-version": "2023-06-01",
            },
        ]
        if api_key:
            header_attempts.append({**base_headers, "Authorization": f"Bearer {api_key}"})
    else:
        header_attempts = [
            {**base_headers, **({"Authorization": f"Bearer {api_key}"} if api_key else {})},
        ]
        if api_key:
            header_attempts.append(
                {**base_headers, "x-api-key": api_key, "anthropic-version": "2023-06-01"}
            )

    collected: list[AIModelOption] = []
    after_id = ""
    active_headers = header_attempts[0]

    for page_idx in range(10):
        page_url = _append_query_param(url, "after_id", after_id) if after_id else url
        resp = await client.get(page_url, headers=active_headers)
        if page_idx == 0 and resp.status_code in (401, 403) and len(header_attempts) > 1:
            active_headers = header_attempts[1]
            resp = await client.get(page_url, headers=active_headers)
        resp.raise_for_status()
        data = resp.json()

        raw_list: list[Any]
        if isinstance(data, dict):
            raw_list = data.get("data") or data.get("models") or []
        elif isinstance(data, list):
            raw_list = data
        else:
            break

        for item in raw_list:
            opt = _extract_model_option(item)
            if opt is not None:
                collected.append(opt)

        if not isinstance(data, dict) or not data.get("has_more"):
            break
        last_id = str(data.get("last_id") or "").strip()
        if not last_id or last_id == after_id:
            break
        after_id = last_id

    return collected


async def fetch_provider_models(provider: AIProviderConfig) -> AIModelListResponse:
    """自动拉取目标 AI 供应商实时可用模型（Magpie 风格多端点探测 + 分页 + models.dev 规范命名）。"""
    pid = provider.provider_name.strip().lower()
    preset = get_provider_preset(pid)
    recommended = list(preset.recommended_models) if preset else []
    protocol = infer_protocol(pid, provider.base_url, provider.protocol)
    fallback_default = normalize_model_id(provider.model) or (preset.default_model if preset else "")

    catalog = await load_models_dev_catalog(allow_network=True)
    catalog_index = build_catalog_index(catalog, pid)
    catalog_models = get_catalog_models_for_provider(catalog, pid)

    preset_items = enrich_and_sort_models(
        [AIModelOption(id=m, name=m) for m in recommended],
        recommended=recommended,
        catalog_index=catalog_index,
        filter_non_chat=False,
    )
    fallback_items = catalog_models if catalog_models else preset_items
    fallback_source = "catalog_sync" if catalog_models else "preset_fallback"
    fallback_ids = [m.id for m in fallback_items]
    resolved_fallback_default = (
        fallback_default if fallback_default in fallback_ids else (fallback_ids[0] if fallback_ids else fallback_default)
    )

    if not provider_has_credentials(provider):
        msg = (
            "填写 API Key 后将从供应商接口实时拉取；当前展示 models.dev 最新官方目录。"
            if catalog_models
            else "填写 API Key 后将自动从供应商接口拉取最新可用模型。"
        )
        return AIModelListResponse(
            ok=False,
            provider_name=pid,
            protocol=protocol,
            source=fallback_source,
            models=fallback_ids,
            model_items=fallback_items,
            default_model=resolved_fallback_default,
            message=msg,
        )

    api_key = provider.api_key.strip()
    candidates = build_model_list_candidates(provider.base_url, protocol, pid)
    fetched_raw: list[AIModelOption] = []
    last_http_error: httpx.HTTPStatusError | None = None
    last_error: Exception | None = None

    try:
        async with httpx.AsyncClient(timeout=18.0, follow_redirects=True) as client:
            for cand_url, mode in candidates:
                try:
                    if mode == "gemini_native":
                        items = await _fetch_gemini_native_models(client, cand_url, api_key)
                    elif mode == "ollama":
                        resp = await client.get(cand_url, headers={"Accept": "application/json"})
                        resp.raise_for_status()
                        data = resp.json()
                        items = []
                        for row in (data.get("models") if isinstance(data, dict) else []) or []:
                            opt = _extract_model_option(row)
                            if opt is not None:
                                items.append(opt)
                    else:
                        items = await _fetch_paged_models(client, cand_url, mode, api_key, provider.base_url)
                    if items:
                        fetched_raw = items
                        break
                except httpx.HTTPStatusError as exc:
                    last_http_error = exc
                    continue
                except Exception as exc:  # noqa: BLE001
                    last_error = exc
                    continue

        ordered_items = enrich_and_sort_models(
            fetched_raw,
            recommended=recommended,
            catalog_index=catalog_index,
            filter_non_chat=True,
        )
        if not ordered_items:
            if last_http_error is not None:
                raise last_http_error
            if last_error is not None:
                raise last_error
            return AIModelListResponse(
                ok=False,
                provider_name=pid,
                protocol=protocol,
                source=fallback_source,
                models=fallback_ids,
                model_items=fallback_items,
                default_model=resolved_fallback_default,
                message="接口未返回模型列表，已回退最新参考目录。",
            )

        ordered_ids = [m.id for m in ordered_items]
        chosen_default = fallback_default if fallback_default in ordered_ids else ordered_ids[0]
        return AIModelListResponse(
            ok=True,
            provider_name=pid,
            protocol=protocol,
            source="live_api",
            models=ordered_ids,
            model_items=ordered_items,
            default_model=chosen_default,
            message=f"已实时获取 {len(ordered_ids)} 个可用对话模型",
        )
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:140].strip() if exc.response is not None else str(exc)
        return AIModelListResponse(
            ok=False,
            provider_name=pid,
            protocol=protocol,
            source=fallback_source,
            models=fallback_ids,
            model_items=fallback_items,
            default_model=resolved_fallback_default,
            message=f"拉取模型失败（HTTP {exc.response.status_code}：{detail}），已显示最新参考目录。",
        )
    except Exception as exc:  # noqa: BLE001
        return AIModelListResponse(
            ok=False,
            provider_name=pid,
            protocol=protocol,
            source=fallback_source,
            models=fallback_ids,
            model_items=fallback_items,
            default_model=resolved_fallback_default,
            message=f"拉取模型失败（{str(exc)[:140]}），已显示最新参考目录。",
        )


def _offline_deterministic_interpret(
    context: AIGroundedContext,
    language: str,
) -> AIInterpretResponse:
    """未配置 API Key 时基于真实结构化统计生成零幻觉离线解读。"""
    m1 = context.facts.get("M1", {})
    m3 = context.facts.get("M3", {})
    completed = context.facts.get("completed_steps", [])

    findings: list[str] = []
    if m1:
        findings.append(
            f"[ref:M1.canonical_sequences] 共完成 {m1.get('input_sequences', 0)} 条原始蛋白体检，"
            f"保留 {m1.get('canonical_sequences', 0)} 条单基因最长规范序列，剔除剪接冗余 {m1.get('isoforms_deduplicated', 0)} 条，"
            f"分流内部终止密码子异常 {m1.get('internal_stop_flagged', 0)} 条。"
        )
    if m3 and m3.get("protein_count"):
        findings.append(
            f"[ref:M3.length_range] 家族蛋白长度分布为 {m3['length_aa_min']}–{m3['length_aa_max']} aa"
            f"（中位数 {m3['length_aa_median']} aa），平均等电点 pI = {m3['pi_mean']}，"
            f"平均亲水性 GRAVY = {m3['gravy_mean']}。"
        )
        findings.append(
            f"[ref:M3.unstable_ratio_pct] {m3['unstable_protein_count']}/{m3['protein_count']} "
            f"({m3['unstable_ratio_pct']}%) 成员不稳定系数 > 40，符合多数转录因子/调控蛋白快速周转特征。"
        )

    candidates = [
        {
            "gene_id": item["gene_id"],
            "reason": f"家族最长蛋白之一（{item['length_aa']} aa, {item['mw_kda']} kDa, pI {item['pi']}），建议重点核查多结构域架构",
        }
        for item in m3.get("top_longest", [])[:3]
    ]

    if language == "en":
        summary = (
            f"Offline grounded summary for {context.species_name} {context.family_name} "
            f"(completed modules: {', '.join(completed) or 'none'}). "
            "Configure an OpenAI-compatible API key in Settings to unlock full biological narrative and chat-to-plot."
        )
        limitations = [
            "Current output is generated by the local deterministic summarizer from structured tables without an external LLM.",
            "Computational predictions (physicochemical indices, cis-elements, selection ratios) require experimental validation (e.g., RT-qPCR, subcellular localization).",
        ]
    else:
        summary = (
            f"已完成 {context.species_name} {context.family_name} 家族的结构化事实汇总"
            f"（已完成模块：{', '.join(completed) or '暂无'}）。当前为本地确定性离线解读；"
            "在右上角配置 DeepSeek / 通义千问 / OpenAI 等兼容 API Key 后，可开启深度生物学阐释与自然语言控图。"
        )
        limitations = [
            "以上数值 100% 源自后端确定性计算表，未向任何外部大模型发送原始基因组序列。",
            "生物信息学预测（理化性质、顺式元件、进化选择压力）不能替代湿实验验证，建议后续针对候选基因补充 RT-qPCR 与亚细胞定位实验。",
        ]

    return AIInterpretResponse(
        scope=context.scope,
        mode="offline_deterministic_fallback",
        summary=summary,
        key_findings=findings or ["当前尚无已完成分析模块，请先点击「一键运行流水线」。"],
        candidate_genes=candidates,
        limitations=limitations,
        citations=context.citations,
    )


_PALETTE_MAP: dict[str, dict[str, str]] = {
    "okabe_ito": {
        "Group I": "#0072B2",
        "Group II": "#E69F00",
        "Group III": "#009E73",
        "Group IV": "#CC79A7",
        "Control": "#999999",
    },
    "plant_fifty": {
        "Group I": "#0B3D2E",
        "Group II": "#1E8E63",
        "Group III": "#3FA97E",
        "Group IV": "#6B3E1E",
        "Control": "#999999",
    },
    "nature": {
        "Group I": "#780018",
        "Group II": "#CC0044",
        "Group III": "#14664B",
        "Group IV": "#4A2C17",
        "Control": "#999999",
    },
}


def _sanitize_plot_patch(raw_patch: dict[str, Any]) -> dict[str, Any]:
    """按白名单清洗 LLM 返回的 plot_patch，防止类型漂移破坏 PlotSpec 契约。"""
    clean: dict[str, Any] = {}
    pal = raw_patch.get("palette_name")
    if isinstance(pal, str) and pal in _PALETTE_MAP:
        clean["palette_name"] = pal
        clean["group_colors"] = dict(_PALETTE_MAP[pal])

    gc = raw_patch.get("group_colors")
    if isinstance(gc, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in gc.items()):
        clean["group_colors"] = gc

    canvas = raw_patch.get("canvas")
    if isinstance(canvas, dict):
        c_clean: dict[str, Any] = {}
        if canvas.get("preset") in ("single_column", "double_column", "custom"):
            c_clean["preset"] = canvas["preset"]
        if isinstance(canvas.get("width_mm"), (int, float)) and 20 < float(canvas["width_mm"]) <= 500:
            c_clean["width_mm"] = float(canvas["width_mm"])
        if isinstance(canvas.get("height_mm"), (int, float)) and 20 < float(canvas["height_mm"]) <= 500:
            c_clean["height_mm"] = float(canvas["height_mm"])
        if c_clean:
            clean["canvas"] = c_clean

    boot = raw_patch.get("bootstrap_threshold")
    if isinstance(boot, (int, float)) and 0 <= float(boot) <= 100:
        clean["bootstrap_threshold"] = float(boot)

    return clean


def _infer_plot_actions(question: str) -> list[dict[str, Any]]:
    """解析用户的自然语言控图意图，产出确定性 PlotSpec Patch 指令。"""
    q = question.lower().strip()
    if not q:
        return []
    patch: dict[str, Any] = {}
    if any(k in q for k in ("nature", "深红", "红绿")):
        patch["palette_name"] = "nature"
        patch["group_colors"] = dict(_PALETTE_MAP["nature"])
    elif any(k in q for k in ("plant", "植物", "森林绿", "深绿")):
        patch["palette_name"] = "plant_fifty"
        patch["group_colors"] = dict(_PALETTE_MAP["plant_fifty"])
    elif any(k in q for k in ("okabe", "色盲")):
        patch["palette_name"] = "okabe_ito"
        patch["group_colors"] = dict(_PALETTE_MAP["okabe_ito"])

    if "单栏" in q or "85" in q:
        patch["canvas"] = {"preset": "single_column", "width_mm": 85.0}
    elif "双栏" in q or "175" in q:
        patch["canvas"] = {"preset": "double_column", "width_mm": 175.0}

    m_boot = re.search(r"(?:bootstrap|自展|支持率)[^\d]{0,6}(\d{2,3})", q)
    if m_boot:
        val = max(0.0, min(100.0, float(m_boot.group(1))))
        patch["bootstrap_threshold"] = val

    if not patch:
        return []
    return [{"tool": "update_plot_spec", "figure_id": "fig1_composite", "patch": patch}]


async def interpret_with_ai(
    context: AIGroundedContext,
    request: AIInterpretRequest,
) -> AIInterpretResponse:
    """优先调用配置的 OpenAI-Compatible 模型，未填 Key 时自动回退本地零幻觉解读，并支持自然语言控图。"""
    tool_actions = _infer_plot_actions(request.question)
    provider = request.provider
    if not provider_has_credentials(provider):
        resp = _offline_deterministic_interpret(context, request.language)
        resp.tool_actions = tool_actions
        if tool_actions:
            resp.summary = f"已执行自然语言控图指令并同步更新画布。{resp.summary}"
        return resp

    system_prompt = (
        "You are GeneKin's grounded bioinformatics research assistant. "
        "STRICT RULES: (1) Only cite numbers and gene IDs present in the provided JSON facts; "
        "(2) Never invent statistics, p-values, or literature references; "
        "(3) Clearly distinguish computational predictions from experimental proof; "
        "(4) Return valid JSON with keys: summary (string), key_findings (list[string]), "
        "candidate_genes (list[{gene_id, reason}]), limitations (list[string]), "
        "plot_patch (optional object ONLY if user asked to adjust plot; allowed keys: "
        "palette_name in ['okabe_ito','plant_fifty','nature'], "
        "canvas as {preset:'single_column'|'double_column', width_mm:85|175}, "
        "bootstrap_threshold as number 0-100)."
    )
    user_payload = {
        "language": request.language,
        "scope": request.scope,
        "question": request.question or "请按期刊审稿标准，对该基因家族当前已完成结果给出通俗准确的科研解读、优先验证候选基因与方法学局限。",
        "grounded_context": context.model_dump(mode="json"),
    }
    client = OpenAICompatibleClient(provider)
    parsed = await client.chat_json(system_prompt, json.dumps(user_payload, ensure_ascii=False))
    if isinstance(parsed.get("plot_patch"), dict):
        sanitized = _sanitize_plot_patch(parsed["plot_patch"])
        if sanitized:
            base_patch = dict(tool_actions[0]["patch"]) if tool_actions else {}
            base_patch.update(sanitized)
            tool_actions = [
                {
                    "tool": "update_plot_spec",
                    "figure_id": "fig1_composite",
                    "patch": base_patch,
                }
            ]
    return AIInterpretResponse(
        scope=context.scope,
        mode="live_llm",
        summary=str(parsed.get("summary", "")),
        key_findings=[str(x) for x in parsed.get("key_findings", [])],
        candidate_genes=list(parsed.get("candidate_genes", [])),
        limitations=[str(x) for x in parsed.get("limitations", [])],
        citations=context.citations,
        tool_actions=tool_actions,
    )
