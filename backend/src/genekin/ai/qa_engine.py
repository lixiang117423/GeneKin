"""基于项目真实分析结果的零幻觉多轮科研问答引擎（支持 Live LLM + 本地确定性精准检索回退）。"""

from __future__ import annotations

import csv
import functools
import json
import platform
import re
from pathlib import Path
from typing import Any

from genekin import __version__
from genekin.ai.client import (
    OpenAICompatibleClient,
    _extract_json_object,
    _infer_plot_actions,
    _sanitize_plot_patch,
    _strip_thinking_tags,
    assemble_grounded_context,
    assert_no_raw_sequences,
    provider_has_credentials,
)
from genekin.contracts.ai import (
    AIChatRequest,
    AIChatResponse,
    AIGroundedContext,
    AIProviderConfig,
    EvidenceCitation,
)
from genekin.contracts.pipeline import StepId, StepRunRecord, StepStatus
from genekin.contracts.plot import PlotSpec
from genekin.contracts.workspace import ProjectMetadata
from genekin.engine.tool_detector import detect_all_tools


@functools.lru_cache(maxsize=1)
def _cached_software_environment() -> dict[str, Any]:
    """缓存当前运行环境的软件与生信引擎版本清单，避免每次对话重复拉起版本探针子进程。"""
    tools: list[dict[str, Any]] = []
    for t in detect_all_tools():
        ver = (t.version or "").splitlines()[0].strip() if t.version else "not-detected"
        tools.append(
            {
                "tool_id": t.tool_id,
                "display_name": t.display_name,
                "version": ver,
                "available": t.available,
                "license_zone": t.license_zone,
                "spdx_license": t.spdx_license,
            }
        )
    return {
        "genekin_version": __version__,
        "python_version": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()}",
        "tools": tools,
    }


def _read_tsv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8") as fh:
        return [dict(r) for r in csv.DictReader(fh, delimiter="\t")]


def _to_float(val: Any) -> float | None:
    try:
        if val is None or val == "" or str(val).lower() in ("none", "nan", "-"):
            return None
        return float(val)
    except (TypeError, ValueError):
        return None


def _to_int(val: Any) -> int | None:
    f = _to_float(val)
    return int(round(f)) if f is not None else None


def _load_project_tables(project: ProjectMetadata) -> dict[str, Any]:
    """从工作区缓存加载所有轻量结构化统计表（不含原始序列）。"""
    ws = Path(project.workspace_dir) / "cache"
    id_map = _read_tsv(ws / "M2_identify" / "id_map.tsv")
    props = _read_tsv(ws / "M3_properties" / "physicochemical_properties.tsv")
    synteny_pairs = _read_tsv(ws / "M6_synteny" / "synteny_pairs.tsv")
    kaks_rows = _read_tsv(ws / "M7_selection" / "kaks_results.tsv")
    promoter_rows = _read_tsv(ws / "M8_promoter" / "promoter_cis_elements.tsv")
    expr_rows = _read_tsv(ws / "M9_expression" / "expression_tau.tsv")

    composite_rows: list[dict[str, Any]] = []
    comp_path = ws / "M5_structure" / "composite_data.json"
    if comp_path.is_file():
        try:
            comp_data = json.loads(comp_path.read_text(encoding="utf-8"))
            composite_rows = list(comp_data.get("rows", []))
        except (OSError, json.JSONDecodeError):
            pass

    leaf_to_group: dict[str, str] = {}
    subfam_path = ws / "M4_phylogeny" / "subfamilies.json"
    if subfam_path.is_file():
        try:
            sf_data = json.loads(subfam_path.read_text(encoding="utf-8"))
            if isinstance(sf_data.get("leaf_to_group"), dict):
                leaf_to_group = {str(k): str(v) for k, v in sf_data["leaf_to_group"].items()}
        except (OSError, json.JSONDecodeError):
            pass

    member_dup_mode: dict[str, str] = {}
    syn_plot_path = ws / "M6_synteny" / "synteny_plot_data.json"
    if syn_plot_path.is_file():
        try:
            sp_data = json.loads(syn_plot_path.read_text(encoding="utf-8"))
            for item in sp_data.get("members", []):
                if isinstance(item, dict) and item.get("renamed_id"):
                    member_dup_mode[str(item["renamed_id"])] = str(item.get("primary_mode", ""))
        except (OSError, json.JSONDecodeError):
            pass

    promoter_genes: list[dict[str, Any]] = []
    prom_plot_path = ws / "M8_promoter" / "promoter_plot_data.json"
    if prom_plot_path.is_file():
        try:
            pp_data = json.loads(prom_plot_path.read_text(encoding="utf-8"))
            if isinstance(pp_data.get("genes"), list):
                promoter_genes = [g for g in pp_data["genes"] if isinstance(g, dict)]
        except (OSError, json.JSONDecodeError):
            pass

    domains_meta: dict[str, Any] = {}
    domains_path = ws / "M2_identify" / "domains.json"
    if domains_path.is_file():
        try:
            d_raw = json.loads(domains_path.read_text(encoding="utf-8"))
            if isinstance(d_raw, dict):
                quarantined = d_raw.get("quarantined") or []
                domains_meta = {
                    "threshold_mode": d_raw.get("threshold_mode"),
                    "min_domain_coverage": d_raw.get("min_domain_coverage"),
                    "quarantined_count": len(quarantined),
                    "quarantined_sample": [
                        {
                            k: q.get(k)
                            for k in ("gene_id", "raw_gene_id", "reason", "best_score", "best_coverage")
                            if k in q
                        }
                        for q in quarantined[:30]
                        if isinstance(q, dict)
                    ],
                }
        except (OSError, json.JSONDecodeError):
            pass

    pangenome_summary: dict[str, Any] = {}
    pan_path = ws / "V2_pangenome" / "pangenome_summary.json"
    if pan_path.is_file():
        try:
            p_raw = json.loads(pan_path.read_text(encoding="utf-8"))
            if isinstance(p_raw, dict):
                pangenome_summary = p_raw
        except (OSError, json.JSONDecodeError):
            pass

    return {
        "id_map": id_map,
        "props": props,
        "composite_rows": composite_rows,
        "leaf_to_group": leaf_to_group,
        "member_dup_mode": member_dup_mode,
        "synteny_pairs": synteny_pairs,
        "kaks_rows": kaks_rows,
        "promoter_rows": promoter_rows,
        "promoter_genes": promoter_genes,
        "expr_rows": expr_rows,
        "domains_meta": domains_meta,
        "pangenome_summary": pangenome_summary,
    }


