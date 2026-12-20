"""基于 Matplotlib（MIT/PSF）的声明式多轨复合图出版级渲染器（PDF / SVG / 600 DPI PNG）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt

from genekin.contracts.plot import PlotSpec


def render_composite_figure(
    composite_data: dict[str, Any],
    spec: PlotSpec,
    out_path: Path,
    fmt: str = "pdf",
) -> Path:
    """按 PlotSpec JSON 物理毫米尺寸渲染四合一出版级复合矢量图（树 + 标签 + 结构域 + 基因结构）。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = composite_data.get("rows", [])
    n_rows = max(1, len(rows))
    tree_layout = composite_data.get("tree_layout", {})
    max_prot = max(1, int(composite_data.get("max_protein_length", 1)))
    max_gene = max(1, int(composite_data.get("max_gene_length", 1)))

    # 严格按物理毫米尺寸换算英寸；若 72+ 基因高度不足则按每行至少 2.3 mm 自适应保可读性
    width_mm = float(spec.canvas.width_mm)
    min_height_mm = max(float(spec.canvas.height_mm), n_rows * 2.4 + 26.0)
    width_in = width_mm / 25.4
    height_in = min_height_mm / 25.4

    rc_override = {
        "pdf.fonttype": 42,  # 矢量文字 TrueType 嵌入，支持 Illustrator 二次编辑
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        "font.family": "sans-serif",
        "font.sans-serif": [spec.typography.latin_font, "DejaVu Sans", "Helvetica"],
    }

    with plt.rc_context(rc_override):
        fig = plt.figure(figsize=(width_in, height_in), dpi=spec.canvas.dpi, facecolor=spec.canvas.background)
        gs = fig.add_gridspec(
            nrows=1,
            ncols=4,
            width_ratios=[2.3, 0.95, 1.85, 2.1],
            wspace=0.06,
            left=0.03,
            right=0.98,
            top=0.93,
            bottom=0.08,
        )
        ax_tree = fig.add_subplot(gs[0, 0])
        ax_label = fig.add_subplot(gs[0, 1], sharey=ax_tree)
        ax_dom = fig.add_subplot(gs[0, 2], sharey=ax_tree)
        ax_gene = fig.add_subplot(gs[0, 3], sharey=ax_tree)

        group_colors = {
            "Group I": "#0072B2",
            "Group II": "#E69F00",
            "Group III": "#009E73",
            "Group IV": "#CC79A7",
            "Group V": "#D55E00",
            "Control": "#999999",
            **spec.group_colors,
        }
        default_color = "#0072B2"
        label_pt = max(5.0, min(spec.typography.label_pt, 6.2 if n_rows > 50 else 7.5))

        # 1. 系统发育树轨道
        for edge in tree_layout.get("edges", []):
            grp = edge.get("group", "Group I")
            color = group_colors.get(grp, "#334155")
            x1, y1, x2, y2 = edge["x1"], edge["y1"], edge["x2"], edge["y2"]
            ax_tree.plot([x1, x1], [y1, y2], color=color, linewidth=0.7, solid_capstyle="round")
            ax_tree.plot([x1, x2], [y2, y2], color=color, linewidth=0.7, solid_capstyle="round")

        for node in tree_layout.get("internal_nodes", []):
            if float(node.get("support", 0.0)) >= spec.bootstrap_threshold:
                ax_tree.scatter(
                    [node["x"]],
                    [node["y"]],
                    s=5.5,
                    color="#1f2937",
                    zorder=4,
                    linewidths=0,
                )

        ax_tree.set_xlim(-0.02, 1.04)
        ax_tree.set_ylim(n_rows - 0.3, -0.7)
        ax_tree.set_title("Phylogeny", fontsize=spec.typography.title_pt, fontweight="bold", pad=6)
        ax_tree.axis("off")

        # 2. 亚家族色带 + 重命名基因名轨道
        for row in rows:
            y = row["row_index"]
            grp = row.get("group", "Group I")
            color = group_colors.get(grp, default_color)
            ax_label.add_patch(
                mpatches.Rectangle((0.0, y - 0.36), 0.14, 0.72, facecolor=color, edgecolor="none")
            )
            ax_label.text(
                0.20,
                y,
                row["renamed_id"],
                va="center",
                ha="left",
                fontsize=label_pt,
                color="#111827",
            )
        ax_label.set_xlim(0.0, 1.0)
        ax_label.set_title("Member", fontsize=spec.typography.title_pt, fontweight="bold", pad=6)
        ax_label.axis("off")

        # 3. Pfam / CDD 结构域轨道
        for row in rows:
            y = row["row_index"]
            grp = row.get("group", "Group I")
            color = group_colors.get(grp, default_color)
            plen = max(1, int(row.get("protein_length", 1)))
            ax_dom.plot([0, plen], [y, y], color="#cbd5e1", linewidth=0.9, zorder=1)
            for dom in row.get("domains", []):
                start = int(dom.get("env_from", 0))
                width = max(8, int(dom.get("env_to", start)) - start)
                ax_dom.add_patch(
                    mpatches.FancyBboxPatch(
                        (start, y - 0.30),
                        width,
                        0.60,
                        boxstyle="round,pad=0.02,rounding_size=4",
                        facecolor=color,
                        edgecolor="#ffffff",
                        linewidth=0.35,
                        zorder=3,
                    )
                )

        ax_dom.set_xlim(0, max_prot * 1.05)
        ax_dom.set_title("Pfam Domains (aa)", fontsize=spec.typography.title_pt, fontweight="bold", pad=6)
        ax_dom.spines["top"].set_visible(False)
        ax_dom.spines["right"].set_visible(False)
        ax_dom.spines["left"].set_visible(False)
        ax_dom.set_yticks([])
        ax_dom.tick_params(axis="x", labelsize=spec.typography.tick_pt, length=2.5)

        # 4. 5'->3' 外显子 (CDS) / UTR / 内含子基因结构轨道
        for row in rows:
            y = row["row_index"]
            grp = row.get("group", "Group I")
            color = group_colors.get(grp, default_color)
            glen = int(row.get("gene_length", 0))
            if glen <= 0:
                continue
            ax_gene.plot([0, glen], [y, y], color="#94a3b8", linewidth=0.8, zorder=1)
            for utr in row.get("utr", []):
                ax_gene.add_patch(
                    mpatches.Rectangle(
                        (utr["start"], y - 0.16),
                        max(15, utr["end"] - utr["start"]),
                        0.32,
                        facecolor="#94a3b8",
                        edgecolor="none",
                        zorder=2,
                    )
                )
            for cds in row.get("cds", []):
                ax_gene.add_patch(
                    mpatches.Rectangle(
                        (cds["start"], y - 0.30),
                        max(20, cds["end"] - cds["start"]),
                        0.60,
                        facecolor=color,
                        edgecolor="#ffffff",
                        linewidth=0.25,
                        zorder=3,
                    )
                )

        ax_gene.set_xlim(0, max_gene * 1.05)
        ax_gene.set_title("Gene Structure (5'->3' bp)", fontsize=spec.typography.title_pt, fontweight="bold", pad=6)
        ax_gene.spines["top"].set_visible(False)
        ax_gene.spines["right"].set_visible(False)
        ax_gene.spines["left"].set_visible(False)
        ax_gene.set_yticks([])
        ax_gene.tick_params(axis="x", labelsize=spec.typography.tick_pt, length=2.5)

        # 总标题与底部图例
        clean_title = spec.title.replace("Motifs, ", "")
        fig.suptitle(
            clean_title,
            fontsize=spec.typography.title_pt + 1.5,
            fontweight="bold",
            y=0.975,
            color="#111827",
        )
        present_groups = sorted({r.get("group", "Group I") for r in rows})
        handles = [
            mpatches.Patch(facecolor=group_colors.get(g, default_color), label=g)
            for g in present_groups
        ]
        handles.append(mpatches.Patch(facecolor="#94a3b8", label="UTR"))
        fig.legend(
            handles=handles,
            loc="lower center",
            ncol=min(len(handles), 6),
            frameon=False,
            fontsize=spec.typography.tick_pt + 0.5,
            bbox_to_anchor=(0.5, 0.01),
        )

        save_kwargs: dict[str, Any] = {"format": fmt.lower(), "facecolor": spec.canvas.background}
        if fmt.lower() == "png":
            save_kwargs["dpi"] = spec.canvas.dpi
        fig.savefig(str(out_path), **save_kwargs)
        plt.close(fig)

    return out_path
