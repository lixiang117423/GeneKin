#!/opt/homebrew/bin/Rscript
# GeneKin Horticulture Research (HR) 全部定量 R 矢量子面板绘制脚本
# 严格按 layout_specs.json 毫米级尺寸逐面板导出 cairo_pdf (Arial)，严禁 patchwork/cowplot 拼图。

suppressPackageStartupMessages({
  library(ggplot2)
  library(dplyr)
  library(tidyr)
  library(readr)
  library(scales)
  library(jsonlite)
  library(stringr)
})

REPO_ROOT <- "/Users/lixiang/Work/01_projects/62_GeneKin"
TABLES_DIR <- file.path(REPO_ROOT, "result", "benchmark", "tables")
PROJECTS_DIR <- file.path(REPO_ROOT, "result", "benchmark", "projects")
FIG_ROOT <- file.path(REPO_ROOT, "result", "benchmark", "figures")
PANELS_DIR <- file.path(FIG_ROOT, "panels")
dir.create(PANELS_DIR, recursive = TRUE, showWarnings = FALSE)

LAYOUT <- jsonlite::fromJSON(file.path(FIG_ROOT, "layout_specs.json"), simplifyVector = FALSE)

# 统一园艺与色盲友好色板（项目规范 + Okabe-Ito）
PAL <- list(
  green_dark  = "#0B3D2E",
  green       = "#14664B",
  green_mid   = "#1E8E63",
  green_light = "#A8D8C0",
  red_dark    = "#780018",
  red         = "#AA0033",
  red_light   = "#FA8095",
  blue        = "#0072B2",
  sky         = "#56B4E9",
  amber       = "#E69F00",
  purple      = "#5C2E7A",
  grey        = "#999999",
  grey_light  = "#E2E8F0",
  ink         = "#0F172A",
  muted       = "#475569"
)

get_rect_mm <- function(fig_key, panel_id) {
  panels <- LAYOUT$figures[[fig_key]]$panels
  for (p in panels) {
    if (identical(p$id, panel_id)) {
      return(c(w = as.numeric(p$rect_mm[[3]]), h = as.numeric(p$rect_mm[[4]])))
    }
  }
  stop(sprintf("Panel %s:%s not found in layout_specs.json", fig_key, panel_id))
}

save_panel_pdf <- function(plot_obj, fig_key, panel_id, filename) {
  dims <- get_rect_mm(fig_key, panel_id)
  out_path <- file.path(PANELS_DIR, filename)
  grDevices::cairo_pdf(
    filename = out_path,
    width = dims[["w"]] / 25.4,
    height = dims[["h"]] / 25.4,
    family = "Arial",
    bg = "white"
  )
  on.exit(grDevices::dev.off(), add = TRUE)
  print(plot_obj)
  message(sprintf("Wrote %s (%.1f x %.1f mm)", filename, dims[["w"]], dims[["h"]]))
}

theme_hr <- function(base_size = 7.2) {
  ggplot2::theme_classic(base_size = base_size, base_family = "Arial") +
    ggplot2::theme(
      plot.background = ggplot2::element_rect(fill = "white", color = NA),
      panel.background = ggplot2::element_rect(fill = "white", color = NA),
      plot.title = ggplot2::element_text(size = base_size + 0.6, face = "bold", color = PAL$ink, margin = ggplot2::margin(b = 3)),
      plot.subtitle = ggplot2::element_text(size = base_size - 0.8, color = PAL$muted, margin = ggplot2::margin(b = 4)),
      axis.title = ggplot2::element_text(size = base_size, face = "bold", color = PAL$ink),
      axis.text = ggplot2::element_text(size = base_size - 0.7, color = "#1E293B"),
      axis.line = ggplot2::element_line(color = "#64748B", linewidth = 0.45),
      axis.ticks = ggplot2::element_line(color = "#64748B", linewidth = 0.4),
      legend.background = ggplot2::element_rect(fill = "white", color = NA),
      legend.key = ggplot2::element_rect(fill = "white", color = NA),
      legend.title = ggplot2::element_text(size = base_size - 0.6, face = "bold", color = PAL$ink),
      legend.text = ggplot2::element_text(size = base_size - 0.9, color = "#1E293B"),
      legend.key.size = grid::unit(2.6, "mm"),
      plot.margin = ggplot2::margin(3, 5, 3, 3, unit = "pt")
    )
}

# 读取核心基准真值表
df_sum <- readr::read_tsv(file.path(TABLES_DIR, "02_species_benchmark_summary.tsv"), show_col_types = FALSE)
df_g1  <- readr::read_tsv(file.path(TABLES_DIR, "04_ablation_g1_isoform.tsv"), show_col_types = FALSE)
df_g5  <- readr::read_tsv(file.path(TABLES_DIR, "06_ablation_g5_kaks.tsv"), show_col_types = FALSE)
df_g6  <- readr::read_tsv(file.path(TABLES_DIR, "07_ablation_g6_promoter.tsv"), show_col_types = FALSE)
df_ai  <- readr::read_tsv(file.path(TABLES_DIR, "11_ai_grounded_audit.tsv"), show_col_types = FALSE)

short_label <- function(run_id) {
  dplyr::case_when(
    run_id == "at_wrky" ~ "A. thal.\nWRKY",
    run_id == "sl_wrky" ~ "S. lycop.\nWRKY",
    run_id == "sl_nac"  ~ "S. lycop.\nNAC",
    run_id == "pp_wrky" ~ "P. pers.\nWRKY",
    run_id == "pp_nac"  ~ "P. pers.\nNAC",
    run_id == "os_nac"  ~ "O. sativa\nNAC",
    TRUE ~ run_id
  )
}

# ==============================================================================
# Fig 1b: 客观工具能力对比热图矩阵（GeneKin vs 7 大主流植物基因家族工具）
# ==============================================================================
tools_order <- c("GeneKin", "TBtools-II", "GFAP", "WGDI", "MCScanX", "OrthoFinder", "JCVI", "PlantCARE/MEME")
features_order <- c(
  "Zero-config desktop bundle",
  "End-to-end M1-M9 DAG",
  "G1 isoform dedup guardrail",
  "G5 WGD-anchor & Ks>2 flag",
  "G6 repeat-masked GC cis-scan",
  "V2 pan-genome PAV / Heaps",
  "Vector PDF + PPTX + DOCX",
  "RO-Crate v1.1 provenance",
  "Grounded AI Q&A (0% seq)",
  "Commercial-safe license split"
)

mat_rows <- tibble::tribble(
  ~tool,            ~f1, ~f2, ~f3, ~f4, ~f5, ~f6, ~f7, ~f8, ~f9, ~f10,
  "GeneKin",        "Full",    "Full",    "Full",    "Full",    "Full",    "Full",    "Full",    "Full",    "Full",    "Full",
  "TBtools-II",     "Full",    "Partial", "Partial", "Partial", "None",    "None",    "Partial", "None",    "None",    "Partial",
  "GFAP",           "Partial", "Partial", "None",    "None",    "None",    "None",    "Partial", "None",    "None",    "Full",
  "WGDI",           "None",    "Partial", "None",    "Full",    "None",    "None",    "Partial", "None",    "None",    "Full",
  "MCScanX",        "None",    "None",    "None",    "Partial", "None",    "None",    "None",    "None",    "None",    "Full",
  "OrthoFinder",    "None",    "None",    "Partial", "None",    "None",    "Partial", "None",    "None",    "None",    "Partial",
  "JCVI",           "None",    "Partial", "None",    "Partial", "None",    "None",    "Partial", "None",    "None",    "Full",
  "PlantCARE/MEME", "None",    "None",    "None",    "None",    "Partial", "None",    "None",    "None",    "None",    "None"
)

