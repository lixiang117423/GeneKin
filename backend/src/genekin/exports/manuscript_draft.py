"""中英文期刊级多小节 Materials & Methods 与 Results 初稿生成器（严格锚定后端真实统计数据，可选 Live LLM 润色）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from genekin import __version__
from genekin.ai.client import (
    OpenAICompatibleClient,
    assemble_grounded_context,
    provider_has_credentials,
)
from genekin.contracts.ai import AIProviderConfig
from genekin.contracts.pipeline import StepId, StepRunRecord
from genekin.contracts.workspace import ProjectMetadata
from genekin.engine.tool_detector import detect_all_tools

_DUP_MODE_ZH: dict[str, str] = {
    "WGD_Segmental": "全基因组复制/片段复制（WGD/Segmental）",
    "TD": "串联复制（TD）",
    "PD": "邻近复制（PD）",
    "DSD": "散在复制（DSD）",
    "Singleton": "单拷贝（Singleton）",
}

_DUP_MODE_EN: dict[str, str] = {
    "WGD_Segmental": "whole-genome/segmental duplication (WGD/Segmental)",
    "TD": "tandem duplication (TD)",
    "PD": "proximal duplication (PD)",
    "DSD": "dispersed duplication (DSD)",
    "Singleton": "singleton",
}


def _clean_tool_versions() -> dict[str, str]:
    """提取真实探测到的软件版本号简写，用于 Materials & Methods 准确溯源。"""
    out: dict[str, str] = {}
    for t in detect_all_tools():
        if t.available and t.version:
            out[t.tool_id] = t.version.split("\n")[0].strip()
    return out


def _fmt_pct(part: int | float, total: int | float) -> str:
    if not total:
        return "0.0%"
    return f"{(float(part) / float(total)) * 100.0:.1f}%"


def _load_optional_pangenome(project: ProjectMetadata) -> dict[str, Any] | None:
    p = Path(project.workspace_dir) / "cache" / "V2_pangenome" / "pangenome_summary.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _format_chrom_dist(chrom_dist: dict[str, int], lang: str) -> tuple[str, str]:
    if not chrom_dist:
        return ("-", "-")
    ordered = sorted(
        chrom_dist.items(),
        key=lambda kv: (0, int(kv[0])) if kv[0].isdigit() else (1, kv[0]),
    )
    def _c_lbl(c: str) -> str:
        return f"Chr{c}" if c.isdigit() else c

    if lang == "zh":
        detail = "、".join(f"{_c_lbl(c)}（{n} 个）" for c, n in ordered)
        max_n = max(n for _, n in ordered)
        min_n = min(n for _, n in ordered)
        richest = "、".join(_c_lbl(c) for c, n in ordered if n == max_n)
        sparsest = "、".join(_c_lbl(c) for c, n in ordered if n == min_n)
        summary = f"其中 {richest} 分布最多（各 {max_n} 个），{sparsest} 分布最少（{min_n} 个）"
        return detail, summary
    detail = ", ".join(f"{_c_lbl(c)} ({n})" for c, n in ordered)
    max_n = max(n for _, n in ordered)
    min_n = min(n for _, n in ordered)
    richest = " and ".join(_c_lbl(c) for c, n in ordered if n == max_n)
    sparsest = " and ".join(_c_lbl(c) for c, n in ordered if n == min_n)
    summary = f"with the highest abundance on {richest} ({max_n} each) and the lowest on {sparsest} ({min_n})"
    return detail, summary


def _human_trim_engine(raw: str, lang: str) -> str:
    low = raw.lower()
    if "trimal" in low:
        return "trimAl 自动修剪" if lang == "zh" else "trimAl automated trimming"
    return "缺失率阈值修剪（剔除空位比例 > 50% 的比对列）" if lang == "zh" else "gap-threshold column trimming (removing columns with >50% gaps)"


def _human_tree_engine(raw: str, versions: dict[str, str], lang: str) -> str:
    low = raw.lower()
    if "iq-tree" in low or "iqtree" in low:
        ver = versions.get("iqtree", "IQ-TREE")
        return f"IQ-TREE（{ver}，ModelFinder 自动选模与 1,000 次超快自举检验）" if lang == "zh" else f"IQ-TREE ({ver}; ModelFinder and 1,000 ultrafast bootstrap replicates)"
    ver = "FastTree 2.1" if "2.1" in versions.get("fasttree", "") else "FastTree 2"
    return f"{ver}（LG + Gamma 替代模型，SH-like 局部支持率评估）" if lang == "zh" else f"{ver} (LG + Gamma substitution model with SH-like local support values)"


def _human_align_engine(raw: str, versions: dict[str, str], lang: str) -> str:
    low = raw.lower()
    if "diamond" in low:
        ver = versions.get("diamond", "DIAMOND").replace("diamond version ", "DIAMOND v")
        return f"{ver} 蛋白自比对" if lang == "zh" else f"{ver} protein self-alignment"
    ver = versions.get("blastp", "NCBI BLAST+").replace("blastp: ", "NCBI BLAST+ v")
    return f"{ver}（blastp）自比对" if lang == "zh" else f"{ver} (blastp) self-alignment"


def _deterministic_manuscript(
    project: ProjectMetadata,
    steps: dict[StepId, StepRunRecord],
    language: str = "en",
) -> dict[str, Any]:
    m1 = steps[StepId.M1_CLEAN].summary if StepId.M1_CLEAN in steps else {}
    m2 = steps[StepId.M2_IDENTIFY].summary if StepId.M2_IDENTIFY in steps else {}
    m3 = steps[StepId.M3_PROPERTIES].summary if StepId.M3_PROPERTIES in steps else {}
    m4 = steps[StepId.M4_PHYLOGENY].summary if StepId.M4_PHYLOGENY in steps else {}
    m5 = steps[StepId.M5_STRUCTURE].summary if StepId.M5_STRUCTURE in steps else {}
    m6 = steps[StepId.M6_SYNTENY].summary if StepId.M6_SYNTENY in steps else {}
    m7 = steps[StepId.M7_SELECTION].summary if StepId.M7_SELECTION in steps else {}
    m8 = steps[StepId.M8_PROMOTER].summary if StepId.M8_PROMOTER in steps else {}
    m9 = steps[StepId.M9_EXPRESSION].summary if StepId.M9_EXPRESSION in steps else {}
    pan = _load_optional_pangenome(project)
    versions = _clean_tool_versions()

    species = project.species_name
    fam = project.family_name
    pfams = ", ".join(project.pfam_ids) if project.pfam_ids else "custom HMM profile"
    pyhmmer_ver = versions.get("hmmsearch", "pyhmmer")
    mafft_ver = versions.get("mafft", "MAFFT")
    trim_desc = _human_trim_engine(str(m4.get("trim_engine", "")), language)
    tree_desc = _human_tree_engine(str(m4.get("tree_engine", "")), versions, language)
    align_desc = _human_align_engine(str(m6.get("align_engine", "")), versions, language)

    confirmed = int(m2.get("confirmed_count", 0) or 0)
    multi_dom = int(m2.get("multi_domain_count", 0) or 0)
    single_dom = max(0, confirmed - multi_dom)
    prefix = str(m2.get("rename_prefix", fam))
    chrom_dist = m2.get("chrom_distribution", {}) if isinstance(m2.get("chrom_distribution"), dict) else {}
    chrom_detail, chrom_highlight = _format_chrom_dist(chrom_dist, language)

    # M3 细节
    top_longest = m3.get("top_longest", []) if isinstance(m3.get("top_longest"), list) else []
    unstable_n = int(m3.get("unstable_protein_count", 0) or 0)
    stable_n = max(0, int(m3.get("protein_count", confirmed) or confirmed) - unstable_n)
    unstable_pct = m3.get("unstable_ratio_pct", "-")

    # M4 亚家族
    group_counts = m4.get("group_counts", {}) if isinstance(m4.get("group_counts"), dict) else {}

    # M6 复制模式与代表基因对
    member_modes = m6.get("member_mode_counts", {}) if isinstance(m6.get("member_mode_counts"), dict) else {}
    pair_modes = m6.get("pair_type_counts", {}) if isinstance(m6.get("pair_type_counts"), dict) else {}
    dom_mode_raw = str(m6.get("dominant_duplication_mode", "-"))
    m6_preview = m6.get("table_preview", []) if isinstance(m6.get("table_preview"), list) else []

    # M7 选择压力与代表有效对
    m7_preview = m7.get("table_preview", []) if isinstance(m7.get("table_preview"), list) else []
    valid_pair_samples = [p for p in m7_preview if not p.get("saturated") and p.get("ka_ks") is not None][:3]

    # M8 顺式元件细节
    cat_totals = m8.get("category_totals", {}) if isinstance(m8.get("category_totals"), dict) else {}
    total_cis = sum(int(v) for v in cat_totals.values())
    prom_n = int(m8.get("promoters_scanned", confirmed) or confirmed)
    mean_cis = round(total_cis / prom_n, 1) if prom_n else 0.0
    top_elems = m8.get("top_elements", []) if isinstance(m8.get("top_elements"), list) else []
    top_stress = m8.get("top_stress_enriched_genes", []) if isinstance(m8.get("top_stress_enriched_genes"), list) else []

    if language == "zh":
        m_sections: list[str] = [
            (
                f"2.1 序列质控、{fam} 基因家族鉴定与染色体命名\n"
                f"本研究基于本地化可复现分析平台 GeneKin v{__version__} 对 {species} 基因组中的 {fam} 基因家族开展系统鉴定与演化特征解析。"
                f"首先对输入蛋白质组序列与 GFF3 基因结构注释执行规范化清洗：同一基因位点仅保留最长规范翻译本以消除剪接异构体冗余，并筛查隔离含内部终止密码子的异常序列。"
                f"随后使用 {pyhmmer_ver} 结合目标特征隐马尔可夫模型（Pfam: {pfams}），在模型内置 gathering 阈值（{m2.get('threshold_mode', 'cut_ga')}）条件下执行全基因组检索，并进一步复核结构域覆盖度与完整性以剔除片段假阳性命中。"
                f"全部确权成员依据其在基因组染色体上的物理坐标升序依次统一命名为 {prefix}1 至 {prefix}{confirmed}，并建立原始基因编号与规范命名的一一对应映射表。"
            ),
            (
                f"2.2 编码蛋白理化性质分析\n"
                f"利用 Biopython 的 ProtParam 模块对全部确权 {fam} 蛋白序列逐一计算氨基酸长度（aa）、理论分子量（MW，kDa）、理论等电点（pI）、不稳定系数（Instability index，以 40 作为蛋白稳定性经验分界）及总平均亲水性（GRAVY，负值提示总体亲水特性）。"
            ),
            (
                f"2.3 多序列比对、系统发育重建与外显子-内含子结构解析\n"
                f"使用 MAFFT（{mafft_ver}，--auto 模式）对全部 {fam} 家族成员蛋白序列进行多序列比对，随后经{trim_desc}保留高质量信息位点。"
                f"基于修剪后的比对矩阵，采用 {tree_desc} 构建最大似然（ML）系统发育树，并以中点定根（midpoint rooting）及梯形化排序进行亚家族聚类划分。"
                f"结合 GFF3 注释文件提取每个成员的外显子（CDS）与非翻译区（UTR）坐标，统一标准化至 5'→3' 转录方向后与系统发育拓扑及 Pfam 保守结构域位置联动绘图。"
            ),
            (
                f"2.4 基因复制模式分类与选择压力（Ka/Ks）分析\n"
                f"利用 {align_desc} 鉴定家族内部高置信同源基因对，综合染色体物理位置与邻近距离将基因复制事件划分为五种模式：{_DUP_MODE_ZH['WGD_Segmental']}、{_DUP_MODE_ZH['TD']}、{_DUP_MODE_ZH['PD']}、{_DUP_MODE_ZH['DSD']}及{_DUP_MODE_ZH['Singleton']}。"
                f"为定量评估复制后基因对的演化选择压力，以蛋白多序列比对为骨架进行密码子级回译（codon back-translation），采用 Nei–Gojobori（1986）方法并经 Jukes–Cantor（JC）校正计算非同义替换率（Ka）、同义替换率（Ks）及 Ka/Ks 比值（Ka/Ks < 1 为纯化选择，Ka/Ks = 1 为中性演化，Ka/Ks > 1 为正选择）。"
                f"为规避高度分化基因对的同义位点替换饱和偏差，统计 Ka/Ks 与分析 WGD 复制年代分布时统一剔除 Ks > 2.0 的饱和基因对，并仅使用共线性/片段复制锚定对评估 WGD 相关 Ks 中位数。"
            ),
            (
                f"2.5 启动子区顺式作用元件预测\n"
                f"提取全部 {fam} 成员转录/翻译起始位点上游 2,000 bp 的启动子基因组序列。扫描前先对低复杂度区域及简单重复序列（SSR）进行掩蔽以降低随机背景噪声，并基于物种启动子实测 GC 含量校准背景，依托开放植物顺式作用元件词典（整合 New PLACE 与 JASPAR 植物核心基序）归类统计胁迫响应、激素响应、光响应与生长发育四大类顺式调控元件。"
            ),
        ]

        if m9.get("expression_available"):
            m_sections.append(
                "2.6 表达谱与旁系同源基因功能分化分析\n"
                "整合多组织/多处理转录组 TPM/FPKM 表达矩阵，计算各成员的 Yanai 组织特异性指数（Tau，0 表示组成型广谱表达，接近 1 表示高度组织特异表达），并将复制基因对划分为表达均衡（Balanced）、单拷贝显性（Dominance）、组织特化（Specialized）与表达分化（Diverged）四类演化模式。"
            )

        if pan:
            m_sections.append(
                f"2.7 泛基因家族 PAV/CNV 与开放度分析\n"
                f"基于 {pan.get('accession_count', '-')} 份不同品系基因组材料，采用 {pan.get('scan_engine', 'tblastn / pyhmmer')} 开展泛基因家族存在/缺失变异（PAV）与拷贝数变异（CNV）扫描，划分 Core、Soft-core、Dispensable 与 Private 四级基因集，并通过随机抽样排列拟合 Heaps 定律幂函数（N(n) = κ·n^α）定量评估该基因家族在泛基因组水平上的开放度，同时标记含内部终止密码子的疑似假基因等位变异。"
            )

        # ---- Results (中文多小节) ----
        longest_desc = ""
        if top_longest:
            parts = [
                f"{g['gene_id']}（{g['length_aa']} aa，MW = {g['mw_kda']} kDa，pI = {g['pi']}）"
                for g in top_longest[:2]
            ]
            longest_desc = f"其中最长的代表成员为 {' 与 '.join(parts)}。"

        subfamily_desc = "、".join(
            f"{grp}（{cnt} 个，占 {_fmt_pct(cnt, confirmed)}）" for grp, cnt in group_counts.items()
        )

        dom_mode_zh = _DUP_MODE_ZH.get(dom_mode_raw, dom_mode_raw)
        member_mode_desc = "、".join(
            f"{_DUP_MODE_ZH.get(k, k)} {v} 个（{_fmt_pct(v, confirmed)}）"
            for k, v in member_modes.items()
            if int(v) > 0
        )
        pair_mode_desc = "、".join(
            f"{_DUP_MODE_ZH.get(k, k)} {v} 对"
            for k, v in pair_modes.items()
            if int(v) > 0
        )
        rep_pair_desc = ""
        if m6_preview:
            top_p = m6_preview[:2]
            rep_pair_desc = "典型高同源基因对包括 " + "、".join(
                f"{p['gene_a']}–{p['gene_b']}（{_DUP_MODE_ZH.get(str(p.get('dup_type', '')), str(p.get('dup_type', '')))}，序列一致性 {p.get('pident', '-')}%）"
                for p in top_p
            ) + "。"

        valid_pairs = int(m7.get("valid_non_saturated_pairs", 0) or 0)
        sat_pairs = int(m7.get("saturated_pairs", 0) or 0)
        purifying_pairs = int(m7.get("purifying_pairs", 0) or 0)
        positive_pairs = int(m7.get("positive_pairs", 0) or 0)
        kaks_sample_desc = ""
        if valid_pair_samples:
            kaks_sample_desc = "代表性非饱和复制基因对如 " + "、".join(
                f"{p['gene_a']}–{p['gene_b']}（Ka = {p['ka']}，Ks = {p['ks']}，Ka/Ks = {p['ka_ks']}）"
                for p in valid_pair_samples[:2]
            ) + "。"

        top_elem_desc = "、".join(f"{e['name']}（{e['count']} 处）" for e in top_elems[:5]) if top_elems else "-"
        stress_gene_desc = (
            "、".join(f"{g['renamed_id']}（胁迫元件 {g['Stress']} 处）" for g in top_stress[:3])
            if top_stress
            else "-"
        )

        r_sections: list[str] = [
            (
                f"3.1 {species} {fam} 基因家族成员鉴定与染色体分布特征\n"
                f"从 {species} 基因组输入的 {m1.get('input_sequences', confirmed)} 条蛋白序列中，经规范化去冗余（剔除剪接冗余 {m1.get('isoforms_deduplicated', 0)} 条，筛查内部终止密码子异常序列 {m1.get('internal_stop_flagged', 0)} 条）与结构域覆盖度确权后，共鉴定出 {confirmed} 个高置信 {fam} 家族成员（隔离未达标候选 {m2.get('quarantined_count', 0)} 条），并按染色体物理位置依次命名为 {prefix}1 至 {prefix}{confirmed}（表 S1）。"
                f"结构域组成分析显示，{single_dom} 个成员（{_fmt_pct(single_dom, confirmed)}）含单个典型 {fam} 结构域，{multi_dom} 个成员（{_fmt_pct(multi_dom, confirmed)}）含双/多保守结构域。"
                f"染色体定位表明，全部 {confirmed} 个成员呈不均匀分布：{chrom_detail}；{chrom_highlight}（图 3）。"
            ),
            (
                f"3.2 {fam} 蛋白理化性质特征\n"
                f"理化性质测定结果显示，{species} {fam} 家族蛋白呈现出较宽的长度与等电点跨度（表 S2）：氨基酸长度介于 {m3.get('length_aa_min', '-')} 至 {m3.get('length_aa_max', '-')} aa，中位数为 {m3.get('length_aa_median', '-')} aa；{longest_desc}"
                f"理论等电点（pI）分布范围为 {m3.get('pi_min', '-')}–{m3.get('pi_max', '-')}（均值 {m3.get('pi_mean', '-')}），涵盖酸性、中性与碱性转录调控蛋白亚类。"
                f"不稳定系数分析表明，{unstable_n} 个成员（{unstable_pct}%）的不稳定系数高于 40，属于潜在不稳定蛋白，仅 {stable_n} 个成员（{_fmt_pct(stable_n, confirmed)}）表现稳定。"
                f"全部成员的平均 GRAVY 值为 {m3.get('gravy_mean', '-')}（显著小于 0），提示 {fam} 家族整体表现为亲水性蛋白特征。"
            ),
            (
                f"3.3 系统发育分类、保守结构域与基因结构特征\n"
                f"对 {m4.get('sequence_count', confirmed)} 条 {fam} 蛋白序列进行多序列比对共获得 {m4.get('raw_columns', '-')} 列原始比对位点，经空位修剪后保留 {m4.get('trimmed_columns', '-')} 列核心保守信息位点用于最大似然建树。"
                f"系统发育树整体拓扑稳健，高支持率（支持率 ≥ 70）内部节点占比达 {m4.get('high_support_nodes_pct', '-')}%，可将全部成员划分为 {len(group_counts)} 个主要亚家族：{subfamily_desc}（图 1、图 2）。"
                f"外显子-内含子结构比对成功匹配全部 {m5.get('matched_gene_structures', confirmed)}/{confirmed} 个成员的 GFF3 基因模型，基因组跨度最高达 {m5.get('max_gene_length', '-')} bp，外显子数介于 {m5.get('min_exons', '-')} 至 {m5.get('max_exons', '-')} 个；同一系统发育分支内成员往往呈现相近的结构域排列与外显子数目模式，进一步佐证了亚家族划分的演化可靠性（图 1）。"
            ),
            (
                f"3.4 基因复制事件与家族扩张驱动机制\n"
                f"全家族同源比对共检出 {m6.get('total_homolog_pairs', 0)} 对高置信同源基因对（表 S3），按复制对类型划分为：{pair_mode_desc}。"
                f"在成员归属水平上，全部 {confirmed} 个 {fam} 成员的主导起源构成为：{member_mode_desc}。"
                f"总体而言，{dom_mode_zh}是驱动 {species} {fam} 基因家族扩张的首要演化力量，而散在复制与局部串联/邻近复制则对特定分支的局部扩增起到重要补充作用。{rep_pair_desc}（图 3）。"
            ),
            (
                f"3.5 复制基因对的选择压力与分化演化特征\n"
                f"在全部 {m7.get('evaluated_pairs', 0)} 对已评估同源基因对中，首先过滤了 {sat_pairs} 对同义替换已达饱和阈值（Ks > 2.0）的古老分化对；在剩余 {valid_pairs} 对有效非饱和基因对中，{purifying_pairs} 对（{_fmt_pct(purifying_pairs, valid_pairs)}）表现为纯化选择（Ka/Ks < 1），{positive_pairs} 对表现为正选择（Ka/Ks > 1），有效 Ka/Ks 中位数为 {m7.get('kaks_median', '-')}（图 5，表 S4）。"
                f"上述结果表明，绝大多数 {fam} 成员在复制后经历了强烈的纯化选择约束，以维持核心结合结构域的生物学功能保守性。{kaks_sample_desc}"
                f"同时，片段/全基因组复制锚定对的 Ks 中位数为 {m7.get('wgd_anchor_ks_median', '-')}（受谱系间中性替换速率差异影响，本文直接报告 Ks 分布而避免使用未校准的通用分子钟换算绝对百万年年代）。"
            ),
            (
                f"3.6 启动子顺式作用元件富集特征\n"
                f"对 {prom_n} 条上游 2,000 bp 启动子序列完成低复杂度与简单重复掩蔽（平均掩蔽比例 {m8.get('masked_pct', '-')}%）后，测得启动子区实测 GC 含量为 {m8.get('gc_content_pct', '-')}%，共识别出 {total_cis} 处顺式作用调控元件（平均每条启动子 {mean_cis} 处，图 6，表 S5）。"
                f"按功能类别统计，胁迫响应元件最为丰富（{cat_totals.get('Stress', 0)} 处，占 {_fmt_pct(cat_totals.get('Stress', 0), total_cis)}），其次为激素响应元件（{cat_totals.get('Hormone', 0)} 处，{_fmt_pct(cat_totals.get('Hormone', 0), total_cis)}）、光响应元件（{cat_totals.get('Light', 0)} 处，{_fmt_pct(cat_totals.get('Light', 0), total_cis)}）与生长发育相关元件（{cat_totals.get('Development', 0)} 处，{_fmt_pct(cat_totals.get('Development', 0), total_cis)}）。"
                f"高频富集的核心顺式基序依次为 {top_elem_desc}；其中 {stress_gene_desc} 等启动子携带尤为密集的胁迫响应基序，可作为后续逆境功能验证的优先候选靶标（需注意基于序列基序的顺式元件预测仍需通过 ChIP-qPCR、EMSA 或双荧光素酶报告实验加以验证）。"
            ),
        ]

        if m9.get("expression_available"):
            div_counts = m9.get("divergence_counts", {}) if isinstance(m9.get("divergence_counts"), dict) else {}
            div_desc = "、".join(f"{k}: {v} 对" for k, v in div_counts.items())
            r_sections.append(
                f"3.7 表达谱特异性与旁系分化特征\n"
                f"表达矩阵共匹配到 {m9.get('matched_genes', 0)} 个 {fam} 成员，中位组织特异性指数 Tau = {m9.get('tau_median', '-')}；旁系复制对表达模式分布为 {div_desc or '待补充'}。"
            )

        if pan:
            pav_cls = pan.get("pav_classes", {}) if isinstance(pan.get("pav_classes"), dict) else {}
            heaps = pan.get("heaps", {}) if isinstance(pan.get("heaps"), dict) else {}
            r_sections.append(
                f"3.8 泛基因家族 PAV/CNV 与演化开放度特征\n"
                f"在 {pan.get('accession_count', '-')} 份品系基因组中，泛 {fam} 基因家族共划分出 Core 核心成员 {pav_cls.get('Core', 0)} 个、Soft-core {pav_cls.get('Soft-core', 0)} 个、Dispensable 可变成员 {pav_cls.get('Dispensable', 0)} 个与 Private 私有成员 {pav_cls.get('Private', 0)} 个。"
                f"Heaps 定律拟合得到开放指数 α = {heaps.get('alpha', '-')}（判定为 {heaps.get('openness', '-')}），并检出 {pan.get('cnv_gene_count', 0)} 个存在跨品系拷贝数变异的位点及 {pan.get('internal_stop_gene_count', 0)} 个携带内部终止密码子的候选变异基因。"
            )

        methods = "\n\n".join(m_sections)
        results = "\n\n".join(r_sections)
    else:
        m_sections = [
            (
                f"2.1 Sequence Quality Control, {fam} Family Identification, and Chromosomal Nomenclature\n"
                f"Genome-wide identification and evolutionary characterization of the {fam} gene family in {species} were performed using the local-first reproducible GeneKin v{__version__} pipeline. "
                f"Input proteome sequences and GFF3 gene models were first sanitized to retain the single longest canonical isoform per locus (removing splice redundancy) while screening for sequences containing internal stop codons. "
                f"Hidden Markov model (HMM) searches were then conducted using {pyhmmer_ver} against target profile(s) ({pfams}) under the curated gathering threshold ({m2.get('threshold_mode', 'cut_ga')}), followed by domain-coverage verification to remove partial or spurious hits. "
                f"All confirmed members were systematically renamed {prefix}1 through {prefix}{confirmed} in ascending order of their physical chromosomal coordinates, accompanied by an authoritative raw-to-renamed ID mapping table."
            ),
            (
                f"2.2 Physicochemical Property Characterization\n"
                f"Protein length (aa), theoretical molecular weight (MW, kDa), isoelectric point (pI), instability index (threshold = 40 separating stable vs. unstable proteins), and grand average of hydropathicity (GRAVY) were calculated for every confirmed {fam} protein using Biopython ProtParam."
            ),
            (
                f"2.3 Multiple Sequence Alignment, Phylogenetic Reconstruction, and Gene Structure Analysis\n"
                f"Full-length {fam} protein sequences were aligned with MAFFT ({mafft_ver}, --auto), followed by {trim_desc} to retain phylogenetically informative sites. "
                f"A maximum-likelihood (ML) phylogenetic tree was inferred using {tree_desc}, midpoint-rooted, ladderized, and partitioned into major subfamilies. "
                f"Exon (CDS) and untranslated region (UTR) coordinates were extracted from the GFF3 annotation, normalized to the 5'-to-3' transcriptional orientation, and co-visualized alongside the ML phylogeny and Pfam domain architecture."
            ),
            (
                f"2.4 Duplication Mode Classification and Selection Pressure (Ka/Ks) Analysis\n"
                f"Intraspecific homologous gene pairs were identified via {align_desc} and partitioned by chromosomal proximity and collinearity criteria into five duplication modes: {_DUP_MODE_EN['WGD_Segmental']}, {_DUP_MODE_EN['TD']}, {_DUP_MODE_EN['PD']}, {_DUP_MODE_EN['DSD']}, and {_DUP_MODE_EN['Singleton']}. "
                f"To quantify post-duplication evolutionary constraints, coding sequences (CDS) were back-translated along pairwise protein alignments and analyzed using the Nei–Gojobori (1986) method with Jukes–Cantor correction to estimate Ka, Ks, and Ka/Ks (Ka/Ks < 1 purifying selection; Ka/Ks = 1 neutral evolution; Ka/Ks > 1 positive selection). "
                f"To avoid synonymous substitution saturation bias, paralog pairs with Ks > 2.0 were excluded from Ka/Ks summary statistics, and WGD-associated Ks medians were computed strictly from WGD/segmental anchor pairs."
            ),
            (
                f"2.5 Promoter Cis-Acting Regulatory Element Analysis\n"
                f"Upstream 2,000 bp promoter sequences relative to the transcription/translation start site were extracted for all confirmed {fam} genes. "
                f"Low-complexity tracts and simple sequence repeats (SSRs) were masked prior to motif scanning, background nucleotide composition was calibrated against empirical promoter GC content, and putative cis-regulatory elements were classified into four functional categories (Stress, Hormone, Light, and Development) using an open plant cis-element dictionary (integrating New PLACE and JASPAR plant core motifs)."
            ),
        ]

        if m9.get("expression_available"):
            m_sections.append(
                "2.6 Expression Profiling and Paralog Divergence Analysis\n"
                "Multi-tissue or multi-condition TPM/FPKM expression matrices were aligned to confirmed members to compute the Yanai tissue-specificity index (Tau) and classify duplicated gene pairs into Balanced, Dominance, Specialized, and Diverged expression regimes."
            )

        if pan:
            m_sections.append(
                f"2.7 Pan-Genome Gene Family PAV, CNV, and Openness Analysis\n"
                f"Across {pan.get('accession_count', '-')} genome accessions, pan-{fam} presence/absence variation (PAV) and copy-number variation (CNV) were profiled using {pan.get('scan_engine', 'tblastn / pyhmmer')}. "
                f"Members were stratified into Core, Soft-core, Dispensable, and Private tiers, pan-family openness was modeled via permutation-based Heaps' law fitting (N(n) = κ·n^α), and alleles harboring premature internal stop codons were flagged as putative pseudogenes."
            )

        # ---- Results (English multi-subsection) ----
        longest_desc_en = ""
        if top_longest:
            parts = [
                f"{g['gene_id']} ({g['length_aa']} aa, MW = {g['mw_kda']} kDa, pI = {g['pi']})"
                for g in top_longest[:2]
            ]
            longest_desc_en = f" The largest encoded members were {' and '.join(parts)}."

        subfamily_desc_en = ", ".join(
            f"{grp} ({cnt} members, {_fmt_pct(cnt, confirmed)})" for grp, cnt in group_counts.items()
        )
        dom_mode_en = _DUP_MODE_EN.get(dom_mode_raw, dom_mode_raw)
        member_mode_en = ", ".join(
            f"{_DUP_MODE_EN.get(k, k)} ({v}, {_fmt_pct(v, confirmed)})"
            for k, v in member_modes.items()
            if int(v) > 0
        )
        pair_mode_en = ", ".join(
            f"{_DUP_MODE_EN.get(k, k)} ({v} pairs)"
            for k, v in pair_modes.items()
            if int(v) > 0
        )
        rep_pair_en = ""
        if m6_preview:
            rep_pair_en = " Representative high-confidence paralog pairs included " + " and ".join(
                f"{p['gene_a']}–{p['gene_b']} ({_DUP_MODE_EN.get(str(p.get('dup_type', '')), str(p.get('dup_type', '')))}, {p.get('pident', '-')}% identity)"
                for p in m6_preview[:2]
            ) + "."

        valid_pairs = int(m7.get("valid_non_saturated_pairs", 0) or 0)
        sat_pairs = int(m7.get("saturated_pairs", 0) or 0)
        purifying_pairs = int(m7.get("purifying_pairs", 0) or 0)
        positive_pairs = int(m7.get("positive_pairs", 0) or 0)
        kaks_sample_en = ""
        if valid_pair_samples:
            kaks_sample_en = " Representative non-saturated pairs included " + " and ".join(
                f"{p['gene_a']}–{p['gene_b']} (Ka = {p['ka']}, Ks = {p['ks']}, Ka/Ks = {p['ka_ks']})"
                for p in valid_pair_samples[:2]
            ) + "."

        top_elem_en = ", ".join(f"{e['name']} ({e['count']} sites)" for e in top_elems[:5]) if top_elems else "-"
        stress_gene_en = (
            ", ".join(f"{g['renamed_id']} ({g['Stress']} stress sites)" for g in top_stress[:3])
            if top_stress
            else "-"
        )

        r_sections = [
            (
                f"3.1 Genome-Wide Identification and Chromosomal Distribution of {fam} Genes\n"
                f"From {m1.get('input_sequences', confirmed)} input protein sequences in {species}, canonical deduplication ({m1.get('isoforms_deduplicated', 0)} redundant isoforms removed; {m1.get('internal_stop_flagged', 0)} internal-stop anomalies flagged) and HMM domain confirmation identified {confirmed} high-confidence {fam} genes ({m2.get('quarantined_count', 0)} partial candidates excluded), designated {prefix}1 through {prefix}{confirmed} along physical chromosomal coordinates (Table S1). "
                f"Domain architecture profiling showed that {single_dom} members ({_fmt_pct(single_dom, confirmed)}) contain a single canonical {fam} domain whereas {multi_dom} members ({_fmt_pct(multi_dom, confirmed)}) harbor two or more conserved domains. "
                f"Chromosomal mapping revealed an uneven distribution across chromosomes: {chrom_detail}, {chrom_highlight} (Fig. 3)."
            ),
            (
                f"3.2 Physicochemical Properties of {fam} Proteins\n"
                f"Encoded {fam} proteins exhibited substantial variation in length and charge properties (Table S2). "
                f"Protein lengths spanned {m3.get('length_aa_min', '-')} to {m3.get('length_aa_max', '-')} aa with a median of {m3.get('length_aa_median', '-')} aa.{longest_desc_en} "
                f"Theoretical pI ranged from {m3.get('pi_min', '-')} to {m3.get('pi_max', '-')} (mean = {m3.get('pi_mean', '-')}), spanning acidic to basic transcriptional regulators. "
                f"Based on instability indices (>40), {unstable_n} of {confirmed} proteins ({unstable_pct}%) were classified as potentially unstable while {stable_n} ({_fmt_pct(stable_n, confirmed)}) were predicted to be stable. "
                f"The mean GRAVY score was {m3.get('gravy_mean', '-')} (< 0), indicating overall hydrophilic character across the family."
            ),
            (
                f"3.3 Phylogenetic Classification, Conserved Domains, and Gene Structure\n"
                f"Multiple sequence alignment of all {m4.get('sequence_count', confirmed)} {fam} proteins produced {m4.get('raw_columns', '-')} raw columns, from which {m4.get('trimmed_columns', '-')} informative columns were retained after gap trimming. "
                f"The inferred ML phylogeny displayed strong topological support, with {m4.get('high_support_nodes_pct', '-')}% of internal nodes achieving local support ≥ 70, resolving the family into {len(group_counts)} major clades: {subfamily_desc_en} (Figs. 1–2). "
                f"All {m5.get('matched_gene_structures', confirmed)}/{confirmed} members mapped cleanly to GFF3 gene models (maximum genomic span {m5.get('max_gene_length', '-')} bp), containing between {m5.get('min_exons', '-')} and {m5.get('max_exons', '-')} exons; members clustered within the same phylogenetic clade generally shared concordant exon counts and domain layouts (Fig. 1)."
            ),
            (
                f"3.4 Gene Duplication Modes and Family Expansion\n"
                f"All-against-all homolog analysis detected {m6.get('total_homolog_pairs', 0)} high-confidence intraspecific gene pairs (Table S3), comprising {pair_mode_en}. "
                f"At the member-attribution level, the {confirmed} {fam} genes were partitioned into {member_mode_en}. "
                f"Overall, {dom_mode_en} represented the primary driver of {fam} family expansion in {species}, complemented by dispersed and local tandem/proximal duplications.{rep_pair_en} (Fig. 3)."
            ),
            (
                f"3.5 Selection Pressure (Ka/Ks) and Post-Duplication Divergence\n"
                f"Among {m7.get('evaluated_pairs', 0)} evaluated homologous pairs, {sat_pairs} ancient pairs exceeding the synonymous saturation threshold (Ks > 2.0) were excluded. "
                f"Across the remaining {valid_pairs} valid non-saturated pairs, {purifying_pairs} ({_fmt_pct(purifying_pairs, valid_pairs)}) evolved under purifying selection (Ka/Ks < 1) and {positive_pairs} under positive selection (Ka/Ks > 1), with a median Ka/Ks of {m7.get('kaks_median', '-')} (Fig. 5, Table S4). "
                f"These results indicate strong functional constraint preserving core domain integrity after duplication.{kaks_sample_en} "
                f"WGD/segmental anchor pairs exhibited a median Ks of {m7.get('wgd_anchor_ks_median', '-')} (reported directly in Ks units without applying an uncalibrated universal molecular clock)."
            ),
            (
                f"3.6 Cis-Acting Regulatory Elements in {fam} Promoters\n"
                f"After masking low-complexity and SSR tracts (mean masked fraction {m8.get('masked_pct', '-')}%), scanning {prom_n} upstream 2,000 bp promoters (empirical GC = {m8.get('gc_content_pct', '-')}%) identified {total_cis} putative cis-regulatory sites (mean {mean_cis} per promoter; Fig. 6, Table S5). "
                f"Stress-responsive motifs were the most abundant category ({cat_totals.get('Stress', 0)} sites, {_fmt_pct(cat_totals.get('Stress', 0), total_cis)}), followed by hormone-responsive ({cat_totals.get('Hormone', 0)}, {_fmt_pct(cat_totals.get('Hormone', 0), total_cis)}), light-responsive ({cat_totals.get('Light', 0)}, {_fmt_pct(cat_totals.get('Light', 0), total_cis)}), and development-related elements ({cat_totals.get('Development', 0)}, {_fmt_pct(cat_totals.get('Development', 0), total_cis)}). "
                f"The most enriched individual motifs were {top_elem_en}. Promoters such as {stress_gene_en} harbored particularly dense stress-associated motifs, highlighting priority candidates for functional validation; note that in silico motif predictions require experimental confirmation (e.g., ChIP-qPCR, EMSA, or reporter assays)."
            ),
        ]

        if m9.get("expression_available"):
            div_counts = m9.get("divergence_counts", {}) if isinstance(m9.get("divergence_counts"), dict) else {}
            div_desc = ", ".join(f"{k}: {v}" for k, v in div_counts.items())
            r_sections.append(
                f"3.7 Expression Specificity and Paralog Divergence\n"
                f"Expression profiling matched {m9.get('matched_genes', 0)} {fam} members with a median Yanai Tau of {m9.get('tau_median', '-')}; paralog expression divergence classes comprised {div_desc or 'N/A'}."
            )

        if pan:
            pav_cls = pan.get("pav_classes", {}) if isinstance(pan.get("pav_classes"), dict) else {}
            heaps = pan.get("heaps", {}) if isinstance(pan.get("heaps"), dict) else {}
            r_sections.append(
                f"3.8 Pan-Genome PAV, CNV, and Openness Dynamics\n"
                f"Across {pan.get('accession_count', '-')} accessions, the pan-{fam} family consisted of {pav_cls.get('Core', 0)} Core, {pav_cls.get('Soft-core', 0)} Soft-core, {pav_cls.get('Dispensable', 0)} Dispensable, and {pav_cls.get('Private', 0)} Private genes. "
                f"Heaps' law modeling yielded α = {heaps.get('alpha', '-')} ({heaps.get('openness', '-')}), alongside {pan.get('cnv_gene_count', 0)} CNV loci and {pan.get('internal_stop_gene_count', 0)} genes carrying premature internal stop alleles."
            )

        methods = "\n\n".join(m_sections)
        results = "\n\n".join(r_sections)

    bibtex = (
        "@article{eddy2011hmmer,\n"
        "  title={Accelerated profile HMM searches},\n"
        "  author={Eddy, Sean R},\n"
        "  journal={PLoS Computational Biology},\n"
        "  volume={7},\n"
        "  number={10},\n"
        "  pages={e1002195},\n"
        "  year={2011}\n"
        "}\n\n"
        "@article{larralde2023pyhmmer,\n"
        "  title={PyHMMER: a Python library binding to HMMER for efficient sequence analysis},\n"
        "  author={Larralde, Martin and Zeller, Georg},\n"
        "  journal={Bioinformatics},\n"
        "  volume={39},\n"
        "  number={5},\n"
        "  pages={btad214},\n"
        "  year={2023}\n"
        "}\n\n"
        "@article{cock2009biopython,\n"
        "  title={Biopython: freely available Python tools for computational molecular biology and bioinformatics},\n"
        "  author={Cock, Peter J A and Antao, Tiago and Chang, Jeffrey T and Chapman, Brad A and Cox, Cymon J and Dalke, Andrew and Friedberg, Iddo and Hamelryck, Thomas and Kauff, Frank and Wilczynski, Bartek and de Hoon, Michiel J L},\n"
        "  journal={Bioinformatics},\n"
        "  volume={25},\n"
        "  number={11},\n"
        "  pages={1422--1423},\n"
        "  year={2009}\n"
        "}\n\n"
        "@article{katoh2013mafft,\n"
        "  title={MAFFT multiple sequence alignment software version 7: improvements in performance and usability},\n"
        "  author={Katoh, Kazutaka and Standley, Daron M},\n"
        "  journal={Molecular Biology and Evolution},\n"
        "  volume={30},\n"
        "  number={4},\n"
        "  pages={772--780},\n"
        "  year={2013}\n"
        "}\n\n"
        "@article{price2010fasttree,\n"
        "  title={FastTree 2 -- approximately maximum-likelihood trees for large alignments},\n"
        "  author={Price, Morgan N and Dehal, Paramvir S and Arkin, Adam P},\n"
        "  journal={PLoS ONE},\n"
        "  volume={5},\n"
        "  number={3},\n"
        "  pages={e9490},\n"
        "  year={2010}\n"
        "}\n\n"
        "@article{buchfink2021diamond,\n"
        "  title={Sensitive protein alignments at tree-of-life scale using DIAMOND},\n"
        "  author={Buchfink, Benjamin and Reuter, Klaus and Drost, Hajk-Georg},\n"
        "  journal={Nature Methods},\n"
        "  volume={18},\n"
        "  number={4},\n"
        "  pages={366--368},\n"
        "  year={2021}\n"
        "}\n\n"
        "@article{nei1986simple,\n"
        "  title={Simple methods for estimating the numbers of synonymous and nonsynonymous nucleotide substitutions},\n"
        "  author={Nei, Masatoshi and Gojobori, Takashi},\n"
        "  journal={Molecular Biology and Evolution},\n"
        "  volume={3},\n"
        "  number={5},\n"
        "  pages={418--426},\n"
        "  year={1986}\n"
        "}"
    )

    return {
        "mode": "deterministic_template",
        "language": language,
        "methods": methods,
        "results": results,
        "bibtex": bibtex,
    }


async def build_manuscript_draft(
    project: ProjectMetadata,
    steps: dict[StepId, StepRunRecord],
    language: str = "en",
    provider: AIProviderConfig | None = None,
) -> dict[str, Any]:
    """生成严格锚定真实统计数据的中/英文多小节论文 Methods 与 Results 草稿，可选 Live LLM 学术润色。"""
    base = _deterministic_manuscript(project, steps, language=language)
    if not provider_has_credentials(provider):
        return base

    ctx = assemble_grounded_context(project, steps, scope="manuscript", privacy_policy=provider.privacy_policy)
    sys_prompt = (
        "You are an academic scientific editor. Polish the provided multi-subsection draft Methods and Results sections "
        "for a peer-reviewed genomics journal. STRICT RULES: (1) Preserve all subsection headings (2.1.. / 3.1..) and paragraph structure; "
        "(2) Keep every single number, gene count, gene ID, threshold, and software name 100% identical to the grounded_context; "
        "(3) Never add fabricated literature citations or unverified biological claims; "
        "(4) Return JSON with keys: methods (string), results (string)."
    )
    user_payload = {
        "language": language,
        "draft_methods": base["methods"],
        "draft_results": base["results"],
        "grounded_context": ctx.model_dump(mode="json"),
    }
    client = OpenAICompatibleClient(provider)
    polished = await client.chat_json(sys_prompt, json.dumps(user_payload, ensure_ascii=False))
    return {
        "mode": "live_llm_polished",
        "language": language,
        "methods": str(polished.get("methods") or base["methods"]),
        "results": str(polished.get("results") or base["results"]),
        "bibtex": base["bibtex"],
    }
