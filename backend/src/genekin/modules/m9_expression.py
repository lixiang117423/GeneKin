"""M9 真实引擎：表达矩阵（TPM/FPKM）标准化聚类与旁系同源表达演化四分类（Balanced/Dominance/Specialized/Diverged）。"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from statistics import mean, stdev
from typing import Any

from genekin.contracts.pipeline import GuardrailLevel, GuardrailReport
from genekin.contracts.workspace import ProjectMetadata


def _pearson(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mx, my = mean(xs), mean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx <= 1e-12 or dy <= 1e-12:
        return 0.0
    return max(-1.0, min(1.0, num / (dx * dy)))


def _tau_specificity(vals: list[float]) -> float:
    """Yanai Tau 组织特异度指数（0=广谱组成型表达，1=单一组织高度特异）。"""
    if len(vals) < 2:
        return 0.0
    vmax = max(vals)
    if vmax <= 1e-9:
        return 0.0
    return round(sum(1.0 - (v / vmax) for v in vals) / (len(vals) - 1), 3)


def _classify_paralog_pair(expr_a: list[float], expr_b: list[float]) -> dict[str, Any]:
    """2025 茄属比较基因组学旁系同源表达演化四分类模型。"""
    log_a = [math.log2(max(0.0, v) + 1.0) for v in expr_a]
    log_b = [math.log2(max(0.0, v) + 1.0) for v in expr_b]
    r = round(_pearson(log_a, log_b), 4)
    diffs = [a - b for a, b in zip(log_a, log_b)]
    abs_mean_fc = round(float(mean([abs(d) for d in diffs])), 3)
    sd_fc = round(float(stdev(diffs)), 3) if len(diffs) >= 2 else 0.0

    if r < 0.4:
        regime = "Diverged"
    elif r >= 0.8 and abs_mean_fc <= 1.0 and sd_fc <= 1.0:
        regime = "Balanced"
    elif r >= 0.8 and sd_fc > 1.0:
        regime = "Specialized"
    elif r >= 0.8 and abs_mean_fc > 1.0:
        regime = "Dominance"
    else:
        regime = "Intermediate"

    return {
        "pearson_r": r,
        "mean_abs_log2fc": abs_mean_fc,
        "sd_log2fc": sd_fc,
        "regime": regime,
    }


def run_m9_expression(
    project: ProjectMetadata,
    out_dir: Path,
) -> tuple[dict[str, Any], list[GuardrailReport], list[str]]:
    """执行 M9：读取 TPM/FPKM 矩阵，计算组织特异度 Tau 并对 M6 旁系同源对做四分类演化解析。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    ws = Path(project.workspace_dir)
    id_map_path = ws / "cache" / "M2_identify" / "id_map.tsv"
    pairs_tsv = ws / "cache" / "M6_synteny" / "synteny_pairs.tsv"

    expr_path: Path | None = None
    for asset in project.assets:
        if asset.role == "expression_matrix" and Path(asset.path).is_file():
            expr_path = Path(asset.path)

    if expr_path is None:
        g7 = GuardrailReport(
            guardrail_id="G7",
            title="全链路 RO-Crate 溯源与可选表达谱检查",
            level=GuardrailLevel.PASS,
            summary="未上传表达矩阵（M9 为可选模块）；上传任意 TPM/FPKM TSV 或 CSV 即可一键激活表达热图与旁系四分类。",
            metrics={"expression_available": False},
            actionable_hint="可拖入多组织/胁迫处理 TPM 表（首列基因 ID，后续列为样本名）立即重跑 M9。",
        )
        return {"expression_available": False, "matched_genes": 0}, [g7], []

    # 读入权威 ID 映射表，支持用户表达表使用 renamed_id / raw_gene_id / raw_transcript_id
    alias_to_renamed: dict[str, str] = {}
    with id_map_path.open("r", encoding="utf-8") as fh:
        header = fh.readline().rstrip("\n").split("\t")
        for line in fh:
            if not line.strip():
                continue
            row = dict(zip(header, line.rstrip("\n").split("\t")))
            rid = row["renamed_id"]
            alias_to_renamed[rid] = rid
            alias_to_renamed[row["raw_gene_id"]] = rid
            alias_to_renamed[row["raw_transcript_id"]] = rid

    delimiter = "\t" if expr_path.suffix.lower() in (".tsv", ".txt") else ","
    samples: list[str] = []
    expr_by_gene: dict[str, list[float]] = {}
    with expr_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh, delimiter=delimiter)
        raw_header = next(reader, None)
        if not raw_header or len(raw_header) < 2:
            raise ValueError("Expression matrix must have gene_id column plus >= 1 sample columns.")
        samples = [s.strip() for s in raw_header[1:]]
        for cols in reader:
            if not cols or not cols[0].strip():
                continue
            raw_gid = cols[0].strip()
            rid = alias_to_renamed.get(raw_gid) or alias_to_renamed.get(raw_gid.split(".")[0])
            if rid is None:
                continue
            vals = [float(v) if v.strip() else 0.0 for v in cols[1 : 1 + len(samples)]]
            expr_by_gene[rid] = vals

    gene_stats: list[dict[str, Any]] = []
    for rid, vals in sorted(expr_by_gene.items()):
        log_vals = [round(math.log2(max(0.0, v) + 1.0), 3) for v in vals]
        gene_stats.append(
            {
                "renamed_id": rid,
                "mean_tpm": round(float(mean(vals)), 2),
                "max_tpm": round(float(max(vals)), 2),
                "tau": _tau_specificity(vals),
                "log2_tpm": log_vals,
            }
        )

    paralog_classes: list[dict[str, Any]] = []
    regime_counts: dict[str, int] = {
        "Balanced": 0,
        "Dominance": 0,
        "Specialized": 0,
        "Diverged": 0,
        "Intermediate": 0,
    }
    if pairs_tsv.is_file():
        with pairs_tsv.open("r", encoding="utf-8") as fh:
            header = fh.readline().rstrip("\n").split("\t")
            for line in fh:
                if not line.strip():
                    continue
                row = dict(zip(header, line.rstrip("\n").split("\t")))
                ga, gb = row["gene_a"], row["gene_b"]
                if ga in expr_by_gene and gb in expr_by_gene:
                    cls = _classify_paralog_pair(expr_by_gene[ga], expr_by_gene[gb])
                    regime_counts[cls["regime"]] += 1
                    paralog_classes.append(
                        {"gene_a": ga, "gene_b": gb, "dup_type": row["dup_type"], **cls}
                    )

    paralog_tsv = out_dir / "paralog_expression_divergence.tsv"
    with paralog_tsv.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("gene_a\tgene_b\tdup_type\tpearson_r\tmean_abs_log2fc\tsd_log2fc\tregime\n")
        for p in paralog_classes:
            fh.write(
                f"{p['gene_a']}\t{p['gene_b']}\t{p['dup_type']}\t{p['pearson_r']}\t"
                f"{p['mean_abs_log2fc']}\t{p['sd_log2fc']}\t{p['regime']}\n"
            )

    plot_json = out_dir / "expression_plot_data.json"
    plot_json.write_text(
        json.dumps(
            {
                "samples": samples,
                "genes": gene_stats,
                "paralog_classes": paralog_classes,
                "regime_counts": regime_counts,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    g7 = GuardrailReport(
        guardrail_id="G7",
        title="表达矩阵对齐与旁系演化四分类完成",
        level=GuardrailLevel.PASS,
        summary=(
            f"成功匹配 {len(gene_stats)} 个家族成员在 {len(samples)} 个条件下的表达谱；"
            f"完成 {len(paralog_classes)} 对旁系同源表达演化分类"
            f"（Balanced: {regime_counts['Balanced']}, Dominance: {regime_counts['Dominance']}, "
            f"Specialized: {regime_counts['Specialized']}, Diverged: {regime_counts['Diverged']}）。"
        ),
        metrics={"matched_genes": len(gene_stats), "sample_count": len(samples), "regime_counts": regime_counts},
        actionable_hint="高 Tau（>0.8）且高度分化（Diverged）的旁系成员是组织特异性功能分化的优先候选。",
    )

    summary = {
        "expression_available": True,
        "sample_count": len(samples),
        "samples": samples,
        "matched_genes": len(gene_stats),
        "evaluated_paralog_pairs": len(paralog_classes),
        "regime_counts": regime_counts,
        "top_specific_genes": sorted(gene_stats, key=lambda x: x["tau"], reverse=True)[:5],
        "table_preview": paralog_classes[:20],
        "expression_plot_data_path": str(plot_json),
    }
    return summary, [g7], [str(paralog_tsv), str(plot_json)]