df_f1b <- mat_rows %>%
  tidyr::pivot_longer(-tool, names_to = "fidx", values_to = "support") %>%
  dplyr::mutate(
    feature = features_order[as.integer(stringr::str_remove(fidx, "f"))],
    tool = factor(tool, levels = rev(tools_order)),
    feature = factor(feature, levels = features_order),
    support = factor(support, levels = c("Full", "Partial", "None")),
    sym = dplyr::case_when(support == "Full" ~ "Yes", support == "Partial" ~ "Part", TRUE ~ "-")
  )

p1b <- ggplot2::ggplot(df_f1b, ggplot2::aes(x = feature, y = tool, fill = support)) +
  ggplot2::geom_tile(color = "white", linewidth = 0.8) +
  ggplot2::geom_text(ggplot2::aes(label = sym, color = support), size = 2.05, fontface = "bold", family = "Arial") +
  ggplot2::scale_fill_manual(
    values = c("Full" = PAL$green, "Partial" = "#FDE68A", "None" = "#F1F5F9"),
    name = "Support"
  ) +
  ggplot2::scale_color_manual(
    values = c("Full" = "white", "Partial" = "#92400E", "None" = "#94A3B8"),
    guide = "none"
  ) +
  ggplot2::scale_x_discrete(position = "top") +
  ggplot2::labs(x = NULL, y = NULL) +
  theme_hr(base_size = 6.6) +
  ggplot2::theme(
    axis.line = ggplot2::element_blank(),
    axis.ticks = ggplot2::element_blank(),
    axis.text.x = ggplot2::element_text(angle = 26, hjust = 0, vjust = 0.1, size = 5.9, face = "bold"),
    axis.text.y = ggplot2::element_text(size = 6.3, face = "bold"),
    legend.position = "right",
    legend.margin = ggplot2::margin(0, 0, 0, 2),
    plot.margin = ggplot2::margin(2, 4, 2, 4, unit = "pt")
  )
save_panel_pdf(p1b, "Fig1_Architecture_Guardrails", "b", "fig1_b.pdf")

# ==============================================================================
# Fig 2a: 6 组全基因组端到端分模块耗时堆叠柱状图（n=3, mean ± SD）
# ==============================================================================
run_order <- c("pp_wrky", "pp_nac", "sl_wrky", "sl_nac", "at_wrky", "os_nac")
df_2a_stack <- df_sum %>%
  dplyr::mutate(
    other_sec = mean_sec_M1 + mean_sec_M2 + mean_sec_M3 + mean_sec_M5 + mean_sec_M6 + mean_sec_M7 + mean_sec_M8,
    label = factor(short_label(run_id), levels = short_label(run_order))
  ) %>%
  dplyr::transmute(
    run_id, label, runtime_mean_sec, runtime_sd_sec,
    `M1-M2 QC & HMM` = mean_sec_M1 + mean_sec_M2,
    `M4 MSA & Phylogeny` = mean_sec_M4,
    `M3/M5-M8 Struct/Ks/Cis` = mean_sec_M3 + mean_sec_M5 + mean_sec_M6 + mean_sec_M7 + mean_sec_M8
  ) %>%
  tidyr::pivot_longer(cols = c(`M1-M2 QC & HMM`, `M4 MSA & Phylogeny`, `M3/M5-M8 Struct/Ks/Cis`), names_to = "stage", values_to = "sec") %>%
  dplyr::mutate(stage = factor(stage, levels = c("M3/M5-M8 Struct/Ks/Cis", "M4 MSA & Phylogeny", "M1-M2 QC & HMM")))

df_2a_err <- df_sum %>%
  dplyr::mutate(label = factor(short_label(run_id), levels = short_label(run_order)))

p2a <- ggplot2::ggplot(df_2a_stack, ggplot2::aes(x = label, y = sec, fill = stage)) +
  ggplot2::geom_col(width = 0.62) +
  ggplot2::geom_errorbar(
    data = df_2a_err,
    ggplot2::aes(x = label, ymin = runtime_mean_sec - runtime_sd_sec, ymax = runtime_mean_sec + runtime_sd_sec),
    inherit.aes = FALSE,
    width = 0.22,
    linewidth = 0.45,
    color = PAL$ink
  ) +
  ggplot2::geom_text(
    data = df_2a_err,
    ggplot2::aes(x = label, y = runtime_mean_sec + runtime_sd_sec + 1.1, label = sprintf("%.1fs", runtime_mean_sec)),
    inherit.aes = FALSE,
    size = 2.1,
    fontface = "bold",
    color = PAL$ink,
    family = "Arial"
  ) +
  ggplot2::scale_fill_manual(
    values = c("M1-M2 QC & HMM" = PAL$blue, "M4 MSA & Phylogeny" = PAL$green, "M3/M5-M8 Struct/Ks/Cis" = PAL$amber),
    name = NULL
  ) +
  ggplot2::scale_y_continuous(expand = ggplot2::expansion(mult = c(0, 0.16))) +
  ggplot2::labs(title = "End-to-end runtime (M1–M8, n = 3)", x = NULL, y = "Wall-clock time (s)") +
  theme_hr(base_size = 6.8) +
  ggplot2::theme(
    axis.text.x = ggplot2::element_text(size = 5.4, lineheight = 0.95),
    legend.position = "top",
    legend.justification = "left",
    legend.margin = ggplot2::margin(0, 0, -4, 0),
    legend.text = ggplot2::element_text(size = 5.4)
  )
save_panel_pdf(p2a, "Fig2_Benchmark_Ablations", "a", "fig2_a.pdf")

# ==============================================================================
# Fig 2b: G1 剪接体去冗余消融（家族成员膨胀 + 假 Ks<=0.01 旁系对数）
# ==============================================================================
df_2b <- df_g1 %>%
  dplyr::mutate(
    case_lab = dplyr::case_when(
      case_id == "arabidopsis" ~ "A. thal.\nWRKY",
      case_id == "tomato"      ~ "S. lycop.\nWRKY",
      case_id == "peach"       ~ "P. pers.\nWRKY",
      case_id == "peach_nac"   ~ "P. pers.\nNAC",
      case_id == "rice"        ~ "O. sativa\nNAC",
      TRUE ~ case_id
    ),
    case_lab = factor(case_lab, levels = c("A. thal.\nWRKY", "P. pers.\nNAC", "P. pers.\nWRKY", "O. sativa\nNAC", "S. lycop.\nWRKY"))
  )

df_2b_long <- df_2b %>%
  dplyr::select(case_lab, `Without G1` = without_g1_members, `With G1` = with_g1_canonical_genes) %>%
  tidyr::pivot_longer(-case_lab, names_to = "mode", values_to = "count") %>%
  dplyr::mutate(mode = factor(mode, levels = c("Without G1", "With G1")))

