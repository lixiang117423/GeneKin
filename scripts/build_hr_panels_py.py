#!/usr/bin/env python3
"""生成 GeneKin HR 论文所需的 Python 矢量子面板（精确按 layout_specs.json 毫米尺寸导出）：
- fig1_a.pdf: GeneKin 系统架构、7 道质控护栏与开源许可证三层隔离架构图
- fig3_a.pdf: Tomato (S. lycopersicum SL3.0) SlWRKY 原生 TBtools 风格高阶 Circos
- fig4_a.pdf: Peach (P. persica NCBIv2) PpWRKY 原生 TBtools 风格高阶 Circos
- fig4_b.pdf: Rice (O. sativa IRGSP-1.0) OsNAC 原生 TBtools 风格高阶 Circos
- fig6_b.pdf: 一键交付生态（Vector PDF/SVG, PPTX, Word DOCX, Apple HIG HTML, RO-Crate v1.1）实测耗时与结构图
"""

from __future__ import annotations

import asyncio
import csv
import json
import sys
import time
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt

REPO_ROOT = Path("/Users/lixiang/Work/01_projects/62_GeneKin")
sys.path.insert(0, str(REPO_ROOT / "backend" / "src"))

from genekin.contracts.plot import CanvasSpec, FigureType, PlotSpec, build_default_plot_specs
from genekin.exports.manuscript_draft import build_manuscript_draft
from genekin.exports.manuscript_exporter import export_manuscript_docx
from genekin.exports.pptx_exporter import SlideFigureItem, export_project_figures_deck_pptx
from genekin.exports.report_builder import export_apple_hig_html_report
from genekin.exports.ro_crate import export_ro_crate_metadata
from genekin.plotting.extra_renderers import render_synteny_figure
from genekin.storage.sqlite_store import SQLiteStore

FIG_ROOT = REPO_ROOT / "result" / "benchmark" / "figures"
PANELS_DIR = FIG_ROOT / "panels"
PROJECTS_DIR = REPO_ROOT / "result" / "benchmark" / "projects"
TABLES_DIR = REPO_ROOT / "result" / "benchmark" / "tables"
LAYOUT = json.loads((FIG_ROOT / "layout_specs.json").read_text(encoding="utf-8"))

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "mathtext.fontset": "custom",
        "mathtext.rm": "Arial",
        "mathtext.it": "Arial:italic",
        "mathtext.bf": "Arial:bold",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "axes.linewidth": 0.7,
    }
)


def _rect_mm(fig_key: str, panel_id: str) -> tuple[float, float]:
    for p in LAYOUT["figures"][fig_key]["panels"]:
        if p["id"] == panel_id:
            return float(p["rect_mm"][2]), float(p["rect_mm"][3])
    raise KeyError(f"{fig_key}:{panel_id}")


def _draw_box(
    ax: plt.Axes,
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    subtitle: str = "",
    *,
    fc: str = "#FFFFFF",
    ec: str = "#CBD5E1",
    tc: str = "#0F172A",
    sc: str = "#475569",
    title_fs: float = 6.8,
    sub_fs: float = 5.4,
    lw: float = 0.8,
    radius: float = 0.018,
) -> None:
    patch = mpatches.FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle=f"round,pad=0.004,rounding_size={radius}",
        facecolor=fc,
        edgecolor=ec,
        linewidth=lw,
    )
    ax.add_patch(patch)
    if subtitle:
        ax.text(x + w / 2, y + h * 0.65, title, ha="center", va="center", fontsize=title_fs, fontweight="bold", color=tc)
        ax.text(x + w / 2, y + h * 0.28, subtitle, ha="center", va="center", fontsize=sub_fs, color=sc, linespacing=1.18)
    else:
        ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=title_fs, fontweight="bold", color=tc)


def _draw_arrow(ax: plt.Axes, x1: float, y1: float, x2: float, y2: float, color: str = "#64748B") -> None:
    ax.annotate(
        "",
        xy=(x2, y2),
        xytext=(x1, y1),
        arrowprops=dict(arrowstyle="-|>,head_length=0.35,head_width=0.22", color=color, lw=0.85),
    )