def _find_mentioned_genes(
    question: str,
    tables: dict[str, Any],
) -> list[dict[str, Any]]:
    """识别用户问题中提及的具体基因编号（兼容重命名 ID 与原始基因 ID），组装跨模块完整档案。"""
    q_low = question.lower()
    id_map: list[dict[str, str]] = tables["id_map"]
    if not id_map:
        return []

    props_by_id = {r.get("gene_id", ""): r for r in tables["props"]}
    comp_by_id = {str(r.get("renamed_id", "")): r for r in tables["composite_rows"]}
    prom_by_id = {
        r.get("renamed_id") or r.get("gene_id", ""): r for r in tables["promoter_rows"]
    }
    expr_by_id = {
        r.get("renamed_id") or r.get("gene_id", ""): r for r in tables["expr_rows"]
    }

    matched_rows: list[dict[str, str]] = []
    seen: set[str] = set()
    # 按编号长度降序匹配，避免 AtWRKY1 误截断 AtWRKY10
    ordered = sorted(id_map, key=lambda r: len(r.get("renamed_id", "")), reverse=True)
    for row in ordered:
        rid = row.get("renamed_id", "")
        raw_id = row.get("raw_gene_id", "")
        if not rid or rid in seen:
            continue
        rid_pat = rf"(?<![a-z0-9_]){re.escape(rid.lower())}(?![a-z0-9_])"
        raw_pat = rf"(?<![a-z0-9_]){re.escape(raw_id.lower())}(?![a-z0-9_])" if raw_id else ""
        if re.search(rid_pat, q_low) or (raw_pat and re.search(raw_pat, q_low)):
            seen.add(rid)
            matched_rows.append(row)
            if len(matched_rows) >= 5:
                break

    profiles: list[dict[str, Any]] = []
    for row in matched_rows:
        rid = row.get("renamed_id", "")
        prop = props_by_id.get(rid, {})
        comp = comp_by_id.get(rid, {})
        prom = prom_by_id.get(rid, {})
        expr = expr_by_id.get(rid, {})

        partners = [
            {
                "partner": p["gene_b"] if p.get("gene_a") == rid else p.get("gene_a", ""),
                "dup_type": p.get("dup_type", ""),
                "pident": _to_float(p.get("pident")),
            }
            for p in tables["synteny_pairs"]
            if p.get("gene_a") == rid or p.get("gene_b") == rid
        ][:5]
        kaks_hits = [
            {
                "partner": k["gene_b"] if k.get("gene_a") == rid else k.get("gene_a", ""),
                "ka": _to_float(k.get("ka")),
                "ks": _to_float(k.get("ks")),
                "ka_ks": _to_float(k.get("ka_ks")),
                "saturated": str(k.get("saturated", "")).lower() == "true",
            }
            for k in tables["kaks_rows"]
            if k.get("gene_a") == rid or k.get("gene_b") == rid
        ][:5]

        profile: dict[str, Any] = {
            "renamed_id": rid,
            "raw_gene_id": row.get("raw_gene_id", ""),
            "chrom": row.get("chrom", ""),
            "start": _to_int(row.get("start")),
            "end": _to_int(row.get("end")),
            "strand": row.get("strand", ""),
            "domain_count": _to_int(row.get("domain_count")),
            "protein_length_aa": _to_int(prop.get("length_aa") or row.get("protein_length")),
            "mw_kda": _to_float(prop.get("mw_kda")),
            "pi": _to_float(prop.get("pi")),
            "instability_index": _to_float(prop.get("instability_index")),
            "stable": str(prop.get("stable", "")).lower() == "true" if prop else None,
            "gravy": _to_float(prop.get("gravy")),
            "subfamily": comp.get("group"),
            "exon_count": comp.get("exon_count"),
            "gene_length_bp": comp.get("gene_length"),
            "synteny_partners": partners,
            "kaks_pairs": kaks_hits,
        }
        if prom:
            profile["promoter_cis"] = {
                k: _to_int(prom.get(k))
                for k in ("Light", "Hormone", "Stress", "Development")
                if k in prom
            }
        if expr:
            profile["expression_tau"] = _to_float(expr.get("tau"))
        profiles.append(profile)
    return profiles


def _detect_intents(question: str) -> set[str]:
    """根据中英文关键词识别用户提问涉及的分析维度。"""
    q = question.lower()
    intents: set[str] = set()
    rules: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("count", ("多少", "几个", "数量", "总数", "鉴定", "成员", "命名", "how many", "count", "total", "number of", "identified", "members")),
        ("chrom", ("染色体", "分布", "chr", "定位", "chromosome", "location", "distribution")),
        ("properties", ("最长", "最短", "理化", "等电点", "pi", "分子量", "mw", "亲水", "疏水", "gravy", "稳定", "不稳定", "长度", "longest", "shortest", "property", "isoelectric", "stable", "unstable", "weight")),
        ("phylogeny", ("系统发育", "进化树", "亚家族", "分支", "分组", "支持率", "bootstrap", "phylogen", "tree", "subfamily", "clade", "group")),
        ("structure", ("外显子", "内含子", "结构域", "基因结构", "双结构域", "多结构域", "exon", "intron", "domain", "structure")),
        ("synteny", ("共线性", "复制", "wgd", "片段复制", "串联", "邻近", "散在", "单拷贝", "tandem", "segmental", "synteny", "duplication", "collinear", "paralog")),
        ("kaks", ("ka/ks", "kaks", "选择压力", "纯化", "正选择", "饱和", "ks", "selection", "purifying", "positive", "saturated")),
        ("promoter", ("启动子", "顺式", "元件", "胁迫", "激素", "光响应", "发育", "w-box", "gc", "promoter", "cis", "motif", "stress", "hormone")),
        ("expression", ("表达", "tau", "组织特异", "转录组", "tpm", "fpkm", "expression", "tissue", "diverg")),
        ("pangenome", ("泛基因", "pav", "cnv", "heaps", "核心基因", "品系", "开放", "pangenome", "pan-genome", "core", "dispensable")),
        ("provenance", ("软件", "版本", "工具", "参数", "阈值", "护栏", "质控", "耗时", "时间", "输入文件", "许可", "license", "version", "software", "tool", "parameter", "threshold", "guardrail", "qc", "runtime", "duration", "method", "方法")),
    )
    for tag, keywords in rules:
        if any(k in q for k in keywords):
            intents.add(tag)
    return intents