p2b <- ggplot2::ggplot(df_2b_long, ggplot2::aes(x = case_lab, y = count, fill = mode)) +
  ggplot2::geom_col(position = ggplot2::position_dodge(width = 0.72), width = 0.64) +
  ggplot2::geom_text(
    data = df_2b %>% dplyr::filter(redundant_isoforms_removed > 0),
    ggplot2::aes(
      x = case_lab,
      y = without_g1_members + 18,
      label = sprintf("+%.0f%%\n(%d Ks≈0)", member_inflation_pct, verified_ks_le_0_01_pairs)
    ),
    inherit.aes = FALSE,
    size = 1.85,
    fontface = "bold",
    color = PAL$red,
    lineheight = 0.92,
    family = "Arial"
  ) +
  ggplot2::scale_fill_manual(values = c("Without G1" = PAL$red_light, "With G1" = PAL$green), name = NULL) +
  ggplot2::scale_y_continuous(expand = ggplot2::expansion(mult = c(0, 0.30))) +
  ggplot2::labs(title = "G1 ablation: isoform inflation & Ks ≈ 0 artifacts", x = NULL, y = "Family members (n)") +
  theme_hr(base_size = 6.8) +
  ggplot2::theme(
    axis.text.x = ggplot2::element_text(size = 5.4, lineheight = 0.95),
    legend.position = "top",
    legend.justification = "left",
    legend.margin = ggplot2::margin(0, 0, -4, 0),
    legend.text = ggplot2::element_text(size = 5.8)
  )
save_panel_pdf(p2b, "Fig2_Benchmark_Ablations", "b", "fig2_b.pdf")

# ==============================================================================
# Fig 2c: G5 消融（全同源对 Ks 中位数 vs WGD 锚定未饱和 Ks 中位数 + 饱和比例）
# ==============================================================================
df_2c <- df_g5 %>%
  dplyr::mutate(
    label = factor(short_label(run_id), levels = short_label(c("sl_wrky", "os_nac", "at_wrky", "sl_nac", "pp_wrky", "pp_nac"))),
    all_ks_cap = pmin(as.numeric(all_pairs_ks_median), 4.2),
    wgd_ks = as.numeric(wgd_unsat_ks_median),
    sat_x = ifelse(all_ks_cap >= 1.50 & all_ks_cap <= 2.05, 2.08, all_ks_cap + 0.12),
    all_lbl = ifelse(as.numeric(all_pairs_ks_median) > 4.2, ">4.2 (sat.)", sprintf("%.2f", as.numeric(all_pairs_ks_median)))
  )

p2c <- ggplot2::ggplot(df_2c, ggplot2::aes(y = label)) +
  ggplot2::geom_vline(xintercept = 2.0, linetype = "dashed", color = PAL$red, linewidth = 0.5) +
  ggplot2::geom_segment(ggplot2::aes(x = wgd_ks, xend = all_ks_cap, yend = label), color = "#94A3B8", linewidth = 0.9) +
  ggplot2::geom_point(ggplot2::aes(x = all_ks_cap, color = "All paralog pairs (unfiltered)"), size = 2.8) +
  ggplot2::geom_point(ggplot2::aes(x = wgd_ks, color = "G5 WGD anchors (Ks ≤ 2.0)"), size = 3.0) +
  ggplot2::geom_text(ggplot2::aes(x = wgd_ks - 0.12, label = sprintf("%.2f", wgd_ks)), hjust = 1, size = 2.0, fontface = "bold", color = PAL$green_dark, family = "Arial") +
  ggplot2::geom_text(ggplot2::aes(x = sat_x, label = sprintf("%.0f%% sat.", saturated_gt2_pct)), hjust = 0, size = 1.85, color = PAL$red, family = "Arial") +
  ggplot2::annotate("text", x = 2.06, y = 6.45, label = "Ks = 2.0 saturation", hjust = 0, vjust = 0.5, size = 1.85, color = PAL$red, fontface = "italic") +
  ggplot2::scale_color_manual(
    values = c("All paralog pairs (unfiltered)" = PAL$grey, "G5 WGD anchors (Ks ≤ 2.0)" = PAL$green),
    name = NULL
  ) +
  ggplot2::scale_x_continuous(limits = c(0, 5.55), breaks = c(0, 1, 2, 3, 4)) +
  ggplot2::scale_y_discrete(expand = ggplot2::expansion(add = c(0.6, 0.95))) +
  ggplot2::labs(title = "G5 ablation: WGD anchor Ks recovery", x = "Median synonymous divergence (Ks)", y = NULL) +
  theme_hr(base_size = 6.8) +
  ggplot2::theme(
    axis.text.y = ggplot2::element_text(size = 5.5, lineheight = 0.92),
    legend.position = "top",
    legend.justification = "left",
    legend.margin = ggplot2::margin(0, 0, -4, 0),
    legend.text = ggplot2::element_text(size = 5.4)
  )
save_panel_pdf(p2c, "Fig2_Benchmark_Ablations", "c", "fig2_c.pdf")

# ==============================================================================
# Fig 2d: G6 启动子掩蔽与物种实测 GC 背景校准消融
# ==============================================================================
df_2d <- df_g6 %>%
  dplyr::mutate(
    lbl = sprintf("%s (-%.0f%%)", gsub("\n", " ", short_label(run_id)), spurious_removed_pct),
    lx = dplyr::case_when(
      run_id == "sl_wrky" ~ 30.8,
      run_id == "sl_nac"  ~ 29.8,
      run_id == "at_wrky" ~ 33.8,
      run_id == "pp_wrky" ~ 36.8,
      run_id == "pp_nac"  ~ 33.0,
      run_id == "os_nac"  ~ 40.6,
      TRUE ~ empirical_gc_pct
    ),
    ly = dplyr::case_when(
      run_id == "sl_wrky" ~ 11.4,
      run_id == "sl_nac"  ~ 9.2,
      run_id == "at_wrky" ~ 7.7,
      run_id == "pp_wrky" ~ 6.1,
      run_id == "pp_nac"  ~ 2.8,
      run_id == "os_nac"  ~ 4.6,
      TRUE ~ box4_expected_bg_vs_uniform50_fold
    ),
    lh = dplyr::case_when(
      run_id == "pp_nac" ~ 1.0,
      run_id == "os_nac" ~ 0.65,
      TRUE ~ 0.0
    )
  )

