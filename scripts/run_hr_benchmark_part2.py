#!/usr/bin/env python3
"""GeneKin HR Benchmark Part 2:
1. 从已完成的 6 组全基因组项目 SQLite/TSV 精准汇总 02_species_benchmark_summary.tsv & 06_ablation_g5_kaks.tsv；
2. 执行 G1（剪接体去冗余）、G2（HMM 阈值精度）、G6（启动子掩蔽与 GC 校准）消融实验；
3. 执行 V2 10 基因组泛基因家族 Benchmark（PRJEB73474）；
4. 执行 32 题跨物种零幻觉 AI 问答 + 20 项原始序列防泄露压力审计；
5. 记录工具链真实版本与硬件元数据。
"""

from __future__ import annotations

import asyncio
import csv
import json
import os
import platform
import random
import re
import shutil
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from Bio import SeqIO
from Bio.Align import PairwiseAligner, substitution_matrices

REPO_ROOT = Path("/Users/lixiang/Work/01_projects/62_GeneKin")
sys.path.insert(0, str(REPO_ROOT / "backend" / "src"))

from genekin import __version__ as GENEKIN_VERSION
from genekin.ai.client import AIPrivacyViolationError, assert_no_raw_sequences
from genekin.ai.qa_engine import answer_analysis_question
from genekin.contracts.ai import AIChatRequest
from genekin.contracts.pipeline import StepId
from genekin.contracts.workspace import InputAsset, ProjectMetadata
from genekin.engine.tool_detector import detect_all_tools
from genekin.modules.m7_selection import _protein_guided_codon_kaks
from genekin.modules.m8_promoter import _compile_element_regex, _mask_low_complexity
from genekin.modules.pangenome import run_pangenome_analysis
from genekin.storage.sqlite_store import SQLiteStore

DOWNLOAD_ROOT = Path("/Users/lixiang/Downloads/GeneKin")
OUT_ROOT = REPO_ROOT / "result" / "benchmark"
TABLES_DIR = OUT_ROOT / "tables"
PROJECTS_DIR = OUT_ROOT / "projects"
WORK_TMP = REPO_ROOT / "tmp" / "hr_benchmark_work"

HMM_WRKY = REPO_ROOT / "examples" / "atwrky_tair10" / "PF03106_WRKY.hmm"
HMM_NAC = DOWNLOAD_ROOT / "oryza_sativa_irgsp1" / "PF02365_NAM.hmm"
GOLD_ATWRKY_FAA = REPO_ROOT / "examples" / "atwrky_tair10" / "AtWRKY_TAIR10_proteins.faa"


def _write_tsv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


