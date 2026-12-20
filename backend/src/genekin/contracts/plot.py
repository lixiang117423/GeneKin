"""契约 3：前后端统一的声明式出版级绘图协议（PlotSpec JSON）。"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class FigureType(StrEnum):
    """软件内 6 套核心出版级图表类型。"""

    COMPOSITE_TREE_DOMAIN = "composite_tree_domain"
    PHYLO_TREE = "phylo_tree"
    CIRCOS_SYNTENY = "circos_synteny"
    LINEAR_SYNTENY = "linear_synteny"
    KAKS_DIST = "kaks_dist"
    PROMOTER_EXPR = "promoter_expr"


class CanvasSpec(BaseModel):
    """物理毫米级画布规范（默认对齐期刊单栏 85 mm / 双栏 175 mm）。"""

    preset: str = Field(default="double_column", description="single_column | double_column | custom")
    width_mm: float = Field(default=175.0, gt=20.0, le=500.0)
    height_mm: float = Field(default=140.0, gt=20.0, le=500.0)
    dpi: int = Field(default=600, ge=150, le=1200)
    background: str = "#FFFFFF"


class TypographySpec(BaseModel):
    """出版级字体规范。"""

    latin_font: str = "Arial"
    italic_font: str = "Times New Roman"
    cjk_font: str = "Source Han Sans SC VF"
    title_pt: float = 9.0
    label_pt: float = 7.0
    tick_pt: float = 6.5


class TrackSpec(BaseModel):
    """复合图中的单个轨道配置。"""

    track_id: str
    label: str
    visible: bool = True
    width_ratio: float = Field(default=1.0, gt=0.05, le=10.0)
    options: dict[str, Any] = Field(default_factory=dict)


class PlotSpec(BaseModel):
    """前后端完全共享的声明式图表配置协议。"""

    figure_id: str
    figure_type: FigureType
    title: str
    palette_name: str = Field(default="okabe_ito", description="okabe_ito | nature | cell | plant_fifty | custom")
    group_colors: dict[str, str] = Field(
        default_factory=lambda: {
            "Group I": "#0072B2",
            "Group II": "#E69F00",
            "Group III": "#009E73",
            "Group IV": "#CC79A7",
            "Control": "#999999",
        }
    )
    canvas: CanvasSpec = Field(default_factory=CanvasSpec)
    typography: TypographySpec = Field(default_factory=TypographySpec)
    tracks: list[TrackSpec] = Field(default_factory=list)
    bootstrap_threshold: float = Field(default=70.0, ge=0.0, le=100.0)
    rotated_nodes: list[str] = Field(default_factory=list)
    collapsed_clades: list[str] = Field(default_factory=list)
    highlighted_genes: list[str] = Field(default_factory=list)
    legend_position: str = Field(default="bottom", description="bottom | right | none")
    extra: dict[str, Any] = Field(default_factory=dict)


def build_default_plot_specs(family_name: str) -> list[PlotSpec]:
    """为新项目生成 6 张标准出版级图表的默认 PlotSpec。"""
    return [
        PlotSpec(
            figure_id="fig1_composite",
            figure_type=FigureType.COMPOSITE_TREE_DOMAIN,
            title=f"{family_name} Phylogeny, Conserved Domains & Gene Structure",
            tracks=[
                TrackSpec(track_id="tree", label="Phylogeny", width_ratio=2.2),
                TrackSpec(track_id="motif", label="Conserved Motifs", width_ratio=1.6),
                TrackSpec(track_id="domain", label="Pfam/CDD Domains", width_ratio=1.6),
                TrackSpec(track_id="gene_structure", label="Exon-Intron", width_ratio=1.8),
            ],
        ),
        PlotSpec(
            figure_id="fig2_phylo",
            figure_type=FigureType.PHYLO_TREE,
            title=f"{family_name} Maximum-Likelihood Phylogenetic Tree",
            canvas=CanvasSpec(preset="single_column", width_mm=120.0, height_mm=120.0),
        ),
        PlotSpec(
            figure_id="fig3_circos",
            figure_type=FigureType.CIRCOS_SYNTENY,
            title=f"{family_name} Chromosomal Distribution & Duplication Modes",
            canvas=CanvasSpec(preset="double_column", width_mm=165.0, height_mm=130.0),
        ),
        PlotSpec(
            figure_id="fig4_linear_synteny",
            figure_type=FigureType.LINEAR_SYNTENY,
            title=f"{family_name} Cross-Species Macro-Synteny",
            canvas=CanvasSpec(preset="double_column", width_mm=175.0, height_mm=95.0),
        ),
        PlotSpec(
            figure_id="fig5_kaks",
            figure_type=FigureType.KAKS_DIST,
            title=f"{family_name} Ka/Ks Selection & Syntenic Ks Distribution",
            canvas=CanvasSpec(preset="double_column", width_mm=175.0, height_mm=85.0),
        ),
        PlotSpec(
            figure_id="fig6_promoter_expr",
            figure_type=FigureType.PROMOTER_EXPR,
            title=f"{family_name} Promoter Cis-Acting Regulatory Elements",
            canvas=CanvasSpec(preset="double_column", width_mm=175.0, height_mm=125.0),
        ),
    ]