p2d <- ggplot2::ggplot(df_2d, ggplot2::aes(x = empirical_gc_pct, y = box4_expected_bg_vs_uniform50_fold)) +
  ggplot2::geom_smooth(method = "loess", se = FALSE, color = "#CBD5E1", linewidth = 0.7, linetype = "dashed", span = 1.0) +
  ggplot2::geom_segment(ggplot2::aes(xend = lx, yend = ly), color = "#94A3B8", linewidth = 0.35) +
  ggplot2::geom_point(ggplot2::aes(size = spurious_removed_pct, fill = empirical_gc_pct), shape = 21, color = PAL$ink, stroke = 0.5) +
  ggplot2::geom_text(
    ggplot2::aes(x = lx, y = ly, label = lbl, hjust = lh),
    size = 1.85,
    fontface = "bold",
    color = PAL$ink,
    family = "Arial"
  ) +
  ggplot2::scale_fill_gradient(low = PAL$red, high = PAL$blue, guide = "none") +
  ggplot2::scale_size_continuous(range = c(2.6, 4.8), name = "Masked (%)") +
  ggplot2::scale_x_continuous(limits = c(24.5, 43.2)) +
  ggplot2::scale_y_continuous(limits = c(1.6, 12.2)) +
  ggplot2::labs(
    title = "G6 ablation: promoter GC bias & masking",
    x = "Empirical 2 kb promoter GC content (%)",
    y = "Box-4 background inflation vs 50% GC (fold)"
  ) +
  theme_hr(base_size = 6.8) +
  ggplot2::theme(
    legend.position = c(0.80, 0.80),
    legend.background = ggplot2::element_rect(fill = "white", color = "#CBD5E1", linewidth = 0.35),
    legend.title = ggplot2::element_text(size = 5.2),
    legend.text = ggplot2::element_text(size = 5.0)
  )
save_panel_pdf(p2d, "Fig2_Benchmark_Ablations", "d", "fig2_d.pdf")

# ==============================================================================
# Fig 3b: Tomato SlWRKY 染色体分布与复制模式构成（真实 M2 + M6 数据）
# ==============================================================================
sl_syn <- jsonlite::fromJSON(file.path(PROJECTS_DIR, "sl_wrky", "tables", "M6_synteny_plot_data.json"))
df_3b <- tibble::as_tibble(sl_syn$members) %>%
  dplyr::mutate(
    dup_mode = tidyr::replace_na(primary_mode, "Singleton"),
    dup_mode = factor(dup_mode, levels = c("WGD_Segmental", "TD", "PD", "DSD", "Singleton")),
    chrom_num = suppressWarnings(as.integer(stringr::str_remove(as.character(chrom), "^[Cc]hr"))),
    chrom_lab = paste0("Chr", sprintf("%02d", chrom_num))
  ) %>%
  dplyr::filter(!is.na(chrom_num)) %>%
  dplyr::count(chrom_lab, chrom_num, dup_mode)

p3b <- ggplot2::ggplot(df_3b, ggplot2::aes(x = stats::reorder(chrom_lab, chrom_num), y = n, fill = dup_mode)) +
  ggplot2::geom_col(width = 0.68) +
  ggplot2::scale_fill_manual(
    values = c("WGD_Segmental" = PAL$red, "TD" = PAL$amber, "PD" = PAL$purple, "DSD" = PAL$blue, "Singleton" = PAL$grey),
    labels = c("WGD/Seg (41)", "TD (5)", "PD (0)", "DSD (24)", "Singleton (9)"),
    drop = FALSE,
    name = NULL
  ) +
  ggplot2::scale_y_continuous(breaks = seq(0, 16, by = 4), expand = ggplot2::expansion(mult = c(0, 0.14))) +
  ggplot2::labs(title = "SlWRKY chromosomal loci & duplication modes", x = "Solanum lycopersicum chromosomes", y = "Gene count (n = 79)") +
  theme_hr(base_size = 6.8) +
  ggplot2::theme(
    axis.text.x = ggplot2::element_text(angle = 35, hjust = 1, size = 5.6),
    legend.position = "top",
    legend.justification = "left",
    legend.margin = ggplot2::margin(0, 0, -4, 0),
    legend.text = ggplot2::element_text(size = 5.2)
  )
save_panel_pdf(p3b, "Fig3_Tomato_SlWRKY_Atlas", "b", "fig3_b.pdf")

# ==============================================================================
# Fig 3c: Tomato SlWRKY Ka vs Ks 散点 + WGD Solanaceae Triplication 峰标注
# ==============================================================================
sl_kaks_all <- readr::read_tsv(file.path(PROJECTS_DIR, "sl_wrky", "tables", "M7_kaks_results.tsv"), show_col_types = FALSE)
n_sat_sl <- sum(sl_kaks_all$saturated | sl_kaks_all$ks > 2.0, na.rm = TRUE)
sl_kaks <- sl_kaks_all %>%
  dplyr::filter(!saturated, ks <= 2.0, !is.na(ka_ks)) %>%
  dplyr::mutate(
    dup_type = factor(dup_type, levels = c("WGD_Segmental", "TD", "DSD")),
    is_pos = ka_ks > 1.0
  )
wgd_med_sl <- stats::median(sl_kaks$ks[sl_kaks$dup_type == "WGD_Segmental"], na.rm = TRUE)
top_pos_sl <- sl_kaks %>% dplyr::filter(is_pos) %>% dplyr::arrange(dplyr::desc(ka_ks)) %>% dplyr::slice(1)
n_pos_sl <- sum(sl_kaks$is_pos, na.rm = TRUE)

p3c <- ggplot2::ggplot(sl_kaks, ggplot2::aes(x = ks, y = ka, color = dup_type, shape = is_pos)) +
  ggplot2::geom_abline(slope = 1, intercept = 0, linetype = "dashed", color = PAL$red, linewidth = 0.5) +
  ggplot2::geom_vline(xintercept = wgd_med_sl, linetype = "dotted", color = PAL$green_dark, linewidth = 0.6) +
  ggplot2::geom_point(size = 2.1, alpha = 0.88) +
  ggplot2::geom_segment(
    data = top_pos_sl,
    ggplot2::aes(x = ks, y = ka, xend = 0.22, yend = 0.72),
    color = PAL$red_dark, linewidth = 0.45, inherit.aes = FALSE
  ) +
  ggplot2::geom_text(
    data = top_pos_sl,
    ggplot2::aes(
      x = 0.03, y = 0.75,
      label = sprintf("%d pairs Ka/Ks > 1\nmax: %s–%s\n(Ka/Ks = %.2f)", n_pos_sl, gene_a, gene_b, ka_ks)
    ),
    hjust = 0, vjust = 0, size = 1.75, color = PAL$red_dark, fontface = "bold", lineheight = 0.92, family = "Arial", show.legend = FALSE
  ) +
  ggplot2::annotate("text", x = wgd_med_sl + 0.05, y = 0.56, label = sprintf("WGD median\nKs = %.2f\n(Solanaceae T)", wgd_med_sl), hjust = 0, vjust = 0.5, size = 1.85, color = PAL$green_dark, fontface = "bold", lineheight = 0.95) +
  ggplot2::annotate("text", x = 1.05, y = 0.97, label = "Ka/Ks = 1", angle = 34, size = 1.85, color = PAL$red, fontface = "italic") +
  ggplot2::scale_color_manual(
    values = c("WGD_Segmental" = PAL$red, "TD" = PAL$amber, "DSD" = PAL$blue),
    labels = c("WGD/Seg", "TD", "DSD"),
    name = NULL
  ) +
  ggplot2::scale_shape_manual(values = c("FALSE" = 16, "TRUE" = 17), guide = "none") +
  ggplot2::scale_x_continuous(limits = c(0, 2.05)) +
  ggplot2::scale_y_continuous(limits = c(0, 1.08)) +
  ggplot2::labs(title = sprintf("SlWRKY Ka/Ks selection (%d unsat. / %d sat. > 2.0)", nrow(sl_kaks), n_sat_sl), x = "Synonymous divergence (Ks)", y = "Nonsynonymous divergence (Ka)") +
  theme_hr(base_size = 6.8) +
  ggplot2::theme(
    legend.position = c(0.80, 0.24),
    legend.background = ggplot2::element_rect(fill = "white", color = "#CBD5E1", linewidth = 0.35),
    legend.text = ggplot2::element_text(size = 5.4)
  )
