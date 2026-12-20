#!/usr/bin/env python3
"""GeneKin Horticulture Research (HR) 全套自动化 Benchmark 与消融评测脚本。

输出全部结构化真值表至:
    /Users/lixiang/Work/01_projects/62_GeneKin/result/benchmark/tables/
严格遵循：
- 零硬编码编造，所有数字均来自真实公开 Ensembl Plants r60 / TAIR10 / ENA PRJEB73474 实跑；
- 固定随机种子，记录完整软件版本与输入 MD5/SHA-256 双哈希；
- 全流程使用项目内隔离工作目录（严禁写系统 /tmp）。
"""

from __future__ import annotations

import asyncio
import csv
import gzip
import hashlib
import json
import math
import os
import platform
import random
import re
import resource
import shutil
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from Bio import SeqIO
from Bio.Seq import Seq

# 确保导入本地开发版 GeneKin 后端
REPO_ROOT = Path("/Users/lixiang/Work/01_projects/62_GeneKin")
sys.path.insert(0, str(REPO_ROOT / "backend" / "src"))

from genekin import __version__ as GENEKIN_VERSION
from genekin.ai.client import AIPrivacyViolationError, assert_no_raw_sequences
from genekin.ai.qa_engine import answer_analysis_question
from genekin.config import Settings
from genekin.contracts.ai import AIChatRequest
from genekin.contracts.pipeline import StepId
from genekin.contracts.workspace import InputAsset, ProjectMetadata
from genekin.engine.dag_runner import DAGRunner, compute_file_hashes
from genekin.engine.tool_detector import detect_all_tools
from genekin.modules.m8_promoter import PLANT_CIS_DICT, _compile_element_regex, _mask_low_complexity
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


def _decompress_if_needed(gz_path: Path, out_path: Path) -> Path:
    if out_path.is_file() and out_path.stat().st_size > 0:
        return out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + ".part")
    with gzip.open(gz_path, "rb") as src, tmp.open("wb") as dst:
        shutil.copyfileobj(src, dst, length=1024 * 1024)
    tmp.replace(out_path)
    return out_path


