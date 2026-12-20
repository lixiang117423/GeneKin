"""M7 真实引擎：纯 Python 蛋白引导密码子回译（替代 ParaAT）+ Nei-Gojobori Ka/Ks（替代 KaKs_Calculator）+ G5 护栏。"""

from __future__ import annotations

import json
import math
from pathlib import Path
from statistics import median
from typing import Any

from Bio import SeqIO
from Bio.Align import PairwiseAligner, substitution_matrices
from Bio.Data import CodonTable

from genekin.contracts.pipeline import GuardrailLevel, GuardrailReport
from genekin.contracts.workspace import ProjectMetadata

_STD_TABLE = CodonTable.unambiguous_dna_by_id[1]
_STOP_CODONS = set(_STD_TABLE.stop_codons)
_BASES = ("A", "C", "G", "T")


def _build_synonymous_site_table() -> dict[str, tuple[float, float]]:
    """预计算标准遗传密码 61 个有义密码子的同义位点数 (S) 与非同义位点数 (N)（Nei-Gojobori 1986，分母剔除终止突变）。"""
    table: dict[str, tuple[float, float]] = {}
    for codon, aa in _STD_TABLE.forward_table.items():
        s_sites = 0.0
        n_sites = 0.0
        for pos in range(3):
            syn_mut = 0
            nsyn_mut = 0
            non_stop = 0
            for b in _BASES:
                if b == codon[pos]:
                    continue
                mut = codon[:pos] + b + codon[pos + 1 :]
                if mut in _STOP_CODONS:
                    continue
                non_stop += 1
                if _STD_TABLE.forward_table.get(mut) == aa:
                    syn_mut += 1
                else:
                    nsyn_mut += 1
            if non_stop > 0:
                s_sites += syn_mut / non_stop
                n_sites += nsyn_mut / non_stop
        table[codon] = (s_sites, n_sites)
    return table


_CODON_SN = _build_synonymous_site_table()


def _codon_diff_sd_nd(c1: str, c2: str) -> tuple[float, float]:
    """Nei-Gojobori (1986) 路径平均法计算单个密码子对的同义/非同义差异 (Sd, Nd)。"""
    if c1 == c2:
        return 0.0, 0.0
    diffs = [i for i in range(3) if c1[i] != c2[i]]
    if len(diffs) == 1:
        aa1 = _STD_TABLE.forward_table.get(c1)
        aa2 = _STD_TABLE.forward_table.get(c2)
        return (1.0, 0.0) if aa1 == aa2 else (0.0, 1.0)

    # 2 或 3 位差异：枚举所有最短单碱基演化路径，跳过经过终止密码子的路径
    from itertools import permutations

    valid_paths = 0
    total_sd = 0.0
    total_nd = 0.0
    for order in permutations(diffs):
        cur = c1
        path_sd = 0.0
        path_nd = 0.0
        valid = True
        for pos in order:
            nxt = cur[:pos] + c2[pos] + cur[pos + 1 :]
            if nxt in _STOP_CODONS:
                valid = False
                break
            if _STD_TABLE.forward_table.get(cur) == _STD_TABLE.forward_table.get(nxt):
                path_sd += 1.0
            else:
                path_nd += 1.0
            cur = nxt
        if valid:
            valid_paths += 1
            total_sd += path_sd
            total_nd += path_nd
    if valid_paths == 0:
        return 0.0, float(len(diffs))
    return total_sd / valid_paths, total_nd / valid_paths


def _jc_correct(p: float) -> float | None:
    """Jukes-Cantor 饱和校正；p >= 0.75 时返回 None 表示完全饱和。"""
    if p <= 0.0:
        return 0.0
    if p >= 0.749:
        return None
    return -0.75 * math.log(1.0 - (4.0 / 3.0) * p)


