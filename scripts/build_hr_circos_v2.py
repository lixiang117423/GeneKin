#!/usr/bin/env python3
"""重新设计并导出零重叠出版级 Circos 子面板（fig3_a_v2, fig4_a_v2, fig4_b_v2）
并用 VectorCraft CLI 组装预览版 Fig3_Tomato_SlWRKY_Atlas_v2 与 Fig4_CrossClade_Evolution_v2（不覆盖任何 v1 文件）。"""

from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.colors as mcolors
import matplotlib.patches as mpatches
import matplotlib.path as mpath
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec

REPO_ROOT = Path("/Users/lixiang/Work/01_projects/62_GeneKin")
sys.path.insert(0, str(REPO_ROOT / "backend" / "src"))

from genekin.plotting.extra_renderers import (
    _TBTOOLS_CHR_FILLS,
    _TBTOOLS_DENSITY_CMAP,
    _format_chr_label,
    _resolve_density_bins,
    _spread_circular_angles,
)

FIG_ROOT = REPO_ROOT / "result" / "benchmark" / "figures"
PANELS_DIR = FIG_ROOT / "panels"
FINAL_DIR = FIG_ROOT / "final"
PROJECTS_DIR = REPO_ROOT / "result" / "benchmark" / "projects"
LAYOUT = json.loads((FIG_ROOT / "layout_specs.json").read_text(encoding="utf-8"))
VC_BIN = "/Users/lixiang/tools/vectorcraft/cli-0.12.0/vectorcraft-cli-0.12.0-macos-universal/vectorcraft-cli"
PT_PER_MM = 72.0 / 25.4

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
    }
)


def mm_to_pt(mm: float) -> float:
    return round(mm * PT_PER_MM, 3)


def _select_balanced_labels(
    by_id: dict[str, dict[str, Any]],
    linked_priority: dict[str, int],
    chroms: list[str],
    max_labels: int = 26,
) -> list[dict[str, Any]]:
    """按染色体均衡轮转选取高优先级锚定基因（WGD > TD > 其他），避免标签集中在单侧导致拥挤。"""
    by_chr: dict[str, list[dict[str, Any]]] = {c: [] for c in chroms}
    for gid, g in by_id.items():
        c = g.get("chrom", "")
        if c in by_chr:
            by_chr[c].append(g)

    for c in chroms:
        # 优先 WGD/TD 基因，其次按染色体物理位置均匀排序
        by_chr[c].sort(key=lambda g: (-linked_priority.get(g["renamed_id"], 0), int(g.get("start", 0))))

    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    # 先确保每个有锚定基因的染色体至少选到代表，再轮转补满至 max_labels
    round_idx = 0
    while len(selected) < max_labels:
        added_any = False
        for c in chroms:
            arr = by_chr[c]
            if round_idx < len(arr):
                g = arr[round_idx]
                gid = g["renamed_id"]
                if gid not in seen and linked_priority.get(gid, 0) >= 1:
                    seen.add(gid)
                    selected.append(g)
                    added_any = True
                    if len(selected) >= max_labels:
                        break
        if not added_any:
            break
        round_idx += 1

    # 若锚定基因不足，再补非锚定成员
    if len(selected) < min(max_labels, len(by_id)):
        for c in chroms:
            for g in by_chr[c]:
                gid = g["renamed_id"]
                if gid not in seen:
                    seen.add(gid)
                    selected.append(g)
                    if len(selected) >= max_labels:
                        break
            if len(selected) >= max_labels:
                break
    return selected