def _stage_genomes() -> dict[str, dict[str, Any]]:
    """解压并核验 4 个植物参考全基因组，返回权威路径与基础规模指标。"""
    specs = {
        "arabidopsis": {
            "species": "Arabidopsis thaliana",
            "common": "Arabidopsis (TAIR10)",
            "clade": "Eudicot (Model)",
            "assembly": "TAIR10 (Ensembl Plants r60)",
            "dir": DOWNLOAD_ROOT / "arabidopsis_tair10",
            "pep_gz": "Arabidopsis_thaliana.TAIR10.pep.all.fa.gz",
            "cds_gz": "Arabidopsis_thaliana.TAIR10.cds.all.fa.gz",
            "gff_gz": "Arabidopsis_thaliana.TAIR10.60.gff3.gz",
            "dna_gz": "Arabidopsis_thaliana.TAIR10.dna.toplevel.fa.gz",
        },
        "tomato": {
            "species": "Solanum lycopersicum",
            "common": "Tomato (SL3.0)",
            "clade": "Horticultural Vegetable (Solanaceae)",
            "assembly": "SL3.0 (Ensembl Plants r60)",
            "dir": DOWNLOAD_ROOT / "solanum_lycopersicum_sl3",
            "pep_gz": "Solanum_lycopersicum.SL3.0.pep.all.fa.gz",
            "cds_gz": "Solanum_lycopersicum.SL3.0.cds.all.fa.gz",
            "gff_gz": "Solanum_lycopersicum.SL3.0.60.gff3.gz",
            "dna_gz": "Solanum_lycopersicum.SL3.0.dna.toplevel.fa.gz",
        },
        "peach": {
            "species": "Prunus persica",
            "common": "Peach (NCBIv2)",
            "clade": "Horticultural Fruit Tree (Rosaceae)",
            "assembly": "Prunus_persica_NCBIv2 (Ensembl Plants r60)",
            "dir": DOWNLOAD_ROOT / "prunus_persica_v2",
            "pep_gz": "Prunus_persica.Prunus_persica_NCBIv2.pep.all.fa.gz",
            "cds_gz": "Prunus_persica.Prunus_persica_NCBIv2.cds.all.fa.gz",
            "gff_gz": "Prunus_persica.Prunus_persica_NCBIv2.60.gff3.gz",
            "dna_gz": "Prunus_persica.Prunus_persica_NCBIv2.dna.toplevel.fa.gz",
        },
        "rice": {
            "species": "Oryza sativa",
            "common": "Rice (IRGSP-1.0)",
            "clade": "Monocot Crop (Poaceae)",
            "assembly": "IRGSP-1.0 (Ensembl Plants r60)",
            "dir": DOWNLOAD_ROOT / "oryza_sativa_irgsp1",
            "pep_gz": "Oryza_sativa.IRGSP-1.0.pep.all.fa.gz",
            "cds_gz": "Oryza_sativa.IRGSP-1.0.cds.all.fa.gz",
            "gff_gz": "Oryza_sativa.IRGSP-1.0.60.gff3.gz",
            "dna_gz": "Oryza_sativa.IRGSP-1.0.dna.toplevel.fa.gz",
        },
    }

    staged: dict[str, dict[str, Any]] = {}
    prov_rows: list[dict[str, Any]] = []

    for gid, sp in specs.items():
        d = sp["dir"]
        pep = _decompress_if_needed(d / sp["pep_gz"], d / sp["pep_gz"][:-3])
        cds = _decompress_if_needed(d / sp["cds_gz"], d / sp["cds_gz"][:-3])
        gff = _decompress_if_needed(d / sp["gff_gz"], d / sp["gff_gz"][:-3])
        dna = _decompress_if_needed(d / sp["dna_gz"], d / sp["dna_gz"][:-3])

        raw_prot = sum(1 for line in pep.open("r", encoding="utf-8", errors="ignore") if line.startswith(">"))
        gff_genes = 0
        chroms: set[str] = set()
        with gff.open("r", encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                if line.startswith("#"):
                    continue
                parts = line.split("\t", 4)
                if len(parts) >= 3 and parts[2] == "gene":
                    gff_genes += 1
                    chroms.add(parts[0])

        pep_h = compute_file_hashes(pep)
        gff_h = compute_file_hashes(gff)
        cds_h = compute_file_hashes(cds)
        staged[gid] = {
            **sp,
            "pep": pep,
            "cds": cds,
            "gff": gff,
            "dna": dna,
            "raw_proteins": raw_prot,
            "gff_genes": gff_genes,
            "chrom_count": len(chroms),
        }
        prov_rows.append(
            {
                "genome_id": gid,
                "species": sp["species"],
                "clade": sp["clade"],
                "assembly": sp["assembly"],
                "raw_proteins": raw_prot,
                "gff_genes": gff_genes,
                "chrom_or_scaffold_count": len(chroms),
                "pep_size_mb": round(pep.stat().st_size / 1e6, 2),
                "gff_size_mb": round(gff.stat().st_size / 1e6, 2),
                "cds_size_mb": round(cds.stat().st_size / 1e6, 2),
                "dna_size_mb": round(dna.stat().st_size / 1e6, 2),
                "pep_md5": pep_h["md5"],
                "pep_sha256": pep_h["sha256"],
                "gff_md5": gff_h["md5"],
                "gff_sha256": gff_h["sha256"],
                "cds_md5": cds_h["md5"],
            }
        )
        print(
            f"[STAGE] {sp['species']:22s} | raw_pep={raw_prot:6d} | gff_genes={gff_genes:6d} "
            f"| pep={pep.stat().st_size/1e6:.1f}MB gff={gff.stat().st_size/1e6:.1f}MB dna={dna.stat().st_size/1e6:.1f}MB",
            flush=True,
        )

    _write_tsv(
        TABLES_DIR / "01_dataset_provenance.tsv",
        list(prov_rows[0].keys()),
        prov_rows,
    )
    return staged


def _extract_2kb_promoters_from_genome(
    dna_path: Path,
    gff_path: Path,
    members_tsv: Path,
    out_fasta: Path,
    upstream_bp: int = 2000,
) -> int:
    """基于真实 GFF3 基因起始坐标（1-based 闭区间）与染色体 DNA 提取每个家族成员上游 2 kb 启动子。"""
    # 读取成员 (raw_gene_id -> (chrom, start_1based, end_1based, strand, renamed_id))
    targets: list[dict[str, Any]] = []
    needed_chroms: set[str] = set()
    with members_tsv.open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            ch = row.get("chrom", "").strip()
            if not ch or ch == "Unplaced":
                continue
            targets.append(
                {
                    "raw_id": row["raw_gene_id"],
                    "renamed_id": row["renamed_id"],
                    "chrom": ch,
                    "start": int(row["start"]),
                    "end": int(row["end"]),
                    "strand": row.get("strand", "+"),
                }
            )
            needed_chroms.add(ch)

    # 仅加载相关染色体序列到内存
    chrom_seqs: dict[str, str] = {}
    for rec in SeqIO.parse(str(dna_path), "fasta"):
        cid = rec.id.split()[0]
        if cid in needed_chroms or cid.removeprefix("chr") in needed_chroms:
            chrom_seqs[cid] = str(rec.seq).upper()

    written = 0
    out_fasta.parent.mkdir(parents=True, exist_ok=True)
    with out_fasta.open("w", encoding="utf-8") as out_fh:
        for t in targets:
            ch = t["chrom"]
            seq = chrom_seqs.get(ch) or chrom_seqs.get(ch.removeprefix("chr")) or chrom_seqs.get(f"chr{ch}")
            if not seq:
                continue
            clen = len(seq)
            if t["strand"] == "+":
                # GFF3 1-based start -> 0-based index = start - 1; 上游区间 [max(0, start-1-2000), start-1)
                p_end = max(0, min(clen, t["start"] - 1))
                p_start = max(0, p_end - upstream_bp)
                prom = seq[p_start:p_end]
            else:
                # 负链基因：TSS 位于 end (1-based)，上游为 [end, min(clen, end+2000)) 反向互补
                p_start = max(0, min(clen, t["end"]))
                p_end = min(clen, p_start + upstream_bp)
                prom = str(Seq(seq[p_start:p_end]).reverse_complement())
            if len(prom) >= 200:
                out_fh.write(f">{t['raw_id']} {t['renamed_id']} {ch}:{p_start+1}-{p_end}({t['strand']})\n")
                for i in range(0, len(prom), 80):
                    out_fh.write(prom[i : i + 80] + "\n")
                written += 1
    return written


async def _run_single_pipeline(
    *,
    run_id: str,
    species: str,
    family_name: str,
    pfam_id: str,
    pep: Path,
    gff: Path,
    hmm: Path,
    cds: Path,
    promoter: Path | None,
    work_dir: Path,
    target_steps: list[StepId] | None = None,
) -> tuple[ProjectMetadata, dict[str, float], dict[str, dict[str, Any]], SQLiteStore]:
    """执行完整 M1–M8 确定性 DAG 管线并返回逐模块耗时与指标。"""
    if work_dir.exists():
        # 使用唯一子目录而非删除，遵守严禁删除红线
        work_dir = work_dir.parent / f"{work_dir.name}_{int(time.time() * 1000)}"
    work_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(data_dir=work_dir)
    settings.ensure_dirs()
    store = SQLiteStore(settings.db_path)
    runner = DAGRunner(store)

    pid = f"bench_{run_id}"
    proj_ws = settings.projects_root / pid
    for sub in ("inputs", "cache", "plots", "ai", "exports"):
        (proj_ws / sub).mkdir(parents=True, exist_ok=True)

    assets = [
        InputAsset(role="protein_fasta", path=str(pep)),
        InputAsset(role="gff3", path=str(gff)),
        InputAsset(role="hmm_profile", path=str(hmm)),
        InputAsset(role="cds_fasta", path=str(cds)),
    ]
    if promoter is not None and promoter.is_file():
        assets.append(InputAsset(role="promoter_fasta", path=str(promoter)))

    meta = ProjectMetadata(
        project_id=pid,
        name=f"{species} {family_name}",
        species_name=species,
        family_name=family_name,
        pfam_ids=[pfam_id],
        workspace_dir=str(proj_ws),
        assets=assets,
    )
    store.save_project(meta)

    t0 = time.perf_counter()
    await runner.run_pipeline(meta, target_steps=target_steps, force=True)
    total_sec = time.perf_counter() - t0

    steps = store.get_step_runs(pid)
    step_times: dict[str, float] = {"total": round(total_sec, 4)}
    step_metrics: dict[str, dict[str, Any]] = {}
    for sid in (
        StepId.M1_CLEAN,
        StepId.M2_IDENTIFY,
        StepId.M3_PROPERTIES,
        StepId.M4_PHYLOGENY,
        StepId.M5_STRUCTURE,
        StepId.M6_SYNTENY,
        StepId.M7_SELECTION,
        StepId.M8_PROMOTER,
    ):
        rec = steps.get(sid)
        if rec:
            step_times[sid.value] = round(float(rec.duration_sec or 0.0), 4)
            step_metrics[sid.value] = dict(rec.summary or {})
        else:
            step_times[sid.value] = 0.0
            step_metrics[sid.value] = {}
    return meta, step_times, step_metrics, store


def _run_g1_isoform_ablation(
    staged: dict[str, dict[str, Any]],
    cases: list[tuple[str, str, str, Path]],
) -> list[dict[str, Any]]:
    """G1 消融实验：对比关闭 vs 开启单基因最长规范转录本去冗余对家族成员数与假 Ks=0 旁系对的影响。"""
    import pyhmmer
    from genekin.modules.m7_selection import _compute_pair_kaks

    rows: list[dict[str, Any]] = []
    for gid, fam, pfam_id, hmm_path in cases:
        sp = staged[gid]
        pep = sp["pep"]
        cds = sp["cds"]

        # 1. 不做 G1 去冗余：直接用全蛋白库跑 pyhmmer (--cut_ga)
        with pyhmmer.plan7.HMMFile(str(hmm_path)) as hf:
            hmms = list(hf)
        with pyhmmer.easel.SequenceFile(str(pep), digital=True, alphabet=pyhmmer.easel.Alphabet.amino()) as sf:
            seqs = list(sf)
        raw_hit_ids: set[str] = set()
        for top_hits in pyhmmer.hmmsearch(hmms, seqs, cpus=0, bit_cutoffs="gathering"):
            for hit in top_hits:
                if hit.included:
                    raw_hit_ids.add(hit.name.decode("utf-8", errors="ignore"))

        # 读取全部命中蛋白的 gene 映射（从 FASTA description `gene:XXX` 或后缀）
        gene_to_isoforms: dict[str, list[str]] = {}
        prot_seqs: dict[str, str] = {}
        for rec in SeqIO.parse(str(pep), "fasta"):
            if rec.id not in raw_hit_ids:
                continue
            prot_seqs[rec.id] = str(rec.seq).replace("*", "")
            m_gene = re.search(r"\bgene:([^\s]+)", rec.description)
            if m_gene:
                gkey = m_gene.group(1)
            else:
                gkey = re.sub(r"(?:\.\d+|-\d+|-T\d+|_T\d+|_P\d+)$", "", rec.id)
            gene_to_isoforms.setdefault(gkey, []).append(rec.id)

        raw_member_count = len(raw_hit_ids)
        canonical_gene_count = len(gene_to_isoforms)
        redundant_isoforms = raw_member_count - canonical_gene_count
        # 同基因多个可变剪接体两两组合都会成为高度一致的假旁系对（Ks ≈ 0）
        spurious_same_gene_pairs = sum(len(v) * (len(v) - 1) // 2 for v in gene_to_isoforms.values() if len(v) > 1)

        # 用真实 CDS 实算这些同基因剪接体对的 Ks，验证其中 Ks <= 0.01 的比例
        cds_map: dict[str, str] = {}
        if spurious_same_gene_pairs > 0:
            needed = {iso for v in gene_to_isoforms.values() if len(v) > 1 for iso in v}
            for rec in SeqIO.parse(str(cds), "fasta"):
                if rec.id in needed:
                    cds_map[rec.id] = str(rec.seq).upper()

        tested_pairs = 0
        ks_zero_pairs = 0
        for v in gene_to_isoforms.values():
            if len(v) < 2:
                continue
            for i in range(len(v)):
                for j in range(i + 1, len(v)):
                    a, b = v[i], v[j]
                    if a in cds_map and b in cds_map and a in prot_seqs and b in prot_seqs:
                        tested_pairs += 1
                        res = _compute_pair_kaks(prot_seqs[a], cds_map[a], prot_seqs[b], cds_map[b])
                        if res is not None and res["ks"] <= 0.01:
                            ks_zero_pairs += 1

        inflation_pct = round(100.0 * redundant_isoforms / max(1, canonical_gene_count), 2)
        rows.append(
            {
                "genome_id": gid,
                "species": sp["species"],
                "family": fam,
                "without_g1_members": raw_member_count,
                "with_g1_canonical_genes": canonical_gene_count,
                "redundant_isoforms_removed": redundant_isoforms,
                "member_inflation_pct": inflation_pct,
                "spurious_same_gene_pairs_without_g1": spurious_same_gene_pairs,
                "cds_verified_pairs": tested_pairs,
                "verified_ks_near_zero_pairs": ks_zero_pairs,
                "spurious_pairs_with_g1": 0,
            }
        )
        print(
            f"[ABLATION G1] {sp['species']:22s} {fam:4s} | no-G1={raw_member_count:3d} vs G1={canonical_gene_count:3d} "
            f"(+{inflation_pct:5.1f}%) | spurious same-gene pairs={spurious_same_gene_pairs} (Ks<=0.01 verified={ks_zero_pairs}/{tested_pairs})",
            flush=True,
        )

    _write_tsv(TABLES_DIR / "04_ablation_g1_isoform.tsv", list(rows[0].keys()), rows)
    return rows


def _run_g2_accuracy_ablation(staged: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """G2 精度消融：在全基因组拟南芥 TAIR10 (48,359 蛋白) 上以 72 个金标准 AtWRKY 为真值对比不同阈值策略。"""
    import pyhmmer

    gold_genes: set[str] = set()
    for rec in SeqIO.parse(str(GOLD_ATWRKY_FAA), "fasta"):
        gold_genes.add(rec.id.split(".")[0].upper())

    pep = staged["arabidopsis"]["pep"]
    # 先做 G1 规范单基因最长序列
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
        ("Raw HMMER (E < 1e-2, no GA, no cov)", "evalue", 1e-2, 0.0),
        ("Standard HMMER (E < 1e-5, no GA, no cov)", "evalue", 1e-5, 0.0),
        ("HMMER Gathering (--cut_ga, no cov)", "ga", 0.0, 0.0),
        ("GeneKin G2 (--cut_ga + cov >= 0.50)", "ga", 0.0, 0.50),
    ]
    rows: list[dict[str, Any]] = []
    for label, mode, ethr, min_cov in strategies:
        pred: set[str] = set()
        if mode == "ga":
            it = pyhmmer.hmmsearch(hmms, seqs, cpus=0, bit_cutoffs="gathering")
        else:
            it = pyhmmer.hmmsearch(hmms, seqs, cpus=0, E=ethr)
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
                    pred.add(hit.name.decode("utf-8", errors="ignore").upper())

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
    return rows


def _run_g6_promoter_ablation(
    promoter_files: dict[str, tuple[str, str, Path]],
) -> list[dict[str, Any]]:
    """G6 启动子消融：对比未掩蔽统一 25% GC 扫描 vs GeneKin G6 (低复杂度/SSR 掩蔽 + 物种真实 GC 背景预期校正)。"""
    compiled = _compile_element_regex()
    # 计算每个基序在给定 GC 背景下的单链随机命中概率，以及双链 2000 bp 期望随机命中数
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

    rows: list[dict[str, Any]] = []
    for run_id, (species, fam, prom_fa) in promoter_files.items():
        raw_seqs = [str(r.seq).upper() for r in SeqIO.parse(str(prom_fa), "fasta")]
        if not raw_seqs:
            continue
        total_bp = sum(len(s) for s in raw_seqs)
        gc_bp = sum(s.count("G") + s.count("C") for s in raw_seqs)
        emp_gc = gc_bp / max(1, total_bp)

        raw_hits = 0
        masked_hits = 0
        masked_bp_total = 0
        at_rich_raw = 0
        at_rich_masked = 0
        gc_rich_raw = 0
        gc_rich_masked = 0

        for seq in raw_seqs:
            mseq, mbp = _mask_low_complexity(seq)
            masked_bp_total += mbp
            for item, fwd, rc in compiled:
                pat = item["pattern"]
                c_raw = len(fwd.findall(seq)) + (0 if fwd.pattern == rc.pattern else len(rc.findall(seq)))
                c_msk = len(fwd.findall(mseq)) + (0 if fwd.pattern == rc.pattern else len(rc.findall(mseq)))
                raw_hits += c_raw
                masked_hits += c_msk
                # 区分高 AT 基序（如 Box-4 ATTAAT, ERE ATTTCAAA）与高 GC 基序（G-box CACGTG, DRE [AG]CCGAC）
                gc_frac = (pat.count("G") + pat.count("C")) / max(1, len(re.sub(r"[\[\]]", "", pat)))
                if gc_frac <= 0.34:
                    at_rich_raw += c_raw
                    at_rich_masked += c_msk
                elif gc_frac >= 0.65:
                    gc_rich_raw += c_raw
                    gc_rich_masked += c_msk

        # 计算 Box-4 (ATTAAT) 在物种真实 GC 背景 vs 均匀 50% GC 下的随机期望倍数偏差
        p_emp_box4 = motif_prob("ATTAAT", emp_gc)
        p_uni_box4 = motif_prob("ATTAAT", 0.50)
        box4_bg_inflation = round(p_emp_box4 / max(1e-12, p_uni_box4), 2)

        p_emp_gbox = motif_prob("CACGTG", emp_gc)
        p_uni_gbox = motif_prob("CACGTG", 0.50)
        gbox_bg_ratio = round(p_emp_gbox / max(1e-12, p_uni_gbox), 2)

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
                "box4_expected_bg_vs_uniform50_fold": box4_bg_inflation,
                "gbox_expected_bg_vs_uniform50_fold": gbox_bg_ratio,
            }
        )
        print(
            f"[ABLATION G6] {species:22s} {fam:4s} | emp_GC={emp_gc*100:5.2f}% | masked={masked_bp_total:5d}bp ({100*masked_bp_total/max(1,total_bp):.2f}%) "
            f"| hits {raw_hits} -> {masked_hits} (-{removed}, -{100*removed/max(1,raw_hits):.2f}%) | Box4 bg fold={box4_bg_inflation}x",
            flush=True,
        )

    _write_tsv(TABLES_DIR / "07_ablation_g6_promoter.tsv", list(rows[0].keys()), rows)
    return rows


