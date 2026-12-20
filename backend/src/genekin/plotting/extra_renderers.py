"""M2-M3 / M4 / M6 / M7 / M8 出版级矢量图表渲染器（PDF/SVG/PNG，TrueType 嵌入，精确毫米尺寸）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any
import math

import matplotlib

matplotlib.use("Agg")
import matplotlib.colors as mcolors
import matplotlib.patches as mpatches
import matplotlib.path as mpath
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec

from genekin.contracts.plot import PlotSpec


_DEFAULT_GROUP_COLORS: dict[str, str] = {
    "Group I": "#0072B2",
    "Group II": "#E69F00",
    "Group III": "#009E73",
    "Group IV": "#CC79A7",
    "Group V": "#D55E00",
    "Group VI": "#56B4E9",
    "Control": "#999999",
}


def _resolve_group_color(spec: PlotSpec, group: str) -> str:
    return spec.group_colors.get(group) or _DEFAULT_GROUP_COLORS.get(group, "#475569")


def _rc(spec: PlotSpec) -> dict[str, Any]:
    return {
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        "font.family": "sans-serif",
        "font.sans-serif": [spec.typography.latin_font, "DejaVu Sans", "Helvetica"],
    }


def _save_fig(fig: Any, out_path: Path, spec: PlotSpec, fmt: str, preview_dpi: int | None = None) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    save_kw: dict[str, Any] = {"format": fmt.lower(), "facecolor": spec.canvas.background}
    if fmt.lower() == "png":
        save_kw["dpi"] = preview_dpi if preview_dpi is not None else spec.canvas.dpi
    fig.savefig(str(out_path), **save_kw)
    plt.close(fig)
    return out_path


def render_properties_figure(
    data: dict[str, Any],
    spec: PlotSpec,
    out_path: Path,
    fmt: str = "pdf",
    preview_dpi: int | None = None,
) -> Path:
    """M2–M3：染色体成员分布、蛋白长度 vs 等电点（pI）与 GRAVY 亲疏水性三联出版图。"""
    w_in = max(175.0, float(spec.canvas.width_mm)) / 25.4
    h_in = 78.0 / 25.4
    rows: list[dict[str, Any]] = data.get("rows", [])
    chrom_dist: dict[str, int] = data.get("chrom_distribution", {})

    with plt.rc_context(_rc(spec)):
        fig, (ax1, ax2, ax3) = plt.subplots(
            1,
            3,
            figsize=(w_in, h_in),
            dpi=preview_dpi or spec.canvas.dpi,
            gridspec_kw={"width_ratios": [1.0, 1.35, 1.0], "wspace": 0.34},
            facecolor=spec.canvas.background,
        )

        # Panel a: Chromosomal distribution
        chroms = sorted(chrom_dist.keys(), key=lambda c: (0, int(c)) if c.isdigit() else (1, c))
        counts = [chrom_dist[c] for c in chroms]
        if chroms:
            bars = ax1.bar(
                [f"Chr{c}" if c.isdigit() else c for c in chroms],
                counts,
                color="#14664B",
                width=0.58,
            )
            ymax = max(counts + [1])
            for bar, v in zip(bars, counts):
                ax1.text(
                    bar.get_x() + bar.get_width() / 2,
                    v + ymax * 0.03,
                    str(v),
                    ha="center",
                    va="bottom",
                    fontsize=spec.typography.tick_pt,
                )
            ax1.set_ylim(0, ymax * 1.18)
        ax1.set_ylabel("Gene Count", fontsize=spec.typography.label_pt + 0.5)
        ax1.set_title("a  Chromosomal Counts", loc="left", fontsize=spec.typography.title_pt, fontweight="bold")
        if len(chroms) > 6:
            ax1.tick_params(axis="x", labelsize=max(5.5, spec.typography.tick_pt - 0.8))
            for lbl in ax1.get_xticklabels():
                lbl.set_rotation(45)
                lbl.set_ha("right")
        else:
            ax1.tick_params(axis="x", labelsize=spec.typography.tick_pt)
        ax1.spines["top"].set_visible(False)
        ax1.spines["right"].set_visible(False)

        # Panel b: Length vs pI colored by protein stability
        stable_rows = [r for r in rows if r.get("stable") is True]
        unstable_rows = [r for r in rows if r.get("stable") is not True]
        if unstable_rows:
            ax2.scatter(
                [r["length_aa"] for r in unstable_rows],
                [r["pi"] for r in unstable_rows],
                c="#0072B2",
                s=22,
                alpha=0.82,
                edgecolor="white",
                linewidth=0.35,
                label=f"Unstable (n={len(unstable_rows)})",
            )
        if stable_rows:
            ax2.scatter(
                [r["length_aa"] for r in stable_rows],
                [r["pi"] for r in stable_rows],
                c="#E69F00",
                marker="D",
                s=28,
                alpha=0.92,
                edgecolor="white",
                linewidth=0.35,
                label=f"Stable (n={len(stable_rows)})",
            )
        ax2.axhline(7.0, color="#94a3b8", linestyle="--", linewidth=0.9)
        ax2.set_xlabel("Protein Length (aa)", fontsize=spec.typography.label_pt + 0.5)
        ax2.set_ylabel("Isoelectric Point (pI)", fontsize=spec.typography.label_pt + 0.5)
        ax2.set_title("b  Length vs. pI", loc="left", fontsize=spec.typography.title_pt, fontweight="bold")
        ax2.legend(frameon=False, fontsize=spec.typography.tick_pt, loc="upper right")
        ax2.spines["top"].set_visible(False)
        ax2.spines["right"].set_visible(False)

        # Panel c: GRAVY distribution
        gravys = [float(r["gravy"]) for r in rows if r.get("gravy") is not None]
        if gravys:
            hist_counts, _, _ = ax3.hist(
                gravys,
                bins=min(14, max(6, len(gravys) // 5)),
                color="#009E73",
                edgecolor="white",
                alpha=0.88,
            )
            mean_g = sum(gravys) / len(gravys)
            ax3.set_ylim(0, max(float(max(hist_counts)) * 1.32, 1.0))
            ax3.axvline(mean_g, color="#CC0044", linestyle="--", linewidth=1.0, label=f"Mean = {mean_g:.2f}")
            leg_loc = "upper left" if mean_g < 0 else "upper right"
            ax3.legend(frameon=False, fontsize=spec.typography.tick_pt, loc=leg_loc)
        ax3.axvline(0.0, color="#64748b", linestyle=":", linewidth=0.9)
        ax3.set_xlabel("GRAVY Score", fontsize=spec.typography.label_pt + 0.5)
        ax3.set_ylabel("Protein Count", fontsize=spec.typography.label_pt + 0.5)
        ax3.set_title("c  Hydropathicity (GRAVY)", loc="left", fontsize=spec.typography.title_pt - 0.3, fontweight="bold")
        ax3.spines["top"].set_visible(False)
        ax3.spines["right"].set_visible(False)

        fig.suptitle(spec.title, fontsize=spec.typography.title_pt + 1.0, fontweight="bold", y=0.98)
        bottom_pad = 0.24 if len(chroms) > 6 else 0.19
        fig.subplots_adjust(top=0.80, bottom=bottom_pad, left=0.07, right=0.95)
        return _save_fig(fig, out_path, spec, fmt, preview_dpi=preview_dpi)


def render_phylo_figure(
    data: dict[str, Any],
    spec: PlotSpec,
    out_path: Path,
    fmt: str = "pdf",
    preview_dpi: int | None = None,
) -> Path:
    """M4（Fig 2）：最大似然系统发育树与亚家族组成双联出版图。"""
    rows: list[dict[str, Any]] = data.get("rows", [])
    tree_layout: dict[str, Any] = data.get("tree_layout", {})
    edges: list[dict[str, Any]] = tree_layout.get("edges", [])
    internal_nodes: list[dict[str, Any]] = tree_layout.get("internal_nodes", [])

    n_rows = max(1, len(rows))
    w_in = max(165.0, float(spec.canvas.width_mm)) / 25.4
    h_in = max(115.0, min(240.0, 26.0 + n_rows * 2.45)) / 25.4

    with plt.rc_context(_rc(spec)):
        fig, (ax1, ax2) = plt.subplots(
            1,
            2,
            figsize=(w_in, h_in),
            dpi=preview_dpi or spec.canvas.dpi,
            gridspec_kw={"width_ratios": [2.25, 1.0], "wspace": 0.28},
            facecolor=spec.canvas.background,
        )

        # Panel a: ML Phylogram
        for e in edges:
            col = _resolve_group_color(spec, str(e.get("group", "")))
            ax1.plot([e["x1"], e["x1"], e["x2"]], [e["y1"], e["y2"], e["y2"]], color=col, linewidth=0.9)

        sup_nodes = [n for n in internal_nodes if float(n.get("support", 0)) >= spec.bootstrap_threshold]
        if sup_nodes:
            ax1.scatter(
                [n["x"] for n in sup_nodes],
                [n["y"] for n in sup_nodes],
                s=10,
                color="#1f2937",
                zorder=4,
                label=f"Support ≥ {int(spec.bootstrap_threshold)}%",
            )

        leaf_fs = max(4.8, min(7.2, 340.0 / max(n_rows, 25)))
        for r in rows:
            y = float(r["row_index"])
            col = _resolve_group_color(spec, str(r.get("group", "")))
            ax1.scatter([1.015], [y], s=14, color=col, marker="s", zorder=3)
            ax1.text(1.045, y, str(r["renamed_id"]), va="center", ha="left", fontsize=leaf_fs, color="#111827")

        ax1.set_xlim(-0.02, 1.32)
        ax1.set_ylim(n_rows + 3.8, -1.0)
        ax1.set_title("a  Maximum-Likelihood Phylogeny", loc="left", fontsize=spec.typography.title_pt, fontweight="bold")
        if sup_nodes:
            ax1.legend(frameon=False, fontsize=spec.typography.tick_pt, loc="lower left")
        ax1.axis("off")

        # Panel b: Subfamily composition bar chart
        counts_map: dict[str, int] = {}
        for r in rows:
            grp = str(r.get("group", "Group I"))
            counts_map[grp] = counts_map.get(grp, 0) + 1
        ordered_grps = sorted(counts_map.keys())
        vals = [counts_map[g] for g in ordered_grps]
        cols = [_resolve_group_color(spec, g) for g in ordered_grps]
        bars = ax2.barh(ordered_grps, vals, color=cols, height=0.52)
        xmax = max(vals + [1])
        for bar, v in zip(bars, vals):
            pct = (v / n_rows) * 100.0
            ax2.text(
                v + xmax * 0.03,
                bar.get_y() + bar.get_height() / 2,
                f"{v} ({pct:.1f}%)",
                va="center",
                fontsize=spec.typography.label_pt,
            )
        ax2.set_xlim(0, xmax * 1.48)
        ax2.invert_yaxis()
        ax2.tick_params(axis="y", labelsize=spec.typography.tick_pt + 0.5)
        ax2.tick_params(axis="x", labelsize=spec.typography.tick_pt)
        ax2.set_xlabel("Member Count", fontsize=spec.typography.label_pt + 0.5)
        ax2.set_title("b  Subfamily Composition", loc="left", fontsize=spec.typography.title_pt, fontweight="bold")
        ax2.spines["top"].set_visible(False)
        ax2.spines["right"].set_visible(False)

        fig.suptitle(spec.title, fontsize=spec.typography.title_pt + 1.0, fontweight="bold", y=0.985)
        fig.subplots_adjust(top=0.91, bottom=0.07, left=0.03, right=0.96)
        return _save_fig(fig, out_path, spec, fmt, preview_dpi=preview_dpi)


_TBTOOLS_DENSITY_CMAP = mcolors.LinearSegmentedColormap.from_list(
    "tbtools_density",
    ["#F1F5F9", "#FDE68A", "#F59E0B", "#EA580C", "#B91C1C"],
)

_TBTOOLS_CHR_FILLS = (
    "#DCE8F5",
    "#D9EFE6",
    "#F5E8D8",
    "#E9E1F5",
    "#F5DFE3",
    "#E3F0D9",
    "#F2ECD5",
    "#DDEBF0",
)


def _format_chr_label(chrom: str) -> str:
    return f"Chr{chrom}" if chrom.isdigit() else chrom


def _resolve_density_bins(
    data: dict[str, Any],
    chroms: list[str],
    chrom_lengths: dict[str, int],
    members: list[dict[str, Any]],
) -> tuple[dict[str, list[int]], int]:
    """读取或即时回退计算每染色体窗口基因密度（兼容旧缓存 JSON）。"""
    window_bp = int(data.get("density_window_bp", 1_000_000) or 1_000_000)
    raw = data.get("gene_density")
    if isinstance(raw, dict) and any(isinstance(raw.get(c), list) and len(raw[c]) > 0 for c in chroms):
        out: dict[str, list[int]] = {}
        for c in chroms:
            vals = raw.get(c)
            if isinstance(vals, list) and vals:
                out[c] = [int(v) for v in vals]
            else:
                n_bins = max(4, (max(1, chrom_lengths[c]) + window_bp - 1) // window_bp)
                out[c] = [0] * n_bins
        return out, window_bp

    out = {}
    for c in chroms:
        n_bins = max(4, (max(1, chrom_lengths[c]) + window_bp - 1) // window_bp)
        out[c] = [0] * n_bins
    for m in members:
        c = m.get("chrom")
        if c in out:
            idx = min(len(out[c]) - 1, max(0, int(m.get("start", 0)) // window_bp))
            out[c][idx] += 1
    return out, window_bp


def _spread_circular_angles(clock_degs: list[float], min_sep_deg: float) -> list[float]:
    """在 [0, 360) 顺时针圆周上执行严格保序最小间距投影（硬保证零重叠）。"""
    n = len(clock_degs)
    if n <= 1:
        return list(clock_degs)
    order = sorted(range(n), key=lambda i: clock_degs[i])
    sorted_vals = [clock_degs[i] for i in order]
    eff_sep = min(min_sep_deg, 348.0 / n)

    # 在最大自然空隙处切开圆周，避免边界拥挤
    gaps = [
        ((sorted_vals[(i + 1) % n] - sorted_vals[i]) % 360.0, i)
        for i in range(n)
    ]
    cut_after = max(gaps, key=lambda x: x[0])[1]
    start_idx = (cut_after + 1) % n

    # 展开到线性单调区间 [0, 360)
    origin = sorted_vals[start_idx]
    linear_order = [order[(start_idx + k) % n] for k in range(n)]
    unwrapped = [((sorted_vals[(start_idx + k) % n] - origin) % 360.0) for k in range(n)]

    # 双向保序投影（PAVA 思想），严格保证 pos[k+1] - pos[k] >= eff_sep
    # 构造带最小间隔偏移的序列 y[k] = unwrapped[k] - k * eff_sep，做非递减保序回归
    y = [unwrapped[k] - k * eff_sep for k in range(n)]
    blocks: list[list[Any]] = []  # [sum_val, count, start_k, end_k]
    for k, val in enumerate(y):
        blocks.append([val, 1, k, k])
        while len(blocks) >= 2 and (blocks[-2][0] / blocks[-2][1]) > (blocks[-1][0] / blocks[-1][1]):
            b2 = blocks.pop()
            b1 = blocks.pop()
            blocks.append([b1[0] + b2[0], b1[1] + b2[1], b1[2], b2[3]])

    projected = [0.0] * n
    for s_val, cnt, k0, k1 in blocks:
        avg = s_val / cnt
        for k in range(k0, k1 + 1):
            projected[k] = avg + k * eff_sep

    # 若展开跨度超出 360 - eff_sep，则按比例压缩回安全圆周区间
    span = projected[-1] - projected[0]
    max_span = 360.0 - eff_sep
    if span > max_span and span > 1e-6:
        mid = 0.5 * (projected[0] + projected[-1])
        scale = max_span / span
        projected = [mid + (p - mid) * scale for p in projected]
        # 压缩后做一次前向夹紧保障硬下界
        for k in range(1, n):
            if projected[k] - projected[k - 1] < eff_sep * 0.99:
                projected[k] = projected[k - 1] + eff_sep * 0.99

    result = [0.0] * n
    for k, orig_idx in enumerate(linear_order):
        result[orig_idx] = (origin + projected[k]) % 360.0
    return result


def _draw_mode_breakdown(
    ax: Any,
    data: dict[str, Any],
    spec: PlotSpec,
    mode_colors: dict[str, str],
    mode_display: dict[str, str],
) -> None:
    """绘制紧凑型五类基因复制模式汇总条形图。"""
    mode_counts: dict[str, int] = data.get("member_mode_counts", {})
    keys = [k for k in ("WGD_Segmental", "TD", "PD", "DSD", "Singleton") if k in mode_counts]
    labels = [mode_display[k] for k in keys]
    vals = [mode_counts[k] for k in keys]
    cols = [mode_colors[k] for k in keys]
    bars = ax.barh(labels, vals, color=cols, height=0.58)
    xmax = max(vals + [1])
    for bar, v in zip(bars, vals):
        ax.text(
            v + xmax * 0.04,
            bar.get_y() + bar.get_height() / 2,
            str(v),
            va="center",
            fontsize=spec.typography.tick_pt + 0.3,
            color="#0F172A",
        )
    ax.set_xlim(0, xmax * 1.32)
    ax.tick_params(axis="y", labelsize=spec.typography.tick_pt)
    ax.tick_params(axis="x", labelsize=spec.typography.tick_pt - 0.3)
    ax.set_xlabel("Gene Count", fontsize=spec.typography.tick_pt + 0.5)
    ax.set_title("b  Duplication Modes", loc="left", fontsize=spec.typography.title_pt - 0.5, fontweight="bold")
    ax.invert_yaxis()
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def _render_tbtools_circos(
    data: dict[str, Any],
    spec: PlotSpec,
    out_path: Path,
    fmt: str = "pdf",
    preview_dpi: int | None = None,
) -> Path:
    """TBtools Advanced Circos 风格种内共线性圈图（染色体外环 + 基因密度热图环 + 灰底红弧共线性连线 + 外圈防碰撞标签）。"""
    chrom_lengths: dict[str, int] = data.get("chrom_lengths", {})
    members: list[dict[str, Any]] = data.get("members", [])
    links: list[dict[str, Any]] = data.get("links", [])
    pair_counts: dict[str, int] = data.get("pair_type_counts", {})
    chroms = sorted(chrom_lengths.keys(), key=lambda c: (0, int(c)) if c.isdigit() else (1, c))

    mode_colors = {
        "WGD_Segmental": "#D62728",
        "TD": "#E69F00",
        "PD": "#64748B",
        "DSD": "#94A3B8",
        "Singleton": "#CBD5E1",
    }
    mode_display = {
        "WGD_Segmental": "WGD / Seg",
        "TD": "Tandem (TD)",
        "PD": "Proximal (PD)",
        "DSD": "Dispersed (DSD)",
        "Singleton": "Singleton",
    }

    embedded = bool(spec.extra.get("embedded_panel", False))
    if embedded:
        w_in = float(spec.canvas.width_mm) / 25.4
        h_in = float(spec.canvas.height_mm) / 25.4
    else:
        w_in = max(175.0, float(spec.canvas.width_mm)) / 25.4
        h_in = max(130.0, float(spec.canvas.height_mm)) / 25.4

    with plt.rc_context(_rc(spec)):
        fig = plt.figure(
            figsize=(w_in, h_in),
            dpi=preview_dpi or spec.canvas.dpi,
            facecolor=spec.canvas.background,
        )
        if embedded:
            gs = GridSpec(2, 1, figure=fig, height_ratios=[8.4, 1.3], hspace=0.02)
            ax_circ = fig.add_subplot(gs[0, 0])
            ax_leg = fig.add_subplot(gs[1, 0])
            ax_bar = None
        else:
            gs = GridSpec(
                2,
                2,
                figure=fig,
                width_ratios=[2.55, 1.0],
                height_ratios=[1.12, 1.0],
                wspace=0.14,
                hspace=0.34,
            )
            ax_circ = fig.add_subplot(gs[:, 0])
            ax_leg = fig.add_subplot(gs[0, 1])
            ax_bar = fig.add_subplot(gs[1, 1])

        ax_circ.set_aspect("equal")
        if embedded:
            ax_circ.set_xlim(-1.48, 1.48)
            ax_circ.set_ylim(-1.48, 1.58)
        else:
            ax_circ.set_xlim(-1.46, 1.46)
            ax_circ.set_ylim(-1.44, 1.44)
        ax_circ.axis("off")

        if chroms:
            total_len = float(sum(max(1, chrom_lengths[c]) for c in chroms))
            if embedded:
                gap_deg = 3.4 if len(chroms) >= 10 else 4.5
            else:
                gap_deg = min(6.5, max(2.8, 30.0 / max(len(chroms), 1)))
            usable_deg = 360.0 - gap_deg * len(chroms)

            # 顺时针角坐标映射：clock_deg=0 位于正上方 12 点钟（数学角 90°）
            chrom_spans: dict[str, tuple[float, float]] = {}
            cursor = gap_deg * 0.5
            for c in chroms:
                span = usable_deg * (max(1, chrom_lengths[c]) / total_len)
                chrom_spans[c] = (cursor, cursor + span)
                cursor += span + gap_deg

            def pos_to_clock_deg(chrom: str, pos_bp: float) -> float:
                c0, c1 = chrom_spans[chrom]
                frac = max(0.0, min(1.0, pos_bp / max(1.0, float(chrom_lengths[chrom]))))
                return c0 + frac * (c1 - c0)

            def clock_to_rad(clock_deg: float) -> float:
                return math.radians(90.0 - clock_deg)

            # 1. 同心圆轨道半径：嵌入模式下加宽染色体环避免短扇区标签溢出
            if embedded:
                r_chr_in, r_chr_out = 0.855, 1.000
                r_den_in, r_den_out = 0.720, 0.818
                r_link = 0.702
                pt_per_unit = min(
                    (float(spec.canvas.width_mm) * 0.96 * 72.0 / 25.4) / 2.96,
                    (float(spec.canvas.height_mm) * 0.79 * 72.0 / 25.4) / 3.06,
                )
            else:
                r_chr_in, r_chr_out = 0.900, 1.000
                r_den_in, r_den_out = 0.735, 0.818
                r_link = 0.718
                pt_per_unit = min(w_in, h_in) * 72.0 / 2.92

            density_map, window_bp = _resolve_density_bins(data, chroms, chrom_lengths, members)
            all_den = sorted(v for arr in density_map.values() for v in arr)
            if len(all_den) >= 20:
                p98 = all_den[min(len(all_den) - 1, int(len(all_den) * 0.98))]
                max_den = max(1, p98)
            else:
                max_den = max(all_den, default=1)
                max_den = max(1, max_den)
            den_norm = mcolors.Normalize(vmin=0, vmax=max_den, clip=True)

            # 决定 Mb 刻度步长
            max_chr_mb = max(chrom_lengths[c] for c in chroms) / 1e6
            tick_step_mb = 5.0 if max_chr_mb <= 35 else (10.0 if max_chr_mb <= 80 else 25.0)

            for idx, c in enumerate(chroms):
                c0, c1 = chrom_spans[c]
                theta1 = 90.0 - c1
                theta2 = 90.0 - c0
                fill_col = _TBTOOLS_CHR_FILLS[idx % len(_TBTOOLS_CHR_FILLS)]
                ax_circ.add_patch(
                    mpatches.Wedge(
                        (0.0, 0.0),
                        r_chr_out,
                        theta1,
                        theta2,
                        width=r_chr_out - r_chr_in,
                        facecolor=fill_col,
                        edgecolor="#334155",
                        linewidth=0.8,
                        zorder=3,
                    )
                )

                # 2. 绘制内圈基因密度热图环（TBtools 经典蓝-黄-红密度环）
                bins = density_map[c]
                n_bins = max(1, len(bins))
                bin_span = (c1 - c0) / n_bins
                for b_idx, cnt in enumerate(bins):
                    b0 = c0 + b_idx * bin_span
                    b1 = b0 + bin_span
                    col = _TBTOOLS_DENSITY_CMAP(den_norm(cnt))
                    ax_circ.add_patch(
                        mpatches.Wedge(
                            (0.0, 0.0),
                            r_den_out,
                            90.0 - b1,
                            90.0 - b0,
                            width=r_den_out - r_den_in,
                            facecolor=col,
                            edgecolor="none",
                            zorder=2,
                        )
                    )
                # 密度环细边框
                ax_circ.add_patch(
                    mpatches.Wedge(
                        (0.0, 0.0),
                        r_den_out,
                        theta1,
                        theta2,
                        width=r_den_out - r_den_in,
                        facecolor="none",
                        edgecolor="#94A3B8",
                        linewidth=0.45,
                        zorder=3,
                    )
                )

                # Mb 刻度细线（嵌入紧凑模式仅画刻度线并将步长标于底栏图例，彻底消除跨染色体 0M/20M 碰撞）
                chr_mb = chrom_lengths[c] / 1e6
                step_mb = (10.0 if max_chr_mb <= 55 else 25.0) if embedded else tick_step_mb
                mb_val = 0.0
                while mb_val <= chr_mb + 1e-6:
                    cd = pos_to_clock_deg(c, mb_val * 1e6)
                    rad = clock_to_rad(cd)
                    r_tk = 0.832 if embedded else 0.880
                    ax_circ.plot(
                        [r_chr_in * math.cos(rad), r_tk * math.cos(rad)],
                        [r_chr_in * math.sin(rad), r_tk * math.sin(rad)],
                        color="#64748B",
                        linewidth=0.45 if embedded else 0.55,
                        zorder=4,
                    )
                    if not embedded and (mb_val == 0.0 or int(round(mb_val)) % int(step_mb * 2) == 0):
                        tx = 0.854 * math.cos(rad)
                        ty = 0.854 * math.sin(rad)
                        ax_circ.text(
                            tx,
                            ty,
                            f"{int(round(mb_val))}M",
                            ha="center",
                            va="center",
                            fontsize=4.4,
                            color="#475569",
                            zorder=5,
                        )
                    mb_val += step_mb

                # 染色体名称标签置于染色体块中轴正中央（按弧长与环宽自适应字号，防溢出碰撞）
                chr_lbl = _format_chr_label(c)
                mid_cd = (c0 + c1) * 0.5
                mid_rad = clock_to_rad(mid_cd)
                rot = -mid_cd
                if 90.0 < mid_cd < 270.0:
                    rot += 180.0
                if embedded:
                    r_mid = 0.5 * (r_chr_in + r_chr_out)
                    arc_pt = r_mid * math.radians(c1 - c0) * pt_per_unit
                    band_pt = (r_chr_out - r_chr_in) * pt_per_unit
                    chr_fs = round(max(4.1, min(5.4, (arc_pt * 0.72) / (0.62 * max(2, len(chr_lbl))), band_pt * 0.68)), 2)
                else:
                    chr_fs = 7.2
                ax_circ.text(
                    (r_chr_in + r_chr_out) * 0.5 * math.cos(mid_rad),
                    (r_chr_in + r_chr_out) * 0.5 * math.sin(mid_rad),
                    chr_lbl,
                    ha="center",
                    va="center",
                    rotation=rot,
                    rotation_mode="anchor",
                    fontsize=chr_fs,
                    fontweight="bold",
                    color="#0F172A",
                    zorder=6,
                )

            # 3. 在染色体外环上标出每个家族成员的基因位点刻度
            by_id: dict[str, dict[str, Any]] = {}
            for m in members:
                if m["chrom"] not in chrom_spans:
                    continue
                by_id[m["renamed_id"]] = m
                cd = pos_to_clock_deg(m["chrom"], m["start"])
                rad = clock_to_rad(cd)
                mcol = mode_colors.get(m.get("primary_mode", "Singleton"), "#64748B")
                ax_circ.plot(
                    [r_chr_in * math.cos(rad), (r_chr_in + 0.032) * math.cos(rad)],
                    [r_chr_in * math.sin(rad), (r_chr_in + 0.032) * math.sin(rad)],
                    color=mcol,
                    linewidth=0.85,
                    zorder=5,
                )

            # 4. 绘制内部贝塞尔共线性弧线：先灰底背景（DSD/PD），再琥珀（TD），最后高亮红弧（WGD_Segmental）
            bg_links = [lk for lk in links if lk.get("dup_type") not in ("WGD_Segmental", "TD")]
            td_links = [lk for lk in links if lk.get("dup_type") == "TD"]
            wgd_links = [lk for lk in links if lk.get("dup_type") == "WGD_Segmental"]

            def _draw_bezier_link(
                lk: dict[str, Any],
                color: str,
                lw: float,
                alpha: float,
                pull: float,
                zorder: int,
                anchor_dot: bool = False,
            ) -> None:
                ca, cb = lk.get("chrom_a", ""), lk.get("chrom_b", "")
                if ca not in chrom_spans or cb not in chrom_spans:
                    return
                ra = clock_to_rad(pos_to_clock_deg(ca, float(lk.get("pos_a", 0))))
                rb = clock_to_rad(pos_to_clock_deg(cb, float(lk.get("pos_b", 0))))
                xa, ya = r_link * math.cos(ra), r_link * math.sin(ra)
                xb, yb = r_link * math.cos(rb), r_link * math.sin(rb)
                cx, cy = (xa + xb) * 0.5 * pull, (ya + yb) * 0.5 * pull
                path = mpath.Path(
                    [(xa, ya), (cx, cy), (xb, yb)],
                    [mpath.Path.MOVETO, mpath.Path.CURVE3, mpath.Path.CURVE3],
                )
                ax_circ.add_patch(
                    mpatches.PathPatch(
                        path,
                        facecolor="none",
                        edgecolor=color,
                        linewidth=lw,
                        alpha=alpha,
                        capstyle="round",
                        zorder=zorder,
                    )
                )
                if anchor_dot:
                    ax_circ.scatter([xa, xb], [ya, yb], s=6.5, color=color, edgecolors="none", alpha=0.9, zorder=zorder + 1)

            for lk in bg_links:
                _draw_bezier_link(lk, color="#CBD5E1", lw=0.72, alpha=0.58, pull=0.12, zorder=2)
            for lk in td_links:
                _draw_bezier_link(lk, color="#E69F00", lw=1.25, alpha=0.92, pull=0.68, zorder=4, anchor_dot=True)
            for lk in wgd_links:
                _draw_bezier_link(lk, color="#D62728", lw=1.35, alpha=0.86, pull=0.04, zorder=5, anchor_dot=True)

            # 5. 外圈防碰撞基因标签（优先标注参与 WGD / TD 共线性的基因，并绘制折线引导线）
            linked_priority: dict[str, int] = {}
            for lk in wgd_links:
                linked_priority[lk["gene_a"]] = 3
                linked_priority[lk["gene_b"]] = 3
            for lk in td_links:
                linked_priority.setdefault(lk["gene_a"], 2)
                linked_priority.setdefault(lk["gene_b"], 2)
            for lk in bg_links:
                linked_priority.setdefault(lk["gene_a"], 1)
                linked_priority.setdefault(lk["gene_b"], 1)

            if embedded:
                # 按染色体轮转均衡选取最多 26 个高优先级基因，保证 360 度圆周 >= 13 度零碰撞间隔
                by_chr: dict[str, list[dict[str, Any]]] = {c: [] for c in chroms}
                for g in by_id.values():
                    if g.get("chrom") in by_chr:
                        by_chr[g["chrom"]].append(g)
                for c in chroms:
                    by_chr[c].sort(key=lambda g: (-linked_priority.get(g["renamed_id"], 0), int(g.get("start", 0))))
                label_genes: list[dict[str, Any]] = []
                seen_lbl: set[str] = set()
                r_idx = 0
                while len(label_genes) < 26:
                    added = False
                    for c in chroms:
                        if r_idx < len(by_chr[c]):
                            g = by_chr[c][r_idx]
                            gid = g["renamed_id"]
                            if gid not in seen_lbl and linked_priority.get(gid, 0) >= 1:
                                seen_lbl.add(gid)
                                label_genes.append(g)
                                added = True
                                if len(label_genes) >= 26:
                                    break
                    if not added:
                        break
                    r_idx += 1
                if not label_genes:
                    label_genes = list(by_id.values())[:26]
            else:
                label_candidates = [
                    by_id[gid]
                    for gid, pri in sorted(linked_priority.items(), key=lambda kv: (-kv[1], kv[0]))
                    if gid in by_id
                ]
                if not label_candidates:
                    label_candidates = list(by_id.values())
                label_genes = label_candidates[:44]

            if label_genes:
                raw_cds = [pos_to_clock_deg(g["chrom"], g["start"]) for g in label_genes]
                spread_cds = _spread_circular_angles(raw_cds, min_sep_deg=13.0 if embedded else 7.4)
                lbl_fs = 4.55 if embedded else max(4.8, min(6.0, 240.0 / max(len(label_genes), 32)))

                for g, true_cd, lbl_cd in zip(label_genes, raw_cds, spread_cds):
                    rad_t = clock_to_rad(true_cd)
                    rad_l = clock_to_rad(lbl_cd)
                    is_wgd = linked_priority.get(g["renamed_id"], 0) >= 3
                    is_td = linked_priority.get(g["renamed_id"], 0) == 2
                    tcol = "#991B1B" if is_wgd else ("#B45309" if is_td else "#475569")
                    lcol = "#DC2626" if is_wgd else ("#D97706" if is_td else "#94A3B8")

                    ax_circ.plot(
                        [
                            1.002 * math.cos(rad_t),
                            1.055 * math.cos(rad_t),
                            1.115 * math.cos(rad_l),
                        ],
                        [
                            1.002 * math.sin(rad_t),
                            1.055 * math.sin(rad_t),
                            1.115 * math.sin(rad_l),
                        ],
                        color=lcol,
                        linewidth=0.52,
                        alpha=0.82,
                        zorder=6,
                    )
                    math_deg = (90.0 - lbl_cd) % 360.0
                    if 90.0 < math_deg < 270.0:
                        text_rot = math_deg - 180.0
                        ha = "right"
                    else:
                        text_rot = math_deg
                        ha = "left"
                    ax_circ.text(
                        1.132 * math.cos(rad_l),
                        1.132 * math.sin(rad_l),
                        g["renamed_id"],
                        ha=ha,
                        va="center",
                        rotation=text_rot,
                        rotation_mode="anchor",
                        fontsize=lbl_fs,
                        fontweight="bold" if is_wgd else "normal",
                        color=tcol,
                        zorder=7,
                    )

            if embedded:
                ax_circ.set_title(
                    spec.title or f"{data.get('species_name', '')} {data.get('family_name', '')} Synteny",
                    loc="left",
                    fontsize=6.9,
                    fontweight="bold",
                    pad=5,
                    color="#0F172A",
                )
            else:
                ax_circ.set_title(
                    "a  Intraspecific Collinearity & Gene Density (TBtools Circos Style)",
                    loc="left",
                    fontsize=spec.typography.title_pt - 0.2,
                    fontweight="bold",
                    pad=4,
                )

        # 图例区：嵌入模式采用紧凑底栏横排图例，独立模式保持右侧双栏图例 + 柱状图
        ax_leg.axis("off")
        ax_leg.set_xlim(0, 1)
        ax_leg.set_ylim(0, 1)
        if embedded:
            emb_tick_mb = 10 if (chroms and max(chrom_lengths[c] for c in chroms) / 1e6 <= 55) else 25
            row1 = [
                (0.01, "#D62728", 1.4, f"WGD/Seg ({pair_counts.get('WGD_Segmental', 0)})"),
                (0.35, "#E69F00", 1.25, f"TD ({pair_counts.get('TD', 0)})"),
                (0.57, "#CBD5E1", 1.0, f"PD/DSD ({pair_counts.get('PD', 0) + pair_counts.get('DSD', 0)})"),
            ]
            for rx0, lcol, llw, ltxt in row1:
                ax_leg.plot([rx0, rx0 + 0.05], [0.74, 0.74], color=lcol, linewidth=llw, solid_capstyle="round")
                ax_leg.text(rx0 + 0.065, 0.74, ltxt, fontsize=5.0, va="center", color="#1E293B")
            ax_leg.text(0.99, 0.74, f"Ticks: {emb_tick_mb} Mb", fontsize=4.8, va="center", ha="right", color="#64748B")
            ax_leg.text(0.01, 0.25, f"Gene density/{window_bp // 1_000_000}Mb: 0", fontsize=4.9, va="center", color="#475569")
            n_grad = 32
            for gi in range(n_grad):
                x0 = 0.45 + 0.34 * (gi / n_grad)
                gw = 0.34 / n_grad
                ax_leg.add_patch(
                    mpatches.Rectangle((x0, 0.12), gw, 0.26, facecolor=_TBTOOLS_DENSITY_CMAP(gi / max(1, n_grad - 1)), edgecolor="none")
                )
            ax_leg.add_patch(mpatches.Rectangle((0.45, 0.12), 0.34, 0.26, facecolor="none", edgecolor="#94A3B8", linewidth=0.45))
            ax_leg.text(0.81, 0.25, f"{max_den if chroms else 0}", fontsize=4.9, va="center", color="#475569")
            fig.subplots_adjust(top=0.915, bottom=0.02, left=0.01, right=0.99)
            return _save_fig(fig, out_path, spec, fmt, preview_dpi=preview_dpi)

        ax_leg.text(0.0, 0.96, "Syntenic Links", fontsize=spec.typography.label_pt + 0.8, fontweight="bold", va="top", color="#0F172A")
        leg_items = [
            ("#D62728", 1.8, f"WGD / Segmental ({pair_counts.get('WGD_Segmental', 0)} pairs)"),
            ("#E69F00", 1.6, f"Tandem TD ({pair_counts.get('TD', 0)} pairs)"),
            ("#CBD5E1", 1.2, f"Background PD/DSD ({pair_counts.get('PD', 0) + pair_counts.get('DSD', 0)} pairs)"),
        ]
        for idx_l, (lcol, llw, ltxt) in enumerate(leg_items):
            yy = 0.81 - idx_l * 0.14
            ax_leg.plot([0.02, 0.18], [yy, yy], color=lcol, linewidth=llw, solid_capstyle="round")
            ax_leg.text(0.23, yy, ltxt, fontsize=spec.typography.tick_pt, va="center", color="#334155")

        # 基因密度热图色条
        ax_leg.text(
            0.0,
            0.37,
            f"Gene Density (per {window_bp // 1_000_000} Mb)",
            fontsize=spec.typography.label_pt + 0.5,
            fontweight="bold",
            va="top",
            color="#0F172A",
        )
        n_grad = 40
        for gi in range(n_grad):
            x0 = 0.02 + 0.82 * (gi / n_grad)
            gw = 0.82 / n_grad
            ax_leg.add_patch(
                mpatches.Rectangle(
                    (x0, 0.17),
                    gw,
                    0.09,
                    facecolor=_TBTOOLS_DENSITY_CMAP(gi / max(1, n_grad - 1)),
                    edgecolor="none",
                )
            )
        ax_leg.add_patch(mpatches.Rectangle((0.02, 0.17), 0.82, 0.09, facecolor="none", edgecolor="#94A3B8", linewidth=0.5))
        ax_leg.text(0.02, 0.12, "Low (0)", fontsize=spec.typography.tick_pt - 0.5, ha="left", va="top", color="#64748B")
        ax_leg.text(0.84, 0.12, f"High ({max_den if chroms else 0})", fontsize=spec.typography.tick_pt - 0.5, ha="right", va="top", color="#64748B")

        # 右下角：五类复制模式成员数汇总
        assert ax_bar is not None
        _draw_mode_breakdown(ax_bar, data, spec, mode_colors, mode_display)

        fig.suptitle(
            f"{data.get('family_name', '')} Intraspecific Synteny & Gene Duplication Atlas",
            fontsize=spec.typography.title_pt + 1.0,
            fontweight="bold",
            y=0.985,
        )
        fig.subplots_adjust(top=0.91, bottom=0.07, left=0.02, right=0.97)
        return _save_fig(fig, out_path, spec, fmt, preview_dpi=preview_dpi)


def _render_tbtools_linear(
    data: dict[str, Any],
    spec: PlotSpec,
    out_path: Path,
    fmt: str = "pdf",
    preview_dpi: int | None = None,
) -> Path:
    """TBtools Dual-Row / Linear Synteny 风格平行染色体共线性图（双排水平染色体 + 灰底红带跨染色体共线性连线）。"""
    chrom_lengths: dict[str, int] = data.get("chrom_lengths", {})
    members: list[dict[str, Any]] = data.get("members", [])
    links: list[dict[str, Any]] = data.get("links", [])
    pair_counts: dict[str, int] = data.get("pair_type_counts", {})
    chroms = sorted(chrom_lengths.keys(), key=lambda c: (0, int(c)) if c.isdigit() else (1, c))

    mode_colors = {
        "WGD_Segmental": "#D62728",
        "TD": "#E69F00",
        "PD": "#64748B",
        "DSD": "#94A3B8",
        "Singleton": "#CBD5E1",
    }
    mode_display = {
        "WGD_Segmental": "WGD / Seg",
        "TD": "Tandem (TD)",
        "PD": "Proximal (PD)",
        "DSD": "Dispersed (DSD)",
        "Singleton": "Singleton",
    }

    w_in = max(175.0, float(spec.canvas.width_mm)) / 25.4
    h_in = max(112.0, float(spec.canvas.height_mm) * 0.88) / 25.4

    with plt.rc_context(_rc(spec)):
        fig = plt.figure(
            figsize=(w_in, h_in),
            dpi=preview_dpi or spec.canvas.dpi,
            facecolor=spec.canvas.background,
        )
        gs = GridSpec(
            2,
            2,
            figure=fig,
            width_ratios=[2.45, 1.0],
            height_ratios=[1.12, 1.0],
            wspace=0.34,
            hspace=0.38,
        )
        ax = fig.add_subplot(gs[:, 0])
        ax_leg = fig.add_subplot(gs[0, 1])
        ax_bar = fig.add_subplot(gs[1, 1])

        ax.set_xlim(-0.04, 1.04)
        ax.set_ylim(-0.08, 1.08)
        ax.axis("off")

        density_map: dict[str, list[int]] = {}
        window_bp = 1_000_000
        max_den = 1
        if chroms:
            split = max(1, (len(chroms) + 1) // 2)
            top_chroms = chroms[:split]
            bot_chroms = chroms[split:] or []
            density_map, window_bp = _resolve_density_bins(data, chroms, chrom_lengths, members)
            all_den = sorted(v for arr in density_map.values() for v in arr)
            if len(all_den) >= 20:
                max_den = max(1, all_den[min(len(all_den) - 1, int(len(all_den) * 0.98))])
            else:
                max_den = max(1, max(all_den, default=1))
            den_norm = mcolors.Normalize(vmin=0, vmax=max_den, clip=True)

            chr_geom: dict[str, tuple[float, float, float, int]] = {}  # chrom -> (x0, x1, y_center, row_idx)
            bar_h = 0.082
            gap_x = 0.032

            def _layout_row(row_chroms: list[str], y_center: float, row_idx: int) -> None:
                if not row_chroms:
                    return
                total_bp = float(sum(max(1, chrom_lengths[c]) for c in row_chroms))
                avail = 1.0 - gap_x * (len(row_chroms) - 1)
                cur_x = 0.0
                for c in row_chroms:
                    w = avail * (max(1, chrom_lengths[c]) / total_bp)
                    chr_geom[c] = (cur_x, cur_x + w, y_center, row_idx)
                    # 基因密度热图条填充染色体内部
                    bins = density_map[c]
                    n_b = max(1, len(bins))
                    bw = w / n_b
                    for bi, cnt in enumerate(bins):
                        ax.add_patch(
                            mpatches.Rectangle(
                                (cur_x + bi * bw, y_center - bar_h / 2),
                                bw,
                                bar_h,
                                facecolor=_TBTOOLS_DENSITY_CMAP(den_norm(cnt)),
                                edgecolor="none",
                                zorder=3,
                            )
                        )
                    ax.add_patch(
                        mpatches.FancyBboxPatch(
                            (cur_x, y_center - bar_h / 2),
                            w,
                            bar_h,
                            boxstyle="round,pad=0.0,rounding_size=0.012",
                            facecolor="none",
                            edgecolor="#334155",
                            linewidth=0.95,
                            zorder=4,
                        )
                    )
                    lbl_y = y_center + bar_h * 0.85 if row_idx == 0 else y_center - bar_h * 0.95
                    if len(row_chroms) >= 4:
                        chr_txt = f"{_format_chr_label(c)}\n{chrom_lengths[c] / 1e6:.0f} Mb"
                        chr_fs = max(5.2, spec.typography.tick_pt - 0.6)
                    else:
                        chr_txt = f"{_format_chr_label(c)} ({chrom_lengths[c] / 1e6:.1f} Mb)"
                        chr_fs = spec.typography.tick_pt + 0.5
                    ax.text(
                        cur_x + w * 0.5,
                        lbl_y,
                        chr_txt,
                        ha="center",
                        va="bottom" if row_idx == 0 else "top",
                        fontsize=chr_fs,
                        fontweight="bold",
                        color="#0F172A",
                        linespacing=1.05,
                        zorder=6,
                    )
                    cur_x += w + gap_x

            _layout_row(top_chroms, 0.84, 0)
            if bot_chroms:
                _layout_row(bot_chroms, 0.16, 1)

            def pos_xy(chrom: str, pos_bp: float, edge: str) -> tuple[float, float, int]:
                x0, x1, yc, ridx = chr_geom[chrom]
                frac = max(0.0, min(1.0, pos_bp / max(1.0, float(chrom_lengths[chrom]))))
                x = x0 + frac * (x1 - x0)
                if edge == "inner":
                    y = yc - bar_h / 2 if ridx == 0 else yc + bar_h / 2
                else:
                    y = yc + bar_h / 2 if ridx == 0 else yc - bar_h / 2
                return x, y, ridx

            # 标出成员位点竖线
            for m in members:
                if m["chrom"] not in chr_geom:
                    continue
                x0, x1, yc, _ = chr_geom[m["chrom"]]
                frac = max(0.0, min(1.0, m["start"] / max(1.0, float(chrom_lengths[m["chrom"]]))))
                gx = x0 + frac * (x1 - x0)
                col = mode_colors.get(m.get("primary_mode", "Singleton"), "#64748B")
                ax.plot([gx, gx], [yc - bar_h / 2, yc + bar_h / 2], color=col, linewidth=0.85, alpha=0.9, zorder=5)

            # 按灰底 -> 琥珀 TD -> 鲜红 WGD 顺序绘制共线性连线（全部向中央平滑拱起，避免针刺突兀）
            ordered_links = (
                [(lk, "#CBD5E1", 0.75, 0.55, 1) for lk in links if lk.get("dup_type") not in ("WGD_Segmental", "TD")]
                + [(lk, "#E69F00", 1.25, 0.9, 3) for lk in links if lk.get("dup_type") == "TD"]
                + [(lk, "#D62728", 1.35, 0.85, 4) for lk in links if lk.get("dup_type") == "WGD_Segmental"]
            )
            for lk, col, lw, alpha, zo in ordered_links:
                ca, cb = lk.get("chrom_a", ""), lk.get("chrom_b", "")
                if ca not in chr_geom or cb not in chr_geom:
                    continue
                ra_idx = chr_geom[ca][3]
                rb_idx = chr_geom[cb][3]
                if ra_idx != rb_idx:
                    xa, ya, _ = pos_xy(ca, float(lk.get("pos_a", 0)), "inner")
                    xb, yb, _ = pos_xy(cb, float(lk.get("pos_b", 0)), "inner")
                    ymid = (ya + yb) * 0.5
                    path = mpath.Path(
                        [(xa, ya), (xa, ymid), (xb, ymid), (xb, yb)],
                        [mpath.Path.MOVETO, mpath.Path.CURVE4, mpath.Path.CURVE4, mpath.Path.CURVE4],
                    )
                else:
                    xa, ya, _ = pos_xy(ca, float(lk.get("pos_a", 0)), "inner")
                    xb, yb, _ = pos_xy(cb, float(lk.get("pos_b", 0)), "inner")
                    dx = abs(xb - xa)
                    if lk.get("dup_type") == "TD":
                        # 串联复制采用紧凑浅弧，比例平滑不刺眼
                        arch = min(0.055, max(0.022, dx * 2.2))
                    else:
                        arch = min(0.24, 0.045 + dx * 0.28)
                    cy = ya - arch if ra_idx == 0 else ya + arch
                    path = mpath.Path(
                        [(xa, ya), ((xa + xb) * 0.5, cy), (xb, yb)],
                        [mpath.Path.MOVETO, mpath.Path.CURVE3, mpath.Path.CURVE3],
                    )
                ax.add_patch(
                    mpatches.PathPatch(
                        path,
                        facecolor="none",
                        edgecolor=col,
                        linewidth=lw,
                        alpha=alpha,
                        zorder=zo,
                    )
                )

        ax.set_title(
            "a  Dual-Row Linear Synteny (TBtools Style)",
            loc="left",
            fontsize=spec.typography.title_pt - 0.2,
            fontweight="bold",
        )

        # 右上角补齐完整图例：共线性连线 + 染色体基因密度色条
        ax_leg.axis("off")
        ax_leg.set_xlim(0, 1)
        ax_leg.set_ylim(0, 1)
        ax_leg.text(0.0, 0.96, "Syntenic Links", fontsize=spec.typography.label_pt + 0.8, fontweight="bold", va="top", color="#0F172A")
        leg_items = [
            ("#D62728", 1.8, f"WGD / Segmental ({pair_counts.get('WGD_Segmental', 0)} pairs)"),
            ("#E69F00", 1.6, f"Tandem TD ({pair_counts.get('TD', 0)} pairs)"),
            ("#CBD5E1", 1.2, f"Background PD/DSD ({pair_counts.get('PD', 0) + pair_counts.get('DSD', 0)} pairs)"),
        ]
        for idx_l, (lcol, llw, ltxt) in enumerate(leg_items):
            yy = 0.80 - idx_l * 0.14
            ax_leg.plot([0.02, 0.18], [yy, yy], color=lcol, linewidth=llw, solid_capstyle="round")
            ax_leg.text(0.23, yy, ltxt, fontsize=spec.typography.tick_pt, va="center", color="#334155")

        ax_leg.text(
            0.0,
            0.36,
            f"Gene Density (per {window_bp // 1_000_000} Mb)",
            fontsize=spec.typography.label_pt + 0.5,
            fontweight="bold",
            va="top",
            color="#0F172A",
        )
        n_grad = 40
        for gi in range(n_grad):
            x0 = 0.02 + 0.82 * (gi / n_grad)
            gw = 0.82 / n_grad
            ax_leg.add_patch(
                mpatches.Rectangle(
                    (x0, 0.16),
                    gw,
                    0.09,
                    facecolor=_TBTOOLS_DENSITY_CMAP(gi / max(1, n_grad - 1)),
                    edgecolor="none",
                )
            )
        ax_leg.add_patch(mpatches.Rectangle((0.02, 0.16), 0.82, 0.09, facecolor="none", edgecolor="#94A3B8", linewidth=0.5))
        ax_leg.text(0.02, 0.11, "Low (0)", fontsize=spec.typography.tick_pt - 0.5, ha="left", va="top", color="#64748B")
        ax_leg.text(0.84, 0.11, f"High ({max_den if chroms else 0})", fontsize=spec.typography.tick_pt - 0.5, ha="right", va="top", color="#64748B")

        _draw_mode_breakdown(ax_bar, data, spec, mode_colors, mode_display)

        fig.suptitle(
            f"{data.get('family_name', '')} Linear Synteny & Gene Duplication Atlas",
            fontsize=spec.typography.title_pt + 1.0,
            fontweight="bold",
            y=0.98,
        )
        fig.subplots_adjust(top=0.89, bottom=0.09, left=0.03, right=0.97)
        return _save_fig(fig, out_path, spec, fmt, preview_dpi=preview_dpi)


def render_synteny_figure(
    data: dict[str, Any],
    spec: PlotSpec,
    out_path: Path,
    fmt: str = "pdf",
    preview_dpi: int | None = None,
) -> Path:
    """M6（Fig 3）：TBtools 风格种内共线性可视化（默认 Advanced Circos 圈图，支持切换双排线性共线性）。"""
    style = str((spec.extra or {}).get("synteny_style", "tbtools_circos")).strip().lower()
    if style == "tbtools_linear":
        return _render_tbtools_linear(data, spec, out_path, fmt=fmt, preview_dpi=preview_dpi)
    return _render_tbtools_circos(data, spec, out_path, fmt=fmt, preview_dpi=preview_dpi)


def render_kaks_figure(
    data: dict[str, Any],
    spec: PlotSpec,
    out_path: Path,
    fmt: str = "pdf",
    preview_dpi: int | None = None,
) -> Path:
    """M7（Fig 5）：Ka/Ks 选择压力散点/分布与 Ks 饱和警戒双联图。"""
    w_in = float(spec.canvas.width_mm) / 25.4
    h_in = float(spec.canvas.height_mm) / 25.4

    with plt.rc_context(_rc(spec)):
        fig, (ax1, ax2) = plt.subplots(
            1,
            2,
            figsize=(w_in, h_in),
            dpi=preview_dpi or spec.canvas.dpi,
            gridspec_kw={"wspace": 0.28},
            facecolor=spec.canvas.background,
        )
        pairs: list[dict[str, Any]] = data.get("pairs", [])
        valid = [p for p in pairs if not p.get("saturated") and p.get("ka_ks") is not None]
        sat = [p for p in pairs if p.get("saturated")]

        ax1.scatter(
            [p["ks"] for p in valid],
            [p["ka"] for p in valid],
            c="#0072B2",
            s=22,
            alpha=0.84,
            edgecolor="white",
            linewidth=0.3,
            label=f"Valid (n={len(valid)})",
        )
        if sat:
            ax1.scatter(
                [min(p["ks"], 2.35) for p in sat],
                [min(p["ka"], 1.5) for p in sat],
                c="#999999",
                marker="x",
                s=22,
                alpha=0.72,
                label=f"Saturated Ks>2 (n={len(sat)})",
            )
        ax1.axvline(2.0, color="#CC0044", linestyle="--", linewidth=1.0, label="Ks = 2.0 saturation")
        ax1.set_xlabel("Synonymous Substitution Rate (Ks)", fontsize=spec.typography.label_pt + 0.5)
        ax1.set_ylabel("Non-synonymous Rate (Ka)", fontsize=spec.typography.label_pt + 0.5)
        ax1.set_title("a  Ka vs. Ks Saturation Check", loc="left", fontsize=spec.typography.title_pt, fontweight="bold")
        ax1.legend(frameon=False, fontsize=spec.typography.tick_pt, loc="upper left")
        ax1.spines["top"].set_visible(False)
        ax1.spines["right"].set_visible(False)

        kaks_vals = [p["ka_ks"] for p in valid]
        if kaks_vals:
            h_cnts, _, _ = ax2.hist(
                kaks_vals,
                bins=min(16, max(6, len(kaks_vals) // 2)),
                color="#009E73",
                edgecolor="white",
                alpha=0.88,
            )
            ax2.set_ylim(0, max(float(max(h_cnts)) * 1.28, 1.0))
            med = sorted(kaks_vals)[len(kaks_vals) // 2]
            ax2.axvline(med, color="#0072B2", linestyle=":", linewidth=1.1, label=f"Median = {med:.3f}")
            ax2.set_xlim(0, max(1.12, max(kaks_vals) * 1.12))
        ax2.axvline(1.0, color="#CC0044", linestyle="--", linewidth=1.0, label="Neutral (Ka/Ks = 1)")
        ax2.set_xlabel("Ka / Ks Ratio", fontsize=spec.typography.label_pt + 0.5)
        ax2.set_ylabel("Paralog Pair Count", fontsize=spec.typography.label_pt + 0.5)
        ax2.set_title("b  Selection Pressure Distribution", loc="left", fontsize=spec.typography.title_pt, fontweight="bold")
        ax2.legend(frameon=True, facecolor="white", edgecolor="#E2E8F0", framealpha=0.96, fontsize=spec.typography.tick_pt, loc="upper center")
        ax2.spines["top"].set_visible(False)
        ax2.spines["right"].set_visible(False)

        fig.suptitle(spec.title, fontsize=spec.typography.title_pt + 1.1, fontweight="bold", y=0.98)
        fig.subplots_adjust(top=0.81, bottom=0.19, left=0.09, right=0.97)
        return _save_fig(fig, out_path, spec, fmt, preview_dpi=preview_dpi)


def render_promoter_figure(
    data: dict[str, Any],
    spec: PlotSpec,
    out_path: Path,
    fmt: str = "pdf",
    preview_dpi: int | None = None,
) -> Path:
    """M8（Fig 6）：上游 2 kb 启动子四大类顺式元件汇总与 Top 元件分布双联图。"""
    w_in = float(spec.canvas.width_mm) / 25.4
    h_in = max(85.0, float(spec.canvas.height_mm) * 0.72) / 25.4

    with plt.rc_context(_rc(spec)):
        fig, (ax1, ax2) = plt.subplots(
            1,
            2,
            figsize=(w_in, h_in),
            dpi=preview_dpi or spec.canvas.dpi,
            gridspec_kw={"width_ratios": [1.0, 1.45], "wspace": 0.44},
            facecolor=spec.canvas.background,
        )
        cat_totals: dict[str, int] = data.get("category_totals", {})
        cats = ["Light", "Hormone", "Stress", "Development"]
        cat_vals = [cat_totals.get(c, 0) for c in cats]
        cat_cols = ["#E69F00", "#0072B2", "#CC0044", "#009E73"]
        bars1 = ax1.bar(cats, cat_vals, color=cat_cols, width=0.55)
        ymax = max(cat_vals + [1])
        for b, v in zip(bars1, cat_vals):
            ax1.text(b.get_x() + b.get_width() / 2, v + ymax * 0.025, str(v), ha="center", fontsize=spec.typography.label_pt)
        ax1.set_ylim(0, ymax * 1.16)
        ax1.set_ylabel("Total Cis-Element Sites", fontsize=spec.typography.label_pt + 0.5)
        ax1.set_title(f"a  4 Categories (GC {data.get('gc_content_pct', 0)}%)", loc="left", fontsize=spec.typography.title_pt, fontweight="bold")
        ax1.tick_params(axis="x", labelsize=spec.typography.tick_pt + 0.5)
        ax1.spines["top"].set_visible(False)
        ax1.spines["right"].set_visible(False)

        top_elems: list[dict[str, Any]] = data.get("top_elements", [])[:10]
        names = [e["name"] for e in top_elems]
        cnts = [e["count"] for e in top_elems]
        bars2 = ax2.barh(names, cnts, color="#14664B", height=0.60)
        xmax = max(cnts + [1])
        for b, v in zip(bars2, cnts):
            ax2.text(v + xmax * 0.025, b.get_y() + b.get_height() / 2, str(v), va="center", fontsize=spec.typography.label_pt)
        ax2.set_xlim(0, xmax * 1.18)
        ax2.invert_yaxis()
        ax2.tick_params(axis="y", labelsize=spec.typography.tick_pt + 0.5)
        ax2.tick_params(axis="x", labelsize=spec.typography.tick_pt)
        ax2.set_xlabel("Site Count across Family Promoters (2 kb)", fontsize=spec.typography.label_pt + 0.5)
        ax2.set_title("b  Top Enriched Cis-Elements", loc="left", fontsize=spec.typography.title_pt, fontweight="bold")
        ax2.spines["top"].set_visible(False)
        ax2.spines["right"].set_visible(False)

        clean_title = spec.title.replace(" & Paralog Expression Divergence", "")
        fig.suptitle(clean_title, fontsize=spec.typography.title_pt + 1.1, fontweight="bold", y=0.98)
        fig.subplots_adjust(top=0.82, bottom=0.16, left=0.09, right=0.97)
        return _save_fig(fig, out_path, spec, fmt, preview_dpi=preview_dpi)