def _build_retrieved_evidence(
    question: str,
    context: AIGroundedContext,
    tables: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]], list[EvidenceCitation]]:
    """执行确定性表格检索与统计排序，为 LLM 与离线问答提供精准零幻觉依据。"""
    matched_genes = _find_mentioned_genes(question, tables)
    intents = _detect_intents(question)
    facts = context.facts
    evidence: dict[str, Any] = {
        "detected_intents": sorted(intents),
        "matched_genes": matched_genes,
    }
    citations: list[EvidenceCitation] = []
    seen_refs: set[str] = set()

    def add_cit(ref_id: str, step_id: str, label: str, value: Any) -> None:
        if ref_id in seen_refs or value is None:
            return
        seen_refs.add(ref_id)
        citations.append(EvidenceCitation(ref_id=ref_id, step_id=step_id, label=label, value=value))

    m1 = facts.get("M1", {})
    m2 = facts.get("M2", {})
    m3 = facts.get("M3", {})
    m4 = facts.get("M4", {})
    m5 = facts.get("M5", {})
    m6 = facts.get("M6", {})
    m7 = facts.get("M7", {})
    m8 = facts.get("M8", {})
    m9 = facts.get("M9", {})
    pan = facts.get("V2_pangenome", {})

    if m2:
        add_cit("M2.confirmed_count", "M2", "确权成员数", m2.get("confirmed_count"))
        if m2.get("chrom_distribution"):
            evidence["chrom_distribution"] = m2["chrom_distribution"]

    if tables["props"]:
        parsed_props = [
            {
                "gene_id": r.get("gene_id", ""),
                "length_aa": _to_int(r.get("length_aa")) or 0,
                "mw_kda": _to_float(r.get("mw_kda")) or 0.0,
                "pi": _to_float(r.get("pi")) or 0.0,
                "instability_index": _to_float(r.get("instability_index")) or 0.0,
                "stable": str(r.get("stable", "")).lower() == "true",
                "gravy": _to_float(r.get("gravy")) or 0.0,
            }
            for r in tables["props"]
        ]
        by_len = sorted(parsed_props, key=lambda x: x["length_aa"], reverse=True)
        by_pi = sorted(parsed_props, key=lambda x: x["pi"], reverse=True)
        evidence["top_longest_proteins"] = by_len[:5]
        evidence["top_shortest_proteins"] = list(reversed(by_len[-5:]))
        evidence["highest_pi_proteins"] = by_pi[:3]
        evidence["lowest_pi_proteins"] = list(reversed(by_pi[-3:]))
        evidence["stable_proteins"] = [p["gene_id"] for p in parsed_props if p["stable"]][:10]

    if tables["composite_rows"]:
        by_exon = sorted(
            tables["composite_rows"],
            key=lambda x: int(x.get("exon_count", 0) or 0),
            reverse=True,
        )
        evidence["most_exons_genes"] = [
            {"renamed_id": r["renamed_id"], "exon_count": r.get("exon_count"), "group": r.get("group")}
            for r in by_exon[:5]
        ]
        evidence["fewest_exons_genes"] = [
            {"renamed_id": r["renamed_id"], "exon_count": r.get("exon_count"), "group": r.get("group")}
            for r in reversed(by_exon[-5:])
        ]

    if tables["kaks_rows"]:
        valid_kaks = [
            {
                "gene_a": r.get("gene_a", ""),
                "gene_b": r.get("gene_b", ""),
                "dup_type": r.get("dup_type", ""),
                "ka": _to_float(r.get("ka")),
                "ks": _to_float(r.get("ks")),
                "ka_ks": _to_float(r.get("ka_ks")),
            }
            for r in tables["kaks_rows"]
            if str(r.get("saturated", "")).lower() != "true" and _to_float(r.get("ka_ks")) is not None
        ]
        pos_pairs = [p for p in valid_kaks if (p["ka_ks"] or 0.0) > 1.0]
        highest_kaks = sorted(valid_kaks, key=lambda x: x["ka_ks"] or 0.0, reverse=True)[:5]
        lowest_kaks = sorted(valid_kaks, key=lambda x: x["ka_ks"] or 0.0)[:5]
        wgd_anchors = [p for p in valid_kaks if p.get("dup_type") == "WGD_Segmental"][:10]
        evidence["positive_selection_pairs"] = pos_pairs[:10]
        evidence["highest_kaks_pairs"] = highest_kaks
        evidence["lowest_kaks_pairs"] = lowest_kaks
        if wgd_anchors:
            evidence["wgd_anchor_kaks_pairs"] = wgd_anchors

    if tables["synteny_pairs"]:
        kaks_lookup: dict[tuple[str, str], dict[str, Any]] = {}
        for kr in tables["kaks_rows"]:
            ka_key = (kr.get("gene_a", ""), kr.get("gene_b", ""))
            kaks_lookup[ka_key] = {
                "ka": _to_float(kr.get("ka")),
                "ks": _to_float(kr.get("ks")),
                "ka_ks": _to_float(kr.get("ka_ks")),
                "saturated": str(kr.get("saturated", "")).lower() == "true",
                "selection_regime": kr.get("selection_regime", ""),
            }
        pairs_by_type: dict[str, list[dict[str, Any]]] = {}
        for r in tables["synteny_pairs"]:
            dt = r.get("dup_type", "Other") or "Other"
            bucket = pairs_by_type.setdefault(dt, [])
            if len(bucket) >= 15:
                continue
            ga, gb = r.get("gene_a", ""), r.get("gene_b", "")
            kinfo = kaks_lookup.get((ga, gb)) or kaks_lookup.get((gb, ga)) or {}
            entry: dict[str, Any] = {
                "gene_a": ga,
                "gene_b": gb,
                "dup_type": dt,
                "pident": _to_float(r.get("pident")),
            }
            if kinfo:
                entry.update(
                    {
                        "ks": kinfo.get("ks"),
                        "ka_ks": kinfo.get("ka_ks"),
                        "saturated": kinfo.get("saturated"),
                    }
                )
            bucket.append(entry)
        evidence["synteny_pairs_by_type"] = pairs_by_type
        evidence["top_synteny_pairs"] = [
            {
                "gene_a": r.get("gene_a", ""),
                "gene_b": r.get("gene_b", ""),
                "dup_type": r.get("dup_type", ""),
                "pident": _to_float(r.get("pident")),
            }
            for r in tables["synteny_pairs"][:8]
        ]

    # 全成员跨模块精简目录（无任何原始序列，支持任意染色体/亚家族/结构域/外显子/复制模式精准问答）
    if tables["id_map"]:
        props_by_id = {r.get("gene_id", ""): r for r in tables["props"]}
        comp_by_id = {str(r.get("renamed_id", "")): r for r in tables["composite_rows"]}
        prom_by_id = {
            r.get("renamed_id") or r.get("gene_id", ""): r for r in tables["promoter_rows"]
        }
        leaf_to_group: dict[str, str] = tables.get("leaf_to_group", {})
        member_dup_mode: dict[str, str] = tables.get("member_dup_mode", {})

        genes_by_chrom: dict[str, list[str]] = {}
        genes_by_subfamily: dict[str, list[str]] = {}
        genes_by_dup_mode: dict[str, list[str]] = {}
        multi_domain_genes: list[dict[str, Any]] = []
        catalog_rows: list[str] = []

        for row in tables["id_map"]:
            rid = row.get("renamed_id", "")
            if not rid:
                continue
            chrom_label = _fmt_chr(row.get("chrom", ""))
            genes_by_chrom.setdefault(chrom_label, []).append(rid)

            prop = props_by_id.get(rid, {})
            comp = comp_by_id.get(rid, {})
            prom = prom_by_id.get(rid, {})
            subfam = str(comp.get("group") or leaf_to_group.get(rid) or "-")
            if subfam != "-":
                genes_by_subfamily.setdefault(subfam, []).append(rid)
            dup_mode = member_dup_mode.get(rid) or "-"
            if dup_mode != "-":
                genes_by_dup_mode.setdefault(dup_mode, []).append(rid)

            dom_n = _to_int(row.get("domain_count")) or 0
            len_aa = _to_int(prop.get("length_aa") or row.get("protein_length")) or 0
            if dom_n >= 2:
                multi_domain_genes.append(
                    {
                        "renamed_id": rid,
                        "chrom": chrom_label,
                        "domain_count": dom_n,
                        "length_aa": len_aa,
                        "subfamily": subfam,
                    }
                )

            cis_txt = (
                f"{prom.get('Light', 0)}/{prom.get('Hormone', 0)}/{prom.get('Stress', 0)}/{prom.get('Development', 0)}"
                if prom
                else "-"
            )
            stable_flag = (
                "Y" if str(prop.get("stable", "")).lower() == "true" else ("N" if prop else "-")
            )
            catalog_rows.append(
                "|".join(
                    [
                        rid,
                        row.get("raw_gene_id", ""),
                        chrom_label,
                        f"{row.get('start', '')}-{row.get('end', '')}",
                        row.get("strand", ""),
                        str(len_aa),
                        str(prop.get("mw_kda", "-")),
                        str(prop.get("pi", "-")),
                        str(prop.get("instability_index", "-")),
                        stable_flag,
                        str(prop.get("gravy", "-")),
                        str(dom_n),
                        str(comp.get("exon_count", "-")),
                        subfam,
                        dup_mode,
                        cis_txt,
                    ]
                )
            )

        evidence["genes_by_chrom"] = {
            k: genes_by_chrom[k]
            for k in sorted(
                genes_by_chrom,
                key=lambda c: (0, int(c[3:])) if c.startswith("Chr") and c[3:].isdigit() else (1, c),
            )
        }
        if genes_by_subfamily:
            evidence["genes_by_subfamily"] = genes_by_subfamily
        if genes_by_dup_mode:
            evidence["genes_by_dup_mode"] = genes_by_dup_mode
        if multi_domain_genes:
            evidence["multi_domain_genes"] = multi_domain_genes[:40]

        header = "id|raw_id|chr|start-end|strand|aa|kDa|pI|II|stable|gravy|domains|exons|subfamily|dup_mode|Light/Hormone/Stress/Dev"
        evidence["member_catalog_header"] = header
        if len(catalog_rows) <= 150:
            evidence["member_catalog_rows"] = catalog_rows
        else:
            # 超大家族（>150 成员）按问题提及的染色体/亚家族/复制模式精准抽样，控制上下文长度
            q_low = question.lower()
            filtered = [
                line
                for line in catalog_rows
                if any(
                    tok and tok.lower() in q_low
                    for tok in (line.split("|")[2], line.split("|")[13], line.split("|")[14])
                )
            ]
            evidence["member_catalog_rows"] = (filtered or catalog_rows)[:80]
            evidence["member_catalog_truncated_from"] = len(catalog_rows)

    # 启动子具体顺式元件（如 W-box、ABRE、G-box）按基因计数排行
    if tables.get("promoter_genes"):
        motif_map: dict[str, list[tuple[str, int]]] = {}
        for g in tables["promoter_genes"]:
            rid = str(g.get("renamed_id", ""))
            els = g.get("elements")
            if not rid or not isinstance(els, dict):
                continue
            for m_name, cnt in els.items():
                c_int = _to_int(cnt) or 0
                if c_int > 0:
                    motif_map.setdefault(str(m_name), []).append((rid, c_int))

        q_low = question.lower()
        target_motifs: list[str] = [
            str(item["name"])
            for item in m8.get("top_elements", [])[:6]
            if isinstance(item, dict) and item.get("name")
        ]
        for m_name in motif_map:
            if m_name.lower() in q_low and m_name not in target_motifs:
                target_motifs.append(m_name)

        top_by_motif: dict[str, list[dict[str, Any]]] = {}
        for m_name in target_motifs:
            hits = motif_map.get(m_name, [])
            if not hits:
                continue
            hits.sort(key=lambda x: (-x[1], x[0]))
            top_by_motif[m_name] = [
                {"renamed_id": rid, "count": cnt} for rid, cnt in hits[:6]
            ]
        if top_by_motif:
            evidence["top_genes_by_motif"] = top_by_motif

    # 按意图精准补充引用徽章
    if "count" in intents or "chrom" in intents or not intents:
        if m1.get("input_sequences") is not None:
            add_cit("M1.input_sequences", "M1", "输入蛋白数", m1.get("input_sequences"))
        if m2.get("multi_domain_count") is not None:
            add_cit("M2.multi_domain_count", "M2", "多结构域成员数", m2.get("multi_domain_count"))
    if "properties" in intents and m3:
        add_cit("M3.length_range", "M3", "长度区间 (aa)", f"{m3.get('length_aa_min')}–{m3.get('length_aa_max')}")
        add_cit("M3.pi_mean", "M3", "平均 pI", m3.get("pi_mean"))
        add_cit("M3.gravy_mean", "M3", "平均 GRAVY", m3.get("gravy_mean"))
    if "phylogeny" in intents and m4:
        add_cit("M4.group_counts", "M4", "亚家族数量", len(m4.get("group_counts", {})))
        add_cit("M4.high_support_nodes_pct", "M4", "高支持率节点", f"{m4.get('high_support_nodes_pct')}%")
    if "structure" in intents and m5:
        add_cit("M5.exon_range", "M5", "外显子数区间", f"{m5.get('min_exons')}–{m5.get('max_exons')}")
    if "synteny" in intents and m6:
        add_cit("M6.total_homolog_pairs", "M6", "同源基因对数", m6.get("total_homolog_pairs"))
        add_cit("M6.dominant_mode", "M6", "主导复制模式", m6.get("dominant_duplication_mode"))
    if "kaks" in intents and m7:
        add_cit("M7.kaks_median", "M7", "Ka/Ks 中位数", m7.get("kaks_median"))
        add_cit("M7.positive_pairs", "M7", "正选择对数", m7.get("positive_pairs"))
        add_cit("M7.saturated_pairs", "M7", "Ks>2 饱和对数", m7.get("saturated_pairs"))
    if "promoter" in intents and m8:
        add_cit("M8.gc_content_pct", "M8", "启动子 GC%", f"{m8.get('gc_content_pct')}%")
        top_el = m8.get("top_elements", [])
        if top_el:
            add_cit("M8.top_element", "M8", "最高频顺式元件", f"{top_el[0]['name']} ({top_el[0]['count']})")
    if "expression" in intents and m9 and m9.get("expression_available"):
        add_cit("M9.tau_median", "M9", "Tau 中位数", m9.get("tau_median"))
    if "pangenome" in intents and pan:
        add_cit("V2.accessions", "V2", "泛基因组品系数", pan.get("accession_count") or pan.get("n_accessions"))
        heaps = pan.get("heaps", {}) if isinstance(pan.get("heaps"), dict) else {}
        if heaps.get("alpha") is not None:
            add_cit("V2.heaps_alpha", "V2", "Heaps α", heaps.get("alpha"))

    for g in matched_genes:
        add_cit(f"gene.{g['renamed_id']}", "M2", g["renamed_id"], f"Chr{g['chrom']} ({g['protein_length_aa']} aa)")

    if not citations:
        citations = list(context.citations[:6])

    assert_no_raw_sequences(evidence)
    return evidence, matched_genes, citations