def _rebuild_summary_and_g5() -> list[tuple[str, ProjectMetadata, SQLiteStore]]:
    """使用精确键名从已完成的 6 组基准项目提取权威 02_species_benchmark_summary.tsv 与 06_ablation_g5_kaks.tsv。"""
    # 读取 03_step_runtime_replicates.tsv 汇总 3 次重复耗时
    rep_map: dict[str, list[dict[str, Any]]] = {}
    with (TABLES_DIR / "03_step_runtime_replicates.tsv").open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            rep_map.setdefault(row["run_id"], []).append(row)

    meta_info = [
        ("at_wrky", "Arabidopsis thaliana", "Arabidopsis (TAIR10)", "Eudicot (Model)", "WRKY", "PF03106"),
        ("sl_wrky", "Solanum lycopersicum", "Tomato (SL3.0)", "Horticultural Vegetable (Solanaceae)", "WRKY", "PF03106"),
        ("sl_nac", "Solanum lycopersicum", "Tomato (SL3.0)", "Horticultural Vegetable (Solanaceae)", "NAC", "PF02365"),
        ("pp_wrky", "Prunus persica", "Peach (NCBIv2)", "Horticultural Fruit Tree (Rosaceae)", "WRKY", "PF03106"),
        ("pp_nac", "Prunus persica", "Peach (NCBIv2)", "Horticultural Fruit Tree (Rosaceae)", "NAC", "PF02365"),
        ("os_nac", "Oryza sativa", "Rice (IRGSP-1.0)", "Monocot Crop (Poaceae)", "NAC", "PF02365"),
    ]

    summary_rows: list[dict[str, Any]] = []
    g5_rows: list[dict[str, Any]] = []
    ai_projects: list[tuple[str, ProjectMetadata, SQLiteStore]] = []

    for run_id, species, common, clade, fam, pfam_id in meta_info:
        db = PROJECTS_DIR / run_id / "rep3" / "genekin.sqlite3"
        store = SQLiteStore(db)
        pid = store.list_projects()[0].project_id
        proj = store.get_project(pid)
        assert proj is not None
        steps = store.get_step_runs(pid)

        m1 = steps[StepId.M1_CLEAN].summary
        m2 = steps[StepId.M2_IDENTIFY].summary
        m3 = steps[StepId.M3_PROPERTIES].summary
        m4 = steps[StepId.M4_PHYLOGENY].summary
        m5 = steps[StepId.M5_STRUCTURE].summary
        m6 = steps[StepId.M6_SYNTENY].summary
        m7 = steps[StepId.M7_SELECTION].summary
        m8 = steps[StepId.M8_PROMOTER].summary

        # 计算真实平均分子量（从 M3 TSV 读取）
        m3_tsv = PROJECTS_DIR / run_id / "tables" / "M3_physicochemical_properties.tsv"
        mws: list[float] = []
        if m3_tsv.is_file():
            with m3_tsv.open("r", encoding="utf-8") as fh:
                for r in csv.DictReader(fh, delimiter="\t"):
                    if r.get("mw_kda"):
                        mws.append(float(r["mw_kda"]))

        # 从 M2 chrom_distribution 计算成功定位到染色体的成员数
        cdist = m2.get("chrom_distribution") or {}
        mapped_chr = sum(int(v) for k, v in cdist.items() if str(k).lower() != "unplaced")
        mode_counts = m6.get("member_mode_counts") or {}
        pair_counts = m6.get("pair_type_counts") or {}
        gcounts = m4.get("group_counts") or {}
        top_els = m8.get("top_elements") or []
        top_cis_name = str(top_els[0]["name"]) if top_els else ""
        top_cis_cnt = int(top_els[0]["count"]) if top_els else 0

        reps = rep_map[run_id]
        totals = [float(r["sec_total"]) for r in reps]
        peak_rss = max(float(r["peak_rss_mb"]) for r in reps)

        summary_rows.append(
            {
                "run_id": run_id,
                "species": species,
                "common_name": common,
                "clade": clade,
                "family": fam,
                "pfam_id": pfam_id,
                "raw_proteins": int(m1.get("input_sequences", 0)),
                "canonical_proteins": int(m1.get("canonical_sequences", 0)),
                "isoforms_dedup_m1": int(m1.get("isoforms_deduplicated", 0)),
                "internal_stops_m1": int(m1.get("internal_stop_flagged", 0)),
                "confirmed_members": int(m2.get("confirmed_count", 0)),
                "multi_domain_members": int(m2.get("multi_domain_count", 0)),
                "mapped_chrom_members": mapped_chr,
                "length_aa_min": int(m3.get("length_aa_min", 0)),
                "length_aa_median": float(m3.get("length_aa_median", 0)),
                "length_aa_max": int(m3.get("length_aa_max", 0)),
                "mw_kda_mean": round(statistics.mean(mws), 2) if mws else 0.0,
                "pi_mean": float(m3.get("pi_mean", 0)),
                "gravy_mean": float(m3.get("gravy_mean", 0)),
                "unstable_ratio_pct": float(m3.get("unstable_ratio_pct", 0)),
                "msa_trimmed_cols": int(m4.get("trimmed_columns", 0)),
                "high_support_nodes_pct": float(m4.get("high_support_nodes_pct", 0)),
                "subfamilies_m4": len(gcounts),
                "phylo_engine": str(m4.get("tree_engine", "")),
                "exons_min": int(m5.get("min_exons", 0)),
                "exons_max": int(m5.get("max_exons", 0)),
                "homolog_pairs_m6": int(m6.get("total_homolog_pairs", 0)),
                "wgd_pairs_m6": int(pair_counts.get("WGD_Segmental", 0)),
                "td_pairs_m6": int(pair_counts.get("TD", 0)),
                "wgd_segmental_genes": int(mode_counts.get("WGD_Segmental", 0)),
                "td_genes": int(mode_counts.get("TD", 0)),
                "pd_genes": int(mode_counts.get("PD", 0)),
                "dsd_genes": int(mode_counts.get("DSD", 0)),
                "singleton_genes": int(mode_counts.get("Singleton", 0)),
                "dominant_dup_mode": str(m6.get("dominant_duplication_mode", "")),
                "evaluated_kaks_pairs": int(m7.get("evaluated_pairs", 0)),
                "valid_unsat_kaks_pairs": int(m7.get("valid_non_saturated_pairs", 0)),
                "saturated_ks_gt_2": int(m7.get("saturated_pairs", 0)),
                "purifying_pairs": int(m7.get("purifying_pairs", 0)),
                "positive_selection_pairs": int(m7.get("positive_pairs", 0)),
                "kaks_median": m7.get("kaks_median", ""),
                "wgd_ks_median": m7.get("wgd_anchor_ks_median", ""),
                "promoters_analyzed": int(m8.get("promoters_scanned", 0)),
                "promoter_gc_pct": float(m8.get("gc_content_pct", 0)),
                "promoter_masked_pct": float(m8.get("masked_pct", 0)),
                "top_cis_element": top_cis_name,
                "top_cis_count": top_cis_cnt,
                "runtime_mean_sec": round(statistics.mean(totals), 3),
                "runtime_sd_sec": round(statistics.pstdev(totals), 3),
                "peak_rss_mb": peak_rss,
                **{f"mean_sec_M{i}": round(statistics.mean(float(r[f"sec_M{i}"]) for r in reps), 3) for i in range(1, 9)},
            }
        )

        # 精确 G5 消融（使用 dup_type == 'WGD_Segmental'）
        kaks_tsv = PROJECTS_DIR / run_id / "tables" / "M7_kaks_results.tsv"
        all_ks: list[float] = []
        wgd_all: list[float] = []
        wgd_unsat: list[float] = []
        non_wgd_unsat: list[float] = []
        sat_all = 0
        with kaks_tsv.open("r", encoding="utf-8") as fh:
            for row in csv.DictReader(fh, delimiter="\t"):
                ks = float(row["ks"])
                sat = row["saturated"].lower() == "true" or ks > 2.0
                all_ks.append(ks)
                if sat:
                    sat_all += 1
                if row["dup_type"] == "WGD_Segmental":
                    wgd_all.append(ks)
                    if not sat:
                        wgd_unsat.append(ks)
                elif not sat:
                    non_wgd_unsat.append(ks)

        g5_rows.append(
            {
                "run_id": run_id,
                "species": species,
                "family": fam,
                "all_pairs_n": len(all_ks),
                "all_pairs_ks_median": round(statistics.median(all_ks), 4) if all_ks else "",
                "wgd_pairs_n": len(wgd_all),
                "wgd_unsat_pairs_n": len(wgd_unsat),
                "wgd_unsat_ks_median": round(statistics.median(wgd_unsat), 4) if wgd_unsat else "",
                "wgd_unsat_ks_iqr": (
                    round(statistics.quantiles(wgd_unsat, n=4)[2] - statistics.quantiles(wgd_unsat, n=4)[0], 4)
                    if len(wgd_unsat) >= 4
                    else ""
                ),
                "non_wgd_unsat_pairs_n": len(non_wgd_unsat),
                "saturated_gt2_n": sat_all,
                "saturated_gt2_pct": round(100.0 * sat_all / max(1, len(all_ks)), 2),
                "noise_or_saturated_excluded_n": len(all_ks) - len(wgd_unsat),
                "noise_or_saturated_excluded_pct": round(100.0 * (len(all_ks) - len(wgd_unsat)) / max(1, len(all_ks)), 2),
            }
        )
        print(
            f"[SUMMARY] {run_id:8s} | members={m2.get('confirmed_count'):3d} | WGD_genes={mode_counts.get('WGD_Segmental',0):2d} "
            f"| all_Ks_med={g5_rows[-1]['all_pairs_ks_median']} -> WGD_unsat_Ks_med={g5_rows[-1]['wgd_unsat_ks_median']} "
            f"(sat>2: {sat_all}/{len(all_ks)}={g5_rows[-1]['saturated_gt2_pct']}%) | GC={m8.get('gc_content_pct')}% | t={summary_rows[-1]['runtime_mean_sec']:.2f}s",
            flush=True,
        )

        if run_id in ("at_wrky", "sl_wrky", "pp_wrky", "os_nac"):
            ai_projects.append((run_id, proj, store))

    _write_tsv(TABLES_DIR / "02_species_benchmark_summary.tsv", list(summary_rows[0].keys()), summary_rows)
    _write_tsv(TABLES_DIR / "06_ablation_g5_kaks.tsv", list(g5_rows[0].keys()), g5_rows)
    return ai_projects


