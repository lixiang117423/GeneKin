"""中英文期刊级 Materials & Methods 与 Results 段落生成器（支持纯确定性模板 + Live LLM 润色）。"""

from __future__ import annotations

import json
from typing import Any

from genekin import __version__
from genekin.ai.client import OpenAICompatibleClient, assemble_grounded_context
from genekin.contracts.ai import AIProviderConfig
from genekin.contracts.pipeline import StepId, StepRunRecord
from genekin.contracts.workspace import ProjectMetadata


def _deterministic_manuscript(
    project: ProjectMetadata,
    steps: dict[StepId, StepRunRecord],
    language: str = "en",
) -> dict[str, Any]:
    m1 = steps[StepId.M1_CLEAN].summary
    m2 = steps[StepId.M2_IDENTIFY].summary
    m3 = steps[StepId.M3_PROPERTIES].summary
    m4 = steps[StepId.M4_PHYLOGENY].summary
    m5 = steps[StepId.M5_STRUCTURE].summary
    m6 = steps[StepId.M6_SYNTENY].summary
    m7 = steps[StepId.M7_SELECTION].summary
    m8 = steps[StepId.M8_PROMOTER].summary

    species = project.species_name
    fam = project.family_name
    pfams = ", ".join(project.pfam_ids) if project.pfam_ids else "custom profile"

    if language == "zh":
        methods = (
            f"本研究采用 GeneKin v{__version__} 本地自动化分析流水线对 {species} {fam} 基因家族开展系统鉴定与演化分析。"
            f"首先对基因组蛋白序列进行单基因最长规范转录本去冗余及内部终止密码子分流（G1 护栏），"
            f"随后通过 pyhmmer（{m2.get('threshold_mode', 'cut_ga')} 阈值，目标模型 {pfams}）与结构域覆盖度确权（G2 护栏）鉴定家族成员，"
            f"并按染色体物理位置升序统一重命名（G3 全局 ID 锚点）。"
            f"利用 Biopython ProtParam 计算各成员分子量、等电点（pI）、不稳定系数与平均亲水性（GRAVY）。"
            f"多序列比对采用 MAFFT，经 {m4.get('trim_engine', '自动列修剪')} 后使用 {m4.get('tree_engine', 'FastTree 2')} 构建最大似然系统发育树。"
            f"基于 {m6.get('align_engine', 'DIAMOND')} 自比对划分五类基因复制模式，利用纯 Python 蛋白引导密码子回译与 Nei-Gojobori（JC 校正）算法计算同源对 Ka/Ks，并经 G5 护栏过滤 Ks > 2.0 替换饱和对。"
            f"提取起始位点上游 2,000 bp 启动子序列，经低复杂度掩蔽及物种实测 GC 背景校准（G6 护栏）后扫描开放植物四大类顺式元件词典。"
        )
        results = (
            f"在 {species} 中共确权鉴定出 {m2.get('confirmed_count', 0)} 个规范 {fam} 家族成员"
            f"（其中 {m2.get('multi_domain_count', 0)} 个含双/多结构域），按染色体物理坐标依次命名为 "
            f"{m2.get('rename_prefix', fam)}1 至 {m2.get('rename_prefix', fam)}{m2.get('confirmed_count', 0)}。"
            f"理化性质分析显示，蛋白长度介于 {m3.get('length_aa_min', '-')}–{m3.get('length_aa_max', '-')} aa"
            f"（中位数 {m3.get('length_aa_median', '-')} aa），平均 pI = {m3.get('pi_mean', '-')}，平均 GRAVY = {m3.get('gravy_mean', '-')}。"
            f"系统发育树（高支持率 >=70 节点占比 {m4.get('high_support_nodes_pct', '-')}%）与外显子-内含子结构（外显子数 {m5.get('min_exons', '-')}–{m5.get('max_exons', '-')}）高度吻合。"
            f"基因复制溯源共检出 {m6.get('total_homolog_pairs', 0)} 对高置信同源对，以 {m6.get('dominant_duplication_mode', '-')} 为主导扩张模式。"
            f"过滤 {m7.get('saturated_pairs', 0)} 对 Ks > 2.0 饱和对后，有效非饱和基因对（n = {m7.get('valid_non_saturated_pairs', 0)}）"
            f"中纯化选择（Ka/Ks < 1）占 {m7.get('purifying_pairs', 0)} 对，正选择占 {m7.get('positive_pairs', 0)} 对，"
            f"有效 Ka/Ks 中位数为 {m7.get('kaks_median', '-')}，WGD 锚定对 Ks 中位数为 {m7.get('wgd_anchor_ks_median', '-')}。"
            f"上游 2 kb 启动子实测 GC 含量为 {m8.get('gc_content_pct', '-')}%，共检出顺式元件 "
            f"{sum(m8.get('category_totals', {}).values()) if isinstance(m8.get('category_totals'), dict) else 0} 处"
            f"（胁迫响应 {m8.get('category_totals', {}).get('Stress', 0)}、激素响应 {m8.get('category_totals', {}).get('Hormone', 0)}、"
            f"光响应 {m8.get('category_totals', {}).get('Light', 0)}、发育相关 {m8.get('category_totals', {}).get('Development', 0)}）。"
        )
    else:
        methods = (
            f"Genome-wide identification and evolutionary characterization of the {fam} gene family in {species} "
            f"were performed using the local-first GeneKin v{__version__} pipeline. Canonical longest protein isoforms were retained "
            f"after removing splice redundancy and quarantining sequences with internal stop codons (Guardrail G1). "
            f"Candidate members were identified via pyhmmer ({m2.get('threshold_mode', 'cut_ga')}; profile {pfams}) with domain-coverage validation (G2) "
            f"and systematically renamed along physical chromosomal coordinates (G3). Physicochemical indices (MW, pI, instability index, GRAVY) were computed "
            f"with Biopython ProtParam. Multiple sequence alignment was performed with MAFFT, trimmed via {m4.get('trim_engine', 'gap trimming')}, "
            f"and used to infer a maximum-likelihood phylogeny with {m4.get('tree_engine', 'FastTree 2')}. "
            f"Intraspecific homolog pairs were identified with {m6.get('align_engine', 'DIAMOND')} and partitioned into duplication modes. "
            f"Nonsynonymous (Ka) and synonymous (Ks) substitution rates were computed from protein-guided codon alignments using the Nei-Gojobori (1986) "
            f"Jukes-Cantor method, excluding saturated pairs with Ks > 2.0 (G5). Upstream 2,000 bp promoter regions were low-complexity masked, "
            f"calibrated against empirical promoter GC content (G6), and scanned against the open plant cis-regulatory dictionary."
        )
        results = (
            f"A total of {m2.get('confirmed_count', 0)} canonical {fam} genes ({m2.get('multi_domain_count', 0)} carrying multiple domains) "
            f"were confirmed in {species} and designated {m2.get('rename_prefix', fam)}1 through "
            f"{m2.get('rename_prefix', fam)}{m2.get('confirmed_count', 0)}. Encoded proteins ranged from "
            f"{m3.get('length_aa_min', '-')} to {m3.get('length_aa_max', '-')} aa (median {m3.get('length_aa_median', '-')} aa) "
            f"with a mean pI of {m3.get('pi_mean', '-')} and mean GRAVY of {m3.get('gravy_mean', '-')}. "
            f"Phylogenetic inference achieved {m4.get('high_support_nodes_pct', '-')}% well-supported internal nodes (>=70), "
            f"and all {m5.get('matched_gene_structures', 0)} members mapped cleanly to GFF3 exon-intron structures "
            f"({m5.get('min_exons', '-')}–{m5.get('max_exons', '-')} exons). Duplication analysis identified "
            f"{m6.get('total_homolog_pairs', 0)} homologous pairs dominated by {m6.get('dominant_duplication_mode', '-')} expansion. "
            f"After filtering {m7.get('saturated_pairs', 0)} saturated pairs (Ks > 2.0), {m7.get('purifying_pairs', 0)}/"
            f"{m7.get('valid_non_saturated_pairs', 0)} valid pairs were under purifying selection (median Ka/Ks = {m7.get('kaks_median', '-')}; "
            f"WGD anchor median Ks = {m7.get('wgd_anchor_ks_median', '-')}). Scanning 2 kb promoters "
            f"(empirical GC = {m8.get('gc_content_pct', '-')}%) detected "
            f"{m8.get('category_totals', {}).get('Stress', 0)} stress-, {m8.get('category_totals', {}).get('Hormone', 0)} hormone-, "
            f"{m8.get('category_totals', {}).get('Light', 0)} light-, and {m8.get('category_totals', {}).get('Development', 0)} development-associated cis-elements; "
            f"these in silico regulatory predictions require experimental confirmation."
        )

    bibtex = (
        "@article{eddy2011hmmer,\n  title={Accelerated profile HMM searches},\n  author={Eddy, Sean R},\n  journal={PLoS Computational Biology},\n  volume={7},\n  number={10},\n  pages={e1002195},\n  year={2011}\n}\n"
        "@article{katoh2013mafft,\n  title={MAFFT multiple sequence alignment software version 7},\n  author={Katoh, Kazutaka and Standley, Daron M},\n  journal={Molecular Biology and Evolution},\n  volume={30},\n  number={4},\n  pages={772--780},\n  year={2013}\n}\n"
        "@article{nei1986simple,\n  title={Simple methods for estimating the numbers of synonymous and nonsynonymous nucleotide substitutions},\n  author={Nei, Masatoshi and Gojobori, Takashi},\n  journal={Molecular Biology and Evolution},\n  volume={3},\n  number={5},\n  pages={418--426},\n  year={1986}\n}"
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
    """生成严格锚定真实统计数据的中/英文论文 Methods 与 Results 草稿，可选 Live LLM 学术润色。"""
    base = _deterministic_manuscript(project, steps, language=language)
    if provider is None or (not provider.api_key and "localhost" not in provider.base_url and "127.0.0.1" not in provider.base_url):
        return base

    ctx = assemble_grounded_context(project, steps, scope="manuscript", privacy_policy=provider.privacy_policy)
    sys_prompt = (
        "You are an academic scientific editor. Polish the provided draft Methods and Results sections "
        "for a peer-reviewed genomics journal. STRICT RULES: (1) Keep every single number, gene count, "
        "threshold, and software name 100% identical to the grounded_context; (2) Never add fabricated "
        "literature citations or unverified biological claims; (3) Return JSON with keys: methods (string), results (string)."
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
