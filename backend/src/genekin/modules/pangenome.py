"""V2 泛基因家族核心引擎：支持多品系裸 DNA 组装直扫（tblastn）与多品系蛋白库批量扫描（pyhmmer），
输出 PAV 矩阵、Core/Soft-core/Dispensable/Private 分级、Heaps 定律开放度拟合与 CNV/内部终止密码子变异热点。"""

from __future__ import annotations

import json
import math
import os
import random
import shutil
import subprocess
from pathlib import Path
from statistics import mean, pstdev
from typing import Any

from Bio import SeqIO

from genekin.contracts.pipeline import GuardrailLevel, GuardrailReport
from genekin.contracts.workspace import ProjectMetadata


def _find_blast_bin(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    for extra in (
        Path("/opt/homebrew/bin"),
        Path("/usr/local/bin"),
        Path.home() / "miniforge3" / "envs" / "blast" / "bin",
        Path.home() / "miniforge3" / "envs" / "bioinftools" / "bin",
    ):
        cand = extra / name
        if cand.is_file():
            return str(cand)
    raise RuntimeError(f"Required NCBI BLAST+ tool '{name}' not found.")


def _cluster_tblastn_loci(
    tsv_path: Path,
    ref_lengths: dict[str, int],
    min_pident: float = 55.0,
    min_cov: float = 0.45,
    max_intron_span: int = 12_000,
) -> dict[str, list[dict[str, Any]]]:
    """将单个品系组装上的 tblastn 外显子 HSP 按染色体位置聚合为独立基因组位点，并检测内部终止密码子。"""
    # 按 (ref_gene, chrom, strand) 分组收集 HSP
    hsps_by_key: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    with tsv_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 11:
                continue
            qseqid = parts[0]
            sseqid = parts[1]
            pident = float(parts[2])
            qstart, qend = int(parts[3]), int(parts[4])
            sstart, send = int(parts[5]), int(parts[6])
            evalue = float(parts[7])
            bitscore = float(parts[8])
            sseq = parts[10]
            if pident < min_pident or evalue > 1e-8:
                continue
            strand = "+" if sstart <= send else "-"
            gstart, gend = (sstart, send) if sstart <= send else (send, sstart)
            # 去掉末端自然终止符，检查比对内部是否出现 '*'（移码/无义突变/假基因信号）
            core_sseq = sseq.rstrip("*")
            has_stop = "*" in core_sseq
            hsps_by_key.setdefault((qseqid, sseqid, strand), []).append(
                {
                    "qstart": min(qstart, qend),
                    "qend": max(qstart, qend),
                    "gstart": gstart,
                    "gend": gend,
                    "pident": pident,
                    "bitscore": bitscore,
                    "has_stop": has_stop,
                }
            )

    # 先按染色体坐标聚合同一基因的多外显子 HSP，并按全局基因组位置解决旁系基因重叠竞争（最优 bitscore 归属）
    candidate_loci: list[dict[str, Any]] = []
    for (qseqid, chrom, strand), hsps in hsps_by_key.items():
        hsps.sort(key=lambda h: h["gstart"])
        clusters: list[list[dict[str, Any]]] = []
        for h in hsps:
            if not clusters or h["gstart"] - clusters[-1][-1]["gend"] > max_intron_span:
                clusters.append([h])
            else:
                clusters[-1].append(h)

        qlen = max(1, ref_lengths.get(qseqid, 1))
        for cl in clusters:
            # 合并 query 覆盖区间
            q_segs = sorted((h["qstart"], h["qend"]) for h in cl)
            merged_q: list[list[int]] = []
            for qs, qe in q_segs:
                if not merged_q or qs > merged_q[-1][1] + 1:
                    merged_q.append([qs, qe])
                else:
                    merged_q[-1][1] = max(merged_q[-1][1], qe)
            cov_aa = sum(e - s + 1 for s, e in merged_q)
            qcov = round(min(1.0, cov_aa / qlen), 3)
            if qcov < min_cov:
                continue
            total_bits = round(sum(h["bitscore"] for h in cl), 1)
            avg_pident = round(mean(h["pident"] for h in cl), 2)
            has_stop = any(h["has_stop"] for h in cl)
            candidate_loci.append(
                {
                    "ref_gene": qseqid,
                    "chrom": chrom,
                    "strand": strand,
                    "start": min(h["gstart"] for h in cl),
                    "end": max(h["gend"] for h in cl),
                    "query_cov": qcov,
                    "pident": avg_pident,
                    "bitscore": total_bits,
                    "has_internal_stop": has_stop,
                }
            )

    # 基因组物理位点去重：若同一染色体同一物理区间被多个同源参考基因命中，仅归属 bitscore 最高的最优直系同源参考基因
    candidate_loci.sort(key=lambda x: x["bitscore"], reverse=True)
    accepted: list[dict[str, Any]] = []
    for loc in candidate_loci:
        overlapped = False
        for prev in accepted:
            if prev["chrom"] != loc["chrom"]:
                continue
            inter = min(prev["end"], loc["end"]) - max(prev["start"], loc["start"])
            if inter > 0:
                shorter = max(1, min(prev["end"] - prev["start"], loc["end"] - loc["start"]))
                if inter / shorter >= 0.35:
                    overlapped = True
                    break
        if not overlapped:
            accepted.append(loc)

    by_gene: dict[str, list[dict[str, Any]]] = {}
    for loc in accepted:
        by_gene.setdefault(loc["ref_gene"], []).append(loc)
    return by_gene


def _fit_heaps_law(
    presence_matrix: dict[str, dict[str, int]],
    accessions: list[str],
    n_perm: int = 40,
    seed: int = 42,
) -> dict[str, Any]:
    """置换抽样计算泛基因家族大小与核心家族衰减曲线，并拟合 Heaps 幂律 N(n) = kappa * n^alpha。"""
    n_acc = len(accessions)
    genes = list(presence_matrix.keys())
    if n_acc == 0 or not genes:
        return {"curve": [], "kappa": 0.0, "alpha": 0.0, "openness": "unknown"}

    rng = random.Random(seed)
    pan_samples: list[list[int]] = [[] for _ in range(n_acc)]
    core_samples: list[list[int]] = [[] for _ in range(n_acc)]

    for _ in range(n_perm):
        order = list(accessions)
        rng.shuffle(order)
        seen_pan: set[str] = set()
        seen_core: set[str] | None = None
        for idx, acc in enumerate(order):
            present = {g for g in genes if presence_matrix[g].get(acc, 0) > 0}
            seen_pan |= present
            seen_core = set(present) if seen_core is None else (seen_core & present)
            pan_samples[idx].append(len(seen_pan))
            core_samples[idx].append(len(seen_core))

    curve: list[dict[str, Any]] = []
    xs_log: list[float] = []
    ys_log: list[float] = []
    for k in range(1, n_acc + 1):
        pm = mean(pan_samples[k - 1])
        ps = pstdev(pan_samples[k - 1]) if n_perm > 1 else 0.0
        cm = mean(core_samples[k - 1])
        cs = pstdev(core_samples[k - 1]) if n_perm > 1 else 0.0
        curve.append(
            {
                "n_genomes": k,
                "pan_mean": round(pm, 2),
                "pan_sd": round(ps, 2),
                "core_mean": round(cm, 2),
                "core_sd": round(cs, 2),
            }
        )
        if pm > 0:
            xs_log.append(math.log(k))
            ys_log.append(math.log(pm))

    # 对数线性最小二乘拟合 log(N) = log(kappa) + alpha * log(n)
    alpha = 0.0
    kappa = curve[0]["pan_mean"] if curve else 0.0
    if len(xs_log) >= 2:
        mx, my = mean(xs_log), mean(ys_log)
        denom = sum((x - mx) ** 2 for x in xs_log)
        if denom > 1e-12:
            alpha = sum((x - mx) * (y - my) for x, y in zip(xs_log, ys_log)) / denom
            kappa = math.exp(my - alpha * mx)

    openness = "open" if alpha > 0.02 else "closed_or_conserved"
    return {
        "curve": curve,
        "kappa": round(kappa, 2),
        "alpha": round(alpha, 4),
        "openness": openness,
    }


def run_pangenome_analysis(
    project: ProjectMetadata,
    input_dir: Path,
    out_dir: Path,
    mode: str = "assemblies",
    min_pident: float = 55.0,
    min_cov: float = 0.45,
) -> tuple[dict[str, Any], list[GuardrailReport], list[str]]:
    """执行 V2 泛基因家族分析（支持多品系裸 DNA 组装 tblastn 直扫与多品系蛋白库模式）。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    ws = Path(project.workspace_dir)
    ref_faa = ws / "cache" / "M2_identify" / "confirmed_family.faa"
    if not ref_faa.is_file():
        ref_faa = ws / "cache" / "M1_clean" / "canonical_proteins.faa"
    if not ref_faa.is_file():
        raise FileNotFoundError("Please run at least M1–M2 on the reference genome before pangenome scanning.")

    ref_records = {rec.id: str(rec.seq) for rec in SeqIO.parse(str(ref_faa), "fasta")}
    ref_lengths = {k: len(v) for k, v in ref_records.items()}
    ref_genes = sorted(ref_records.keys())

    if not input_dir.is_dir():
        raise FileNotFoundError(f"Pangenome directory not found: {input_dir}")

    fasta_files = sorted(
        p
        for p in input_dir.iterdir()
        if p.is_file() and p.suffix.lower() in (".fna", ".fa", ".fasta", ".faa")
    )
    if not fasta_files:
        raise ValueError(f"No FASTA files found in pangenome directory: {input_dir}")

    accessions: list[str] = []
    copy_matrix: dict[str, dict[str, int]] = {g: {} for g in ref_genes}
    stop_matrix: dict[str, dict[str, bool]] = {g: {} for g in ref_genes}
    acc_totals: dict[str, int] = {}
    loci_detail: dict[str, dict[str, list[dict[str, Any]]]] = {}

    threads = max(1, (os.cpu_count() or 2) // 2)
    db_cache = out_dir / "blast_dbs"
    db_cache.mkdir(parents=True, exist_ok=True)

    if mode == "assemblies":
        makeblastdb = _find_blast_bin("makeblastdb")
        tblastn = _find_blast_bin("tblastn")
        for fpath in fasta_files:
            acc = fpath.stem
            accessions.append(acc)
            db_prefix = db_cache / acc
            if not Path(f"{db_prefix}.nin").is_file() and not Path(f"{db_prefix}.nal").is_file():
                subprocess.run(
                    [makeblastdb, "-in", str(fpath), "-dbtype", "nucl", "-out", str(db_prefix)],
                    capture_output=True,
                    text=True,
                    timeout=180,
                    check=True,
                )
            tsv_out = out_dir / f"{acc}_tblastn.tsv"
            subprocess.run(
                [
                    tblastn,
                    "-query",
                    str(ref_faa),
                    "-db",
                    str(db_prefix),
                    "-out",
                    str(tsv_out),
                    "-outfmt",
                    "6 qseqid sseqid pident qstart qend sstart send evalue bitscore length sseq",
                    "-evalue",
                    "1e-8",
                    "-num_threads",
                    str(threads),
                    "-max_target_seqs",
                    "10",
                ],
                capture_output=True,
                text=True,
                timeout=300,
                check=True,
            )
            by_gene = _cluster_tblastn_loci(tsv_out, ref_lengths, min_pident=min_pident, min_cov=min_cov)
            loci_detail[acc] = by_gene
            total_cn = 0
            for g in ref_genes:
                locs = by_gene.get(g, [])
                cn = len(locs)
                copy_matrix[g][acc] = cn
                stop_matrix[g][acc] = any(loc["has_internal_stop"] for loc in locs)
                total_cn += cn
            acc_totals[acc] = total_cn
        scan_engine = "NCBI BLAST+ tblastn (DNA-level reference-guided pangenome annotation)"
    else:
        # 多品系蛋白库模式：pyhmmer + blastp 锚定
        import pyhmmer

        blastp = _find_blast_bin("blastp")
        hmm_path: Path | None = None
        for asset in project.assets:
            if asset.role == "hmm_profile" and Path(asset.path).is_file():
                hmm_path = Path(asset.path)
        for fpath in fasta_files:
            acc = fpath.stem
            accessions.append(acc)
            cand_faa = fpath
            if hmm_path is not None:
                with pyhmmer.easel.SequenceFile(str(fpath), digital=True, alphabet=pyhmmer.easel.Alphabet.amino()) as sf:
                    seqs = list(sf)
                with pyhmmer.plan7.HMMFile(str(hmm_path)) as hf:
                    hmms = list(hf)
                hit_ids: set[str] = set()
                for th in pyhmmer.hmmsearch(hmms, seqs, bit_cutoffs="gathering", cpus=threads):
                    for h in th:
                        if h.included:
                            hit_ids.add(h.name.decode("utf-8", errors="replace") if isinstance(h.name, bytes) else str(h.name))
                cand_faa = out_dir / f"{acc}_hmm_hits.faa"
                with cand_faa.open("w", encoding="utf-8", newline="\n") as out_fh:
                    for rec in SeqIO.parse(str(fpath), "fasta"):
                        if rec.id in hit_ids:
                            out_fh.write(f">{rec.id}\n{str(rec.seq)}\n")

            tsv_out = out_dir / f"{acc}_blastp.tsv"
            subprocess.run(
                [
                    blastp,
                    "-query",
                    str(cand_faa),
                    "-subject",
                    str(ref_faa),
                    "-out",
                    str(tsv_out),
                    "-outfmt",
                    "6 qseqid sseqid pident bitscore",
                    "-evalue",
                    "1e-10",
                    "-max_target_seqs",
                    "1",
                ],
                capture_output=True,
                text=True,
                timeout=180,
                check=True,
            )
            counts_by_ref: dict[str, int] = {}
            seen_q: set[str] = set()
            with tsv_out.open("r", encoding="utf-8") as fh:
                for line in fh:
                    parts = line.rstrip("\n").split("\t")
                    if len(parts) >= 4 and parts[0] not in seen_q:
                        seen_q.add(parts[0])
                        if float(parts[2]) >= min_pident:
                            counts_by_ref[parts[1]] = counts_by_ref.get(parts[1], 0) + 1
            total_cn = 0
            for g in ref_genes:
                cn = counts_by_ref.get(g, 0)
                copy_matrix[g][acc] = cn
                stop_matrix[g][acc] = False
                total_cn += cn
            acc_totals[acc] = total_cn
        scan_engine = "pyhmmer (--cut_ga) + BLASTP reference anchoring"

    # 计算四级 PAV 分类（Core / Soft-core / Dispensable / Private / Absent）与 CNV/移码热点
    n_acc = len(accessions)
    pav_classes: dict[str, int] = {"Core": 0, "Soft-core": 0, "Dispensable": 0, "Private": 0, "Absent": 0}
    gene_rows: list[dict[str, Any]] = []
    cnv_hotspots: list[dict[str, Any]] = []
    stop_alleles: list[dict[str, Any]] = []

    for g in ref_genes:
        cns = [copy_matrix[g][a] for a in accessions]
        present_n = sum(1 for c in cns if c > 0)
        freq = present_n / max(1, n_acc)
        if present_n == 0:
            cls = "Absent"
        elif present_n == n_acc:
            cls = "Core"
        elif n_acc >= 10 and freq >= 0.9:
            cls = "Soft-core"
        elif present_n == 1:
            cls = "Private"
        else:
            cls = "Dispensable"
        pav_classes[cls] += 1

        has_cnv = (max(cns) - min(cns)) > 0
        stop_accs = [a for a in accessions if stop_matrix[g].get(a)]
        row_info = {
            "gene_id": g,
            "pav_class": cls,
            "present_accessions": present_n,
            "total_accessions": n_acc,
            "presence_pct": round(freq * 100.0, 1),
            "min_cn": min(cns),
            "max_cn": max(cns),
            "mean_cn": round(mean(cns), 2),
            "has_cnv": has_cnv,
            "internal_stop_accessions": stop_accs,
            "copy_numbers": copy_matrix[g],
        }
        gene_rows.append(row_info)
        if has_cnv or cls != "Core":
            cnv_hotspots.append(
                {
                    "gene_id": g,
                    "pav_class": cls,
                    "min_cn": min(cns),
                    "max_cn": max(cns),
                    "present_ratio": f"{present_n}/{n_acc}",
                }
            )
        if stop_accs:
            stop_alleles.append({"gene_id": g, "accessions_with_internal_stop": stop_accs})

    heaps = _fit_heaps_law(copy_matrix, accessions)

    # 写 PAV / 拷贝数矩阵 TSV
    matrix_tsv = out_dir / "pangenome_pav_matrix.tsv"
    with matrix_tsv.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("gene_id\tpav_class\tpresence_pct\tmin_cn\tmax_cn\t" + "\t".join(accessions) + "\n")
        for r in gene_rows:
            cn_cols = "\t".join(str(r["copy_numbers"][a]) for a in accessions)
            fh.write(f"{r['gene_id']}\t{r['pav_class']}\t{r['presence_pct']}\t{r['min_cn']}\t{r['max_cn']}\t{cn_cols}\n")

    plot_data = {
        "species_name": project.species_name,
        "family_name": project.family_name,
        "scan_engine": scan_engine,
        "accessions": accessions,
        "accession_totals": acc_totals,
        "pav_classes": pav_classes,
        "heaps": heaps,
        "genes": gene_rows,
        "cnv_hotspots": cnv_hotspots[:25],
        "stop_alleles": stop_alleles[:25],
    }
    plot_json = out_dir / "pangenome_plot_data.json"
    plot_json.write_text(json.dumps(plot_data, ensure_ascii=False, indent=2), encoding="utf-8")

    guardrail = GuardrailReport(
        guardrail_id="G-PAN",
        title="泛基因家族 PAV / CNV 与自然移码终止筛查",
        level=GuardrailLevel.PASS,
        summary=(
            f"在 {n_acc} 份品系基因组上完成 {len(ref_genes)} 个参考 {project.family_name} 成员扫描（{scan_engine}）："
            f"Core {pav_classes['Core']}、Soft-core {pav_classes['Soft-core']}、"
            f"Dispensable {pav_classes['Dispensable']}、Private {pav_classes['Private']}；"
            f"检出跨品系 CNV/PAV 变异成员 {len(cnv_hotspots)} 个，含内部终止/疑似假基因等位变异 {len(stop_alleles)} 个，"
            f"Heaps 开放度 α = {heaps['alpha']}。"
        ),
        metrics={
            "n_accessions": n_acc,
            "pav_classes": pav_classes,
            "cnv_variable_genes": len(cnv_hotspots),
            "internal_stop_genes": len(stop_alleles),
            "heaps_alpha": heaps["alpha"],
        },
        actionable_hint="内部终止/移码等位变异与拷贝数缺失成员是解析品系适应性表型分化的高价值候选。",
    )

    summary = {
        "mode": mode,
        "scan_engine": scan_engine,
        "n_accessions": n_acc,
        "accessions": accessions,
        "accession_totals": acc_totals,
        "reference_family_size": len(ref_genes),
        "pav_classes": pav_classes,
        "cnv_variable_count": len(cnv_hotspots),
        "internal_stop_allele_count": len(stop_alleles),
        "heaps_alpha": heaps["alpha"],
        "heaps_kappa": heaps["kappa"],
        "heaps_openness": heaps["openness"],
        "cnv_hotspots": cnv_hotspots[:12],
        "stop_alleles": stop_alleles[:12],
        "matrix_tsv_path": str(matrix_tsv),
        "plot_data_path": str(plot_json),
    }
    summary_json = out_dir / "pangenome_summary.json"
    summary_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary, [guardrail], [str(matrix_tsv), str(plot_json), str(summary_json)]
