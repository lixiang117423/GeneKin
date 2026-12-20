"""OpenAI-Compatible AI 客户端、隐私脱敏护栏与离线确定性回退解读器。"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from genekin.contracts.ai import (
    AIGroundedContext,
    AIInterpretRequest,
    AIInterpretResponse,
    AIProviderConfig,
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
            if k not in ("table_preview", "cleaned_fasta")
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
            citations.append(
                EvidenceCitation(
                    ref_id="M1.internal_stop_flagged",
                    step_id="M1",
                    label="分流含内部终止密码子序列数",
                    value=record.summary.get("internal_stop_flagged", 0),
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
            citations.append(
                EvidenceCitation(
                    ref_id="M3.unstable_ratio_pct",
                    step_id="M3",
                    label="不稳定蛋白占比 (II > 40)",
                    value=f"{record.summary['unstable_ratio_pct']}%",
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


class OpenAICompatibleClient:
    """标准 OpenAI-Compatible Chat Completions 客户端（DeepSeek/Qwen/OpenAI/硅基流动/Ollama）。"""

    def __init__(self, config: AIProviderConfig) -> None:
        self.config = config

    async def chat_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        assert_no_raw_sequences({"system": system_prompt, "user": user_prompt})
        endpoint = self.config.base_url.rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"

        body = {
            "model": self.config.model,
            "temperature": self.config.temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(endpoint, headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()
        content = data["choices"][0]["message"]["content"]
        return json.loads(content)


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


async def interpret_with_ai(
    context: AIGroundedContext,
    request: AIInterpretRequest,
) -> AIInterpretResponse:
    """优先调用配置的 OpenAI-Compatible 模型，未填 Key 时自动回退本地零幻觉解读。"""
    provider = request.provider
    if provider is None or (not provider.api_key and "localhost" not in provider.base_url and "127.0.0.1" not in provider.base_url):
        return _offline_deterministic_interpret(context, request.language)

    system_prompt = (
        "You are GeneKin's grounded bioinformatics research assistant. "
        "STRICT RULES: (1) Only cite numbers and gene IDs present in the provided JSON facts; "
        "(2) Never invent statistics, p-values, or literature references; "
        "(3) Clearly distinguish computational predictions from experimental proof; "
        "(4) Return valid JSON with keys: summary (string), key_findings (list[string]), "
        "candidate_genes (list[{gene_id, reason}]), limitations (list[string])."
    )
    user_payload = {
        "language": request.language,
        "scope": request.scope,
        "question": request.question or "请按期刊审稿标准，对该基因家族当前已完成结果给出通俗准确的科研解读、优先验证候选基因与方法学局限。",
        "grounded_context": context.model_dump(mode="json"),
    }
    client = OpenAICompatibleClient(provider)
    parsed = await client.chat_json(system_prompt, json.dumps(user_payload, ensure_ascii=False))
    return AIInterpretResponse(
        scope=context.scope,
        mode="live_llm",
        summary=str(parsed.get("summary", "")),
        key_findings=[str(x) for x in parsed.get("key_findings", [])],
        candidate_genes=list(parsed.get("candidate_genes", [])),
        limitations=[str(x) for x in parsed.get("limitations", [])],
        citations=context.citations,
    )