def build_fig1_a() -> None:
    """绘制清晰出版级 GeneKin 系统架构、7 道自动质控护栏与三层开源许可证隔离示意图。"""
    w_mm, h_mm = _rect_mm("Fig1_Architecture_Guardrails", "a")
    fig, ax = plt.subplots(figsize=(w_mm / 25.4, h_mm / 25.4))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    fig.patch.set_facecolor("white")

    # 顶层标题条：4 列清晰架构流
    headers = [
        (0.01, 0.19, "1. Inputs & Workbench", "#F1F5F9", "#334155"),
        (0.22, 0.36, "2. Deterministic DAG Engine (M1–M9 + V2)", "#E8F5EF", "#0B3D2E"),
        (0.60, 0.19, "3. 7 QC Guardrails & Licensing", "#FEF2F2", "#780018"),
        (0.81, 0.18, "4. Zero-Hallucination Delivery", "#EFF6FF", "#005599"),
    ]
    for x, w, label, fc, tc in headers:
        _draw_box(ax, x, 0.91, w, 0.075, label, fc=fc, ec=tc, tc=tc, title_fs=6.4, lw=0.75, radius=0.012)

    # Col 1: Inputs & Desktop Shell
    _draw_box(ax, 0.01, 0.67, 0.19, 0.20, "Cross-Platform Desktop", "Tauri v2 (Rust Sidecar)\nReact 19 + TypeScript\nZero-config bundled runtime", fc="#FFFFFF", ec="#94A3B8", title_fs=6.2, sub_fs=5.1)
    _draw_box(ax, 0.01, 0.43, 0.19, 0.20, "Single-Genome Inputs", "Proteome FASTA + GFF3\nPfam HMM + CDS FASTA\n2 kb Promoters + TPM", fc="#F8FAFC", ec="#94A3B8", title_fs=6.2, sub_fs=5.1)
    _draw_box(ax, 0.01, 0.20, 0.19, 0.19, "Pan-Genome Inputs", "Multi-accession assemblies\n(DNA tblastn / Proteome)\nZero GFF3 required", fc="#F8FAFC", ec="#94A3B8", title_fs=6.2, sub_fs=5.1)
    _draw_box(ax, 0.01, 0.03, 0.19, 0.13, "Isomorphic Backend", "Local FastAPI ↔ Remote HPC\nREST + WebSocket + SQLite", fc="#F1F5F9", ec="#64748B", title_fs=6.0, sub_fs=5.0)

    # Col 2: M1-M9 + V2 DAG grid (2 columns x 5 rows)
    mods = [
        (0.22, 0.74, "M1 Sequence QC", "Canonical dedup + stop check"),
        (0.405, 0.74, "M2 Identification", "pyhmmer (--cut_ga) + GFF3"),
        (0.22, 0.58, "M3 Properties", "MW, pI, GRAVY, instability"),
        (0.405, 0.58, "M4 Phylogeny", "MAFFT + FastTree 2 / IQ-TREE"),
        (0.22, 0.42, "M5 Gene Structure", "Exon/CDS/UTR + domain track"),
        (0.405, 0.42, "M6 Synteny & Dup", "DIAMOND + 5-mode + Circos"),
        (0.22, 0.26, "M7 Ka/Ks Dating", "Codon back-trans + NG86 JC"),
        (0.405, 0.26, "M8–M9 Cis & Expr", "Masked 2 kb GC + Tau expr"),
    ]
    for x, y, t, s in mods:
        _draw_box(ax, x, y, 0.175, 0.13, t, s, fc="#FFFFFF", ec="#1E8E63", tc="#0B3D2E", title_fs=6.0, sub_fs=4.9, lw=0.75)
    _draw_box(ax, 0.22, 0.03, 0.36, 0.19, "V2 Pan-Genome Gene Family Engine", "DNA tblastn exon-clustering / proteome scan → PAV/CNV matrix\nCore / Soft-core / Dispensable / Private + Heaps' law (N = κ·n^α)", fc="#E8F5EF", ec="#0B3D2E", tc="#0B3D2E", title_fs=6.2, sub_fs=5.0, lw=0.85)

    # Col 3: 7 Guardrails + 3-Tier License
    _draw_box(
        ax,
        0.60,
        0.43,
        0.19,
        0.44,
        "Automated Guardrails",
        "G1: Canonical isoform dedup\nG2: --cut_ga + ≥50% cov\nG3: Authoritative ID map\nG4: Phylo memory fallback\nG5: WGD anchor & Ks>2 flag\nG6: Repeat mask + emp. GC\nG7: RO-Crate v1.1 checksums",
        fc="#FFFBFB",
        ec="#AA0033",
        tc="#780018",
        title_fs=6.1,
        sub_fs=4.95,
        lw=0.8,
    )
    _draw_box(
        ax,
        0.60,
        0.03,
        0.19,
        0.36,
        "3-Tier License Isolation",
        "Green (MIT/BSD in-process):\npyhmmer, Biopython, MAFFT\n\nYellow (GPL CLI isolated):\nDIAMOND, FastTree, IQ-TREE\n\nRed (Excluded, zero bloat):\nMEME, KaKs_Calc3, PlantCARE",
        fc="#FFFDF5",
        ec="#D97706",
        tc="#92400E",
        title_fs=6.0,
        sub_fs=4.75,
        lw=0.8,
    )

    # Col 4: Delivery & AI Grounded
    _draw_box(ax, 0.81, 0.67, 0.18, 0.20, "Publication Figures", "Interactive SVG canvas\nTrue-vector PDF / SVG\n600 DPI PNG + native PPTX", fc="#FFFFFF", ec="#0072B2", tc="#005599", title_fs=6.0, sub_fs=5.0)
    _draw_box(ax, 0.81, 0.43, 0.18, 0.20, "Grounded AI Copilot", "Structured Fact JSON only\nInline ref_id citations\n0% raw sequence egress", fc="#EFF6FF", ec="#0072B2", tc="#005599", title_fs=6.0, sub_fs=5.0)
    _draw_box(ax, 0.81, 0.20, 0.18, 0.19, "Manuscript & Reports", "Word .docx / LaTeX / BibTeX\nApple HIG offline HTML\nMulti-sheet Excel workbook", fc="#FFFFFF", ec="#0072B2", tc="#005599", title_fs=6.0, sub_fs=5.0)
    _draw_box(ax, 0.81, 0.03, 0.18, 0.13, "MCP & Reproducibility", "RO-Crate v1.1 JSON-LD\nDeterministic stdio MCP", fc="#F1F5F9", ec="#475569", tc="#1E293B", title_fs=5.9, sub_fs=4.9)

    # Arrows between columns
    for y in (0.77, 0.53, 0.29, 0.11):
        _draw_arrow(ax, 0.202, y, 0.218, y)
    for y in (0.65, 0.21):
        _draw_arrow(ax, 0.582, y, 0.598, y)
    for y in (0.77, 0.53, 0.29, 0.11):
        _draw_arrow(ax, 0.792, y, 0.808, y)

    PANELS_DIR.mkdir(parents=True, exist_ok=True)
    fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
    fig.savefig(PANELS_DIR / "fig1_a.pdf", format="pdf", facecolor="white")
    plt.close(fig)
    print("Wrote fig1_a.pdf")