def _suggested_questions(context: AIGroundedContext, language: str) -> list[str]:
    fam = context.family_name
    if language == "en":
        return [
            f"How many {fam} genes were identified in total and how are they distributed across chromosomes?",
            f"Which duplication mode dominates {fam} family expansion?",
            f"What are the longest protein and highest Ka/Ks paralog pairs?",
            f"Which promoter cis-elements and stress-enriched {fam} genes stand out?",
        ]
    return [
        f"本次分析一共鉴定到多少个 {fam}？各染色体分布如何？",
        f"{fam} 家族扩张以哪种复制模式为主？有多少对片段/串联复制？",
        f"最长的蛋白和 Ka/Ks 最高的基因对分别是哪些？",
        f"启动子中富集哪些顺式元件？哪些基因最值得优先做逆境验证？",
    ]


def _fmt_chr(chrom: str) -> str:
    c = str(chrom).strip()
    return f"Chr{c}" if c.isdigit() else c


def _build_project_dossier(
    project: ProjectMetadata,
    steps: dict[StepId, StepRunRecord],
    tables: dict[str, Any],
    plots: list[PlotSpec] | None = None,
) -> dict[str, Any]:
    """构建完整项目元数据、软件版本、参数、质控护栏与图件规格档案（零原始序列）。"""
    input_assets = []
    for asset in project.assets:
        item: dict[str, Any] = {
            "role": asset.role,
            "filename": Path(asset.path).name,
        }
        if asset.checksum:
            item["size_bytes"] = asset.checksum.size_bytes
            item["md5"] = asset.checksum.md5
            item["sha256_prefix"] = asset.checksum.sha256[:16]
        input_assets.append(item)

    steps_audit: dict[str, Any] = {}
    for sid in StepId:
        rec = steps.get(sid)
        if rec is None:
            continue
        steps_audit[sid.value] = {
            "status": rec.status.value,
            "params": rec.params,
            "duration_sec": round(rec.duration_sec, 3) if rec.duration_sec is not None else None,
            "started_at": rec.started_at.isoformat() if rec.started_at else None,
            "finished_at": rec.finished_at.isoformat() if rec.finished_at else None,
            "artifacts": [Path(a).name for a in rec.artifacts],
            "guardrails": [
                {
                    "id": g.guardrail_id,
                    "title": g.title,
                    "level": g.level.value if hasattr(g.level, "value") else str(g.level),
                    "summary": g.summary,
                    "metrics": g.metrics,
                    "hint": g.actionable_hint,
                }
                for g in rec.guardrails
            ],
            "error_message": rec.error_message,
        }

    dossier: dict[str, Any] = {
        "project_metadata": {
            "project_id": project.project_id,
            "name": project.name,
            "species_name": project.species_name,
            "family_name": project.family_name,
            "pfam_ids": project.pfam_ids,
            "analysis_mode": project.mode.value if hasattr(project.mode, "value") else str(project.mode),
            "created_at": project.created_at.isoformat(),
            "updated_at": project.updated_at.isoformat(),
            "input_assets": input_assets,
        },
        "software_environment": _cached_software_environment(),
        "pipeline_steps_audit": steps_audit,
    }
    if tables.get("domains_meta"):
        dossier["domain_filtering_audit"] = tables["domains_meta"]
    if tables.get("pangenome_summary"):
        dossier["pangenome_summary"] = tables["pangenome_summary"]
    if tables.get("expr_rows"):
        parsed_expr = [
            {
                "gene_id": r.get("renamed_id") or r.get("gene_id", ""),
                "tau": _to_float(r.get("tau")),
                "max_tissue": r.get("max_tissue", ""),
                "max_expr": _to_float(r.get("max_expr")),
            }
            for r in tables["expr_rows"]
            if _to_float(r.get("tau")) is not None
        ]
        if parsed_expr:
            by_tau = sorted(parsed_expr, key=lambda x: x["tau"] or 0.0, reverse=True)
            dossier["expression_top_specific_tau"] = by_tau[:8]
            dossier["expression_most_constitutive_tau"] = list(reversed(by_tau[-8:]))
    if plots:
        dossier["figure_specs"] = [
            {
                "figure_id": p.figure_id,
                "title": p.title,
                "palette_name": p.palette_name,
                "canvas": p.canvas.model_dump(mode="json") if hasattr(p.canvas, "model_dump") else p.canvas,
                "bootstrap_threshold": p.bootstrap_threshold,
                "extra": p.extra,
            }
            for p in plots
        ]
    return dossier