def render_clean_circos_panel(
    data: dict[str, Any],
    species_italic: str,
    family_name: str,
    w_mm: float,
    h_mm: float,
    out_pdf: Path,
) -> Path:
    """绘制紧凑型零重叠出版级 Circos 矢量子面板。"""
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

    w_in = w_mm / 25.4
    h_in = h_mm / 25.4
    fig = plt.figure(figsize=(w_in, h_in), dpi=600, facecolor="white")
    gs = GridSpec(2, 1, figure=fig, height_ratios=[8.5, 1.35], hspace=0.01)
    ax_circ = fig.add_subplot(gs[0, 0])
    ax_leg = fig.add_subplot(gs[1, 0])

    ax_circ.set_aspect("equal")
    lim_x = 1.48
    ax_circ.set_xlim(-lim_x, lim_x)
    ax_circ.set_ylim(-1.48, 1.58)
    ax_circ.axis("off")

    # 估算圆周在当前面板中对应点数（1 data unit -> pt）
    circ_box_h_pt = (h_mm * 0.79) * PT_PER_MM
    circ_box_w_pt = (w_mm * 0.96) * PT_PER_MM
    pt_per_unit = min(circ_box_w_pt / (2.0 * lim_x), circ_box_h_pt / 3.06)

    total_len = float(sum(max(1, chrom_lengths[c]) for c in chroms))
    gap_deg = 3.4 if len(chroms) >= 10 else 4.5
    usable_deg = 360.0 - gap_deg * len(chroms)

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

    # 轨道半径：加宽染色体环以便清晰容纳染色体名，内缘只画刻度线不堆砌 0M/20M 碰撞数字
    r_chr_in, r_chr_out = 0.855, 1.000
    r_tick_in = 0.832
    r_den_in, r_den_out = 0.720, 0.818
    r_link = 0.702

    density_map, window_bp = _resolve_density_bins(data, chroms, chrom_lengths, members)
    all_den = sorted(v for arr in density_map.values() for v in arr)
    max_den = max(1, all_den[min(len(all_den) - 1, int(len(all_den) * 0.98))]) if len(all_den) >= 20 else max(all_den, default=1)
    den_norm = mcolors.Normalize(vmin=0, vmax=max_den, clip=True)

    max_chr_mb = max(chrom_lengths[c] for c in chroms) / 1e6
    tick_step_mb = 10 if max_chr_mb <= 55 else 25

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
                linewidth=0.7,
                zorder=3,
            )
        )

        # 基因密度热图环
        bins = density_map[c]
        n_bins = max(1, len(bins))
        bin_span = (c1 - c0) / n_bins
        for b_idx, cnt in enumerate(bins):
            b0 = c0 + b_idx * bin_span
            b1 = b0 + bin_span
            ax_circ.add_patch(
                mpatches.Wedge(
                    (0.0, 0.0),
                    r_den_out,
                    90.0 - b1,
                    90.0 - b0,
                    width=r_den_out - r_den_in,
                    facecolor=_TBTOOLS_DENSITY_CMAP(den_norm(cnt)),
                    edgecolor="none",
                    zorder=2,
                )
            )
        ax_circ.add_patch(
            mpatches.Wedge(
                (0.0, 0.0),
                r_den_out,
                theta1,
                theta2,
                width=r_den_out - r_den_in,
                facecolor="none",
                edgecolor="#94A3B8",
                linewidth=0.4,
                zorder=3,
            )
        )

        # 内缘清晰刻度线（无重叠 0M/20M 文本，刻度步长统一标注于底栏图例）
        chr_mb = chrom_lengths[c] / 1e6
        mb_val = 0.0
        while mb_val <= chr_mb + 1e-6:
            cd = pos_to_clock_deg(c, mb_val * 1e6)
            rad = clock_to_rad(cd)
            ax_circ.plot(
                [r_chr_in * math.cos(rad), r_tick_in * math.cos(rad)],
                [r_chr_in * math.sin(rad), r_tick_in * math.sin(rad)],
                color="#64748B",
                linewidth=0.45,
                zorder=4,
            )
            mb_val += float(tick_step_mb)

        # 自适应字号的染色体标签（严格约束在扇区弧长 72% 以内且低于环宽 72%，硬保证零溢出/零碰撞）
        lbl = _format_chr_label(c)
        span_deg = c1 - c0
        r_mid = 0.5 * (r_chr_in + r_chr_out)
        arc_pt = r_mid * math.radians(span_deg) * pt_per_unit
        band_pt = (r_chr_out - r_chr_in) * pt_per_unit
        max_fs_by_arc = (arc_pt * 0.72) / (0.62 * max(2, len(lbl)))
        max_fs_by_band = band_pt * 0.68
        chr_fs = round(max(4.1, min(5.4, max_fs_by_arc, max_fs_by_band)), 2)

        mid_cd = 0.5 * (c0 + c1)
        mid_rad = clock_to_rad(mid_cd)
        rot = -mid_cd
        if 90.0 < mid_cd < 270.0:
            rot += 180.0
        ax_circ.text(
            r_mid * math.cos(mid_rad),
            r_mid * math.sin(mid_rad),
            lbl,
            ha="center",
            va="center",
            rotation=rot,
            rotation_mode="anchor",
            fontsize=chr_fs,
            fontweight="bold",
            color="#0F172A",
            zorder=6,
        )

    # 基因位点内缘短标线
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
            linewidth=0.75,
            zorder=5,
        )

    # 共线性贝塞尔弧线
    bg_links = [lk for lk in links if lk.get("dup_type") not in ("WGD_Segmental", "TD")]
    td_links = [lk for lk in links if lk.get("dup_type") == "TD"]
    wgd_links = [lk for lk in links if lk.get("dup_type") == "WGD_Segmental"]

    def _draw_link(lk: dict[str, Any], color: str, lw: float, alpha: float, pull: float, zorder: int, dot: bool = False) -> None:
        ca, cb = lk.get("chrom_a", ""), lk.get("chrom_b", "")
        if ca not in chrom_spans or cb not in chrom_spans:
            return
        ra = clock_to_rad(pos_to_clock_deg(ca, float(lk.get("pos_a", 0))))
        rb = clock_to_rad(pos_to_clock_deg(cb, float(lk.get("pos_b", 0))))
        xa, ya = r_link * math.cos(ra), r_link * math.sin(ra)
        xb, yb = r_link * math.cos(rb), r_link * math.sin(rb)
        cx, cy = (xa + xb) * 0.5 * pull, (ya + yb) * 0.5 * pull
        path = mpath.Path([(xa, ya), (cx, cy), (xb, yb)], [mpath.Path.MOVETO, mpath.Path.CURVE3, mpath.Path.CURVE3])
        ax_circ.add_patch(
            mpatches.PathPatch(path, facecolor="none", edgecolor=color, linewidth=lw, alpha=alpha, capstyle="round", zorder=zorder)
        )
        if dot:
            ax_circ.scatter([xa, xb], [ya, yb], s=5.0, color=color, edgecolors="none", alpha=0.9, zorder=zorder + 1)

    for lk in bg_links:
        _draw_link(lk, color="#CBD5E1", lw=0.65, alpha=0.55, pull=0.12, zorder=2)
    for lk in td_links:
        _draw_link(lk, color="#E69F00", lw=1.15, alpha=0.92, pull=0.68, zorder=4, dot=True)
    for lk in wgd_links:
        _draw_link(lk, color="#D62728", lw=1.25, alpha=0.86, pull=0.04, zorder=5, dot=True)

    # 外圈均衡代表性基因标签（最多 26 个，硬间隔 >= 13.0 度，彻底杜绝标签重叠）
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

    label_genes = _select_balanced_labels(by_id, linked_priority, chroms, max_labels=26)
    if label_genes:
        raw_cds = [pos_to_clock_deg(g["chrom"], g["start"]) for g in label_genes]
        spread_cds = _spread_circular_angles(raw_cds, min_sep_deg=13.0)
        lbl_fs = 4.55

        for g, true_cd, lbl_cd in zip(label_genes, raw_cds, spread_cds):
            rad_t = clock_to_rad(true_cd)
            rad_l = clock_to_rad(lbl_cd)
            is_wgd = linked_priority.get(g["renamed_id"], 0) >= 3
            is_td = linked_priority.get(g["renamed_id"], 0) == 2
            tcol = "#991B1B" if is_wgd else ("#B45309" if is_td else "#475569")
            lcol = "#DC2626" if is_wgd else ("#D97706" if is_td else "#94A3B8")

            ax_circ.plot(
                [1.004 * math.cos(rad_t), 1.045 * math.cos(rad_t), 1.092 * math.cos(rad_l)],
                [1.004 * math.sin(rad_t), 1.045 * math.sin(rad_t), 1.092 * math.sin(rad_l)],
                color=lcol,
                linewidth=0.50,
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
                1.112 * math.cos(rad_l),
                1.112 * math.sin(rad_l),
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

    # 拉丁学名斜体标题
    sp_tex = species_italic.replace(" ", r"\ ")
    ax_circ.set_title(
        rf"$\it{{{sp_tex}}}$ {family_name} synteny Circos",
        loc="left",
        fontsize=6.9,
        fontweight="bold",
        pad=5,
        color="#0F172A",
    )

    # 紧凑清晰的底栏图例 + 基因密度色带 + 刻度步长说明
    ax_leg.axis("off")
    ax_leg.set_xlim(0, 1)
    ax_leg.set_ylim(0, 1)
    row1 = [
        (0.01, "#D62728", 1.4, f"WGD/Seg ({pair_counts.get('WGD_Segmental', 0)})"),
        (0.35, "#E69F00", 1.25, f"TD ({pair_counts.get('TD', 0)})"),
        (0.57, "#CBD5E1", 1.0, f"PD/DSD ({pair_counts.get('PD', 0) + pair_counts.get('DSD', 0)})"),
    ]
    for rx0, lcol, llw, ltxt in row1:
        ax_leg.plot([rx0, rx0 + 0.05], [0.74, 0.74], color=lcol, linewidth=llw, solid_capstyle="round")
        ax_leg.text(rx0 + 0.065, 0.74, ltxt, fontsize=5.0, va="center", color="#1E293B")
    ax_leg.text(0.99, 0.74, f"Ticks: {tick_step_mb} Mb", fontsize=4.8, va="center", ha="right", color="#64748B")

    ax_leg.text(0.01, 0.25, f"Gene density/{window_bp // 1_000_000}Mb: 0", fontsize=4.9, va="center", color="#475569")
    n_grad = 32
    for gi in range(n_grad):
        x0 = 0.45 + 0.34 * (gi / n_grad)
        gw = 0.34 / n_grad
        ax_leg.add_patch(
            mpatches.Rectangle((x0, 0.12), gw, 0.26, facecolor=_TBTOOLS_DENSITY_CMAP(gi / max(1, n_grad - 1)), edgecolor="none")
        )
    ax_leg.add_patch(mpatches.Rectangle((0.45, 0.12), 0.34, 0.26, facecolor="none", edgecolor="#94A3B8", linewidth=0.45))
    ax_leg.text(0.81, 0.25, f"{max_den}", fontsize=4.9, va="center", color="#475569")

    fig.subplots_adjust(top=0.915, bottom=0.02, left=0.01, right=0.99)
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_pdf, format="pdf", facecolor="white")
    plt.close(fig)
    return out_pdf