def build_native_circos_panels() -> None:
    """直接调用 GeneKin 原生 render_synteny_figure 导出番茄 SlWRKY、桃 PpWRKY、水稻 OsNAC 高阶 Circos 矢量子面板。"""
    targets = [
        ("sl_wrky", "Fig3_Tomato_SlWRKY_Atlas", "a", "fig3_a.pdf"),
        ("pp_wrky", "Fig4_CrossClade_Evolution", "a", "fig4_a.pdf"),
        ("os_nac", "Fig4_CrossClade_Evolution", "b", "fig4_b.pdf"),
    ]
    for run_id, fig_key, panel_id, out_name in targets:
        w_mm, h_mm = _rect_mm(fig_key, panel_id)
        db = PROJECTS_DIR / run_id / "rep3" / "genekin.sqlite3"
        store = SQLiteStore(db)
        pid = store.list_projects()[0].project_id
        proj = store.get_project(pid)
        assert proj is not None
        sp_tex = proj.species_name.replace(" ", r"\ ")
        spec = PlotSpec(
            figure_id="fig3_circos",
            figure_type=FigureType.CIRCOS_SYNTENY,
            title=rf"$\it{{{sp_tex}}}$ {proj.family_name} synteny Circos",
            palette_name="okabe_ito",
            canvas=CanvasSpec(width_mm=w_mm, height_mm=h_mm, dpi=600, font_family="Arial"),
            extra={"synteny_style": "tbtools_circos", "embedded_panel": True},
        )
        syn_data = json.loads((PROJECTS_DIR / run_id / "tables" / "M6_synteny_plot_data.json").read_text(encoding="utf-8"))
        out_path = PANELS_DIR / out_name
        render_synteny_figure(syn_data, spec, out_path, fmt="pdf")
        print(f"Wrote {out_name} ({out_path.stat().st_size/1024:.1f} KB) at {w_mm}x{h_mm} mm")