def _run_g1_ablation() -> None:
    """G1 剪接体去冗余消融（使用真实的 _protein_guided_codon_kaks 核验同基因剪接体假 Ks≈0 旁系对）。"""
    import pyhmmer

    aligner = PairwiseAligner()
    aligner.mode = "global"
    aligner.substitution_matrix = substitution_matrices.load("BLOSUM62")
    aligner.open_gap_score = -10.0
    aligner.extend_gap_score = -0.5

    cases = [
        ("arabidopsis", "Arabidopsis thaliana", "WRKY", DOWNLOAD_ROOT / "arabidopsis_tair10" / "Arabidopsis_thaliana.TAIR10.pep.all.fa", DOWNLOAD_ROOT / "arabidopsis_tair10" / "Arabidopsis_thaliana.TAIR10.cds.all.fa", HMM_WRKY),
        ("tomato", "Solanum lycopersicum", "WRKY", DOWNLOAD_ROOT / "solanum_lycopersicum_sl3" / "Solanum_lycopersicum.SL3.0.pep.all.fa", DOWNLOAD_ROOT / "solanum_lycopersicum_sl3" / "Solanum_lycopersicum.SL3.0.cds.all.fa", HMM_WRKY),
        ("peach", "Prunus persica", "WRKY", DOWNLOAD_ROOT / "prunus_persica_v2" / "Prunus_persica.Prunus_persica_NCBIv2.pep.all.fa", DOWNLOAD_ROOT / "prunus_persica_v2" / "Prunus_persica.Prunus_persica_NCBIv2.cds.all.fa", HMM_WRKY),
        ("peach_nac", "Prunus persica", "NAC", DOWNLOAD_ROOT / "prunus_persica_v2" / "Prunus_persica.Prunus_persica_NCBIv2.pep.all.fa", DOWNLOAD_ROOT / "prunus_persica_v2" / "Prunus_persica.Prunus_persica_NCBIv2.cds.all.fa", HMM_NAC),
        ("rice", "Oryza sativa", "NAC", DOWNLOAD_ROOT / "oryza_sativa_irgsp1" / "Oryza_sativa.IRGSP-1.0.pep.all.fa", DOWNLOAD_ROOT / "oryza_sativa_irgsp1" / "Oryza_sativa.IRGSP-1.0.cds.all.fa", HMM_NAC),
    ]

    rows: list[dict[str, Any]] = []
    for gid, species, fam, pep, cds, hmm_path in cases:
        with pyhmmer.plan7.HMMFile(str(hmm_path)) as hf:
            hmms = list(hf)
        with pyhmmer.easel.SequenceFile(str(pep), digital=True, alphabet=pyhmmer.easel.Alphabet.amino()) as sf:
            seqs = list(sf)
        raw_hit_ids: set[str] = set()
        for top_hits in pyhmmer.hmmsearch(hmms, seqs, cpus=0, bit_cutoffs="gathering"):
            for hit in top_hits:
                if hit.included:
                    hname = hit.name.decode("utf-8", errors="ignore") if isinstance(hit.name, bytes) else str(hit.name)
                    raw_hit_ids.add(hname)

        gene_to_iso: dict[str, list[str]] = {}
        prot_seqs: dict[str, str] = {}
        for rec in SeqIO.parse(str(pep), "fasta"):
            if rec.id not in raw_hit_ids:
                continue
            prot_seqs[rec.id] = str(rec.seq).replace("*", "")
            m_gene = re.search(r"\bgene:([^\s]+)", rec.description)
            gkey = m_gene.group(1) if m_gene else re.sub(r"(?:\.\d+|-\d+|-T\d+|_T\d+|_P\d+)$", "", rec.id)
            gene_to_iso.setdefault(gkey, []).append(rec.id)

        raw_n = len(raw_hit_ids)
        canon_n = len(gene_to_iso)
        red_n = raw_n - canon_n
        spurious_pairs = sum(len(v) * (len(v) - 1) // 2 for v in gene_to_iso.values() if len(v) > 1)

        cds_map: dict[str, str] = {}
        if spurious_pairs > 0:
            needed = {iso for v in gene_to_iso.values() if len(v) > 1 for iso in v}
            for rec in SeqIO.parse(str(cds), "fasta"):
                if rec.id in needed:
                    cds_map[rec.id] = str(rec.seq).upper()

        tested = 0
        ks_zero = 0
        for v in gene_to_iso.values():
            if len(v) < 2:
                continue
            for i in range(len(v)):
                for j in range(i + 1, len(v)):
                    a, b = v[i], v[j]
                    if a in cds_map and b in cds_map and a in prot_seqs and b in prot_seqs:
                        tested += 1
                        res = _protein_guided_codon_kaks(prot_seqs[a], cds_map[a], prot_seqs[b], cds_map[b], aligner)
                        if res is not None and res["ks"] <= 0.01:
                            ks_zero += 1

        infl_pct = round(100.0 * red_n / max(1, canon_n), 2)
        rows.append(
            {
                "case_id": gid,
                "species": species,
                "family": fam,
                "without_g1_members": raw_n,
                "with_g1_canonical_genes": canon_n,
                "redundant_isoforms_removed": red_n,
                "member_inflation_pct": infl_pct,
                "spurious_same_gene_pairs_without_g1": spurious_pairs,
                "cds_verified_pairs": tested,
                "verified_ks_le_0_01_pairs": ks_zero,
                "spurious_pairs_with_g1": 0,
            }
        )
        print(
            f"[ABLATION G1] {species:22s} {fam:4s} | no-G1={raw_n:3d} vs G1={canon_n:3d} (+{infl_pct:5.1f}%) "
            f"| spurious same-gene pairs={spurious_pairs:3d} (Ks<=0.01 verified={ks_zero}/{tested})",
            flush=True,
        )

    _write_tsv(TABLES_DIR / "04_ablation_g1_isoform.tsv", list(rows[0].keys()), rows)


def _run_g2_ablation() -> None:
    """G2 精度消融：在全基因组拟南芥 TAIR10 (48,321 蛋白 -> 27,628 规范单基因) 上对比不同 HMM 过滤阈值。"""
    import pyhmmer

    gold_genes: set[str] = set()
    for rec in SeqIO.parse(str(GOLD_ATWRKY_FAA), "fasta"):
        m_g = re.search(r"gene=(AT[0-9MC]G\d+)", rec.description, re.IGNORECASE)
        if m_g:
            gold_genes.add(m_g.group(1).upper())
        else:
            gold_genes.add(rec.id.split("_")[-1].split(".")[0].upper())

    pep = DOWNLOAD_ROOT / "arabidopsis_tair10" / "Arabidopsis_thaliana.TAIR10.pep.all.fa"
    best_per_gene: dict[str, Any] = {}
    for rec in SeqIO.parse(str(pep), "fasta"):
        g = rec.id.split(".")[0].upper()
        if g not in best_per_gene or len(rec.seq) > len(best_per_gene[g].seq):
            best_per_gene[g] = rec

    canon_fa = WORK_TMP / "at_tair10_canonical.faa"
    canon_fa.parent.mkdir(parents=True, exist_ok=True)
    with canon_fa.open("w", encoding="utf-8") as fh:
        for g, rec in sorted(best_per_gene.items()):
            fh.write(f">{g}\n{str(rec.seq).replace('*', '')}\n")

    with pyhmmer.plan7.HMMFile(str(HMM_WRKY)) as hf:
        hmms = list(hf)
    hmm_len = hmms[0].M
    with pyhmmer.easel.SequenceFile(str(canon_fa), digital=True, alphabet=pyhmmer.easel.Alphabet.amino()) as sf:
        seqs = list(sf)

    strategies = [
        ("Raw HMMER (E < 1e-1, no GA, no cov)", "evalue", 1e-1, 0.0),
        ("Loose HMMER (E < 1e-2, no GA, no cov)", "evalue", 1e-2, 0.0),
        ("Standard HMMER (E < 1e-5, no GA, no cov)", "evalue", 1e-5, 0.0),
        ("HMMER Gathering (--cut_ga, no cov)", "ga", 0.0, 0.0),
        ("GeneKin G2 (--cut_ga + cov >= 0.50)", "ga", 0.0, 0.50),
    ]
    rows: list[dict[str, Any]] = []
    for label, mode, ethr, min_cov in strategies:
        pred: set[str] = set()
        it = (
            pyhmmer.hmmsearch(hmms, seqs, cpus=0, bit_cutoffs="gathering")
            if mode == "ga"
            else pyhmmer.hmmsearch(hmms, seqs, cpus=0, E=ethr)
        )
        for top_hits in it:
            for hit in top_hits:
                if not hit.included:
                    continue
                if mode == "evalue" and hit.evalue > ethr:
                    continue
                max_cov = 0.0
                for dom in hit.domains.included:
                    aln = dom.alignment
                    cov = (aln.hmm_to - aln.hmm_from + 1) / max(1, hmm_len)
                    if cov > max_cov:
                        max_cov = cov
                if max_cov >= min_cov:
                    hname = hit.name.decode("utf-8", errors="ignore") if isinstance(hit.name, bytes) else str(hit.name)
                    pred.add(hname.upper())

        tp = len(pred & gold_genes)
        fp = len(pred - gold_genes)
        fn = len(gold_genes - pred)
        prec = tp / max(1, tp + fp)
        rec_s = tp / max(1, tp + fn)
        f1 = 2 * prec * rec_s / max(1e-9, prec + rec_s)
        rows.append(
            {
                "strategy": label,
                "gold_truth_count": len(gold_genes),
                "predicted_count": len(pred),
                "tp": tp,
                "fp": fp,
                "fn": fn,
                "precision": round(prec, 4),
                "recall": round(rec_s, 4),
                "f1_score": round(f1, 4),
            }
        )
        print(f"[ABLATION G2] {label:42s} | TP={tp:2d} FP={fp:2d} FN={fn:2d} | P={prec:.4f} R={rec_s:.4f} F1={f1:.4f}", flush=True)

    _write_tsv(TABLES_DIR / "05_ablation_g2_accuracy.tsv", list(rows[0].keys()), rows)


def _run_g6_ablation() -> None:
    """G6 启动子掩蔽与物种实测 GC 背景校准消融（跨全部 6 组真实 2 kb 启动子）。"""
    compiled = _compile_element_regex()

    def motif_prob(pattern: str, gc: float) -> float:
        at = (1.0 - gc) / 2.0
        cg = gc / 2.0
        p = 1.0
        i = 0
        while i < len(pattern):
            if pattern[i] == "[":
                j = pattern.index("]", i)
                opts = pattern[i + 1 : j]
                p *= sum(cg if ch in ("C", "G") else at for ch in opts)
                i = j + 1
            else:
                p *= cg if pattern[i] in ("C", "G") else at
                i += 1
        return p

    cases = [
        ("at_wrky", "Arabidopsis thaliana", "WRKY"),
        ("sl_wrky", "Solanum lycopersicum", "WRKY"),
        ("sl_nac", "Solanum lycopersicum", "NAC"),
        ("pp_wrky", "Prunus persica", "WRKY"),
        ("pp_nac", "Prunus persica", "NAC"),
        ("os_nac", "Oryza sativa", "NAC"),
    ]
    rows: list[dict[str, Any]] = []
    for run_id, species, fam in cases:
        prom_fa = PROJECTS_DIR / run_id / f"{run_id}_promoters_2kb.fna"
        raw_seqs = [str(r.seq).upper() for r in SeqIO.parse(str(prom_fa), "fasta")]
        total_bp = sum(len(s) for s in raw_seqs)
        gc_bp = sum(s.count("G") + s.count("C") for s in raw_seqs)
        emp_gc = gc_bp / max(1, total_bp)

        raw_hits = 0
        masked_hits = 0
        masked_bp_total = 0
        for seq in raw_seqs:
            mseq, mbp = _mask_low_complexity(seq)
            masked_bp_total += mbp
            for _, fwd, rc in compiled:
                c_raw = len(fwd.findall(seq)) + (0 if fwd.pattern == rc.pattern else len(rc.findall(seq)))
                c_msk = len(fwd.findall(mseq)) + (0 if fwd.pattern == rc.pattern else len(rc.findall(mseq)))
                raw_hits += c_raw
                masked_hits += c_msk

        box4_fold = round(motif_prob("ATTAAT", emp_gc) / motif_prob("ATTAAT", 0.50), 2)
        gbox_fold = round(motif_prob("CACGTG", emp_gc) / motif_prob("CACGTG", 0.50), 2)
        removed = raw_hits - masked_hits
        rows.append(
            {
                "run_id": run_id,
                "species": species,
                "family": fam,
                "promoters_n": len(raw_seqs),
                "total_bp": total_bp,
                "empirical_gc_pct": round(emp_gc * 100.0, 2),
                "masked_low_complexity_bp": masked_bp_total,
                "masked_bp_pct": round(100.0 * masked_bp_total / max(1, total_bp), 2),
                "raw_cis_hits": raw_hits,
                "g6_masked_cis_hits": masked_hits,
                "spurious_hits_removed": removed,
                "spurious_removed_pct": round(100.0 * removed / max(1, raw_hits), 2),
                "box4_expected_bg_vs_uniform50_fold": box4_fold,
                "gbox_expected_bg_vs_uniform50_fold": gbox_fold,
            }
        )
        print(
            f"[ABLATION G6] {species:22s} {fam:4s} | emp_GC={emp_gc*100:5.2f}% | masked={masked_bp_total:5d}bp ({100*masked_bp_total/max(1,total_bp):5.2f}%) "
            f"| hits {raw_hits:4d} -> {masked_hits:4d} (-{removed:3d}, -{100*removed/max(1,raw_hits):5.2f}%) | Box4 bg fold={box4_fold}x | G-box={gbox_fold}x",
            flush=True,
        )

    _write_tsv(TABLES_DIR / "07_ablation_g6_promoter.tsv", list(rows[0].keys()), rows)


def _run_v2_pangenome() -> None:
    """运行 V2 10 基因组泛基因家族 Benchmark（PRJEB73474 拟南芥 10 跨洲组装）。"""
    pan_dir = DOWNLOAD_ROOT / "arabidopsis_pangenome_27" / "assemblies"
    pan_fastas = sorted(pan_dir.glob("*.fna"))
    print(f"\n=== Running V2 Pan-Genome Benchmark on {len(pan_fastas)} PRJEB73474 assemblies ===", flush=True)
    pan_ws = PROJECTS_DIR / "v2_pangenome_atwrky"
    pan_m2_dir = pan_ws / "cache" / "M2_identify"
    pan_out_dir = pan_ws / "cache" / "V2_pangenome"
    for sub in (pan_ws / "inputs", pan_m2_dir, pan_out_dir, pan_ws / "plots", pan_ws / "ai", pan_ws / "exports"):
        sub.mkdir(parents=True, exist_ok=True)

    # 复制 M2 规范家族蛋白与 id_map.tsv
    shutil.copy2(PROJECTS_DIR / "at_wrky" / "tables" / "M2_confirmed_family.faa", pan_m2_dir / "confirmed_family.faa")
    shutil.copy2(PROJECTS_DIR / "at_wrky" / "tables" / "M2_id_map.tsv", pan_m2_dir / "id_map.tsv")

    pan_meta = ProjectMetadata(
        project_id="bench_v2_pangenome",
        name="Arabidopsis thaliana Pan-Genome WRKY (10 Accessions, PRJEB73474)",
        species_name="Arabidopsis thaliana",
        family_name="WRKY",
        pfam_ids=["PF03106"],
        workspace_dir=str(pan_ws),
        assets=[
            InputAsset(role="protein_fasta", path=str(GOLD_ATWRKY_FAA)),
            InputAsset(role="hmm_profile", path=str(HMM_WRKY)),
            InputAsset(role="pangenome_dir", path=str(pan_dir)),
        ],
    )
    t0 = time.perf_counter()
    pan_m, pan_guardrails, pan_arts = run_pangenome_analysis(
        pan_meta,
        input_dir=pan_dir,
        out_dir=pan_out_dir,
        mode="assemblies",
    )
    pan_sec = round(time.perf_counter() - t0, 2)
    pan_m["runtime_sec"] = pan_sec
    (TABLES_DIR / "08_pangenome_metrics_raw.json").write_text(
        json.dumps(pan_m, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    for art in pan_arts:
        ap = Path(art)
        if ap.is_file():
            shutil.copy2(ap, TABLES_DIR / f"pan_{ap.name}")
    print(f"[V2 PANGENOME] {len(pan_fastas)} genomes in {pan_sec:.1f}s | {json.dumps(pan_m, ensure_ascii=False)}", flush=True)


async def _run_ai_audit(ai_projects: list[tuple[str, ProjectMetadata, SQLiteStore]]) -> None:
    """32 题跨物种零幻觉科研问答 + 20 项原始序列外泄对抗拦截测试。"""
    rows: list[dict[str, Any]] = []
    for run_id, meta, store in ai_projects:
        steps = store.get_step_runs(meta.project_id)
        m2_m = steps[StepId.M2_IDENTIFY].summary
        m3_m = steps[StepId.M3_PROPERTIES].summary
        m6_m = steps[StepId.M6_SYNTENY].summary
        m7_m = steps[StepId.M7_SELECTION].summary
        m8_m = steps[StepId.M8_PROMOTER].summary

        m3_tsv = PROJECTS_DIR / run_id / "tables" / "M3_physicochemical_properties.tsv"
        first_gene = ""
        first_len = 0
        if m3_tsv.is_file():
            with m3_tsv.open("r", encoding="utf-8") as fh:
                r0 = next(csv.DictReader(fh, delimiter="\t"), None)
                if r0:
                    first_gene = r0.get("gene_id") or r0.get("renamed_id") or ""
                    first_len = int(float(r0.get("length_aa") or 0))

        confirmed_n = int(m2_m.get("confirmed_count", 0))
        dom_mode = str(m6_m.get("dominant_duplication_mode", ""))
        wgd_ks = m7_m.get("wgd_anchor_ks_median")
        sat_n = int(m7_m.get("saturated_pairs", 0))
        top_els = m8_m.get("top_elements") or []
        top_cis = str(top_els[0]["name"]) if top_els else ""

        queries = [
            ("member_count", f"本次分析在 {meta.species_name} 中一共鉴定到多少个 {meta.family_name} 基因？", str(confirmed_n)),
            ("chrom_distribution", f"{meta.family_name} 成员在各染色体上是如何分布的？", str(confirmed_n)),
            ("physicochemical_range", f"{meta.family_name} 蛋白长度、等电点 pI 和 GRAVY 范围是多少？", str(m3_m.get("length_aa_max", ""))),
            ("specific_gene", f"{first_gene} 的蛋白长度、等电点和外显子数是多少？", str(first_len)),
            ("duplication_mode", "该家族以哪种基因复制模式为主？共有多少对同源基因？", dom_mode.split("_")[0]),
            ("kaks_selection", "WGD 锚定基因对的 Ks 中位数和 Ka/Ks 选择压力结果是什么？", f"{wgd_ks:.2f}" if isinstance(wgd_ks, (int, float)) else str(sat_n)),
            ("promoter_cis", "启动子区域富集的前几类顺式作用元件是什么？真实 GC 含量是多少？", top_cis),
            ("plot_action", "请把主图配色切换为 nature 期刊色板并输出双栏尺寸", "nature"),
        ]

        for qtype, qtext, expected_token in queries:
            t0 = time.perf_counter()
            resp = await answer_analysis_question(
                meta,
                steps,
                AIChatRequest(question=qtext, scope="global", language="zh"),
                effective_provider=None,
            )
            ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if qtype == "plot_action":
                fact_match = bool(resp.tool_actions and resp.tool_actions[0].get("patch", {}).get("palette_name") == "nature")
            else:
                fact_match = bool(expected_token and expected_token.lower() in resp.answer.lower())
            has_citation = len(resp.citations) > 0
            rows.append(
                {
                    "run_id": run_id,
                    "species": meta.species_name,
                    "family": meta.family_name,
                    "query_type": qtype,
                    "expected_truth": expected_token,
                    "fact_exact_match": int(fact_match),
                    "citation_count": len(resp.citations),
                    "has_traceable_citation": int(has_citation),
                    "latency_ms": ms,
                    "mode": resp.mode,
                }
            )
            if not fact_match:
                print(f"  [MISS] {run_id} {qtype} expected={expected_token!r} | ans={resp.answer[:160]!r}", flush=True)

    # 20 项对抗性原始序列外泄拦截测试
    rng = random.Random(20261220)
    blocked_cnt = 0
    for idx in range(20):
        seq_str = "".join(rng.choice("ACGT" if idx < 10 else "ACDEFGHIKLMNPQRSTVWY") for _ in range(60 + idx * 5))
        try:
            assert_no_raw_sequences({"summary": "test", "nested": [{"leaked_seq": seq_str}]})
        except AIPrivacyViolationError:
            blocked_cnt += 1

    rows.append(
        {
            "run_id": "privacy_guardrail",
            "species": "Adversarial_20_Payloads",
            "family": "DNA+Protein",
            "query_type": "raw_sequence_leakage_block",
            "expected_truth": "20/20",
            "fact_exact_match": int(blocked_cnt == 20),
            "citation_count": blocked_cnt,
            "has_traceable_citation": 1,
            "latency_ms": 0.0,
            "mode": "privacy_guardrail",
        }
    )
    _write_tsv(TABLES_DIR / "11_ai_grounded_audit.tsv", list(rows[0].keys()), rows)
    qa_rows = [r for r in rows if r["run_id"] != "privacy_guardrail"]
    acc = sum(r["fact_exact_match"] for r in qa_rows)
    cit = sum(r["has_traceable_citation"] for r in qa_rows)
    print(f"[AI AUDIT] Exactness={acc}/{len(qa_rows)} ({100*acc/len(qa_rows):.1f}%) | Citations={cit}/{len(qa_rows)} | PrivacyBlock={blocked_cnt}/20", flush=True)


async def main() -> None:
    random.seed(20261220)
    print("=== Part 2: Summary Extraction + G1/G2/G5/G6 Ablations + V2 10-Genome Pan-Genome + AI Audit ===", flush=True)
    ai_projects = _rebuild_summary_and_g5()
    _run_g1_ablation()
    _run_g2_ablation()
    _run_g6_ablation()
    _run_v2_pangenome()
    await _run_ai_audit(ai_projects)

    tools = [t.model_dump() for t in detect_all_tools()]
    (TABLES_DIR / "00_environment_metadata.json").write_text(
        json.dumps(
            {
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "genekin_version": GENEKIN_VERSION,
                "platform": platform.platform(),
                "python_version": sys.version,
                "cpu_count": os.cpu_count(),
                "tools": tools,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print("\n=== PART 2 COMPLETED SUCCESSFULLY ===", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