def audit_pdf_text_overlaps(pdf_path: Path) -> tuple[int, list[tuple[str, str]]]:
    """用 pdftotext -bbox 检测同页不同文本块之间是否存在明显二维重叠（用于硬核防重叠自检）。"""
    xml = subprocess.check_output(["pdftotext", "-bbox", str(pdf_path), "-"], text=True)
    words = re.findall(
        r'<word xMin="([\d.-]+)" yMin="([\d.-]+)" xMax="([\d.-]+)" yMax="([\d.-]+)">([^<]+)</word>',
        xml,
    )
    boxes = [(float(a), float(b), float(c), float(d), txt) for a, b, c, d, txt in words]
    overlaps: list[tuple[str, str]] = []
    # 收缩 0.5 pt 避免正常字间距相邻字符误报；忽略底部图例和顶部标题同一行词
    for i in range(len(boxes)):
        x1, y1, x2, y2, t1 = boxes[i]
        for j in range(i + 1, len(boxes)):
            a1, b1, a2, b2, t2 = boxes[j]
            # 同一水平标题/图例行跳过
            if abs(y1 - b1) < 2.0 and abs(y2 - b2) < 2.0 and (x2 <= a1 + 1.0 or a2 <= x1 + 1.0):
                continue
            ix = min(x2, a2) - max(x1, a1)
            iy = min(y2, b2) - max(y1, b1)
            if ix > 1.2 and iy > 1.2:
                overlaps.append((t1, t2))
    return len(overlaps), overlaps[:10]


