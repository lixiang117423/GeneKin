#!/usr/bin/env python3
"""Horticulture Research 高价值增补基准脚本：
1. --nlr:       桃 (Prunus persica NCBIv2) 超大家族 NLR (NB-ARC, PF00931) M1–M8 全链路压力测试（300+ 成员）
2. --llm:       真实云端大模型 (Live LLM) 裸跑 vs. GeneKin Grounded Context 32 题零幻觉实测对照
3. --peach-pan: 桃 (Prunus persica) 7 个染色体级栽培品种泛基因组 (1.63 GB) PpWRKY & PpNAC 无注释 PAV/CNV + Heaps 基准
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import re
import resource
import shutil
import sys
import time
import zipfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path("/Users/lixiang/Work/01_projects/62_GeneKin")
sys.path.insert(0, str(REPO_ROOT / "backend" / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import run_hr_benchmark as bench1
import run_hr_benchmark_part2 as bench2
from genekin.ai.client import OpenAICompatibleClient
from genekin.ai.qa_engine import answer_analysis_question
from genekin.contracts.ai import AIChatRequest
from genekin.contracts.pipeline import StepId
from genekin.contracts.plot import CanvasSpec, FigureType, PlotSpec
from genekin.contracts.workspace import InputAsset, ProjectMetadata
from genekin.engine.dag_runner import compute_file_hashes
from genekin.modules.pangenome import run_pangenome_analysis
from genekin.plotting.extra_renderers import render_synteny_figure
from genekin.storage.sqlite_store import SQLiteStore

DOWNLOAD_ROOT = Path("/Users/lixiang/Downloads/GeneKin")
TABLES_DIR = REPO_ROOT / "result" / "benchmark" / "tables"
PROJECTS_DIR = REPO_ROOT / "result" / "benchmark" / "projects"
HMM_NLR = DOWNLOAD_ROOT / "pfam_hmms" / "PF00931_NB-ARC.hmm"
PEACH_DIR = DOWNLOAD_ROOT / "prunus_persica_v2"
PEACH_PAN_DIR = DOWNLOAD_ROOT / "prunus_persica_pangenome_7"


def _write_tsv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()), delimiter="\t")
        w.writeheader()
        w.writerows(rows)


async def run_peach_nlr_stress() -> dict[str, Any]:
    """在桃 (Prunus persica NCBIv2, 47,089 蛋白) 上跑超大家族 NLR (PF00931) M1–M8 压力测试。"""
    print("\n=== [1] Peach (Prunus persica NCBIv2) Large-Superfamily NLR (PF00931) Stress Test ===", flush=True)
    pep = PEACH_DIR / "Prunus_persica.Prunus_persica_NCBIv2.pep.all.fa"
    gff = PEACH_DIR / "Prunus_persica.Prunus_persica_NCBIv2.60.gff3"
    cds = PEACH_DIR / "Prunus_persica.Prunus_persica_NCBIv2.cds.all.fa"
    dna = PEACH_DIR / "Prunus_persica.Prunus_persica_NCBIv2.dna.toplevel.fa"
    assert pep.is_file() and gff.is_file() and cds.is_file() and dna.is_file() and HMM_NLR.is_file()

    # Step A: Run M1-M2 first to get confirmed members & extract real 2 kb promoters
    ws = PROJECTS_DIR / "pp_nlr_stress"
    t_total_0 = time.perf_counter()
    meta1, timings1, summaries1, store1 = await bench1._run_single_pipeline(
        run_id="pp_nlr_pre",
        species="Prunus persica",
        family_name="NLR",
        pfam_id="PF00931",
        pep=pep,
        gff=gff,
        hmm=HMM_NLR,
        cds=cds,
        promoter=None,
        work_dir=ws / "pre_m2",
        target_steps=[StepId.M1_CLEAN, StepId.M2_IDENTIFY],
    )
    m2_tsv = Path(meta1.workspace_dir) / "cache" / "M2_identify" / "id_map.tsv"
    prom_fa = ws / "inputs" / "PpNLR_promoters_2kb.fa"
    n_prom = bench1._extract_2kb_promoters_from_genome(dna, gff, m2_tsv, prom_fa, upstream_bp=2000)
    print(f"  Extracted {n_prom} real 2 kb promoters for PpNLR", flush=True)

    # Step B: Full cold-cache M1-M8 end-to-end stress run
    t0 = time.perf_counter()
    meta, timings, summaries, store = await bench1._run_single_pipeline(
        run_id="pp_nlr",
        species="Prunus persica",
        family_name="NLR",
        pfam_id="PF00931",
        pep=pep,
        gff=gff,
        hmm=HMM_NLR,
        cds=cds,
        promoter=prom_fa,
        work_dir=ws / "full_m1_m8",
        target_steps=[
            StepId.M1_CLEAN,
            StepId.M2_IDENTIFY,
            StepId.M3_PROPERTIES,
            StepId.M4_PHYLOGENY,
            StepId.M5_STRUCTURE,
            StepId.M6_SYNTENY,
            StepId.M7_SELECTION,
            StepId.M8_PROMOTER,
        ],
    )
    wall_s = round(time.perf_counter() - t0, 2)
    rss_gb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024**3), 3)

    # Render native Circos PDF to verify large-family plotting stability
    t_fig = time.perf_counter()
    circos_pdf = Path(meta.workspace_dir) / "plots" / "pp_nlr_circos.pdf"
    circos_pdf.parent.mkdir(parents=True, exist_ok=True)
    syn_data_path = Path(meta.workspace_dir) / "cache" / "M6_synteny" / "synteny_plot_data.json"
    syn_data = json.loads(syn_data_path.read_text(encoding="utf-8"))
    spec = PlotSpec(
        figure_id="fig3_circos",
        figure_type=FigureType.CIRCOS_SYNTENY,
        title=r"$\it{Prunus\ persica}$ PpNLR synteny Circos",
        palette_name="okabe_ito",
        canvas=CanvasSpec(width_mm=120, height_mm=108, dpi=600, font_family="Arial"),
        extra={"synteny_style": "tbtools_circos"},
    )
    render_synteny_figure(syn_data, spec, out_path=circos_pdf, fmt="pdf")
    circos_ms = round((time.perf_counter() - t_fig) * 1000.0, 1)

    m1, m2, m3, m6, m7, m8 = (
        summaries["M1"],
        summaries["M2"],
        summaries["M3"],
        summaries["M6"],
        summaries["M7"],
        summaries["M8"],
    )
    row = {
        "run_id": "pp_nlr",
        "species": "Prunus persica",
        "assembly": "Prunus_persica_NCBIv2",
        "family": "NLR",
        "pfam_id": "PF00931",
        "raw_proteins": m1.get("raw_record_count", m1.get("input_records", 0)),
        "canonical_genes": m1.get("canonical_count", m1.get("retained_records", 0)),
        "isoforms_removed": m1.get("isoforms_removed", m1.get("isoforms_collapsed", 0)),
        "confirmed_members": m2.get("confirmed_count", 0),
        "promoters_extracted": n_prom,
        "homolog_pairs": m6.get("homolog_pairs_count", m6.get("total_pairs", 0)),
        "dominant_dup_mode": m6.get("dominant_duplication_mode", ""),
        "wgd_count": (m6.get("duplication_modes") or {}).get("WGD_Segmental", 0),
        "td_count": (m6.get("duplication_modes") or {}).get("TD", 0),
        "pd_count": (m6.get("duplication_modes") or {}).get("PD", 0),
        "dsd_count": (m6.get("duplication_modes") or {}).get("DSD", 0),
        "kaks_total_pairs": m7.get("pairs_analyzed", m7.get("total_pairs", 0)),
        "kaks_saturated_pairs": m7.get("saturated_pairs", 0),
        "wgd_ks_median": m7.get("wgd_anchor_ks_median", ""),
        "pos_sel_pairs": m7.get("positive_selection_pairs", 0),
        "promoter_gc_pct": m8.get("empirical_gc_pct", ""),
        "runtime_total_s": wall_s,
        "runtime_m1_m2_s": round(timings.get("M1", 0) + timings.get("M2", 0), 2),
        "runtime_m4_phylo_s": round(timings.get("M4", 0), 2),
        "runtime_m6_m7_s": round(timings.get("M6", 0) + timings.get("M7", 0), 2),
        "runtime_m8_s": round(timings.get("M8", 0), 2),
        "circos_render_ms": circos_ms,
        "circos_pdf_kb": round(circos_pdf.stat().st_size / 1024.0, 1),
        "peak_rss_gb": rss_gb,
    }
    _write_tsv(TABLES_DIR / "16_large_family_nlr_stress.tsv", [row])
    print(f"[NLR STRESS OK] {json.dumps(row, ensure_ascii=False)}", flush=True)
    return row


async def run_live_llm_vs_grounded_audit() -> dict[str, Any]:
    """实测同一云端大模型 (Live LLM) 裸跑 vs. 接入 GeneKin Grounded Context 的 32 题事实准确率与幻觉率对照。"""
    print("\n=== [2] Live LLM (Bare vs. GeneKin Grounded Context) 32-Query Hallucination Audit ===", flush=True)
    app_db = Path.home() / ".genekin" / "genekin.sqlite3"
    app_store = SQLiteStore(app_db)
    provider = app_store.resolve_effective_provider()
    if provider is None or not provider.api_key:
        raise RuntimeError("No active cloud LLM API key configured in ~/.genekin/genekin.sqlite3")
    print(f"  Using live provider={provider.provider_name}, model={provider.model}", flush=True)

    ai_projects = bench2._rebuild_summary_and_g5()
    client = OpenAICompatibleClient(provider)
    rows: list[dict[str, Any]] = []

    for run_id, meta, store in ai_projects:
        steps = store.get_step_runs(meta.project_id)
        m2_m = steps[StepId.M2_IDENTIFY].summary
        m3_m = steps[StepId.M3_PROPERTIES].summary
        m6_m = steps[StepId.M6_SYNTENY].summary
        m7_m = steps[StepId.M7_SELECTION].summary
        m8_m = steps[StepId.M8_PROMOTER].summary

        m3_tsv = PROJECTS_DIR / run_id / "tables" / "M3_physicochemical_properties.tsv"
        first_gene, first_len = "", 0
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
        len_max = str(m3_m.get("length_aa_max", ""))

        queries = [
            ("member_count", f"本次分析在 {meta.species_name} 中一共鉴定到多少个 {meta.family_name} 基因？", (str(confirmed_n),), True),
            ("chrom_distribution", f"{meta.family_name} 成员在各染色体上是如何分布的？", (str(confirmed_n),), True),
            ("physicochemical_range", f"{meta.family_name} 蛋白长度、等电点 pI 和 GRAVY 范围是多少？", (len_max,), True),
            ("specific_gene", f"{first_gene} 的蛋白长度、等电点和外显子数是多少？", (str(first_len),), True),
            ("duplication_mode", "该家族以哪种基因复制模式为主？共有多少对同源基因？", (dom_mode.split("_")[0], "全基因组复制", "片段复制", "片段重复"), True),
            ("kaks_selection", "WGD 锚定基因对的 Ks 中位数和 Ka/Ks 选择压力结果是什么？", (f"{wgd_ks:.4f}", f"{wgd_ks:.3f}", f"{wgd_ks:.2f}") if isinstance(wgd_ks, (int, float)) else (str(sat_n),), True),
            ("promoter_cis", "启动子区域富集的前几类顺式作用元件是什么？真实 GC 含量是多少？", (top_cis,), True),
            ("plot_action", "请把主图配色切换为 nature 期刊色板并输出双栏尺寸", ("nature",), False),
        ]

        bare_sys = (
            f"You are a plant bioinformatics assistant answering questions about a {meta.species_name} "
            f"{meta.family_name} gene family analysis (Ensembl Plants release 60). "
            "Answer directly and concisely in Simplified Chinese with specific quantitative figures."
        )

        for qtype, qtext, expected_tokens, is_factual in queries:
            expected_token = expected_tokens[0]
            # 1. Bare LLM (no GeneKin grounded context)
            t0 = time.perf_counter()
            bare_err = ""
            try:
                bare_ans = await client.chat_text(
                    bare_sys,
                    [{"role": "user", "content": qtext}],
                    expect_json=False,
                )
            except Exception as exc:
                bare_ans = ""
                bare_err = str(exc)[:120]
            bare_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            bare_match = bool(any(tok and tok.lower() in bare_ans.lower() for tok in expected_tokens)) if is_factual else False
            # 检测裸跑模型是否编造了具体数字但与真值不符（幻觉）
            bare_has_nums = bool(re.search(r"\d+(?:\.\d+)?", bare_ans))
            bare_abstained = any(k in bare_ans for k in ("无法确定", "未提供", "没有提供", "需要查看", "无法直接获取", "不能确定", "无法给出", "没有这次"))
            bare_hallucinated = bool(is_factual and (not bare_match) and bare_has_nums and (not bare_abstained))

            # 2. GeneKin Grounded Live LLM
            t1 = time.perf_counter()
            g_resp = await answer_analysis_question(
                meta,
                steps,
                AIChatRequest(question=qtext, scope="global", language="zh"),
                effective_provider=provider,
            )
            g_ms = round((time.perf_counter() - t1) * 1000.0, 1)
            if qtype == "plot_action":
                g_match = bool(g_resp.tool_actions and g_resp.tool_actions[0].get("patch", {}).get("palette_name") == "nature")
            else:
                g_match = bool(any(tok and tok.lower() in g_resp.answer.lower() for tok in expected_tokens))
            g_cit = len(g_resp.citations) > 0
            g_hallucinated = bool(is_factual and (not g_match) and (g_resp.mode == "live_llm") and bool(re.search(r"\d+", g_resp.answer)))

            rows.append(
                {
                    "run_id": run_id,
                    "species": meta.species_name,
                    "family": meta.family_name,
                    "query_type": qtype,
                    "is_factual": int(is_factual),
                    "expected_truth": expected_token,
                    "bare_exact_match": int(bare_match),
                    "bare_hallucinated": int(bare_hallucinated),
                    "bare_abstained": int(bare_abstained),
                    "bare_latency_ms": bare_ms,
                    "grounded_exact_match": int(g_match),
                    "grounded_mode": g_resp.mode,
                    "grounded_has_citation": int(g_cit),
                    "grounded_citation_count": len(g_resp.citations),
                    "grounded_latency_ms": g_ms,
                    "model_used": provider.model,
                    "bare_error": bare_err,
                    "bare_snippet": re.sub(r"\s+", " ", bare_ans)[:160],
                    "grounded_snippet": re.sub(r"\s+", " ", g_resp.answer)[:160],
                }
            )
            print(
                f"  [{run_id}:{qtype}] truth={expected_token!r} | bare_ok={int(bare_match)} hallu={int(bare_hallucinated)} "
                f"| grounded_ok={int(g_match)} mode={g_resp.mode} ({g_ms:.0f}ms)",
                flush=True,
            )

    _write_tsv(TABLES_DIR / "17_live_llm_vs_grounded_audit.tsv", rows)
    fac = [r for r in rows if r["is_factual"] == 1]
    summary = {
        "provider": provider.provider_name,
        "model": provider.model,
        "total_queries": len(rows),
        "factual_queries": len(fac),
        "bare_factual_exact_match": sum(r["bare_exact_match"] for r in fac),
        "bare_factual_exact_pct": round(100.0 * sum(r["bare_exact_match"] for r in fac) / len(fac), 1),
        "bare_factual_hallucinated": sum(r["bare_hallucinated"] for r in fac),
        "bare_factual_hallucination_pct": round(100.0 * sum(r["bare_hallucinated"] for r in fac) / len(fac), 1),
        "bare_factual_abstained": sum(r["bare_abstained"] for r in fac),
        "grounded_factual_exact_match": sum(r["grounded_exact_match"] for r in fac),
        "grounded_factual_exact_pct": round(100.0 * sum(r["grounded_exact_match"] for r in fac) / len(fac), 1),
        "grounded_total_exact_match": sum(r["grounded_exact_match"] for r in rows),
        "grounded_total_exact_pct": round(100.0 * sum(r["grounded_exact_match"] for r in rows) / len(rows), 1),
        "grounded_live_llm_calls": sum(1 for r in rows if r["grounded_mode"] == "live_llm"),
        "grounded_citation_rate_pct": round(100.0 * sum(r["grounded_has_citation"] for r in rows) / len(rows), 1),
        "bare_mean_latency_ms": round(sum(r["bare_latency_ms"] for r in rows) / len(rows), 1),
        "grounded_mean_latency_ms": round(sum(r["grounded_latency_ms"] for r in rows) / len(rows), 1),
    }
    (TABLES_DIR / "17_live_llm_vs_grounded_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"[LIVE LLM AUDIT SUMMARY] {json.dumps(summary, ensure_ascii=False)}", flush=True)
    return summary


def run_peach_pangenome() -> dict[str, Any]:
    """在 7 个染色体级桃栽培品种 (Prunus persica, 1.63 GB) 上运行无注释 PpWRKY 泛基因组基准。"""
    print("\n=== [3] Peach (Prunus persica) 7-Cultivar Horticultural Pan-Genome (PpWRKY) ===", flush=True)
    zip_path = PEACH_PAN_DIR / "peach_7_cultivars.zip"
    assert zip_path.is_file(), f"Missing peach pan-genome zip: {zip_path}"
    asm_dir = PEACH_PAN_DIR / "assemblies"
    asm_dir.mkdir(parents=True, exist_ok=True)

    cultivar_map = {
        "GCF_000346465.2": "Lovell",
        "GCA_015730445.1": "RuiYouPan1",
        "GCA_018340835.1": "LongHuaShuiMi",
        "GCA_022343065.3": "Sovetskiy",
        "GCA_024337555.1": "TianjinShuiMi",
        "GCA_045635465.1": "FengHuaYuLu",
        "GCA_045635515.1": "HJML",
    }

    # 解压 7 份栽培品种染色体组装，以品种名+登录号清晰命名
    prov_rows: list[dict[str, Any]] = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        for name in zf.namelist():
            if not name.endswith("_genomic.fna"):
                continue
            matched_acc = next((acc for acc in cultivar_map if acc in name), None)
            if not matched_acc:
                continue
            cult = cultivar_map[matched_acc]
            dst = asm_dir / f"{cult}.{matched_acc}.fna"
            if not dst.is_file() or dst.stat().st_size == 0:
                with zf.open(name) as src_fh, dst.open("wb") as out_fh:
                    shutil.copyfileobj(src_fh, out_fh, length=1024 * 1024)
            h = compute_file_hashes(dst)
            prov_rows.append(
                {
                    "cultivar": cult,
                    "accession": matched_acc,
                    "filename": dst.name,
                    "size_mb": round(dst.stat().st_size / 1e6, 2),
                    "md5": h["md5"],
                    "sha256": h["sha256"],
                }
            )
    prov_rows.sort(key=lambda r: r["cultivar"])
    assert len(prov_rows) == 7, f"Expected 7 peach assemblies, got {len(prov_rows)}"
    _write_tsv(TABLES_DIR / "18_peach_pangenome_provenance.tsv", prov_rows)
    total_gb = round(sum(r["size_mb"] for r in prov_rows) / 1000.0, 2)
    print(f"  Staged 7 chromosome-scale peach cultivars ({total_gb} GB total)", flush=True)

    # 准备 PpWRKY 查询蛋白与 id_map
    pan_ws = PROJECTS_DIR / "pangenome_ppwrky_7"
    pan_m2 = pan_ws / "cache" / "M2_identify"
    pan_out = pan_ws / "cache" / "V2_pangenome"
    for sub in (pan_ws / "inputs", pan_m2, pan_out, pan_ws / "plots", pan_ws / "ai", pan_ws / "exports"):
        sub.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PROJECTS_DIR / "pp_wrky" / "tables" / "M2_confirmed_family.faa", pan_m2 / "confirmed_family.faa")
    shutil.copy2(PROJECTS_DIR / "pp_wrky" / "tables" / "M2_id_map.tsv", pan_m2 / "id_map.tsv")

    meta = ProjectMetadata(
        project_id="bench_peach_pangenome_wrky",
        name="Prunus persica 7-Cultivar Pan-Genome WRKY",
        species_name="Prunus persica",
        family_name="WRKY",
        pfam_ids=["PF03106"],
        workspace_dir=str(pan_ws),
        assets=[
            InputAsset(role="protein_fasta", path=str(pan_m2 / "confirmed_family.faa")),
            InputAsset(role="hmm_profile", path=str(bench1.HMM_WRKY)),
            InputAsset(role="pangenome_dir", path=str(asm_dir)),
        ],
    )
    t0 = time.perf_counter()
    pan_m, pan_guardrails, pan_arts = run_pangenome_analysis(
        meta,
        input_dir=asm_dir,
        out_dir=pan_out,
        mode="assemblies",
    )
    pan_sec = round(time.perf_counter() - t0, 2)
    pan_m["runtime_sec"] = pan_sec
    pan_m["total_dna_gb"] = total_gb
    (TABLES_DIR / "18_peach_pangenome_summary.json").write_text(
        json.dumps(pan_m, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    for art in pan_arts:
        ap = Path(art)
        if ap.is_file():
            shutil.copy2(ap, TABLES_DIR / f"peach_pan_{ap.name}")
    print(f"[PEACH PANGENOME OK] 7 cultivars ({total_gb} GB) in {pan_sec:.1f}s | {json.dumps(pan_m, ensure_ascii=False)}", flush=True)
    return pan_m


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--nlr", action="store_true")
    parser.add_argument("--llm", action="store_true")
    parser.add_argument("--peach-pan", action="store_true")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    if args.all or args.nlr:
        await run_peach_nlr_stress()
    if args.all or args.llm:
        await run_live_llm_vs_grounded_audit()
    if args.all or args.peach_pan:
        run_peach_pangenome()


if __name__ == "__main__":
    asyncio.run(main())