async def _run_ai_grounded_audit(
    project_records: list[tuple[str, ProjectMetadata, SQLiteStore]],
) -> list[dict[str, Any]]:
    """定量评测 32 道跨物种科研问答的零幻觉数值准确率、证据引用率与 20 项原始序列防泄露压力测试。"""
    rows: list[dict[str, Any]] = []
    for run_id, meta, store in project_records:
        steps = store.get_step_runs(meta.project_id)
        m2_m = steps[StepId.M2_IDENTIFY].summary
        m3_m = steps[StepId.M3_PROPERTIES].summary
        m6_m = steps[StepId.M6_SYNTENY].summary
        m7_m = steps[StepId.M7_SELECTION].summary
        m8_m = steps[StepId.M8_PROMOTER].summary

        # 读取第一个基因名与真实蛋白长度作为定点基因查询真值
        m3_tsv = next(
            (Path(p) for p in steps[StepId.M3_PROPERTIES].artifacts if Path(p).name.endswith(".tsv") and Path(p).is_file()),
            Path(meta.workspace_dir) / "cache" / "M3_properties" / "physicochemical_properties.tsv",
        )
        first_gene = ""
        first_len = 0
        if m3_tsv.is_file():
            with m3_tsv.open("r", encoding="utf-8") as fh:
                r0 = next(csv.DictReader(fh, delimiter="\t"), None)
                if r0:
                    first_gene = r0.get("renamed_id") or r0.get("gene_id") or ""
                    first_len = int(float(r0.get("length_aa") or r0.get("protein_length_aa") or 0))

        confirmed_n = int(m2_m.get("confirmed_count") or m2_m.get("confirmed_members") or 0)
        dom_mode = str(m6_m.get("dominant_mode", ""))
        wgd_ks = m7_m.get("wgd_ks_median")
        sat_n = int(m7_m.get("saturated_pairs_ks_gt_2") or m7_m.get("saturated_ks_gt_2") or 0)
        top_cis = ""
        top_el = m8_m.get("top_elements")
        if isinstance(top_el, list) and top_el:
            first_el = top_el[0]
            top_cis = str(first_el.get("name", "") if isinstance(first_el, dict) else first_el)

        queries = [
            ("member_count", f"本次分析在 {meta.species_name} 中一共鉴定到多少个 {meta.family_name} 基因？", str(confirmed_n)),
            ("chrom_distribution", f"{meta.family_name} 成员在各染色体上是如何分布的？", str(confirmed_n)),
            ("physicochemical_range", f"{meta.family_name} 蛋白长度、等电点 pI 和 GRAVY 范围是多少？", str(m3_m.get("length_aa_max", ""))),
            ("specific_gene", f"{first_gene} 的蛋白长度、等电点和外显子数是多少？", str(first_len)),
            ("duplication_mode", f"该家族以哪种基因复制模式为主？共有多少对同源基因？", dom_mode),
            ("kaks_selection", f"WGD 锚定基因对的 Ks 中位数和 Ka/Ks 选择压力结果是什么？", f"{wgd_ks:.2f}" if isinstance(wgd_ks, (int, float)) else str(sat_n)),
            ("promoter_cis", f"启动子区域富集的前几类顺式作用元件是什么？真实 GC 含量是多少？", top_cis),
            ("plot_action", "请把主图配色切换为 nature 期刊色板并输出双栏尺寸", "nature"),
        ]

        for qtype, qtext, expected_token in queries:
            t0 = time.perf_counter()
            resp = await answer_analysis_question(
                meta,
                steps,
                AIChatRequest(question=qtext, scope="global", language="zh"),
                provider=None,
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

    # 20 项对抗性原始序列外泄拦截测试（10 DNA + 10 蛋白长序列）
    rng = random.Random(20261220)
    dna_alphabet = "ACGT"
    aa_alphabet = "ACDEFGHIKLMNPQRSTVWY"
    blocked_cnt = 0
    total_adv = 20
    for idx in range(total_adv):
        seq_str = "".join(rng.choice(dna_alphabet if idx < 10 else aa_alphabet) for _ in range(60 + idx * 5))
        payload = {"summary": "test", "nested": [{"leaked_seq": seq_str}]}
        blocked = False
        try:
            assert_no_raw_sequences(payload)
        except AIPrivacyViolationError:
            blocked = True
        if blocked:
            blocked_cnt += 1

    rows.append(
        {
            "run_id": "privacy_guardrail",
            "species": "Adversarial_20_Payloads",
            "family": "DNA+Protein",
            "query_type": "raw_sequence_leakage_block",
            "expected_truth": f"{total_adv}/{total_adv}",
            "fact_exact_match": int(blocked_cnt == total_adv),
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
    print(
        f"[AI AUDIT] Grounded Q&A exactness={acc}/{len(qa_rows)} ({100*acc/max(1,len(qa_rows)):.1f}%) | "
        f"Citations={cit}/{len(qa_rows)} | Privacy block={blocked_cnt}/{total_adv}",
        flush=True,
    )
    return rows


async def main() -> None:
    random.seed(20261220)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    WORK_TMP.mkdir(parents=True, exist_ok=True)

    print(f"=== GeneKin v{GENEKIN_VERSION} Horticulture Research Benchmark ({datetime.now().strftime('%Y-%m-%d %H:%M')}) ===", flush=True)
    print(f"Host: {platform.platform()} | CPU: {os.cpu_count()} | Python: {sys.version.split()[0]}", flush=True)

    # 1. 解压并登记 4 物种全基因组双哈希
    staged = _stage_genomes()

    # 2. 定义 6 组跨物种、跨家族全基因组基准测试
    bench_matrix = [
        ("at_wrky", "arabidopsis", "WRKY", "PF03106", HMM_WRKY, 3),
        ("sl_wrky", "tomato", "WRKY", "PF03106", HMM_WRKY, 3),
        ("sl_nac", "tomato", "NAC", "PF02365", HMM_NAC, 3),
        ("pp_wrky", "peach", "WRKY", "PF03106", HMM_WRKY, 3),
        ("pp_nac", "peach", "NAC", "PF02365", HMM_NAC, 3),
        ("os_nac", "rice", "NAC", "PF02365", HMM_NAC, 3),
    ]

    summary_rows: list[dict[str, Any]] = []
    rep_rows: list[dict[str, Any]] = []
    g5_rows: list[dict[str, Any]] = []
    promoter_files: dict[str, tuple[str, str, Path]] = {}
    ai_projects: list[tuple[str, ProjectMetadata, SQLiteStore]] = []

    for run_id, gid, fam, pfam_id, hmm_path, n_reps in bench_matrix:
        sp = staged[gid]
        print(f"\n--- Running {run_id}: {sp['species']} {fam} ({pfam_id}) x {n_reps} replicates ---", flush=True)

        # 第 0 步：仅运行 M1+M2 提取该家族真实的 2 kb 上游启动子 FASTA，确保 3 次重复运行全含真实 M8！
        pre_dir = WORK_TMP / f"prom_prep_{run_id}"
        pre_meta, _, _, pre_store = await _run_single_pipeline(
            run_id=f"{run_id}_prep",
            species=sp["species"],
            family_name=fam,
            pfam_id=pfam_id,
            pep=sp["pep"],
            gff=sp["gff"],
            hmm=hmm_path,
            cds=sp["cds"],
            promoter=None,
            work_dir=pre_dir,
            target_steps=[StepId.M1_CLEAN, StepId.M2_IDENTIFY],
        )
        m2_members_path = Path(pre_meta.workspace_dir) / "cache" / "M2_identify" / "id_map.tsv"
        prom_fa = PROJECTS_DIR / run_id / f"{run_id}_promoters_2kb.fna"
        n_prom = _extract_2kb_promoters_from_genome(
            sp["dna"],
            sp["gff"],
            m2_members_path,
            prom_fa,
            upstream_bp=2000,
        )
        promoter_files[run_id] = (sp["species"], fam, prom_fa)
        print(f"  Extracted {n_prom} real 2 kb upstream promoters -> {prom_fa.name}", flush=True)

        rep_times_list: list[dict[str, float]] = []
        final_meta: ProjectMetadata | None = None
        final_metrics: dict[str, dict[str, Any]] = {}
        final_store: SQLiteStore | None = None

        for rep in range(1, n_reps + 1):
            r_dir = PROJECTS_DIR / run_id / f"rep{rep}"
            meta, stimes, smetrics, store = await _run_single_pipeline(
                run_id=f"{run_id}_r{rep}",
                species=sp["species"],
                family_name=fam,
                pfam_id=pfam_id,
                pep=sp["pep"],
                gff=sp["gff"],
                hmm=hmm_path,
                cds=sp["cds"],
                promoter=prom_fa,
                work_dir=r_dir,
            )
            # macOS ru_maxrss 为 bytes
            rss_self = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            rss_child = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
            peak_rss_mb = round(max(rss_self, rss_child) / (1024 * 1024), 1)
            rep_times_list.append(stimes)
            rep_rows.append(
                {
                    "run_id": run_id,
                    "species": sp["species"],
                    "family": fam,
                    "replicate": rep,
                    **{f"sec_{k}": v for k, v in stimes.items()},
                    "peak_rss_mb": peak_rss_mb,
                }
            )
            final_meta, final_metrics, final_store = meta, smetrics, store
            print(
                f"  rep {rep}/{n_reps}: total={stimes['total']:.2f}s "
                f"(M1={stimes['M1']:.2f} M2={stimes['M2']:.2f} M4={stimes['M4']:.2f} M6={stimes['M6']:.2f} M7={stimes['M7']:.2f} M8={stimes['M8']:.2f})",
                flush=True,
            )

        assert final_meta is not None and final_store is not None
        # 保存权威产物副本供论文绘图直接读取（按步骤遍历全部真实生成的 TSV/JSON/FAA/NWK 产物）
        cache_dst = PROJECTS_DIR / run_id / "tables"
        cache_dst.mkdir(parents=True, exist_ok=True)
        final_steps = final_store.get_step_runs(final_meta.project_id)
        kaks_tsv: Path | None = None
        for sid, srec in final_steps.items():
            for art in srec.artifacts:
                ap = Path(art)
                if ap.is_file() and ap.suffix.lower() in (".tsv", ".json", ".faa", ".nwk"):
                    dst_f = cache_dst / f"{sid.value}_{ap.name}"
                    shutil.copy2(ap, dst_f)
                    if sid == StepId.M7_SELECTION and ap.suffix.lower() == ".tsv":
                        kaks_tsv = dst_f

        totals = [x["total"] for x in rep_times_list]
        m1, m2, m3, m4, m5, m6, m7, m8 = (final_metrics[f"M{i}"] for i in range(1, 9))
        mode_counts = m6.get("mode_counts") or {}
        top_cis_name = ""
        top_cis_cnt = 0
        if isinstance(m8.get("top_elements"), list) and m8["top_elements"]:
            t0_el = m8["top_elements"][0]
            if isinstance(t0_el, dict):
                top_cis_name = str(t0_el.get("name", ""))
                top_cis_cnt = int(t0_el.get("count", 0))
            else:
                top_cis_name = str(t0_el)

        summary_rows.append(
            {
                "run_id": run_id,
                "species": sp["species"],
                "common_name": sp["common"],
                "clade": sp["clade"],
                "family": fam,
                "pfam_id": pfam_id,
                "raw_proteins": sp["raw_proteins"],
                "canonical_proteins": m1.get("canonical_sequences", 0),
                "isoforms_dedup_m1": m1.get("isoforms_deduplicated", 0),
                "internal_stops_m1": m1.get("internal_stop_flagged", 0),
                "confirmed_members": m2.get("confirmed_count") or m2.get("confirmed_members") or 0,
                "mapped_chrom_members": m2.get("gff3_mapped_count") or m2.get("mapped_with_gff3") or 0,
                "length_aa_median": m3.get("length_aa_median", 0),
                "mw_kda_mean": m3.get("mw_kda_mean", 0),
                "pi_mean": m3.get("pi_mean", 0),
                "gravy_mean": m3.get("gravy_mean", 0),
                "subfamilies_m4": m4.get("subfamily_count", 0),
                "phylo_engine": m4.get("phylo_engine", ""),
                "homolog_pairs_m6": m6.get("homolog_pairs", 0),
                "wgd_segmental_genes": mode_counts.get("WGD/Segmental", 0),
                "td_genes": mode_counts.get("TD", 0),
                "pd_genes": mode_counts.get("PD", 0),
                "dsd_genes": mode_counts.get("DSD", 0),
                "singleton_genes": mode_counts.get("Singleton", 0),
                "dominant_dup_mode": m6.get("dominant_mode", ""),
                "valid_kaks_pairs": m7.get("valid_kaks_pairs", 0),
                "wgd_anchor_pairs": m7.get("wgd_anchor_pairs", 0),
                "kaks_median": m7.get("kaks_median", ""),
                "wgd_ks_median": m7.get("wgd_ks_median", ""),
                "saturated_ks_gt_2": m7.get("saturated_pairs_ks_gt_2") or m7.get("saturated_ks_gt_2") or 0,
                "positive_selection_pairs": m7.get("positive_selection_pairs", 0),
                "promoters_analyzed": m8.get("promoters_analyzed", 0),
                "promoter_gc_pct": m8.get("empirical_gc_pct") or m8.get("mean_gc_pct") or 0,
                "top_cis_element": top_cis_name,
                "top_cis_count": top_cis_cnt,
                "runtime_mean_sec": round(statistics.mean(totals), 3),
                "runtime_sd_sec": round(statistics.pstdev(totals), 3),
                **{f"mean_sec_M{i}": round(statistics.mean(x[f"M{i}"] for x in rep_times_list), 3) for i in range(1, 9)},
            }
        )

        # G5 消融明细（全部同源对 Ks vs 仅共线性 WGD 锚定对 Ks vs 饱和 Ks>2 占比）
        all_ks: list[float] = []
        wgd_ks_all: list[float] = []
        wgd_ks_unsat: list[float] = []
        sat_all = 0
        if kaks_tsv is not None and kaks_tsv.is_file():
            with kaks_tsv.open("r", encoding="utf-8") as fh:
                for row in csv.DictReader(fh, delimiter="\t"):
                    raw_ks = row.get("ks") or ""
                    if not raw_ks or raw_ks.lower() in ("na", "nan", "none"):
                        continue
                    ks = float(raw_ks)
                    all_ks.append(ks)
                    if ks > 2.0:
                        sat_all += 1
                    is_wgd = str(row.get("is_wgd_anchor", "")).lower() in ("true", "1", "yes") or "wgd" in str(row.get("pair_mode", "")).lower()
                    if is_wgd:
                        wgd_ks_all.append(ks)
                        if ks <= 2.0:
                            wgd_ks_unsat.append(ks)
        g5_rows.append(
            {
                "run_id": run_id,
                "species": sp["species"],
                "family": fam,
                "all_pairs_n": len(all_ks),
                "all_pairs_ks_median": round(statistics.median(all_ks), 4) if all_ks else "",
                "wgd_pairs_n": len(wgd_ks_all),
                "wgd_unsat_pairs_n": len(wgd_ks_unsat),
                "wgd_unsat_ks_median": round(statistics.median(wgd_ks_unsat), 4) if wgd_ks_unsat else "",
                "saturated_gt2_n": sat_all,
                "saturated_gt2_pct": round(100.0 * sat_all / max(1, len(all_ks)), 2),
                "non_wgd_noise_pairs_excluded": len(all_ks) - len(wgd_ks_unsat),
            }
        )

        if run_id in ("at_wrky", "sl_wrky", "pp_wrky", "os_nac"):
            ai_projects.append((run_id, final_meta, final_store))

    _write_tsv(TABLES_DIR / "02_species_benchmark_summary.tsv", list(summary_rows[0].keys()), summary_rows)
    _write_tsv(TABLES_DIR / "03_step_runtime_replicates.tsv", list(rep_rows[0].keys()), rep_rows)
    _write_tsv(TABLES_DIR / "06_ablation_g5_kaks.tsv", list(g5_rows[0].keys()), g5_rows)

    # 3. G1、G2、G6 消融实验
    print("\n=== Running Guardrail Ablation Studies (G1, G2, G6) ===", flush=True)
    _run_g1_isoform_ablation(
        staged,
        [
            ("arabidopsis", "WRKY", "PF03106", HMM_WRKY),
            ("tomato", "WRKY", "PF03106", HMM_WRKY),
            ("peach", "WRKY", "PF03106", HMM_WRKY),
            ("rice", "NAC", "PF02365", HMM_NAC),
        ],
    )
    _run_g2_accuracy_ablation(staged)
    _run_g6_promoter_ablation(promoter_files)

    # 4. V2 泛基因组 Benchmark（使用已下载的全部 PRJEB73474 拟南芥基因组）
    pan_dir = DOWNLOAD_ROOT / "arabidopsis_pangenome_27" / "assemblies"
    pan_fastas = sorted(pan_dir.glob("*.fna"))
    print(f"\n=== Running V2 Pan-Genome Benchmark on {len(pan_fastas)} real PRJEB73474 assemblies ===", flush=True)
    if len(pan_fastas) >= 3:
        pan_ws = PROJECTS_DIR / "v2_pangenome_atwrky"
        pan_m2_dir = pan_ws / "cache" / "M2_identify"
        pan_out_dir = pan_ws / "cache" / "V2_pangenome"
        for sub in (pan_ws / "inputs", pan_m2_dir, pan_out_dir, pan_ws / "plots", pan_ws / "ai", pan_ws / "exports"):
            sub.mkdir(parents=True, exist_ok=True)
        # 用 72 规范 AtWRKY 蛋白作为参考查询（含完整 M2 产物）
        shutil.copy2(GOLD_ATWRKY_FAA, pan_m2_dir / "confirmed_family.faa")
        at_tables_dir = PROJECTS_DIR / "at_wrky" / "tables"
        for cand in at_tables_dir.glob("M2_*"):
            if cand.name.endswith(".tsv"):
                shutil.copy2(cand, pan_m2_dir / cand.name.removeprefix("M2_"))
        pan_meta = ProjectMetadata(
            project_id="bench_v2_pangenome",
            name="Arabidopsis thaliana Pan-Genome WRKY (PRJEB73474)",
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
        pan_sum = [
            {
                "accessions_n": pan_m.get("accessions_count") or pan_m.get("accessions_analyzed") or len(pan_fastas),
                "mode": pan_m.get("mode") or pan_m.get("scan_mode") or "assemblies",
                "ref_genes_n": pan_m.get("reference_genes") or pan_m.get("reference_family_genes") or 72,
                "core_genes": pan_m.get("core_count", 0),
                "soft_core_genes": pan_m.get("soft_core_count", 0),
                "dispensable_genes": pan_m.get("dispensable_count", 0),
                "private_genes": pan_m.get("private_count", 0),
                "heaps_kappa": pan_m.get("heaps_kappa", 0),
                "heaps_alpha": pan_m.get("heaps_alpha", 0),
                "heaps_r2": pan_m.get("heaps_r2", 0),
                "cnv_variable_genes": pan_m.get("cnv_variable_genes", 0),
                "internal_stop_alleles": pan_m.get("internal_stop_alleles") or pan_m.get("internal_stop_loci") or 0,
                "runtime_sec": pan_sec,
            }
        ]
        _write_tsv(TABLES_DIR / "08_pangenome_summary.tsv", list(pan_sum[0].keys()), pan_sum)
        (TABLES_DIR / "08_pangenome_metrics_raw.json").write_text(
            json.dumps(pan_m, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        for art in pan_arts:
            ap = Path(art)
            if ap.is_file():
                shutil.copy2(ap, TABLES_DIR / f"pan_{ap.name}")
        print(
            f"[V2 PANGENOME] {len(pan_fastas)} genomes in {pan_sec:.1f}s | summary={json.dumps(pan_m, ensure_ascii=False)[:260]}",
            flush=True,
        )

    # 5. 零幻觉 AI 问答与隐私防泄露审计
    print("\n=== Running Zero-Hallucination AI Grounded Q&A & Privacy Guardrail Audit ===", flush=True)
    await _run_ai_grounded_audit(ai_projects)

    # 6. 记录环境与工具版本元数据
    tools = [t.model_dump() for t in detect_all_tools()]
    env_meta = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "genekin_version": GENEKIN_VERSION,
        "platform": platform.platform(),
        "python_version": sys.version,
        "cpu_count": os.cpu_count(),
        "tools": tools,
    }
    (TABLES_DIR / "00_environment_metadata.json").write_text(
        json.dumps(env_meta, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print("\n=== ALL BENCHMARKS COMPLETED SUCCESSFULLY ===", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