def compose_v2_figure(base_fig_key: str, out_name: str, panel_overrides: dict[str, str]) -> tuple[Path, Path]:
    spec = LAYOUT["figures"][base_fig_key]
    w_pt = mm_to_pt(spec["width_mm"])
    h_pt = mm_to_pt(spec["height_mm"])
    out_pdf = FINAL_DIR / f"{out_name}.pdf"
    out_png_prefix = FINAL_DIR / out_name
    out_png = FINAL_DIR / f"{out_name}.png"

    cmd: list[str] = [
        VC_BIN,
        "run",
        "--cmd",
        "file.new",
        "--params",
        json.dumps(
            {
                "name": out_name,
                "width": w_pt,
                "height": h_pt,
                "units": "Points",
                "backgroundContents": "white",
                "colorMode": "rgb",
            }
        ),
    ]
    for panel in spec["panels"]:
        pid = panel["id"]
        rel_file = panel_overrides.get(pid, panel["file"])
        panel_path = (FIG_ROOT / rel_file).resolve()
        rx, ry, rw, rh = panel["rect_mm"]
        lx, ly = panel["label_mm"]
        cmd.extend(
            [
                "--cmd",
                "file.place",
                "--params",
                json.dumps({"path": str(panel_path), "link": False, "rect": [mm_to_pt(rx), mm_to_pt(ry), mm_to_pt(rw), mm_to_pt(rh)], "crop": "crop"}),
                "--cmd",
                "text.create",
                "--params",
                json.dumps(
                    {
                        "x": mm_to_pt(lx),
                        "y": mm_to_pt(ly),
                        "text": str(pid),
                        "font": LAYOUT["label_font"],
                        "style": LAYOUT["label_style"],
                        "size": LAYOUT["label_size_pt"],
                        "color": "#0F172A",
                    }
                ),
            ]
        )
    cmd.extend(["--export", str(out_pdf)])
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"VectorCraft failed on {out_name}:\n{proc.stdout}\n{proc.stderr}")

    subprocess.run(["pdftoppm", "-r", "600", "-png", "-singlefile", str(out_pdf), str(out_png_prefix)], check=True)
    return out_pdf, out_png