def _protein_guided_codon_kaks(
    prot_a: str,
    cds_a: str,
    prot_b: str,
    cds_b: str,
    aligner: PairwiseAligner,
) -> dict[str, Any] | None:
    """纯 Python 蛋白引导密码子回译并计算 Nei-Gojobori + JC 校正 Ka/Ks。"""
    aln = aligner.align(prot_a, prot_b)[0]
    aligned_a, aligned_b = aln[0], aln[1]

    # 将 CDS 切为 3 bp 密码子列表（去除末端终止密码子）
    codons_a = [cds_a[i : i + 3] for i in range(0, len(cds_a) - 2, 3)]
    codons_b = [cds_b[i : i + 3] for i in range(0, len(cds_b) - 2, 3)]
    if codons_a and codons_a[-1] in _STOP_CODONS:
        codons_a = codons_a[:-1]
    if codons_b and codons_b[-1] in _STOP_CODONS:
        codons_b = codons_b[:-1]

    ia = 0
    ib = 0
    total_s = 0.0
    total_n = 0.0
    total_sd = 0.0
    total_nd = 0.0
    aligned_codons = 0

    for ch_a, ch_b in zip(aligned_a, aligned_b):
        has_a = ch_a != "-"
        has_b = ch_b != "-"
        if has_a and has_b:
            if ia < len(codons_a) and ib < len(codons_b):
                ca, cb = codons_a[ia], codons_b[ib]
                if ca in _CODON_SN and cb in _CODON_SN:
                    sa, na = _CODON_SN[ca]
                    sb, nb = _CODON_SN[cb]
                    total_s += 0.5 * (sa + sb)
                    total_n += 0.5 * (na + nb)
                    sd, nd = _codon_diff_sd_nd(ca, cb)
                    total_sd += sd
                    total_nd += nd
                    aligned_codons += 1
        if has_a:
            ia += 1
        if has_b:
            ib += 1

    if aligned_codons < 20 or total_s <= 0 or total_n <= 0:
        return None

    ps = total_sd / total_s
    pn = total_nd / total_n
    ks = _jc_correct(ps)
    ka = _jc_correct(pn)

    saturated = ks is None or ks > 2.0
    ks_val = round(ks, 4) if ks is not None else 9.9999
    ka_val = round(ka, 4) if ka is not None else 9.9999
    kaks_val = round(ka_val / ks_val, 4) if (ks is not None and ks > 1e-4 and ka is not None) else None

    return {
        "aligned_codons": aligned_codons,
        "ka": ka_val,
        "ks": ks_val,
        "ka_ks": kaks_val,
        "saturated": saturated,
        "selection_regime": (
            "saturated_ks>2"
            if saturated
            else ("zero_ks" if kaks_val is None else ("positive" if kaks_val > 1.0 else "purifying"))
        ),
    }


def _load_cds_by_renamed_id(cds_path: Path, id_map_rows: list[dict[str, Any]]) -> dict[str, str]:
    raw_cds: dict[str, str] = {}
    for rec in SeqIO.parse(str(cds_path), "fasta"):
        seq_s = str(rec.seq).strip().upper().replace("U", "T")
        raw_cds[rec.id] = seq_s
        if "_" in rec.id:
            tail = rec.id.rsplit("_", 1)[-1]
            raw_cds.setdefault(tail, seq_s)
            raw_cds.setdefault(tail.split(".")[0], seq_s)
        raw_cds.setdefault(rec.id.split(".")[0], seq_s)

    mapped: dict[str, str] = {}
    for row in id_map_rows:
        rid = row["renamed_id"]
        for key in (rid, row.get("raw_transcript_id", ""), row.get("raw_gene_id", "")):
            if key and key in raw_cds:
                mapped[rid] = raw_cds[key]
                break
    return mapped