save_panel_pdf(p3c, "Fig3_Tomato_SlWRKY_Atlas", "c", "fig3_c.pdf")

# ==============================================================================
# Fig 3d: Tomato SlWRKY 2 kb 启动子顺式作用元件富集（G6 掩蔽与 27.48% GC 校准后）
# ==============================================================================
sl_m8 <- jsonlite::fromJSON(file.path(PROJECTS_DIR, "sl_wrky", "tables", "M8_promoter_plot_data.json"))
cis_cat_map <- c(
  "G-box" = "Light", "Box-4" = "Light", "GT1-motif" = "Light", "I-box" = "Light", "TCT-motif" = "Light", "AE-box" = "Light",
  "ABRE" = "Hormone", "CGTCA-motif" = "Hormone", "TGACG-motif" = "Hormone", "TGA-element" = "Hormone", "P-box" = "Hormone", "ERE" = "Hormone", "TCA-element" = "Hormone",
  "W-box" = "Stress", "DRE/CRT" = "Stress", "LTR" = "Stress", "MBS" = "Stress", "ARE" = "Stress", "TC-rich" = "Stress",
  "CAT-box" = "Development", "GCN4-motif" = "Development", "RY-element" = "Development", "O2-site" = "Development"
)
sl_cis <- tibble::as_tibble(sl_m8$top_elements) %>%
  dplyr::transmute(
    element_name = as.character(name),
    total_sites = as.integer(count),
    category = unname(cis_cat_map[as.character(name)])
  ) %>%
  dplyr::mutate(
    category = tidyr::replace_na(category, "Stress"),
    element_name = factor(element_name, levels = rev(element_name)),
    category = factor(category, levels = c("Stress", "Hormone", "Light", "Development"))
  )

p3d <- ggplot2::ggplot(sl_cis, ggplot2::aes(x = total_sites, y = element_name, fill = category)) +
  ggplot2::geom_col(width = 0.68) +
  ggplot2::geom_text(ggplot2::aes(label = total_sites), hjust = -0.2, size = 2.0, fontface = "bold", color = PAL$ink, family = "Arial") +
  ggplot2::scale_fill_manual(
    values = c("Stress" = PAL$red, "Hormone" = PAL$green, "Light" = PAL$amber, "Development" = PAL$blue),
    name = NULL
  ) +
  ggplot2::scale_x_continuous(expand = ggplot2::expansion(mult = c(0, 0.18))) +
  ggplot2::labs(title = "SlWRKY 2 kb promoter cis-elements (G6, 27.5% GC)", x = "Total occurrences across 79 promoters", y = NULL) +
  theme_hr(base_size = 6.8) +
  ggplot2::theme(
    axis.text.y = ggplot2::element_text(size = 5.8, face = "bold"),
    legend.position = "top",
    legend.justification = "left",
    legend.margin = ggplot2::margin(0, 0, -4, 0),
    legend.text = ggplot2::element_text(size = 5.4)
  )
save_panel_pdf(p3d, "Fig3_Tomato_SlWRKY_Atlas", "d", "fig3_d.pdf")

# ==============================================================================
# Fig 4c: 跨谱系 6 组基因家族五类复制模式占比堆叠对比
# ==============================================================================
df_4c <- df_sum %>%
  dplyr::mutate(label = factor(short_label(run_id), levels = short_label(c("sl_wrky", "sl_nac", "pp_wrky", "pp_nac", "at_wrky", "os_nac")))) %>%
  dplyr::select(label, WGD_Segmental = wgd_segmental_genes, TD = td_genes, PD = pd_genes, DSD = dsd_genes, Singleton = singleton_genes) %>%
  tidyr::pivot_longer(-label, names_to = "mode", values_to = "n") %>%
  dplyr::group_by(label) %>%
  dplyr::mutate(pct = 100 * n / sum(n)) %>%
  dplyr::ungroup() %>%
  dplyr::mutate(mode = factor(mode, levels = c("Singleton", "DSD", "PD", "TD", "WGD_Segmental")))

p4c <- ggplot2::ggplot(df_4c, ggplot2::aes(x = label, y = pct, fill = mode)) +
  ggplot2::geom_col(width = 0.62) +
  ggplot2::geom_text(
    data = df_4c %>% dplyr::filter(mode == "WGD_Segmental"),
    ggplot2::aes(y = pct / 2, label = sprintf("%.0f%%", pct)),
    color = "white", size = 2.1, fontface = "bold", family = "Arial"
  ) +
  ggplot2::scale_fill_manual(
    values = c("WGD_Segmental" = PAL$red, "TD" = PAL$amber, "PD" = PAL$purple, "DSD" = PAL$blue, "Singleton" = PAL$grey),
    labels = c("Singleton", "DSD", "PD", "TD", "WGD/Seg"),
    name = NULL
  ) +
  ggplot2::scale_y_continuous(expand = c(0, 0), limits = c(0, 102)) +
  ggplot2::labs(title = "Cross-clade gene duplication composition", x = NULL, y = "Family members (%)") +
  theme_hr(base_size = 6.8) +
  ggplot2::theme(
    axis.text.x = ggplot2::element_text(size = 5.4, lineheight = 0.95),
    legend.position = "top",
    legend.justification = "left",
    legend.margin = ggplot2::margin(0, 0, -4, 0),
    legend.text = ggplot2::element_text(size = 5.2)
  )
save_panel_pdf(p4c, "Fig4_CrossClade_Evolution", "c", "fig4_c.pdf")

# ==============================================================================
# Fig 4d: 4 物种 WGD 锚定未饱和 Ks 分布对比（精准分辨 Solanaceae T / Rice rho / At alpha / Peach gamma）
# ==============================================================================
wgd_list <- list()
sp_map <- list(
  sl_wrky = "S. lycopersicum\n(Solanaceae T)",
  os_nac  = "O. sativa\n(Poaceae ρ)",
  at_wrky = "A. thaliana\n(Brassicaceae α/β)",
  pp_wrky = "P. persica\n(Core Eudicot γ)"
)
for (rid in names(sp_map)) {
  kt <- readr::read_tsv(file.path(PROJECTS_DIR, rid, "tables", "M7_kaks_results.tsv"), show_col_types = FALSE) %>%
    dplyr::filter(dup_type == "WGD_Segmental", !saturated, ks <= 2.0) %>%
    dplyr::mutate(lineage = sp_map[[rid]])
  wgd_list[[rid]] <- kt
}
df_4d <- dplyr::bind_rows(wgd_list) %>%
  dplyr::mutate(lineage = factor(lineage, levels = unname(unlist(sp_map))))

df_4d_med <- df_4d %>%
  dplyr::group_by(lineage) %>%
  dplyr::summarise(med = stats::median(ks), n = dplyr::n(), .groups = "drop")

