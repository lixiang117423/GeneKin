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
    if provider is None or (not provider.api_key and "localhost" not in provider.base_url and "127.0.0.1" not in provider.base_url):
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