def _local_grounded_answer(
    question: str,
    context: AIGroundedContext,
    evidence: dict[str, Any],
    matched_genes: list[dict[str, Any]],
    language: str,
    dossier: dict[str, Any] | None = None,
) -> str:
    """无外接 API Key 时基于真实分析结果直接精准回答用户问题（零幻觉）。"""
    facts = context.facts
    completed = facts.get("completed_steps", [])
    fam = context.family_name
    species = context.species_name
    if not completed:
        return (
            f"No completed analysis modules yet for {species} {fam}. Please click 'Run Pipeline' first."
            if language == "en"
            else f"当前项目（{species} {fam}）尚未运行分析流水线，请先点击右上角「一键运行流水线」生成结果后再提问。"
        )

    intents = set(evidence.get("detected_intents", []))
    m1 = facts.get("M1", {})
    m2 = facts.get("M2", {})
    m3 = facts.get("M3", {})
    m4 = facts.get("M4", {})
    m5 = facts.get("M5", {})
    m6 = facts.get("M6", {})
    m7 = facts.get("M7", {})
    m8 = facts.get("M8", {})
    m9 = facts.get("M9", {})
    pan = facts.get("V2_pangenome", {})

    parts: list[str] = []

    # 1. 具体基因定点查询
    if matched_genes:
        for g in matched_genes:
            if language == "en":
                line = (
                    f"**{g['renamed_id']}** (raw ID: `{g['raw_gene_id']}`, Chr{g['chrom']}:{g['start']}–{g['end']}, strand `{g['strand']}`): "
                    f"{g['protein_length_aa']} aa, MW {g['mw_kda']} kDa, pI {g['pi']}, GRAVY {g['gravy']}, "
                    f"{'stable' if g['stable'] else 'unstable'} (II={g['instability_index']}); "
                    f"subfamily {g.get('subfamily') or '-'}, {g.get('domain_count')} domain(s), {g.get('exon_count')} exon(s)."
                )
            else:
                stab = "稳定" if g["stable"] else "不稳定"
                line = (
                    f"**{g['renamed_id']}**（原始编号 `{g['raw_gene_id']}`，位于 Chr{g['chrom']}:{g['start']}–{g['end']}，链向 `{g['strand']}`）："
                    f"蛋白长 **{g['protein_length_aa']} aa**，分子量 {g['mw_kda']} kDa，等电点 pI = {g['pi']}，GRAVY = {g['gravy']}，"
                    f"不稳定系数 {g['instability_index']}（{stab}）；归属 **{g.get('subfamily') or '-'}**，"
                    f"含 {g.get('domain_count')} 个保守结构域、{g.get('exon_count')} 个外显子。"
                )
            if g.get("synteny_partners"):
                p_txt = ", ".join(f"{p['partner']} ({p['dup_type']}, {p['pident']}%)" for p in g["synteny_partners"][:3])
                line += f" Homolog partners: {p_txt}." if language == "en" else f" 同源伴侣：{p_txt}。"
            if g.get("promoter_cis"):
                c_txt = ", ".join(f"{k}:{v}" for k, v in g["promoter_cis"].items())
                line += f" Promoter cis-elements: {c_txt}." if language == "en" else f" 启动子顺式元件：{c_txt}。"
            parts.append(line)

    # 2. 成员数量与鉴定结果
    if "count" in intents or (not intents and not matched_genes):
        confirmed = m2.get("confirmed_count")
        multi = m2.get("multi_domain_count", 0)
        single = (int(confirmed) - int(multi)) if confirmed is not None else 0
        prefix = m2.get("rename_prefix", fam)
        chrom_dist = m2.get("chrom_distribution", {})
        ordered_chr = sorted(chrom_dist.items(), key=lambda kv: (0, int(kv[0])) if kv[0].isdigit() else (1, kv[0]))
        chr_txt = (
            "、".join(f"{_fmt_chr(c)}: {n}" for c, n in ordered_chr)
            if language == "zh"
            else ", ".join(f"{_fmt_chr(c)}: {n}" for c, n in ordered_chr)
        )
        if language == "en":
            parts.append(
                f"A total of **{confirmed}** confirmed {fam} members were identified in *{species}* "
                f"(renamed `{prefix}1`–`{prefix}{confirmed}` from {m1.get('input_sequences', confirmed)} input sequences; "
                f"{single} single-domain and {multi} multi-domain members). "
                f"Chromosomal distribution: {chr_txt}."
            )
        else:
            parts.append(
                f"本次分析在 *{species}* 中共鉴定并确权了 **{confirmed} 个 {fam} 家族成员**"
                f"（从 {m1.get('input_sequences', confirmed)} 条输入蛋白经去冗余与结构域确权获得，按染色体顺序命名为 `{prefix}1`–`{prefix}{confirmed}`；"
                f"其中单结构域 {single} 个，双/多结构域 {multi} 个）。各染色体分布：{chr_txt}。"
            )

    # 3. 染色体分布专项（即使问题同时含“多少”，仍输出最值与完整逐条统计）
    if "chrom" in intents and m2.get("chrom_distribution"):
        chrom_dist = m2["chrom_distribution"]
        ordered_chr = sorted(chrom_dist.items(), key=lambda kv: (0, int(kv[0])) if kv[0].isdigit() else (1, kv[0]))
        max_n = max(chrom_dist.values())
        min_n = min(chrom_dist.values())
        max_chrs = [_fmt_chr(c) for c, n in ordered_chr if n == max_n]
        min_chrs = [_fmt_chr(c) for c, n in ordered_chr if n == min_n]
        if language == "en":
            parts.append(
                f"Chromosomal distribution across {len(ordered_chr)} chromosomes: "
                + ", ".join(f"{_fmt_chr(c)} ({n})" for c, n in ordered_chr)
                + f". Highest: {', '.join(max_chrs)} ({max_n}); lowest: {', '.join(min_chrs)} ({min_n})."
            )
        else:
            parts.append(
                f"全部 {m2.get('confirmed_count')} 个 {fam} 成员在 {len(ordered_chr)} 条染色体上的分布为："
                + "、".join(f"{_fmt_chr(c)}（{n} 个）" for c, n in ordered_chr)
                + f"；其中 **{'、'.join(max_chrs)} 最多（{max_n} 个）**，{'、'.join(min_chrs)} 最少（{min_n} 个）。"
            )

    # 4. 理化性质与极值基因
    if "properties" in intents and m3:
        longest = evidence.get("top_longest_proteins", [])[:2]
        shortest = evidence.get("top_shortest_proteins", [])[:2]
        hi_pi = evidence.get("highest_pi_proteins", [])[:1]
        lo_pi = evidence.get("lowest_pi_proteins", [])[:1]
        if language == "en":
            l_txt = ", ".join(f"{g['gene_id']} ({g['length_aa']} aa)" for g in longest)
            s_txt = ", ".join(f"{g['gene_id']} ({g['length_aa']} aa)" for g in shortest)
            parts.append(
                f"Protein length spans **{m3.get('length_aa_min')}–{m3.get('length_aa_max')} aa** (median {m3.get('length_aa_median')} aa; longest: {l_txt}; shortest: {s_txt}). "
                f"pI ranges {m3.get('pi_min')}–{m3.get('pi_max')} (mean {m3.get('pi_mean')}), mean GRAVY = {m3.get('gravy_mean')}, "
                f"and {m3.get('unstable_protein_count')}/{m3.get('protein_count')} ({m3.get('unstable_ratio_pct')}%) are unstable (II > 40)."
            )
        else:
            l_txt = "、".join(f"{g['gene_id']}（{g['length_aa']} aa, {g['mw_kda']} kDa）" for g in longest)
            s_txt = "、".join(f"{g['gene_id']}（{g['length_aa']} aa）" for g in shortest)
            pi_ext = ""
            if hi_pi and lo_pi:
                pi_ext = f"（最高 {hi_pi[0]['gene_id']} pI={hi_pi[0]['pi']}，最低 {lo_pi[0]['gene_id']} pI={lo_pi[0]['pi']}）"
            parts.append(
                f"蛋白长度范围为 **{m3.get('length_aa_min')}–{m3.get('length_aa_max')} aa**（中位数 {m3.get('length_aa_median')} aa），"
                f"最长为 {l_txt}，最短为 {s_txt}；理论等电点 pI 范围 {m3.get('pi_min')}–{m3.get('pi_max')}（均值 {m3.get('pi_mean')}）{pi_ext}；"
                f"平均 GRAVY = {m3.get('gravy_mean')}（整体亲水），{m3.get('unstable_protein_count')}/{m3.get('protein_count')}（{m3.get('unstable_ratio_pct')}%）成员不稳定系数 > 40。"
            )

    # 5. 系统发育与亚家族
    if "phylogeny" in intents and m4:
        gc = m4.get("group_counts", {})
        g_txt = "、".join(f"{k}: {v} 个" for k, v in gc.items()) if language == "zh" else ", ".join(f"{k}: {v}" for k, v in gc.items())
        if language == "en":
            parts.append(
                f"Phylogenetic tree ({m4.get('tree_engine')}) retained {m4.get('trimmed_columns')} trimmed columns with "
                f"**{m4.get('high_support_nodes_pct')}%** high-support nodes (≥70), dividing members into {len(gc)} subfamilies: {g_txt}."
            )
        else:
            parts.append(
                f"系统发育分析（{m4.get('tree_engine')}，修剪后 {m4.get('trimmed_columns')} 列）高支持率节点（≥70）占比 **{m4.get('high_support_nodes_pct')}%**，"
                f"共划分为 {len(gc)} 个亚家族：{g_txt}。"
            )

    # 6. 基因结构与外显子
    if "structure" in intents and m5:
        most_ex = evidence.get("most_exons_genes", [])[:2]
        ex_txt = "、".join(f"{g['renamed_id']}（{g['exon_count']} 个）" for g in most_ex) if language == "zh" else ", ".join(f"{g['renamed_id']} ({g['exon_count']})" for g in most_ex)
        if language == "en":
            parts.append(
                f"Exon counts range from **{m5.get('min_exons')} to {m5.get('max_exons')}** across {m5.get('matched_gene_structures')} matched gene models "
                f"(most exons: {ex_txt}; max genomic span {m5.get('max_gene_length')} bp)."
            )
        else:
            parts.append(
                f"GFF3 基因结构匹配 {m5.get('matched_gene_structures')} 个成员，外显子数范围为 **{m5.get('min_exons')}–{m5.get('max_exons')} 个**"
                f"（外显子最多：{ex_txt}；最长基因跨度 {m5.get('max_gene_length')} bp）。"
            )

    # 7. 共线性与复制模式
    if "synteny" in intents and m6:
        pm = m6.get("pair_type_counts", {})
        mm = m6.get("member_mode_counts", {})
        pm_txt = "、".join(f"{k}: {v} 对" for k, v in pm.items()) if language == "zh" else ", ".join(f"{k}: {v}" for k, v in pm.items())
        mm_txt = "、".join(f"{k}: {v} 个" for k, v in mm.items() if v) if language == "zh" else ", ".join(f"{k}: {v}" for k, v in mm.items() if v)
        if language == "en":
            parts.append(
                f"Synteny & duplication analysis identified **{m6.get('total_homolog_pairs')}** high-confidence homologous pairs ({pm_txt}). "
                f"Dominant expansion mode: **{m6.get('dominant_duplication_mode')}** (member breakdown: {mm_txt})."
            )
        else:
            parts.append(
                f"共线性与基因复制分析共鉴定到 **{m6.get('total_homolog_pairs')} 对**高置信同源基因对（{pm_txt}）；"
                f"家族扩张主导模式为 **{m6.get('dominant_duplication_mode')}**（成员归属：{mm_txt}）。"
            )

    # 8. Ka/Ks 选择压力
    if "kaks" in intents and m7 and m7.get("cds_available"):
        pos_list = evidence.get("positive_selection_pairs", [])
        hi_list = evidence.get("highest_kaks_pairs", [])[:2]
        hi_txt = "、".join(f"{p['gene_a']}–{p['gene_b']} (Ka/Ks={p['ka_ks']})" for p in hi_list)
        if language == "en":
            parts.append(
                f"Across {m7.get('evaluated_pairs')} evaluated pairs, {m7.get('saturated_pairs')} were Ks>2.0 saturated; "
                f"among {m7.get('valid_non_saturated_pairs')} valid pairs, **{m7.get('purifying_pairs')}** show purifying selection (Ka/Ks<1) and "
                f"**{m7.get('positive_pairs')}** show positive selection (median Ka/Ks = {m7.get('kaks_median')}; WGD anchor median Ks = {m7.get('wgd_anchor_ks_median')}). "
                f"Highest Ka/Ks pairs: {hi_txt}."
            )
        else:
            pos_note = (
                "正选择对包括 " + "、".join(f"{p['gene_a']}–{p['gene_b']} (Ka/Ks={p['ka_ks']})" for p in pos_list[:3])
                if pos_list
                else "未检出 Ka/Ks > 1 的正选择基因对"
            )
            parts.append(
                f"M7 选择压力共评估 {m7.get('evaluated_pairs')} 对同源基因（过滤 Ks > 2.0 饱和对 {m7.get('saturated_pairs')} 对），"
                f"在 {m7.get('valid_non_saturated_pairs')} 对有效对中，**{m7.get('purifying_pairs')} 对受纯化选择**，{pos_note}；"
                f"有效 Ka/Ks 中位数 = **{m7.get('kaks_median')}**，WGD 锚定对 Ks 中位数 = {m7.get('wgd_anchor_ks_median')}。最高 Ka/Ks 对：{hi_txt}。"
            )

    # 9. 启动子顺式元件
    if "promoter" in intents and m8 and m8.get("promoter_available"):
        cats = m8.get("category_totals", {})
        top_el = m8.get("top_elements", [])[:5]
        top_st = m8.get("top_stress_enriched_genes", [])[:3]
        cat_txt = "、".join(f"{k}: {v}" for k, v in cats.items())
        el_txt = "、".join(f"{e['name']} ({e['count']})" for e in top_el)
        st_txt = "、".join(f"{g['renamed_id']} ({g['Stress']} 处)" for g in top_st)
        if language == "en":
            parts.append(
                f"Promoter 2 kb analysis (empirical GC = {m8.get('gc_content_pct')}%) found cis-elements across categories: {cat_txt}. "
                f"Top motifs: {el_txt}. Top stress-enriched promoters: "
                + ", ".join(f"{g['renamed_id']} ({g['Stress']})" for g in top_st)
                + "."
            )
        else:
            parts.append(
                f"上游 2 kb 启动子分析（实测 GC = **{m8.get('gc_content_pct')}%**）四大类顺式元件统计为：{cat_txt}；"
                f"Top 5 高频元件：{el_txt}；胁迫响应元件最富集的优先候选基因：{st_txt}（提示：顺式元件预测需结合湿实验或转录组验证）。"
            )

    # 10. 表达谱
    if "expression" in intents:
        if m9 and m9.get("expression_available"):
            parts.append(
                f"M9 expression matched {m9.get('matched_genes')} genes with median Tau = {m9.get('tau_median')}; paralog divergence: {m9.get('divergence_counts')}."
                if language == "en"
                else f"M9 表达谱共匹配 {m9.get('matched_genes')} 个成员，中位组织特异性指数 Tau = **{m9.get('tau_median')}**；旁系分化分类：{m9.get('divergence_counts')}。"
            )
        else:
            parts.append(
                "No TPM/FPKM expression matrix has been uploaded to this project yet; import one in module M9 to analyze expression."
                if language == "en"
                else "当前项目尚未导入 TPM/FPKM 表达矩阵，可在左侧「M9 表达谱」模块中一键导入后自动计算。"
            )

    # 11. 泛基因组
    if "pangenome" in intents:
        if pan:
            heaps = pan.get("heaps", {}) if isinstance(pan.get("heaps"), dict) else {}
            parts.append(
                f"Pan-genome analysis ({pan.get('accession_count') or pan.get('n_accessions')} accessions): PAV classes {pan.get('pav_classes')}, Heaps α = {heaps.get('alpha')} ({heaps.get('openness')})."
                if language == "en"
                else f"V2 泛基因家族分析（{pan.get('accession_count') or pan.get('n_accessions')} 份品系）：PAV 分类 {pan.get('pav_classes')}，Heaps 开放指数 α = **{heaps.get('alpha')}**（{heaps.get('openness')}）。"
            )
        else:
            parts.append(
                "Pan-genome analysis has not been run for this project yet."
                if language == "en"
                else "当前项目尚未运行 V2 泛基因家族分析。"
            )

    # 12. 软件版本、运行参数、质控护栏与耗时溯源
    if "provenance" in intents and dossier:
        env = dossier.get("software_environment", {})
        tools_avail = [
            f"{t['display_name']} ({t['version']}, {t['spdx_license']})"
            for t in env.get("tools", [])
            if t.get("available")
        ]
        steps_audit = dossier.get("pipeline_steps_audit", {})
        step_durs = [
            f"{sid}: {info['duration_sec']}s"
            for sid, info in steps_audit.items()
            if info.get("status") == "completed" and info.get("duration_sec") is not None
        ]
        guardrail_lines = []
        for sid, info in steps_audit.items():
            for g in info.get("guardrails", []):
                guardrail_lines.append(f"{g['id']} ({g['level']}): {g['summary']}")
        if language == "en":
            parts.append(
                f"GeneKin **v{env.get('genekin_version')}** (Python {env.get('python_version')}, {env.get('platform')}). "
                f"Detected engines: {', '.join(tools_avail) or 'built-in Python engines'}. "
                + (f"Step durations: {', '.join(step_durs)}. " if step_durs else "")
                + (f"Guardrails: {'; '.join(guardrail_lines[:5])}." if guardrail_lines else "")
            )
        else:
            parts.append(
                f"当前运行环境为 **GeneKin v{env.get('genekin_version')}**（Python {env.get('python_version')}，{env.get('platform')}）。"
                f"已探测到的底层引擎与版本：{'；'.join(tools_avail) or '内置 Python 引擎'}。"
                + (f" 各步骤耗时：{'、'.join(step_durs)}。" if step_durs else "")
                + (f" 自动化质控护栏：{'；'.join(guardrail_lines[:5])}。" if guardrail_lines else "")
            )

    if not parts:
        # 兜底给全局精炼事实卡片，覆盖最核心数字
        confirmed = m2.get("confirmed_count", "-")
        dom_mode = m6.get("dominant_duplication_mode", "-")
        kaks_med = m7.get("kaks_median", "-")
        parts.append(
            f"Summary for *{species}* {fam}: **{confirmed}** confirmed members, dominant duplication mode **{dom_mode}**, "
            f"median non-saturated Ka/Ks = **{kaks_med}**. Ask about a specific gene (e.g., `{m2.get('rename_prefix', fam)}1`), "
            "chromosome counts, physicochemical stats, duplication pairs, Ka/Ks, or promoter motifs—or configure an AI API key in Settings for deep open-ended reasoning."
            if language == "en"
            else f"已基于 *{species}* {fam} 真实分析结果检索：共确权 **{confirmed} 个成员**，主导复制模式为 **{dom_mode}**，有效 Ka/Ks 中位数 = **{kaks_med}**。"
            f"你可以继续精准提问具体基因（如 `{m2.get('rename_prefix', fam)}1`）、染色体分布、最长/最短蛋白、正选择对或启动子顺式元件；在顶部「设置」中配置 AI Key 后可开启更深入的开放式科研问答。"
        )

    return "\n\n".join(parts)