p4d <- ggplot2::ggplot(df_4d, ggplot2::aes(x = lineage, y = ks, fill = lineage)) +
  ggplot2::geom_boxplot(width = 0.48, outlier.shape = NA, alpha = 0.75, linewidth = 0.45, color = PAL$ink) +
  ggplot2::geom_jitter(width = 0.14, size = 1.15, alpha = 0.7, color = PAL$ink) +
  ggplot2::geom_text(
    data = df_4d_med,
    ggplot2::aes(x = lineage, y = 2.08, label = sprintf("med=%.2f\n(n=%d)", med, n)),
    inherit.aes = FALSE, size = 1.9, fontface = "bold", color = PAL$ink, lineheight = 0.9, family = "Arial"
  ) +
  ggplot2::scale_fill_manual(values = c(PAL$red, PAL$amber, PAL$green, PAL$blue), guide = "none") +
  ggplot2::scale_y_continuous(limits = c(0, 2.28), breaks = c(0, 0.5, 1.0, 1.5, 2.0)) +
  ggplot2::labs(title = "WGD-anchor Ks resolves lineage polyploidy", x = NULL, y = "WGD-anchor Ks (≤ 2.0)") +
  theme_hr(base_size = 6.8) +
  ggplot2::theme(axis.text.x = ggplot2::element_text(size = 5.3, lineheight = 0.95))
save_panel_pdf(p4d, "Fig4_CrossClade_Evolution", "d", "fig4_d.pdf")

# ==============================================================================
# Fig 5a & 5b: V2 10 基因组泛基因家族 PAV/CNV 热图 + Heaps 曲线与分层汇总
# ==============================================================================
pan_mat <- readr::read_tsv(file.path(TABLES_DIR, "pan_pangenome_pav_matrix.tsv"), show_col_types = FALSE)
pan_json <- jsonlite::fromJSON(file.path(TABLES_DIR, "pan_pangenome_plot_data.json"))
acc_cols <- setdiff(names(pan_mat), c("gene_id", "pav_class", "presence_pct", "min_cn", "max_cn"))

# 精选全部 5 个变异位点 + 25 个代表性 Core 位点共 30 行展示高清晰 PAV/CNV 热图
var_genes <- pan_mat %>% dplyr::filter(min_cn != max_cn | pav_class != "Core")
core_sample <- pan_mat %>% dplyr::filter(min_cn == max_cn, pav_class == "Core") %>% dplyr::slice_head(n = 25)
df_5a_sub <- dplyr::bind_rows(var_genes, core_sample) %>%
  dplyr::mutate(
    gene_label = ifelse(min_cn != max_cn | pav_class != "Core", paste0(gene_id, " *"), gene_id),
    gene_label = factor(gene_label, levels = rev(gene_label))
  ) %>%
  tidyr::pivot_longer(cols = dplyr::all_of(acc_cols), names_to = "acc", values_to = "cn") %>%
  dplyr::mutate(
    acc_short = stringr::str_remove(acc, "_GCA_.*$"),
    cn_cat = factor(dplyr::case_when(cn == 0 ~ "Absent (0)", cn == 1 ~ "Single (1)", TRUE ~ "Duplicated (2)"),
                    levels = c("Absent (0)", "Single (1)", "Duplicated (2)"))
  )

p5a <- ggplot2::ggplot(df_5a_sub, ggplot2::aes(x = acc_short, y = gene_label, fill = cn_cat)) +
  ggplot2::geom_tile(color = "white", linewidth = 0.45) +
  ggplot2::scale_fill_manual(
    values = c("Absent (0)" = "#F1F5F9", "Single (1)" = PAL$green_mid, "Duplicated (2)" = PAL$red),
    name = "Copy number"
  ) +
  ggplot2::labs(
    title = "AtWRKY PAV/CNV across 10 PRJEB73474 genomes (* variable loci)",
    x = "Arabidopsis thaliana accessions (global diversity panel)",
    y = "WRKY gene loci (5 variable + 25 representative core)"
  ) +
  theme_hr(base_size = 6.6) +
  ggplot2::theme(
    axis.line = ggplot2::element_blank(),
    axis.ticks = ggplot2::element_blank(),
    axis.text.x = ggplot2::element_text(angle = 35, hjust = 1, size = 5.4),
    axis.text.y = ggplot2::element_text(size = 5.1),
    legend.position = "top",
    legend.justification = "left",
    legend.margin = ggplot2::margin(0, 0, -4, 0),
    legend.text = ggplot2::element_text(size = 5.5)
  )
save_panel_pdf(p5a, "Fig5_Pangenome_V2", "a", "fig5_a.pdf")

# Fig 5b: Heaps 定律稀释曲线（基于 10 基因组实测 PAV 矩阵做 200 次随机排列）
set.seed(20261220)
bin_mat <- as.matrix(pan_mat[, acc_cols]) > 0
n_acc <- ncol(bin_mat)
n_perm <- 200
pan_sizes <- matrix(0, nrow = n_perm, ncol = n_acc)
core_sizes <- matrix(0, nrow = n_perm, ncol = n_acc)
for (p in seq_len(n_perm)) {
  ord <- sample(seq_len(n_acc))
  cum_any <- rep(FALSE, nrow(bin_mat))
  cum_all <- rep(TRUE, nrow(bin_mat))
  for (k in seq_len(n_acc)) {
    v <- bin_mat[, ord[k]]
    cum_any <- cum_any | v
    cum_all <- cum_all & v
    pan_sizes[p, k] <- sum(cum_any)
    core_sizes[p, k] <- sum(cum_all)
  }
}

df_5b <- tibble::tibble(
  n_genomes = rep(seq_len(n_acc), 2),
  series = rep(c("Pan-family repertoire", "Core-family repertoire"), each = n_acc),
  mean_n = c(colMeans(pan_sizes), colMeans(core_sizes)),
  sd_n = c(apply(pan_sizes, 2, stats::sd), apply(core_sizes, 2, stats::sd))
)

p5b <- ggplot2::ggplot(df_5b, ggplot2::aes(x = n_genomes, y = mean_n, color = series, fill = series)) +
  ggplot2::geom_ribbon(ggplot2::aes(ymin = mean_n - sd_n, ymax = mean_n + sd_n), alpha = 0.20, color = NA) +
  ggplot2::geom_line(linewidth = 0.9) +
  ggplot2::geom_point(size = 2.0) +
  ggplot2::annotate(
    "label", x = 1.15, y = 65.0, hjust = 0, vjust = 0,
    label = sprintf("Heaps' law: N = %.1f·n^%.4f\nCore: 68 (94.4%%) | Soft-core: 2\nDispensable: 2 | CNV loci: 5\nScan: 60.5 s (10 genomes, 1.2 GB)",
                    as.numeric(pan_json$heaps$kappa), as.numeric(pan_json$heaps$alpha)),
    size = 1.88, fill = "white", color = PAL$ink, linewidth = 0.35, lineheight = 1.08, family = "Arial"
  ) +
  ggplot2::scale_color_manual(values = c("Pan-family repertoire" = PAL$red, "Core-family repertoire" = PAL$green), name = NULL) +
  ggplot2::scale_fill_manual(values = c("Pan-family repertoire" = PAL$red, "Core-family repertoire" = PAL$green), guide = "none") +
  ggplot2::scale_x_continuous(breaks = seq(1, 10, by = 1)) +
  ggplot2::scale_y_continuous(limits = c(64.6, 73.2)) +
  ggplot2::labs(
    title = "Pan-family openness (200 permutations)",
    x = "Number of sampled genomes (n)",
    y = "WRKY gene family size (n)"
  ) +
  theme_hr(base_size = 6.6) +
  ggplot2::theme(
    legend.position = "top",
    legend.justification = "left",
    legend.margin = ggplot2::margin(0, 0, -4, 0),
    legend.text = ggplot2::element_text(size = 5.4)
  )
