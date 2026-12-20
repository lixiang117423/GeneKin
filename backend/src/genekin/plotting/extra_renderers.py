"""M6/M7/M8/M9 出版级矢量图表渲染器（PDF/SVG/600 DPI PNG，TrueType 嵌入，精确毫米尺寸）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from genekin.contracts.plot import PlotSpec


def _rc(spec: PlotSpec) -> dict[str, Any]:
    return {
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        "font.family": "sans-serif",
        "font.sans-serif": [spec.typography.latin_font, "DejaVu Sans", "Helvetica"],
    }


def render_synteny_figure(data: dict[str, Any], spec: PlotSpec, out_path: Path, fmt: str = "pdf") -> Path:
    """Fig 3：染色体物理分布与五类基因复制模式双联出版图。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w_in = float(spec.canvas.width_mm) / 25.4
    h_in = max(95.0, float(spec.canvas.height_mm) * 0.65) / 25.4

    with plt.rc_context(_rc(spec)):
        fig, (ax1, ax2) = plt.subplots(
            1, 2, figsize=(w_in, h_in), dpi=spec.canvas.dpi,
            gridspec_kw={"width_ratios": [1.7, 1.0], "wspace": 0.28},
            facecolor=spec.canvas.background,
        )
        chrom_lengths: dict[str, int] = data.get("chrom_lengths", {})
        members: list[dict[str, Any]] = data.get("members", [])
        chroms = sorted(chrom_lengths.keys(), key=lambda c: (0, int(c)) if c.isdigit() else (1, c))
        mode_colors = {
            "WGD_Segmental": "#0072B2",
            "TD": "#D55E00",
            "PD": "#E69F00",
            "DSD": "#009E73",
            "Singleton": "#999999",
        }

        for idx, chrom in enumerate(chroms):
            clen_mb = chrom_lengths[chrom] / 1e6
            ax1.plot([idx, idx], [0, clen_mb], color="#cbd5e1", linewidth=6, solid_capstyle="round", zorder=1)
        for m in members:
            if m["chrom"] not in chroms:
                continue
            cx = chroms.index(m["chrom"])
            pos_mb = m["start"] / 1e6
            col = mode_colors.get(m.get("primary_mode", "Singleton"), "#0072B2")
            ax1.scatter([cx], [pos_mb], s=26, color=col, edgecolor="white", linewidth=0.4, zorder=3)

        ax1.set_xticks(range(len(chroms)))
        ax1.set_xticklabels([f"Chr{c}" if c.isdigit() else c for c in chroms], fontsize=spec.typography.tick_pt + 1)
        ax1.set_ylabel("Physical Position (Mb)", fontsize=spec.typography.label_pt + 1)
        ax1.set_title("Chromosomal Distribution", fontsize=spec.typography.title_pt, fontweight="bold")
        ax1.invert_yaxis()
        ax1.spines["top"].set_visible(False)
        ax1.spines["right"].set_visible(False)

        mode_counts: dict[str, int] = data.get("member_mode_counts", {})
        labels = [k for k in ("WGD_Segmental", "TD", "PD", "DSD", "Singleton") if k in mode_counts]
        vals = [mode_counts[k] for k in labels]
        cols = [mode_colors[k] for k in labels]
        bars = ax2.barh(labels, vals, color=cols, height=0.58)
        for bar, v in zip(bars, vals):
            ax2.text(v + 0.6, bar.get_y() + bar.get_height() / 2, str(v), va="center", fontsize=spec.typography.label_pt)
        ax2.set_xlabel("Gene Count", fontsize=spec.typography.label_pt + 1)
        ax2.set_title("Duplication Modes", fontsize=spec.typography.title_pt, fontweight="bold")
        ax2.invert_yaxis()
        ax2.spines["top"].set_visible(False)
        ax2.spines["right"].set_visible(False)

        fig.suptitle(spec.title, fontsize=spec.typography.title_pt + 1.2, fontweight="bold", y=0.98)
        fig.subplots_adjust(top=0.84, bottom=0.14, left=0.09, right=0.96)
        save_kw: dict[str, Any] = {"format": fmt.lower(), "facecolor": spec.canvas.background}
        if fmt.lower() == "png":
            save_kw["dpi"] = spec.canvas.dpi
        fig.savefig(str(out_path), **save_kw)
        plt.close(fig)
    return out_path