def run_m7_selection(
    project: ProjectMetadata,
    out_dir: Path,
) -> tuple[dict[str, Any], list[GuardrailReport], list[str]]:
    """执行 M7：蛋白引导密码子回译、Ka/Ks 与共线性锚定对 Ks 分布（G5 护栏）。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    ws = Path(project.workspace_dir)
    pairs_tsv = ws / "cache" / "M6_synteny" / "synteny_pairs.tsv"
    id_map_path = ws / "cache" / "M2_identify" / "id_map.tsv"
    faa_path = ws / "cache" / "M2_identify" / "confirmed_family.faa"

    cds_path: Path | None = None
    for asset in project.assets:
        if asset.role == "cds_fasta" and Path(asset.path).is_file():
            cds_path = Path(asset.path)

    if cds_path is None:
        g5 = GuardrailReport(
            guardrail_id="G5",
            title="选择压力与 WGD Ks 拟峰质控",
            level=GuardrailLevel.WARN,
            summary="未检测到 CDS FASTA 文件，已跳过 Ka/Ks 计算；提供 CDS 序列即可一键自动补算。",
            metrics={"evaluated_pairs": 0},
            actionable_hint="在项目输入中补充规范 CDS FASTA 文件即可运行纯 Python 密码子回译与 Ka/Ks。",
        )
        return {"evaluated_pairs": 0, "cds_available": False}, [g5], []

    id_rows: list[dict[str, Any]] = []
    with id_map_path.open("r", encoding="utf-8") as fh:
        header = fh.readline().rstrip("\n").split("\t")
        for line in fh:
            if line.strip():
                id_rows.append(dict(zip(header, line.rstrip("\n").split("\t"))))

    prots = {rec.id: str(rec.seq).strip().upper() for rec in SeqIO.parse(str(faa_path), "fasta")}
    cds_map = _load_cds_by_renamed_id(cds_path, id_rows)

    aligner = PairwiseAligner()
    aligner.mode = "global"
    aligner.substitution_matrix = substitution_matrices.load("BLOSUM62")
    aligner.open_gap_score = -10.0
    aligner.extend_gap_score = -0.5

    results: list[dict[str, Any]] = []
    with pairs_tsv.open("r", encoding="utf-8") as fh:
        header = fh.readline().rstrip("\n").split("\t")
        for line in fh:
            if not line.strip():
                continue
            row = dict(zip(header, line.rstrip("\n").split("\t")))
            ga, gb = row["gene_a"], row["gene_b"]
            if ga not in prots or gb not in prots or ga not in cds_map or gb not in cds_map:
                continue
            # 替换非常见氨基酸字符以兼容 BLOSUM62
            pa = "".join(ch if ch in "ARNDCQEGHILKMFPSTWYV" else "X" for ch in prots[ga])
            pb = "".join(ch if ch in "ARNDCQEGHILKMFPSTWYV" else "X" for ch in prots[gb])
            res = _protein_guided_codon_kaks(pa, cds_map[ga], pb, cds_map[gb], aligner)
            if res is None:
                continue
            results.append(
                {
                    "gene_a": ga,
                    "gene_b": gb,
                    "dup_type": row["dup_type"],
                    "pident": float(row["pident"]),
                    **res,
                }
            )

    kaks_tsv = out_dir / "kaks_results.tsv"
    with kaks_tsv.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("gene_a\tgene_b\tdup_type\tpident\taligned_codons\tka\tks\tka_ks\tsaturated\tselection_regime\n")
        for r in results:
            kaks_s = "" if r["ka_ks"] is None else str(r["ka_ks"])
            fh.write(
                f"{r['gene_a']}\t{r['gene_b']}\t{r['dup_type']}\t{r['pident']}\t{r['aligned_codons']}\t"
                f"{r['ka']}\t{r['ks']}\t{kaks_s}\t{r['saturated']}\t{r['selection_regime']}\n"
            )

    valid_non_sat = [r for r in results if not r["saturated"] and r["ka_ks"] is not None]
    saturated_count = sum(1 for r in results if r["saturated"])
    purifying_count = sum(1 for r in valid_non_sat if r["ka_ks"] < 1.0)
    positive_pairs = [r for r in valid_non_sat if r["ka_ks"] > 1.0]
    wgd_anchors_ks = [r["ks"] for r in valid_non_sat if r["dup_type"] == "WGD_Segmental"]

    kaks_median = round(float(median([r["ka_ks"] for r in valid_non_sat])), 4) if valid_non_sat else None
    wgd_ks_median = round(float(median(wgd_anchors_ks)), 4) if wgd_anchors_ks else None

    plot_data = {
        "species_name": project.species_name,
        "family_name": project.family_name,
        "pairs": results,
        "wgd_anchor_ks": wgd_anchors_ks,
        "kaks_median": kaks_median,
        "wgd_ks_median": wgd_ks_median,
    }
    plot_json = out_dir / "kaks_plot_data.json"
    plot_json.write_text(json.dumps(plot_data, ensure_ascii=False, indent=2), encoding="utf-8")

    g5 = GuardrailReport(
        guardrail_id="G5",
        title="WGD 共线性 Ks 纯化与替换饱和过滤",
        level=GuardrailLevel.WARN if saturated_count > 0 else GuardrailLevel.PASS,
        summary=(
            f"共评估 {len(results)} 对同源基因：过滤 Ks > 2.0 替换饱和对 {saturated_count} 对；"
            f"有效非饱和对 {len(valid_non_sat)} 对中，纯化选择 (Ka/Ks < 1) 占 {purifying_count} 对，"
            f"正选择 (Ka/Ks > 1) 占 {len(positive_pairs)} 对；有效 Ka/Ks 中位数 = {kaks_median}，"
            f"WGD/Segmental 锚定对 Ks 中位数 = {wgd_ks_median}。"
        ),
        metrics={
            "evaluated_pairs": len(results),
            "valid_non_saturated_pairs": len(valid_non_sat),
            "saturated_ks_gt_2_pairs": saturated_count,
            "purifying_pairs": purifying_count,
            "positive_pairs": len(positive_pairs),
            "kaks_median": kaks_median,
            "wgd_anchor_ks_median": wgd_ks_median,
        },
        actionable_hint=(
            "Ks > 2.0 饱和基因对已自动标示并从 WGD 拟峰统计中剔除，避免同义替换饱和扭曲演化年代估算。"
            if saturated_count > 0
            else "所有评估基因对均处于非饱和区间（Ks <= 2.0），WGD Ks 估算可靠。"
        ),
    )

    summary = {
        "cds_available": True,
        "method": "Python protein-guided codon back-translation + Nei-Gojobori (1986) JC",
        "evaluated_pairs": len(results),
        "valid_non_saturated_pairs": len(valid_non_sat),
        "saturated_pairs": saturated_count,
        "purifying_pairs": purifying_count,
        "positive_pairs": len(positive_pairs),
        "kaks_median": kaks_median,
        "wgd_anchor_ks_median": wgd_ks_median,
        "positive_selection_list": positive_pairs[:10],
        "table_preview": results[:20],
        "kaks_plot_data_path": str(plot_json),
    }
    return summary, [g5], [str(kaks_tsv), str(plot_json)]