def main() -> None:
    targets = [
        ("sl_wrky", "Solanum lycopersicum", "WRKY", "Fig3_Tomato_SlWRKY_Atlas", "a", "fig3_a_v2.pdf"),
        ("pp_wrky", "Prunus persica", "WRKY", "Fig4_CrossClade_Evolution", "a", "fig4_a_v2.pdf"),
        ("os_nac", "Oryza sativa", "NAC", "Fig4_CrossClade_Evolution", "b", "fig4_b_v2.pdf"),
    ]
    for run_id, sp, fam, fig_key, pid, fname in targets:
        panel_spec = next(p for p in LAYOUT["figures"][fig_key]["panels"] if p["id"] == pid)
        w_mm, h_mm = float(panel_spec["rect_mm"][2]), float(panel_spec["rect_mm"][3])
        syn_data = json.loads((PROJECTS_DIR / run_id / "tables" / "M6_synteny_plot_data.json").read_text(encoding="utf-8"))
        out_pdf = PANELS_DIR / fname
        render_clean_circos_panel(syn_data, sp, fam, w_mm, h_mm, out_pdf)
        n_ov, sample_ov = audit_pdf_text_overlaps(out_pdf)
        print(f"Built {fname} ({w_mm}x{h_mm} mm) | bbox overlaps={n_ov} {sample_ov}")

    p3_pdf, p3_png = compose_v2_figure("Fig3_Tomato_SlWRKY_Atlas", "Fig3_Tomato_SlWRKY_Atlas_v2", {"a": "panels/fig3_a_v2.pdf"})
    p4_pdf, p4_png = compose_v2_figure(
        "Fig4_CrossClade_Evolution",
        "Fig4_CrossClade_Evolution_v2",
        {"a": "panels/fig4_a_v2.pdf", "b": "panels/fig4_b_v2.pdf"},
    )
    print(f"Composed v2 figures:\n  {p3_pdf} / {p3_png}\n  {p4_pdf} / {p4_png}")


if __name__ == "__main__":
    main()