def render_kaks_figure(data: dict[str, Any], spec: PlotSpec, out_path: Path, fmt: str = "pdf") -> Path:
    """Fig 5：Ka/Ks 选择压力散点/分布与 WGD 锚定对 Ks 分布双联图（含 Ks=2.0 饱和警戒线）。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w_in = float(spec.canvas.width_mm) / 25.4
    h_in = float(spec.canvas.height_mm) / 25.4

    with plt.rc_context(_rc(spec)):
        fig, (ax1, ax2) = plt.subplots(
            1, 2, figsize=(w_in, h_in), dpi=spec.canvas.dpi,
            gridspec_kw={"wspace": 0.28}, facecolor=spec.canvas.background,
        )
        pairs: list[dict[str, Any]] = data.get("pairs", [])
        valid = [p for p in pairs if not p.get("saturated") and p.get("ka_ks") is not None]
        sat = [p for p in pairs if p.get("saturated")]

        ax1.scatter(
            [p["ks"] for p in valid],
            [p["ka"] for p in valid],
            c="#0072B2", s=20, alpha=0.8, label=f"Valid (n={len(valid)})",
        )
        if sat:
            ax1.scatter(
                [min(p["ks"], 2.35) for p in sat],
                [min(p["ka"], 1.5) for p in sat],
                c="#999999", marker="x", s=22, alpha=0.7, label=f"Saturated Ks>2 (n={len(sat)})",
            )
        ax1.axvline(2.0, color="#CC0044", linestyle="--", linewidth=1.0, label="Ks = 2.0 saturation")
        ax1.set_xlabel("Synonymous Substitution Rate (Ks)", fontsize=spec.typography.label_pt + 1)
        ax1.set_ylabel("Non-synonymous Rate (Ka)", fontsize=spec.typography.label_pt + 1)
        ax1.set_title("Ka vs Ks (G5 Guardrail)", fontsize=spec.typography.title_pt, fontweight="bold")
        ax1.legend(frameon=False, fontsize=spec.typography.tick_pt)
        ax1.spines["top"].set_visible(False)
        ax1.spines["right"].set_visible(False)

        kaks_vals = [p["ka_ks"] for p in valid]
        if kaks_vals:
            ax2.hist(kaks_vals, bins=min(18, max(6, len(kaks_vals) // 3)), color="#009E73", edgecolor="white", alpha=0.88)
        ax2.axvline(1.0, color="#CC0044", linestyle="--", linewidth=1.0, label="Neutral (Ka/Ks = 1)")
        ax2.set_xlabel("Ka / Ks Ratio", fontsize=spec.typography.label_pt + 1)
        ax2.set_ylabel("Paralog Pair Count", fontsize=spec.typography.label_pt + 1)
        ax2.set_title("Selection Pressure Distribution", fontsize=spec.typography.title_pt, fontweight="bold")
        ax2.legend(frameon=False, fontsize=spec.typography.tick_pt)
        ax2.spines["top"].set_visible(False)
        ax2.spines["right"].set_visible(False)

        fig.suptitle(spec.title, fontsize=spec.typography.title_pt + 1.2, fontweight="bold", y=0.98)
        fig.subplots_adjust(top=0.82, bottom=0.18, left=0.09, right=0.97)
        save_kw: dict[str, Any] = {"format": fmt.lower(), "facecolor": spec.canvas.background}
        if fmt.lower() == "png":
            save_kw["dpi"] = spec.canvas.dpi
        fig.savefig(str(out_path), **save_kw)
        plt.close(fig)
    return out_path


def render_promoter_figure(data: dict[str, Any], spec: PlotSpec, out_path: Path, fmt: str = "pdf") -> Path:
    """Fig 6：上游 2 kb 启动子四大类顺式元件汇总与 Top 元件分布双联图。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w_in = float(spec.canvas.width_mm) / 25.4
    h_in = max(85.0, float(spec.canvas.height_mm) * 0.72) / 25.4

    with plt.rc_context(_rc(spec)):
        fig, (ax1, ax2) = plt.subplots(
            1, 2, figsize=(w_in, h_in), dpi=spec.canvas.dpi,
            gridspec_kw={"width_ratios": [1.0, 1.5], "wspace": 0.30},
            facecolor=spec.canvas.background,
        )
        cat_totals: dict[str, int] = data.get("category_totals", {})
        cats = ["Light", "Hormone", "Stress", "Development"]
        cat_vals = [cat_totals.get(c, 0) for c in cats]
        cat_cols = ["#E69F00", "#0072B2", "#CC0044", "#009E73"]
        bars1 = ax1.bar(cats, cat_vals, color=cat_cols, width=0.55)
        for b, v in zip(bars1, cat_vals):
            ax1.text(b.get_x() + b.get_width() / 2, v + max(cat_vals + [1]) * 0.02, str(v), ha="center", fontsize=spec.typography.label_pt)
        ax1.set_ylabel("Total Cis-Element Sites", fontsize=spec.typography.label_pt + 1)
        ax1.set_title(f"4 Functional Categories (GC {data.get('gc_content_pct', 0)}%)", fontsize=spec.typography.title_pt, fontweight="bold")
        ax1.tick_params(axis="x", labelsize=spec.typography.tick_pt + 0.5)
        ax1.spines["top"].set_visible(False)
        ax1.spines["right"].set_visible(False)

        top_elems: list[dict[str, Any]] = data.get("top_elements", [])[:10]
        names = [e["name"] for e in top_elems]
        cnts = [e["count"] for e in top_elems]
        bars2 = ax2.barh(names, cnts, color="#14664B", height=0.62)
        for b, v in zip(bars2, cnts):
            ax2.text(v + max(cnts + [1]) * 0.02, b.get_y() + b.get_height() / 2, str(v), va="center", fontsize=spec.typography.label_pt)
        ax2.invert_yaxis()
        ax2.set_xlabel("Site Count across Family Promoters (2 kb)", fontsize=spec.typography.label_pt + 1)
        ax2.set_title("Top Enriched Cis-Elements", fontsize=spec.typography.title_pt, fontweight="bold")
        ax2.spines["top"].set_visible(False)
        ax2.spines["right"].set_visible(False)

        fig.suptitle(spec.title, fontsize=spec.typography.title_pt + 1.2, fontweight="bold", y=0.98)
        fig.subplots_adjust(top=0.82, bottom=0.16, left=0.09, right=0.97)
        save_kw: dict[str, Any] = {"format": fmt.lower(), "facecolor": spec.canvas.background}
        if fmt.lower() == "png":
            save_kw["dpi"] = spec.canvas.dpi
        fig.savefig(str(out_path), **save_kw)
        plt.close(fig)
    return out_path