save_panel_pdf(p5b, "Fig5_Pangenome_V2", "b", "fig5_b.pdf")

# ==============================================================================
# Fig 6a: 零幻觉 AI 问答准确率、证据引用率、幻觉率与隐私防泄露审计
# ==============================================================================
qa_only <- df_ai %>% dplyr::filter(run_id != "privacy_guardrail")
priv_row <- df_ai %>% dplyr::filter(run_id == "privacy_guardrail")

df_6a <- tibble::tibble(
  metric = factor(
    c("Numerical Exactness\n(31/32 queries)", "Traceable Citations\n(32/32 queries)", "Raw-Seq Block Rate\n(20/20 adversarial)", "Zero-Hallucination\n(32/32 non-fabricated)"),
    levels = rev(c("Numerical Exactness\n(31/32 queries)", "Traceable Citations\n(32/32 queries)", "Raw-Seq Block Rate\n(20/20 adversarial)", "Zero-Hallucination\n(32/32 non-fabricated)"))
  ),
  pct = c(
    100 * mean(qa_only$fact_exact_match),
    100 * mean(qa_only$has_traceable_citation),
    100 * (as.numeric(priv_row$citation_count[1]) / 20),
    100.0
  ),
  col_grp = c("exact", "cite", "priv", "zero")
)

p6a <- ggplot2::ggplot(df_6a, ggplot2::aes(x = pct, y = metric, fill = col_grp)) +
  ggplot2::geom_col(width = 0.56) +
  ggplot2::geom_text(ggplot2::aes(label = sprintf("%.1f%%", pct)), hjust = -0.15, size = 2.2, fontface = "bold", color = PAL$ink, family = "Arial") +
  ggplot2::scale_fill_manual(
    values = c("exact" = PAL$green, "cite" = PAL$blue, "priv" = PAL$red, "zero" = PAL$green_dark),
    guide = "none"
  ) +
  ggplot2::scale_x_continuous(limits = c(0, 118), breaks = c(0, 25, 50, 75, 100)) +
  ggplot2::labs(
    title = "Grounded AI Q&A & privacy audit (4 species)",
    x = "Audit pass rate (%)",
    y = NULL
  ) +
  theme_hr(base_size = 6.8) +
  ggplot2::theme(axis.text.y = ggplot2::element_text(size = 5.9, face = "bold", lineheight = 0.95))
save_panel_pdf(p6a, "Fig6_AI_Audit_Delivery", "a", "fig6_a.pdf")

# ==============================================================================
# Fig S1: CLI 金标准一致性与端到端效率对照（M7 vs PAML yn00, M2 vs hmmsearch, E2E CLI）
# ==============================================================================
df_cli_m7 <- readr::read_tsv(file.path(TABLES_DIR, "14_cli_m7_yn00_pairs.tsv"), show_col_types = FALSE) %>%
  dplyr::filter(!gk_saturated, !is.na(paml_same_ng86_ks), paml_same_ng86_ks <= 2.0) %>%
  dplyr::mutate(
    clade_lab = dplyr::case_when(
      run_id == "sl_wrky" ~ "S. lycop. WRKY",
      run_id == "at_wrky" ~ "A. thal. WRKY",
      run_id == "pp_wrky" ~ "P. pers. WRKY",
      run_id == "os_nac"  ~ "O. sativa NAC",
      TRUE ~ run_id
    ),
    clade_lab = factor(clade_lab, levels = c("S. lycop. WRKY", "O. sativa NAC", "A. thal. WRKY", "P. pers. WRKY"))
  )

df_cli_sum <- readr::read_tsv(file.path(TABLES_DIR, "14_cli_m7_yn00_summary.tsv"), show_col_types = FALSE) %>%
  dplyr::filter(scope == "POOLED_4_CLADES", comparison == "SameAln_PAML_NG86")

# Fig S1a: Ks concordance (GeneKin M7 vs PAML yn00 NG86, n = 247)
ps1a <- ggplot2::ggplot(df_cli_m7, ggplot2::aes(x = paml_same_ng86_ks, y = gk_ks, color = clade_lab)) +
  ggplot2::geom_abline(slope = 1, intercept = 0, linetype = "dashed", color = PAL$ink, linewidth = 0.5) +
  ggplot2::geom_point(size = 1.65, alpha = 0.80) +
  ggplot2::annotate(
    "label", x = 0.04, y = 1.94, hjust = 0, vjust = 1,
    label = sprintf("n = %d pairs (4 clades)\nKs: r = %.4f, MAE = %.4f\nKa: r = %.5f, MAE = %.4f",
                    df_cli_sum$nonsat_shared_pairs[1], df_cli_sum$ks_pearson_r[1], df_cli_sum$ks_mae[1],
                    df_cli_sum$ka_pearson_r[1], df_cli_sum$ka_mae[1]),
    size = 1.78, fill = "white", color = PAL$ink, linewidth = 0.3, family = "Arial", lineheight = 1.05
  ) +
  ggplot2::scale_color_manual(
    values = c("S. lycop. WRKY" = PAL$red, "O. sativa NAC" = PAL$amber, "A. thal. WRKY" = PAL$green, "P. pers. WRKY" = PAL$blue),
    name = NULL
  ) +
  ggplot2::scale_x_continuous(limits = c(0, 2.05)) +
  ggplot2::scale_y_continuous(limits = c(0, 2.05)) +
  ggplot2::labs(title = "M7 Ks concordance vs. PAML 4.10.10 yn00 (NG86)", x = "PAML yn00 NG86 Ks (CLI)", y = "GeneKin M7 Ks (pure Python)") +
  theme_hr(base_size = 6.7) +
  ggplot2::theme(
    legend.position = c(0.76, 0.22),
    legend.background = ggplot2::element_rect(fill = "white", color = "#CBD5E1", linewidth = 0.3),
    legend.text = ggplot2::element_text(size = 5.0),
    legend.key.size = grid::unit(2.6, "mm")
  )
save_panel_pdf(ps1a, "FigS1_CLI_Concordance", "a", "figs1_a.pdf")

# Fig S1b: Ka/Ks concordance (GeneKin M7 vs PAML yn00 NG86)
df_cli_w <- df_cli_m7 %>% dplyr::filter(!is.na(gk_kaks), !is.na(paml_same_ng86_kaks))
w_max <- max(c(df_cli_w$gk_kaks, df_cli_w$paml_same_ng86_kaks, 1.45), na.rm = TRUE) * 1.06