def build_fig6_b_and_measure_delivery() -> None:
    """实测 Tomato SlWRKY 项目的一键交付各格式导出耗时与文件大小，并绘制 Fig 6b 矢量柱状对比图。"""
    db = PROJECTS_DIR / "sl_wrky" / "rep3" / "genekin.sqlite3"
    store = SQLiteStore(db)
    pid = store.list_projects()[0].project_id
    proj = store.get_project(pid)
    assert proj is not None
    steps = store.get_step_runs(pid)

    exp_dir = REPO_ROOT / "tmp" / "hr_benchmark_work" / "delivery_bench"
    exp_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []

    # 1. Native Circos Vector PDF
    t0 = time.perf_counter()
    spec = PlotSpec(
        figure_id="fig3_circos",
        figure_type=FigureType.CIRCOS_SYNTENY,
        title="SlWRKY Circos",
        canvas=CanvasSpec(width_mm=175, height_mm=155, dpi=600, font_family="Arial"),
        extra={"synteny_style": "tbtools_circos"},
    )
    syn_data = json.loads((PROJECTS_DIR / "sl_wrky" / "tables" / "M6_synteny_plot_data.json").read_text(encoding="utf-8"))
    pdf_file = exp_dir / "sl_wrky_circos.pdf"
    render_synteny_figure(syn_data, spec, pdf_file, fmt="pdf")
    t_pdf = (time.perf_counter() - t0) * 1000.0
    results.append({"artifact": "Vector Circos PDF", "category": "Figure", "ms": round(t_pdf, 1), "size_kb": round(pdf_file.stat().st_size / 1024, 1)})

    # 2. Native Editable Vector PowerPoint (.pptx)
    t0 = time.perf_counter()
    svg_file = exp_dir / "sl_wrky_circos.svg"
    render_synteny_figure(syn_data, spec, svg_file, fmt="svg")
    pptx_out = exp_dir / "sl_wrky_deck.pptx"
    export_project_figures_deck_pptx(
        proj,
        steps,
        [SlideFigureItem(title="SlWRKY Synteny Circos", subtitle="TBtools-style Circos", image_path=svg_file, caption="Tomato SlWRKY synteny (editable native PowerPoint vectors)", svg_path=svg_file)],
        pptx_out,
    )
    t_pptx = (time.perf_counter() - t0) * 1000.0
    results.append({"artifact": "Editable Vector PPTX", "category": "Slides", "ms": round(t_pptx, 1), "size_kb": round(pptx_out.stat().st_size / 1024, 1)})

    # 3. Word Manuscript (.docx)
    t0 = time.perf_counter()
    draft = asyncio.run(build_manuscript_draft(proj, steps, language="en"))
    docx_out = exp_dir / "sl_wrky_draft.docx"
    export_manuscript_docx(proj, steps, draft, docx_out)
    t_docx = (time.perf_counter() - t0) * 1000.0
    results.append({"artifact": "Word Draft (.docx)", "category": "Manuscript", "ms": round(t_docx, 1), "size_kb": round(docx_out.stat().st_size / 1024, 1)})

    # 4. Apple HIG Offline HTML Report
    t0 = time.perf_counter()
    html_out = exp_dir / "sl_wrky_report.html"
    plot_specs = {s.figure_id: s for s in build_default_plot_specs(proj.family_name)}
    export_apple_hig_html_report(proj, steps, plot_specs, html_out)
    t_html = (time.perf_counter() - t0) * 1000.0
    results.append({"artifact": "Apple HIG HTML Report", "category": "Report", "ms": round(t_html, 1), "size_kb": round(html_out.stat().st_size / 1024, 1)})

    # 5. RO-Crate v1.1 Provenance JSON-LD
    t0 = time.perf_counter()
    crate_out = exp_dir / "sl_wrky_rocrate.json"
    export_ro_crate_metadata(proj, steps, crate_out)
    t_crate = (time.perf_counter() - t0) * 1000.0
    results.append({"artifact": "RO-Crate v1.1 Provenance", "category": "Provenance", "ms": round(t_crate, 1), "size_kb": round(crate_out.stat().st_size / 1024, 1)})

    # 写入真实实测 TSV
    with (TABLES_DIR / "12_delivery_export_benchmark.tsv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["artifact", "category", "ms", "size_kb"], delimiter="\t")
        w.writeheader()
        w.writerows(results)
    print("Measured delivery benchmark:", results)

    # 绘制 Fig 6b 干净水平条形图
    w_mm, h_mm = _rect_mm("Fig6_AI_Audit_Delivery", "b")
    fig, ax = plt.subplots(figsize=(w_mm / 25.4, h_mm / 25.4))
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    labels = [r["artifact"] for r in results][::-1]
    vals = [r["ms"] for r in results][::-1]
    sizes = [r["size_kb"] for r in results][::-1]
    colors = ["#0072B2", "#14664B", "#AA0033", "#E69F00", "#5C2E7A"][::-1]

    y_pos = list(range(len(labels)))
    bars = ax.barh(y_pos, vals, height=0.58, color=colors, edgecolor="none", alpha=0.92)
    max_v = max(vals) * 1.75
    ax.set_xlim(0, max_v)
    ax.set_yticks(y_pos)
    ax.set_yticklabels(labels, fontsize=6.4, color="#111827")
    ax.set_xlabel("Export generation time on SlWRKY (ms)", fontsize=6.8, fontweight="bold", color="#111827")
    ax.set_title("One-click reproducible delivery outputs", fontsize=7.3, fontweight="bold", color="#0F172A", pad=6)

    for bar, v, sz in zip(bars, vals, sizes):
        ax.text(
            v + max_v * 0.02,
            bar.get_y() + bar.get_height() / 2,
            f"{v:.0f} ms ({sz:.0f} KB)",
            va="center",
            ha="left",
            fontsize=5.6,
            color="#334155",
            fontweight="bold",
        )

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#94A3B8")
    ax.spines["bottom"].set_color("#94A3B8")
    ax.tick_params(axis="x", labelsize=6.2, colors="#334155")
    ax.grid(axis="x", linestyle="--", linewidth=0.45, color="#CBD5E1", alpha=0.7)
    ax.set_axisbelow(True)

    fig.tight_layout(pad=0.6)
    fig.savefig(PANELS_DIR / "fig6_b.pdf", format="pdf", facecolor="white")
    plt.close(fig)
    print("Wrote fig6_b.pdf")


if __name__ == "__main__":
    build_fig1_a()
    build_native_circos_panels()
    build_fig6_b_and_measure_delivery()