async def answer_analysis_question(
    project: ProjectMetadata,
    steps: dict[StepId, StepRunRecord],
    request: AIChatRequest,
    effective_provider: AIProviderConfig | None,
    plots: list[PlotSpec] | None = None,
) -> AIChatResponse:
    """结合项目全量结构化分析结果、软件版本/参数/护栏档案与 TSV 表检索回答用户自然语言问题（Live LLM 优先，离线精准回退）。"""
    policy = effective_provider.privacy_policy if effective_provider else None
    context = (
        assemble_grounded_context(project, steps, scope=request.scope, privacy_policy=policy)
        if policy
        else assemble_grounded_context(project, steps, scope=request.scope)
    )
    tables = _load_project_tables(project)
    evidence, matched_genes, citations = _build_retrieved_evidence(request.question, context, tables)
    dossier = _build_project_dossier(project, steps, tables, plots=plots)
    tool_actions = _infer_plot_actions(request.question)
    suggestions = _suggested_questions(context, request.language)

    if not provider_has_credentials(effective_provider):
        ans = _local_grounded_answer(
            request.question,
            context,
            evidence,
            matched_genes,
            request.language,
            dossier=dossier,
        )
        if tool_actions:
            prefix = (
                "Applied your plot adjustment command and refreshed the canvas.\n\n"
                if request.language == "en"
                else "已执行你的自然语言改图指令并实时刷新画布。\n\n"
            )
            ans = prefix + ans
        return AIChatResponse(
            answer=ans,
            mode="local_grounded_qa",
            provider_used="local_deterministic",
            model_used="grounded-table-engine",
            citations=citations,
            matched_genes=matched_genes,
            suggested_questions=suggestions,
            tool_actions=tool_actions,
        )

    assert effective_provider is not None
    lang_label = "Simplified Chinese (简体中文)" if request.language == "zh" else "English"
    system_prompt = (
        "You are GeneKin's zero-hallucination bioinformatics research Q&A assistant. "
        f"Answer directly, accurately, and concisely in {lang_label} using clean Markdown based STRICTLY on the provided `project_dossier`, `grounded_context`, and `retrieved_evidence` JSON. "
        "HARD RULES:\n"
        "1. Every number, gene count, gene ID, chromosomal location, subfamily, domain count, exon count, duplication pair, Ka/Ks value, cis-element count, software version, parameter, threshold, guardrail metric, and runtime MUST come verbatim from the provided JSON. Never invent or guess.\n"
        "2. Answer the user's exact question directly in the first sentence. When comparing chromosomes, subfamilies, genes, pairs, tools, or parameters, use a compact Markdown table or bullet list, followed by concise practical/biological interpretation.\n"
        "3. You have full access to the entire project's structured data: `project_dossier` (project metadata, input assets & checksums, live `software_environment` with exact tool versions & licenses, `pipeline_steps_audit` with every step's params/duration/guardrails/artifacts, `domain_filtering_audit`, `figure_specs`, `pangenome_summary`, `expression_*`), `grounded_context` (M1–M9 summaries), and `retrieved_evidence` (`chrom_distribution`, `genes_by_chrom`, `genes_by_subfamily`, `genes_by_dup_mode`, `multi_domain_genes`, `member_catalog_rows`, `synteny_pairs_by_type`, `top_genes_by_motif`, `positive_selection_pairs`, `highest_kaks_pairs`, `lowest_kaks_pairs`, `wgd_anchor_kaks_pairs`). Always inspect these fields thoroughly before stating something is absent.\n"
        "4. If a module or optional input has genuinely not been run (e.g., M9 expression matrix not uploaded or pan-genome not run), clearly state that and tell the user which module/step to run.\n"
        "5. Output clean Markdown directly (do NOT wrap your reply in JSON). ONLY if the user explicitly asks to modify figure style/width/bootstrap, append one fenced block at the very end:\n"
        "```plot_patch\n{\"palette_name\":\"nature\",\"canvas\":{\"preset\":\"double_column\",\"width_mm\":175},\"bootstrap_threshold\":70}\n```\n"
        "(allowed keys: `palette_name` in ['okabe_ito','plant_fifty','nature'], `canvas` with preset 'single_column'|'double_column' and width_mm 85|175, `bootstrap_threshold` 0-100)."
    )

    context_payload = {
        "project_dossier": dossier,
        "grounded_context": context.model_dump(mode="json"),
        "retrieved_evidence": evidence,
    }
    assert_no_raw_sequences(context_payload)

    messages: list[dict[str, str]] = [
        {
            "role": "user",
            "content": f"[PROJECT_ANALYSIS_EVIDENCE_JSON]\n{json.dumps(context_payload, ensure_ascii=False)}",
        },
        {
            "role": "assistant",
            "content": "Understood. I will answer strictly in clean Markdown using the verified GeneKin analysis results above.",
        },
    ]
    for msg in request.history[-6:]:
        if msg.content.strip():
            messages.append({"role": msg.role, "content": msg.content.strip()})
    messages.append({"role": "user", "content": request.question.strip()})

    client = OpenAICompatibleClient(effective_provider)
    try:
        raw_reply = await client.chat_text(system_prompt, messages, expect_json=False)
        answer_text = _strip_thinking_tags(raw_reply)
        if not answer_text:
            # 偶发思考模型首次返回空 content 时自动重试一次
            raw_reply = await client.chat_text(system_prompt, messages, expect_json=False)
            answer_text = _strip_thinking_tags(raw_reply)

        # 优先提取末尾可选的 ```plot_patch ... ``` 控图指令块并从展示正文剥离
        patch_block = re.search(r"```plot_patch\s*(\{.*?\})\s*```", answer_text, flags=re.DOTALL)
        if patch_block:
            try:
                raw_patch = json.loads(patch_block.group(1))
                if isinstance(raw_patch, dict):
                    sanitized = _sanitize_plot_patch(raw_patch)
                    if sanitized:
                        base_patch = dict(tool_actions[0]["patch"]) if tool_actions else {}
                        base_patch.update(sanitized)
                        tool_actions = [
                            {"tool": "update_plot_spec", "figure_id": "fig1_composite", "patch": base_patch}
                        ]
            except json.JSONDecodeError:
                pass
            answer_text = (
                answer_text[: patch_block.start()] + answer_text[patch_block.end() :]
            ).strip()

        # 兼容个别仍返回 {"answer": "..."} JSON 包装的模型回复
        trimmed = answer_text.lstrip()
        if trimmed.startswith("{") or trimmed.startswith("```json"):
            try:
                parsed = _extract_json_object(answer_text)
                if isinstance(parsed.get("answer"), str) and parsed["answer"].strip():
                    answer_text = parsed["answer"].strip()
                if isinstance(parsed.get("plot_patch"), dict):
                    sanitized = _sanitize_plot_patch(parsed["plot_patch"])
                    if sanitized:
                        base_patch = dict(tool_actions[0]["patch"]) if tool_actions else {}
                        base_patch.update(sanitized)
                        tool_actions = [
                            {"tool": "update_plot_spec", "figure_id": "fig1_composite", "patch": base_patch}
                        ]
            except ValueError:
                pass

        if not answer_text:
            raise ValueError("Empty content returned by live LLM")

        return AIChatResponse(
            answer=answer_text,
            mode="live_llm",
            provider_used=effective_provider.provider_name,
            model_used=effective_provider.model,
            citations=citations,
            matched_genes=matched_genes,
            suggested_questions=suggestions,
            tool_actions=tool_actions,
        )
    except Exception as exc:  # noqa: BLE001
        fallback_ans = _local_grounded_answer(
            request.question,
            context,
            evidence,
            matched_genes,
            request.language,
            dossier=dossier,
        )
        warn_msg = (
            f"Live LLM ({effective_provider.provider_name}/{effective_provider.model}) request failed ({str(exc)[:140]}); answered via local grounded engine."
            if request.language == "en"
            else f"云端模型（{effective_provider.provider_name} / {effective_provider.model}）调用失败（{str(exc)[:140]}），已自动回退本地零幻觉结果引擎作答，请在「设置」中检查密钥与网络。"
        )
        return AIChatResponse(
            answer=fallback_ans,
            mode="local_grounded_qa",
            provider_used="local_deterministic",
            model_used="grounded-table-engine",
            citations=citations,
            matched_genes=matched_genes,
            suggested_questions=suggestions,
            tool_actions=tool_actions,
            warning=warn_msg,
        )