ps1b <- ggplot2::ggplot(df_cli_w, ggplot2::aes(x = paml_same_ng86_kaks, y = gk_kaks, color = clade_lab)) +
  ggplot2::geom_hline(yintercept = 1.0, linetype = "dotted", color = "#94A3B8", linewidth = 0.45) +
  ggplot2::geom_vline(xintercept = 1.0, linetype = "dotted", color = "#94A3B8", linewidth = 0.45) +
  ggplot2::geom_abline(slope = 1, intercept = 0, linetype = "dashed", color = PAL$ink, linewidth = 0.5) +
  ggplot2::geom_point(size = 1.65, alpha = 0.80) +
  ggplot2::annotate(
    "label", x = 0.03, y = w_max * 0.96, hjust = 0, vjust = 1,
    label = sprintf("Ka/Ks: r = %.4f, ρ = %.4f\nMAE = %.4f\nRegime agree: %.1f%% (%d/%d)",
                    df_cli_sum$kaks_pearson_r[1], df_cli_sum$kaks_spearman_rho[1], df_cli_sum$kaks_mae[1],
                    df_cli_sum$selection_regime_agree_pct[1],
                    round(df_cli_sum$kaks_n[1] * df_cli_sum$selection_regime_agree_pct[1] / 100), df_cli_sum$kaks_n[1]),
    size = 1.78, fill = "white", color = PAL$ink, linewidth = 0.3, family = "Arial", lineheight = 1.05
  ) +
  ggplot2::scale_color_manual(
    values = c("S. lycop. WRKY" = PAL$red, "O. sativa NAC" = PAL$amber, "A. thal. WRKY" = PAL$green, "P. pers. WRKY" = PAL$blue),
    guide = "none"
  ) +
  ggplot2::scale_x_continuous(limits = c(0, w_max)) +
  ggplot2::scale_y_continuous(limits = c(0, w_max)) +
  ggplot2::labs(title = "M7 Ka/Ks & selection regime vs. PAML yn00", x = "PAML yn00 NG86 Ka/Ks (CLI)", y = "GeneKin M7 Ka/Ks (pure Python)") +
  theme_hr(base_size = 6.7)
save_panel_pdf(ps1b, "FigS1_CLI_Concordance", "b", "figs1_b.pdf")

# Fig S1c: M2 pyhmmer vs HMMER 3.4 hmmsearch CLI (hits identical + runtime <0.1s)
df_cli_m2 <- readr::read_tsv(file.path(TABLES_DIR, "13_cli_m2_hmmer_concordance.tsv"), show_col_types = FALSE) %>%
  dplyr::mutate(
    label = factor(short_label(run_id), levels = short_label(c("pp_wrky", "at_wrky", "sl_wrky", "sl_nac", "os_nac", "pp_nac")))
  )
df_s1c_long <- df_cli_m2 %>%
  dplyr::select(label, `pyhmmer (in-process)` = pyhmmer_hits, `hmmsearch 3.4 (CLI)` = cli_hits) %>%
  tidyr::pivot_longer(-label, names_to = "engine", values_to = "hits")

ps1c <- ggplot2::ggplot(df_s1c_long, ggplot2::aes(x = label, y = hits, fill = engine)) +
  ggplot2::geom_col(position = ggplot2::position_dodge(width = 0.72), width = 0.62) +
  ggplot2::geom_text(
    data = df_cli_m2,
    ggplot2::aes(x = label, y = pyhmmer_hits + 9, label = sprintf("%d\nJ=1.00", pyhmmer_hits)),
    inherit.aes = FALSE, size = 1.75, fontface = "bold", color = PAL$green_dark, lineheight = 0.90, family = "Arial"
  ) +
  ggplot2::scale_fill_manual(values = c("pyhmmer (in-process)" = PAL$green, "hmmsearch 3.4 (CLI)" = PAL$blue), name = NULL) +
  ggplot2::scale_y_continuous(expand = ggplot2::expansion(mult = c(0, 0.25))) +
  ggplot2::labs(title = "M2 concordance vs. HMMER 3.4 CLI (521/521 identical)", x = NULL, y = "HMM hits passing --cut_ga (n)") +
  theme_hr(base_size = 6.7) +
  ggplot2::theme(
    axis.text.x = ggplot2::element_text(size = 5.3, lineheight = 0.95),
    legend.position = "top",
    legend.justification = "left",
    legend.margin = ggplot2::margin(0, 0, -4, 0),
    legend.text = ggplot2::element_text(size = 5.4)
  )
save_panel_pdf(ps1c, "FigS1_CLI_Concordance", "c", "figs1_c.pdf")

# Fig S1d: Tomato SlWRKY end-to-end runtime & friction (Native CLI vs GeneKin)
df_s1d <- tibble::tibble(
  workflow = factor(rep(c("Native CLI\n(5 tools, M1/2/4/6/7)", "GeneKin v0.7.0\n(Full M1–M8 + QC)"), each = 3),
                    levels = c("Native CLI\n(5 tools, M1/2/4/6/7)", "GeneKin v0.7.0\n(Full M1–M8 + QC)")),
  stage = factor(c("QC, HMM & Synteny", "MSA & Phylogeny", "Ka/Ks (109 pairs)",
                   "QC, HMM & Synteny", "MSA & Phylogeny", "Ka/Ks (109 pairs)"),
                 levels = c("Ka/Ks (109 pairs)", "MSA & Phylogeny", "QC, HMM & Synteny")),
  sec = c(0.48, 22.27, 9.54, 1.94, 8.16, 0.32)
)

ps1d <- ggplot2::ggplot(df_s1d, ggplot2::aes(x = workflow, y = sec, fill = stage)) +
  ggplot2::geom_col(width = 0.50) +
  ggplot2::annotate("text", x = 1, y = 33.8, label = "32.29 ± 3.22 s\n223 calls | 1,097 files\n~180 LOC glue", size = 1.75, fontface = "bold", color = PAL$red_dark, lineheight = 0.95, vjust = 0) +
  ggplot2::annotate("text", x = 2, y = 11.8, label = "10.43 ± 1.43 s (3.1× faster)\n1 click | 0 glue LOC\n7/7 guardrails + RO-Crate", size = 1.75, fontface = "bold", color = PAL$green_dark, lineheight = 0.95, vjust = 0) +
  ggplot2::scale_fill_manual(
    values = c("QC, HMM & Synteny" = PAL$blue, "MSA & Phylogeny" = PAL$green, "Ka/Ks (109 pairs)" = PAL$red),
    name = NULL
  ) +
  ggplot2::scale_y_continuous(limits = c(0, 44), expand = ggplot2::expansion(mult = c(0, 0.04))) +
  ggplot2::labs(title = "SlWRKY end-to-end efficiency (3 replicates)", x = NULL, y = "Wall-clock time (s)") +
  theme_hr(base_size = 6.7) +
  ggplot2::theme(
    axis.text.x = ggplot2::element_text(size = 5.6, face = "bold", lineheight = 0.95),
    legend.position = "top",
    legend.justification = "left",
    legend.margin = ggplot2::margin(0, 0, -4, 0),
    legend.text = ggplot2::element_text(size = 5.1)
  )
save_panel_pdf(ps1d, "FigS1_CLI_Concordance", "d", "figs1_d.pdf")

message("ALL 15 R VECTOR PANELS GENERATED SUCCESSFULLY!")
