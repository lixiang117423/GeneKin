"""V2 泛基因家族出版级双联矢量渲染器（左：品系×成员 PAV/CNV 热图；右：Heaps 稀疏化曲线 + 品系总拷贝数）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.colors as mcolors
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np

from genekin.contracts.plot import PlotSpec


def render_pangenome_figure(
    data: dict[str, Any],
    spec: PlotSpec,
    out_path: Path,
    fmt: str = "pdf",
) -> Path:
    """渲染泛基因家族 PAV/CNV 热图与 Heaps 定律开放度双联出版图（PDF/SVG/600 DPI PNG）。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    accessions: list[str] = data.get("accessions", [])
    genes: list[dict[str, Any]] = data.get("genes", [])
    heaps = data.get("heaps", {})
    acc_totals: dict[str, int] = data.get("accession_totals", {})

    # 按变异优先排序：Dispensable/Private/CNV 放顶部，Core 放下方，便于一眼看清差异
    order_rank = {"Absent": 0, "Private": 1, "Dispensable": 2, "Soft-core": 3, "Core": 4}
    sorted_genes = sorted(
        genes,
        key=lambda g: (order_rank.get(g["pav_class"], 4), 0 if g.get("has_cnv") else 1, g["gene_id"]),
    )

    n_genes = max(1, len(sorted_genes))
    n_acc = max(1, len(accessions))
    mat = np.zeros((n_genes, n_acc), dtype=float)
    for r_idx, g in enumerate(sorted_genes):
        cns = g.get("copy_numbers", {})
        for c_idx, acc in enumerate(accessions):
            val = int(cns.get(acc, 0))
            mat[r_idx, c_idx] = min(3, val)  # 0=Absent, 1=Single, 2=Dup(2), 3=Multi(>=3)

    width_mm = max(175.0, float(spec.canvas.width_mm))
    height_mm = max(135.0, min(260.0, n_genes * 2.3 + 34.0))

    rc = {
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        "font.family": "sans-serif",
        "font.sans-serif": [spec.typography.latin_font, "DejaVu Sans", "Helvetica"],
    }

    with plt.rc_context(rc):
        fig = plt.figure(figsize=(width_mm / 25.4, height_mm / 25.4), dpi=spec.canvas.dpi, facecolor="#FFFFFF")
        gs = fig.add_gridspec(
            nrows=2,
            ncols=2,
            width_ratios=[1.85, 1.15],
            height_ratios=[1.0, 1.0],
            wspace=0.28,
            hspace=0.34,
            left=0.11,
            right=0.97,
            top=0.91,
            bottom=0.10,
        )
        ax_hm = fig.add_subplot(gs[:, 0])
        ax_heaps = fig.add_subplot(gs[0, 1])
        ax_bar = fig.add_subplot(gs[1, 1])

        cmap = mcolors.ListedColormap(["#E5E7EB", "#0072B2", "#E69F00", "#780018"])
        norm = mcolors.BoundaryNorm([-0.5, 0.5, 1.5, 2.5, 3.5], cmap.N)
        ax_hm.imshow(mat, aspect="auto", cmap=cmap, norm=norm, interpolation="nearest")

        # 标记含内部终止密码子/移码信号的单元（白心圆点）
        for r_idx, g in enumerate(sorted_genes):
            stop_set = set(g.get("internal_stop_accessions", []))
            for c_idx, acc in enumerate(accessions):
                if acc in stop_set:
                    ax_hm.scatter([c_idx], [r_idx], s=10, color="#FFFFFF", edgecolor="#111827", linewidth=0.5, zorder=4)

        ax_hm.set_xticks(range(n_acc))
        ax_hm.set_xticklabels(
            [a.split("_GCA")[0] for a in accessions],
            rotation=35,
            ha="right",
            fontsize=max(5.5, min(7.5, 110 / max(n_acc, 10))),
        )
        ax_hm.set_yticks(range(n_genes))
        ax_hm.set_yticklabels(
            [g["gene_id"] for g in sorted_genes],
            fontsize=max(4.5, min(6.5, 420 / max(n_genes, 40))),
        )
        ax_hm.set_title("Pan-Family PAV & Copy Number Matrix", fontsize=spec.typography.title_pt, fontweight="bold", pad=6)

        handles = [
            mpatches.Patch(facecolor="#E5E7EB", label="0 (Absent)"),
            mpatches.Patch(facecolor="#0072B2", label="1 (Single)"),
            mpatches.Patch(facecolor="#E69F00", label="2 (CNV Gain)"),
            mpatches.Patch(facecolor="#780018", label=">=3 (Multi)"),
        ]
        ax_hm.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=4, frameon=False, fontsize=6.5)

        # 右上：Heaps 稀释曲线
        curve = heaps.get("curve", [])
        if curve:
            xs = [c["n_genomes"] for c in curve]
            pan_m = [c["pan_mean"] for c in curve]
            pan_s = [c["pan_sd"] for c in curve]
            core_m = [c["core_mean"] for c in curve]
            core_s = [c["core_sd"] for c in curve]
            ax_heaps.plot(xs, pan_m, "-o", color="#780018", linewidth=1.6, markersize=3.5, label="Pan-family")
            ax_heaps.fill_between(xs, np.array(pan_m) - np.array(pan_s), np.array(pan_m) + np.array(pan_s), color="#780018", alpha=0.14)
            ax_heaps.plot(xs, core_m, "-s", color="#0072B2", linewidth=1.6, markersize=3.5, label="Core-family")
            ax_heaps.fill_between(xs, np.array(core_m) - np.array(core_s), np.array(core_m) + np.array(core_s), color="#0072B2", alpha=0.14)
        ax_heaps.set_xlabel("Number of Genomes (n)", fontsize=spec.typography.label_pt + 0.5)
        ax_heaps.set_ylabel("Family Orthogroups", fontsize=spec.typography.label_pt + 0.5)
        ax_heaps.set_title(
            f"Heaps Curve (α = {heaps.get('alpha', 0)}, {heaps.get('openness', '')})",
            fontsize=spec.typography.title_pt,
            fontweight="bold",
        )
        ax_heaps.legend(frameon=False, fontsize=6.5)
        ax_heaps.spines["top"].set_visible(False)
        ax_heaps.spines["right"].set_visible(False)

        # 右下：各品系家族总拷贝数
        short_names = [a.split("_GCA")[0] for a in accessions]
        totals = [acc_totals.get(a, 0) for a in accessions]
        bars = ax_bar.barh(short_names, totals, color="#14664B", height=0.6)
        for b, v in zip(bars, totals):
            ax_bar.text(v + 0.5, b.get_y() + b.get_height() / 2, str(v), va="center", fontsize=6.5)
        ax_bar.invert_yaxis()
        ax_bar.set_xlabel("Total Detected Copies", fontsize=spec.typography.label_pt + 0.5)
        ax_bar.set_title("Per-Accession Copy Number", fontsize=spec.typography.title_pt, fontweight="bold")
        ax_bar.spines["top"].set_visible(False)
        ax_bar.spines["right"].set_visible(False)

        fig.suptitle(
            f"{data.get('species_name', '')} {data.get('family_name', '')} Pan-Genome Family Atlas (n = {n_acc})",
            fontsize=spec.typography.title_pt + 1.5,
            fontweight="bold",
            y=0.965,
        )
        save_kw: dict[str, Any] = {"format": fmt.lower(), "facecolor": "#FFFFFF"}
        if fmt.lower() == "png":
            save_kw["dpi"] = spec.canvas.dpi
        fig.savefig(str(out_path), **save_kw)
        plt.close(fig)
    return out_path
