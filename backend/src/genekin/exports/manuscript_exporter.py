"""多格式论文初稿导出器：Word (.docx)、Markdown (.md)、LaTeX (.tex)、可打印 HTML (.html) 与 BibTeX (.bib)。

Word (.docx) 采用零外部依赖纯 Python OOXML WordprocessingML 构建：
- 正文字体：英文/数字 Arial + 中文思源黑体 VF
- 拉丁学名与统计符号（*Ka/Ks*, *P* 等）：Times New Roman 真斜体
- 自动生成规范学术三线汇总表、章节标题、可选高清配图与格式化参考文献
"""

from __future__ import annotations

import base64
import html
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from PIL import Image

from genekin import __version__
from genekin.contracts.pipeline import StepId, StepRunRecord
from genekin.contracts.workspace import ProjectMetadata

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
_A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
_PIC_NS = "http://schemas.openxmlformats.org/drawingml/2006/picture"


def _xml_esc(text: str) -> str:
    return escape(text, {'"': "&quot;", "'": "&apos;"})


def _parse_bibtex_entries(bibtex: str) -> list[dict[str, str]]:
    """从 BibTeX 字符串解析结构化文献条目用于 Word/HTML/LaTeX 参考文献排版。"""
    entries: list[dict[str, str]] = []
    blocks = re.split(r"\n(?=@\w+\{)", bibtex.strip())
    for blk in blocks:
        blk = blk.strip()
        if not blk.startswith("@"):
            continue
        key_m = re.match(r"@\w+\{([^,]+),", blk)
        entry: dict[str, str] = {"key": key_m.group(1).strip() if key_m else "ref"}
        for field_m in re.finditer(r"(\w+)\s*=\s*\{([^}]*)\}", blk):
            entry[field_m.group(1).lower()] = field_m.group(2).strip()
        entries.append(entry)
    return entries


def _format_ref_text(entry: dict[str, str]) -> str:
    """格式化单条学术参考文献（期刊名用 *...* 标出供斜体渲染）。"""
    author = entry.get("author", "").replace(" and ", ", ")
    year = entry.get("year", "")
    title = entry.get("title", "")
    journal = entry.get("journal", "")
    vol = entry.get("volume", "")
    num = entry.get("number", "")
    pages = entry.get("pages", "").replace("--", "–")
    vol_str = f"{vol}({num})" if vol and num else vol
    tail = f"{vol_str}: {pages}" if vol_str and pages else (vol_str or pages)
    j_part = f"*{journal}*" if journal else ""
    parts = [p for p in (f"{author} ({year})." if author else "", f"{title}.", j_part, f"{tail}." if tail else "") if p]
    return " ".join(parts)


def _summary_table_rows(
    project: ProjectMetadata,
    steps: dict[StepId, StepRunRecord],
    language: str,
) -> list[tuple[str, str, str]]:
    """汇总 M1–M9 核心定量指标（三线表数据来源）。"""
    m1 = steps[StepId.M1_CLEAN].summary if StepId.M1_CLEAN in steps else {}
    m2 = steps[StepId.M2_IDENTIFY].summary if StepId.M2_IDENTIFY in steps else {}
    m3 = steps[StepId.M3_PROPERTIES].summary if StepId.M3_PROPERTIES in steps else {}
    m4 = steps[StepId.M4_PHYLOGENY].summary if StepId.M4_PHYLOGENY in steps else {}
    m5 = steps[StepId.M5_STRUCTURE].summary if StepId.M5_STRUCTURE in steps else {}
    m6 = steps[StepId.M6_SYNTENY].summary if StepId.M6_SYNTENY in steps else {}
    m7 = steps[StepId.M7_SELECTION].summary if StepId.M7_SELECTION in steps else {}
    m8 = steps[StepId.M8_PROMOTER].summary if StepId.M8_PROMOTER in steps else {}

    dom_mode = str(m6.get("dominant_duplication_mode", "—")).replace("_", "/")
    pi_val = m3.get("pi_mean")
    pi_str = f"{float(pi_val):.2f}" if isinstance(pi_val, (int, float)) else "—"
    gravy_val = m3.get("gravy_mean")
    gravy_str = f"{float(gravy_val):.3f}" if isinstance(gravy_val, (int, float)) else "—"
    m8_ok = bool(m8.get("promoter_available")) and m8.get("gc_content_pct") is not None
    m8_str = (
        f"{m8.get('gc_content_pct')}% / {m8.get('masked_pct', 0)}%"
        if m8_ok
        else ("N/A（未提供启动子）" if language == "zh" else "N/A (not provided)")
    )
    if language == "zh":
        rows = [
            ("M1 序列质控", "规范保留蛋白 / 剔除剪接冗余", f"{m1.get('canonical_sequences', '—')} / {m1.get('isoforms_deduplicated', '—')}"),
            ("M2 成员鉴定", f"确权 {project.family_name} 成员（多结构域）", f"{m2.get('confirmed_count', '—')} ({m2.get('multi_domain_count', 0)})"),
            ("M3 理化性质", "蛋白长度区间 / 平均 pI / GRAVY", f"{m3.get('length_aa_min', '—')}–{m3.get('length_aa_max', '—')} aa / {pi_str} / {gravy_str}"),
            ("M4 系统发育", "修剪比对位点 / 高支持率节点占比", f"{m4.get('trimmed_columns', '—')} cols / {m4.get('high_support_nodes_pct', '—')}%"),
            ("M5 基因结构", "匹配基因模型 / 外显子数区间", f"{m5.get('matched_gene_structures', '—')} / {m5.get('min_exons', '—')}–{m5.get('max_exons', '—')}"),
            ("M6 共线性复制", "同源对总数 / 主导复制模式", f"{m6.get('total_homolog_pairs', '—')} / {dom_mode}"),
            ("M7 选择压力", "有效 Ka/Ks 中位数 / WGD 锚定 Ks 中位数", f"{m7.get('kaks_median', '—')} / {m7.get('wgd_anchor_ks_median', '—')}"),
            ("M8 启动子元件", "启动子实测 GC% / 掩蔽比例", m8_str),
        ]
    else:
        rows = [
            ("M1 Sequence QC", "Canonical proteins / Isoforms removed", f"{m1.get('canonical_sequences', '—')} / {m1.get('isoforms_deduplicated', '—')}"),
            ("M2 Identification", f"Confirmed {project.family_name} members (multi-domain)", f"{m2.get('confirmed_count', '—')} ({m2.get('multi_domain_count', 0)})"),
            ("M3 Properties", "Length range / Mean pI / Mean GRAVY", f"{m3.get('length_aa_min', '—')}–{m3.get('length_aa_max', '—')} aa / {pi_str} / {gravy_str}"),
            ("M4 Phylogeny", "Trimmed alignment / High-support nodes", f"{m4.get('trimmed_columns', '—')} cols / {m4.get('high_support_nodes_pct', '—')}%"),
            ("M5 Gene Structure", "Matched models / Exon count range", f"{m5.get('matched_gene_structures', '—')} / {m5.get('min_exons', '—')}–{m5.get('max_exons', '—')}"),
            ("M6 Synteny", "Homolog pairs / Dominant mode", f"{m6.get('total_homolog_pairs', '—')} / {dom_mode}"),
            ("M7 Selection", "Median Ka/Ks / WGD anchor median Ks", f"{m7.get('kaks_median', '—')} / {m7.get('wgd_anchor_ks_median', '—')}"),
            ("M8 Promoter", "Empirical GC% / Masked repeat %", m8_str),
        ]
    return rows


def _docx_runs_xml(
    text: str,
    *,
    species_name: str = "",
    bold: bool = False,
    size_half_pt: int = 21,
    color: str | None = None,
) -> str:
    """将文本转为 WordprocessingML <w:r> 列表，自动对拉丁学名与 *斜体* 应用真斜体 Times New Roman。"""
    patterns: list[str] = [r"\*([^*]+)\*"]
    if species_name.strip():
        patterns.append(rf"({re.escape(species_name.strip())})")
    combined = re.compile("|".join(patterns))

    b_xml = "<w:b/>" if bold else ""
    c_xml = f'<w:color w:val="{color}"/>' if color else ""
    sz_xml = f'<w:sz w:val="{size_half_pt}"/><w:szCs w:val="{size_half_pt}"/>'

    out: list[str] = []
    pos = 0
    for m in combined.finditer(text):
        if m.start() > pos:
            plain = text[pos : m.start()]
            out.append(
                "<w:r><w:rPr>"
                '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:eastAsia="思源黑体 VF" w:cs="Arial"/>'
                f"{b_xml}{c_xml}{sz_xml}</w:rPr>"
                f'<w:t xml:space="preserve">{_xml_esc(plain)}</w:t></w:r>'
            )
        it_txt = m.group(1) if m.group(1) is not None else m.group(0)
        out.append(
            "<w:r><w:rPr>"
            '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="思源黑体 VF" w:cs="Times New Roman"/>'
            f"<w:i/>{b_xml}{c_xml}{sz_xml}</w:rPr>"
            f'<w:t xml:space="preserve">{_xml_esc(it_txt)}</w:t></w:r>'
        )
        pos = m.end()

    if pos < len(text) or not out:
        tail = text[pos:]
        out.append(
            "<w:r><w:rPr>"
            '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:eastAsia="思源黑体 VF" w:cs="Arial"/>'
            f"{b_xml}{c_xml}{sz_xml}</w:rPr>"
            f'<w:t xml:space="preserve">{_xml_esc(tail)}</w:t></w:r>'
        )
    return "".join(out)


def _docx_paragraph(
    text: str,
    *,
    species_name: str = "",
    style: str | None = None,
    bold: bool = False,
    size_half_pt: int = 21,
    color: str | None = None,
    align: str | None = None,
    space_before: int = 0,
    space_after: int = 120,
    line_spacing: int = 300,
) -> str:
    ppr_parts: list[str] = []
    if style:
        ppr_parts.append(f'<w:pStyle w:val="{style}"/>')
    if align:
        ppr_parts.append(f'<w:jc w:val="{align}"/>')
    ppr_parts.append(
        f'<w:spacing w:before="{space_before}" w:after="{space_after}" w:line="{line_spacing}" w:lineRule="auto"/>'
    )
    runs = _docx_runs_xml(
        text,
        species_name=species_name,
        bold=bold,
        size_half_pt=size_half_pt,
        color=color,
    )
    return f"<w:p><w:pPr>{''.join(ppr_parts)}</w:pPr>{runs}</w:p>"


def _docx_three_line_table(
    headers: tuple[str, str, str],
    rows: list[tuple[str, str, str]],
    species_name: str,
) -> str:
    """生成规范学术三线表（顶线 1.5pt、表头底线 0.75pt、底线 1.5pt，无竖线）。"""
    col_widths = (2200, 4200, 2900)  # dxa (总宽 ~9300 dxa ≈ 164 mm)
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in col_widths)

    def _cell(txt: str, w: int, is_header: bool, is_last: bool) -> str:
        top_b = '<w:top w:val="single" w:sz="12" w:space="0" w:color="0F172A"/>' if is_header else '<w:top w:val="none"/>'
        if is_header:
            bot_b = '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="334155"/>'
        elif is_last:
            bot_b = '<w:bottom w:val="single" w:sz="12" w:space="0" w:color="0F172A"/>'
        else:
            bot_b = '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
        shd = '<w:shd w:val="clear" w:color="auto" w:fill="F1F5F3"/>' if is_header else ""
        return (
            "<w:tc>"
            f'<w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>{shd}'
            '<w:vAlign w:val="center"/>'
            f"<w:tcBorders>{top_b}<w:left w:val=\"none\"/>{bot_b}<w:right w:val=\"none\"/></w:tcBorders>"
            '<w:tcMar><w:top w:w="90" w:type="dxa"/><w:bottom w:w="90" w:type="dxa"/>'
            '<w:left w:w="100" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tcMar>'
            "</w:tcPr>"
            + _docx_paragraph(
                txt,
                species_name=species_name,
                bold=is_header,
                size_half_pt=19,
                color="0F172A" if is_header else "1E293B",
                space_before=0,
                space_after=0,
                line_spacing=240,
            )
            + "</w:tc>"
        )

    tr_list: list[str] = [
        "<w:tr><w:trPr><w:tblHeader/></w:trPr>"
        + "".join(_cell(headers[i], col_widths[i], True, False) for i in range(3))
        + "</w:tr>"
    ]
    for r_idx, row in enumerate(rows):
        is_last = r_idx == len(rows) - 1
        tr_list.append(
            "<w:tr>"
            + "".join(_cell(row[i], col_widths[i], False, is_last) for i in range(3))
            + "</w:tr>"
        )

    return (
        "<w:tbl>"
        '<w:tblPr><w:tblW w:w="9300" w:type="dxa"/><w:jc w:val="center"/>'
        '<w:tblBorders><w:top w:val="none"/><w:left w:val="none"/><w:bottom w:val="none"/>'
        '<w:right w:val="none"/><w:insideH w:val="none"/><w:insideV w:val="none"/></w:tblBorders>'
        "</w:tblPr>"
        f"<w:tblGrid>{grid}</w:tblGrid>"
        + "".join(tr_list)
        + "</w:tbl>"
    )


def _docx_image_paragraph(rel_id: str, img_path: Path, doc_pr_id: int, max_width_mm: float = 152.0) -> str:
    """将本地 PNG 嵌入 Word 正文（严格保比例，不超 A4 正文栏宽）。"""
    with Image.open(img_path) as im:
        pw, ph = im.size
    pw = max(1, pw)
    ph = max(1, ph)
    cx = int(round(max_width_mm * 36000.0))  # 1 mm = 36000 EMU
    cy = int(round(cx * (ph / pw)))
    max_cy = int(round(195.0 * 36000.0))
    if cy > max_cy:
        scale = max_cy / cy
        cy = max_cy
        cx = int(round(cx * scale))

    return (
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="140" w:after="60"/></w:pPr>'
        "<w:r><w:drawing>"
        f'<wp:inline distT="0" distB="0" distL="0" distR="0" xmlns:wp="{_WP_NS}">'
        f'<wp:extent cx="{cx}" cy="{cy}"/>'
        f'<wp:docPr id="{doc_pr_id}" name="Figure_{doc_pr_id}"/>'
        "<wp:cNvGraphicFramePr>"
        f'<a:graphicFrameLocks xmlns:a="{_A_NS}" noChangeAspect="1"/>'
        "</wp:cNvGraphicFramePr>"
        f'<a:graphic xmlns:a="{_A_NS}">'
        '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        f'<pic:pic xmlns:pic="{_PIC_NS}">'
        "<pic:nvPicPr>"
        f'<pic:cNvPr id="{doc_pr_id}" name="fig_{doc_pr_id}.png"/>'
        "<pic:cNvPicPr/>"
        "</pic:nvPicPr>"
        "<pic:blipFill>"
        f'<a:blip r:embed="{rel_id}"/>'
        "<a:stretch><a:fillRect/></a:stretch>"
        "</pic:blipFill>"
        "<pic:spPr>"
        f'<a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        "</pic:spPr>"
        "</pic:pic>"
        "</a:graphicData>"
        "</a:graphic>"
        "</wp:inline>"
        "</w:drawing></w:r></w:p>"
    )


def _split_subsections(section_text: str) -> list[tuple[str | None, str]]:
    """把含 `2.1 ...` / `3.1 ...` 小标题的段落拆分为 `(小标题, 正文)` 列表。"""
    chunks: list[tuple[str | None, str]] = []
    for raw_block in re.split(r"\n{2,}", section_text.strip()):
        blk = raw_block.strip()
        if not blk:
            continue
        lines = blk.splitlines()
        if len(lines) >= 2 and re.match(r"^\d+\.\d+\s+", lines[0].strip()):
            chunks.append((lines[0].strip(), "\n".join(line.strip() for line in lines[1:] if line.strip())))
        else:
            chunks.append((None, " ".join(line.strip() for line in lines if line.strip())))
    return chunks


def export_manuscript_docx(
    project: ProjectMetadata,
    steps: dict[StepId, StepRunRecord],
    draft: dict[str, Any],
    out_path: Path,
    *,
    figures: list[tuple[str, Path, str]] | None = None,
) -> Path:
    """生成规范可编辑 Microsoft Word (.docx) 论文初稿（含三线表、多小节正文、可选插图与参考文献）。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lang = str(draft.get("language", "zh"))
    species = project.species_name
    fam = project.family_name
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    title_txt = (
        f"{species} {fam} 基因家族全基因组鉴定与演化调控特征分析"
        if lang == "zh"
        else f"Genome-Wide Identification and Evolutionary Characterization of the {fam} Gene Family in {species}"
    )
    raw_mode = str(draft.get("mode", "deterministic_template"))
    mode_label = (
        ("AI 学术润色（事实锚定）" if raw_mode == "live_llm_polished" else "确定性统计模板")
        if lang == "zh"
        else ("AI-Polished (Grounded)" if raw_mode == "live_llm_polished" else "Deterministic Template")
    )
    meta_txt = (
        f"生成引擎：GeneKin v{__version__}  |  模式：{mode_label}  |  时间：{now_str}"
        if lang == "zh"
        else f"Generated by GeneKin v{__version__}  |  Mode: {mode_label}  |  Timestamp: {now_str}"
    )

    body_parts: list[str] = [
        _docx_paragraph(
            title_txt,
            species_name=species,
            style="Title",
            bold=True,
            size_half_pt=28,
            color="0F172A",
            align="center",
            space_before=0,
            space_after=100,
            line_spacing=280,
        ),
        _docx_paragraph(
            meta_txt,
            species_name=species,
            size_half_pt=18,
            color="64748B",
            align="center",
            space_before=0,
            space_after=180,
            line_spacing=240,
        ),
    ]

    # Section 1 + Table 1：核心定量统计三线表
    s1_heading = "1. 核心统计概览（Summary Statistics）" if lang == "zh" else "1. Summary Statistics"
    body_parts.append(
        _docx_paragraph(s1_heading, style="Heading1", bold=True, size_half_pt=25, color="14664B", space_before=120, space_after=80)
    )
    tbl_title = (
        f"表 1. {species} {fam} 基因家族分析核心定量汇总"
        if lang == "zh"
        else f"Table 1. Quantitative Summary of the {species} {fam} Gene Family Analysis"
    )
    body_parts.append(
        _docx_paragraph(tbl_title, species_name=species, bold=True, size_half_pt=20, color="0F172A", space_before=80, space_after=80)
    )
    headers = ("模块", "核心指标", "统计结果") if lang == "zh" else ("Module", "Key Metric", "Observed Value")
    body_parts.append(_docx_three_line_table(headers, _summary_table_rows(project, steps, lang), species))
    body_parts.append(_docx_paragraph("", space_before=0, space_after=120))

    # Section 2: Materials & Methods
    m_heading = "2. 材料与方法（Materials & Methods）" if lang == "zh" else "2. Materials and Methods"
    body_parts.append(
        _docx_paragraph(m_heading, style="Heading1", bold=True, size_half_pt=26, color="14664B", space_before=200, space_after=100)
    )
    for sub_head, para in _split_subsections(str(draft.get("methods", ""))):
        if sub_head:
            body_parts.append(
                _docx_paragraph(sub_head, species_name=species, style="Heading2", bold=True, size_half_pt=22, color="0F172A", space_before=140, space_after=60)
            )
        body_parts.append(
            _docx_paragraph(para, species_name=species, size_half_pt=21, color="1E293B", align="both", space_after=120, line_spacing=310)
        )

    # Section 3: Results
    r_heading = "3. 结果（Results）" if lang == "zh" else "3. Results"
    body_parts.append(
        _docx_paragraph(r_heading, style="Heading1", bold=True, size_half_pt=26, color="14664B", space_before=240, space_after=100)
    )
    for sub_head, para in _split_subsections(str(draft.get("results", ""))):
        if sub_head:
            body_parts.append(
                _docx_paragraph(sub_head, species_name=species, style="Heading2", bold=True, size_half_pt=22, color="0F172A", space_before=140, space_after=60)
            )
        body_parts.append(
            _docx_paragraph(para, species_name=species, size_half_pt=21, color="1E293B", align="both", space_after=120, line_spacing=310)
        )

    # Section 4: Optional Embedded Figures
    media_files: list[tuple[str, str, Path]] = []  # (rel_id, media_name, path)
    valid_figs = [(lbl, p, cap) for (lbl, p, cap) in (figures or []) if p.is_file()]
    if valid_figs:
        f_heading = "4. 核心图件与图注（Figures & Legends）" if lang == "zh" else "4. Figures and Legends"
        body_parts.append(
            _docx_paragraph(f_heading, style="Heading1", bold=True, size_half_pt=26, color="14664B", space_before=240, space_after=100)
        )
        for idx, (fig_label, fig_path, fig_caption) in enumerate(valid_figs, start=1):
            rel_id = f"rIdImg{idx}"
            media_name = f"figure_{idx}.png"
            media_files.append((rel_id, media_name, fig_path))
            body_parts.append(_docx_image_paragraph(rel_id, fig_path, doc_pr_id=100 + idx))
            body_parts.append(
                _docx_paragraph(
                    f"{fig_label}. {fig_caption}",
                    species_name=species,
                    size_half_pt=18,
                    color="475569",
                    align="both",
                    space_before=40,
                    space_after=180,
                    line_spacing=260,
                )
            )

    # Section 5: References
    refs = _parse_bibtex_entries(str(draft.get("bibtex", "")))
    if refs:
        ref_heading = "参考文献（References）" if lang == "zh" else "References"
        body_parts.append(
            _docx_paragraph(ref_heading, style="Heading1", bold=True, size_half_pt=26, color="14664B", space_before=220, space_after=100)
        )
        for idx, entry in enumerate(refs, start=1):
            body_parts.append(
                _docx_paragraph(
                    f"[{idx}] {_format_ref_text(entry)}",
                    species_name=species,
                    size_half_pt=19,
                    color="334155",
                    space_before=0,
                    space_after=80,
                    line_spacing=260,
                )
            )

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{_W_NS}" xmlns:r="{_R_NS}" xmlns:wp="{_WP_NS}" xmlns:a="{_A_NS}" xmlns:pic="{_PIC_NS}">'
        "<w:body>"
        + "".join(body_parts)
        + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1440" w:right="1300" w:bottom="1440" w:left="1300" w:header="720" w:footer="720" w:gutter="0"/>'
        "</w:sectPr>"
        "</w:body>"
        "</w:document>"
    )

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:styles xmlns:w="{_W_NS}">'
        "<w:docDefaults><w:rPrDefault><w:rPr>"
        '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:eastAsia="思源黑体 VF" w:cs="Arial"/>'
        '<w:sz w:val="21"/><w:szCs w:val="21"/>'
        "</w:rPr></w:rPrDefault></w:docDefaults>"
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:pPr><w:keepNext/></w:pPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:pPr><w:keepNext/></w:pPr></w:style>'
        "</w:styles>"
    )

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        "</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    doc_rels_list = [
        '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
    ]
    for rel_id, media_name, _ in media_files:
        doc_rels_list.append(
            f'<Relationship Id="{rel_id}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/{media_name}"/>'
        )
    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(doc_rels_list)
        + "</Relationships>"
    )

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("word/document.xml", document_xml)
        zf.writestr("word/styles.xml", styles_xml)
        zf.writestr("word/_rels/document.xml.rels", doc_rels)
        for _, media_name, img_path in media_files:
            zf.write(img_path, f"word/media/{media_name}")

    return out_path


def export_manuscript_markdown(
    project: ProjectMetadata,
    steps: dict[StepId, StepRunRecord],
    draft: dict[str, Any],
    out_path: Path,
) -> Path:
    """导出标准 Markdown (.md) 论文初稿。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lang = str(draft.get("language", "zh"))
    rows = _summary_table_rows(project, steps, lang)
    table_md = [
        "| Module | Key Metric | Value |" if lang == "en" else "| 模块 | 核心指标 | 统计结果 |",
        "| --- | --- | --- |",
        *[f"| {a} | {b} | {c} |" for a, b, c in rows],
    ]
    md = "\n".join(
        [
            "---",
            f'title: "{project.species_name} {project.family_name} Gene Family Manuscript Draft"',
            f'generator: "GeneKin v{__version__}"',
            f'language: "{lang}"',
            f'generated_at: "{datetime.now().strftime("%Y-%m-%d %H:%M")}"',
            "---",
            "",
            f"# *{project.species_name}* {project.family_name} Gene Family Manuscript Draft",
            "",
            "## Summary Table",
            "",
            *table_md,
            "",
            "## Materials & Methods",
            "",
            str(draft.get("methods", "")),
            "",
            "## Results",
            "",
            str(draft.get("results", "")),
            "",
            "## References (BibTeX)",
            "",
            "```bibtex",
            str(draft.get("bibtex", "")),
            "```",
            "",
        ]
    )
    out_path.write_text(md, encoding="utf-8")
    return out_path


def _tex_escape(text: str, species_name: str = "") -> str:
    rep = {
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
    escaped = "".join(rep.get(ch, ch) for ch in text)
    if species_name.strip():
        sp_esc = "".join(rep.get(ch, ch) for ch in species_name.strip())
        escaped = escaped.replace(sp_esc, rf"\textit{{{sp_esc}}}")
    return escaped


def export_manuscript_latex(
    project: ProjectMetadata,
    steps: dict[StepId, StepRunRecord],
    draft: dict[str, Any],
    out_path: Path,
) -> Path:
    """导出期刊投稿级 LaTeX (.tex) 论文初稿（支持中文 ctex 与英文 article）。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lang = str(draft.get("language", "zh"))
    species = project.species_name
    fam = project.family_name
    doc_class = r"\documentclass[11pt,a4paper]{ctexart}" if lang == "zh" else r"\documentclass[11pt,a4paper]{article}"
    rows = _summary_table_rows(project, steps, lang)

    lines: list[str] = [
        doc_class,
        r"\usepackage[utf8]{inputenc}",
        r"\usepackage[margin=2.5cm]{geometry}",
        r"\usepackage{booktabs}",
        r"\usepackage{graphicx}",
        r"\usepackage{hyperref}",
        "",
        rf"\title{{{_tex_escape(f'{species} {fam} Gene Family Analysis', species)}}}",
        rf"\author{{Generated by GeneKin v{__version__}}}",
        rf"\date{{{datetime.now().strftime('%Y-%m-%d')}}}",
        "",
        r"\begin{document}",
        r"\maketitle",
        "",
        r"\begin{table}[htbp]",
        r"\centering",
        rf"\caption{{{_tex_escape(f'Summary statistics of {species} {fam} gene family analysis.', species)}}}",
        r"\begin{tabular}{lll}",
        r"\toprule",
        "Module & Metric & Value \\\\" if lang == "en" else "模块 & 核心指标 & 统计结果 \\\\",
        r"\midrule",
    ]
    for a, b, c in rows:
        lines.append(f"{_tex_escape(a, species)} & {_tex_escape(b, species)} & {_tex_escape(c, species)} \\\\")
    lines.extend([r"\bottomrule", r"\end{tabular}", r"\end{table}", ""])

    lines.append(r"\section{Materials and Methods}" if lang == "en" else r"\section{材料与方法}")
    for sub_head, para in _split_subsections(str(draft.get("methods", ""))):
        if sub_head:
            clean_sub = re.sub(r"^\d+\.\d+\s+", "", sub_head)
            lines.append(rf"\subsection{{{_tex_escape(clean_sub, species)}}}")
        lines.append(_tex_escape(para, species))
        lines.append("")

    lines.append(r"\section{Results}" if lang == "en" else r"\section{结果}")
    for sub_head, para in _split_subsections(str(draft.get("results", ""))):
        if sub_head:
            clean_sub = re.sub(r"^\d+\.\d+\s+", "", sub_head)
            lines.append(rf"\subsection{{{_tex_escape(clean_sub, species)}}}")
        lines.append(_tex_escape(para, species))
        lines.append("")

    refs = _parse_bibtex_entries(str(draft.get("bibtex", "")))
    if refs:
        lines.append(r"\begin{thebibliography}{99}")
        for entry in refs:
            ref_str = _tex_escape(_format_ref_text(entry).replace("*", ""), species)
            lines.append(rf"\bibitem{{{entry['key']}}} {ref_str}")
        lines.append(r"\end{thebibliography}")

    lines.append(r"\end{document}")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def export_manuscript_html(
    project: ProjectMetadata,
    steps: dict[StepId, StepRunRecord],
    draft: dict[str, Any],
    out_path: Path,
    *,
    figures: list[tuple[str, Path, str]] | None = None,
) -> Path:
    """导出可打印/另存 PDF 的单文件学术排版 HTML 论文初稿。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lang = str(draft.get("language", "zh"))
    species = project.species_name
    fam = project.family_name

    def _rich_html(text: str) -> str:
        esc = html.escape(text)
        if species.strip():
            esc = esc.replace(html.escape(species.strip()), f"<em>{html.escape(species.strip())}</em>")
        esc = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", esc)
        return esc

    rows_html = "".join(
        f"<tr><td>{_rich_html(a)}</td><td>{_rich_html(b)}</td><td>{_rich_html(c)}</td></tr>"
        for a, b, c in _summary_table_rows(project, steps, lang)
    )

    def _sec_html(raw: str) -> str:
        blocks: list[str] = []
        for sub_head, para in _split_subsections(raw):
            if sub_head:
                blocks.append(f"<h3>{_rich_html(sub_head)}</h3>")
            blocks.append(f"<p>{_rich_html(para)}</p>")
        return "\n".join(blocks)

    figs_html = ""
    valid_figs = [(lbl, p, cap) for (lbl, p, cap) in (figures or []) if p.is_file()]
    if valid_figs:
        items = []
        for lbl, p, cap in valid_figs:
            b64 = base64.b64encode(p.read_bytes()).decode("ascii")
            items.append(
                f'<figure><img src="data:image/png;base64,{b64}" alt="{html.escape(lbl)}"/>'
                f"<figcaption><strong>{html.escape(lbl)}.</strong> {_rich_html(cap)}</figcaption></figure>"
            )
        figs_html = f"<h2>{'4. 核心图件与图注' if lang == 'zh' else '4. Figures and Legends'}</h2>" + "\n".join(items)

    refs = _parse_bibtex_entries(str(draft.get("bibtex", "")))
    refs_html = "".join(f"<li>{_rich_html(_format_ref_text(e))}</li>" for e in refs)

    doc = f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="UTF-8"/>
<title>{html.escape(f'{species} {fam} Manuscript Draft')}</title>
<style>
  @page {{ size: A4; margin: 22mm 20mm; }}
  body {{ font-family: Arial, "Source Han Sans SC VF", "PingFang SC", sans-serif; color: #111827; max-width: 820px; margin: 32px auto; padding: 0 24px; line-height: 1.75; }}
  h1 {{ font-size: 22px; text-align: center; margin-bottom: 6px; }}
  .meta {{ text-align: center; color: #64748b; font-size: 12px; margin-bottom: 24px; }}
  h2 {{ font-size: 16px; color: #14664b; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px; margin-top: 26px; }}
  h3 {{ font-size: 14px; color: #0f172a; margin-top: 16px; margin-bottom: 6px; }}
  p {{ text-align: justify; margin: 0 0 12px; font-size: 13.5px; }}
  em {{ font-family: "Times New Roman", serif; font-style: italic; }}
  table {{ width: 100%; border-collapse: collapse; margin: 14px 0 20px; font-size: 12.5px; }}
  th, td {{ padding: 7px 10px; text-align: left; }}
  thead tr {{ border-top: 2px solid #0f172a; border-bottom: 1px solid #334155; background: #f8fafc; }}
  tbody tr:last-child {{ border-bottom: 2px solid #0f172a; }}
  tbody tr {{ border-bottom: 1px solid #e2e8f0; }}
  figure {{ margin: 18px 0; text-align: center; page-break-inside: avoid; }}
  figure img {{ max-width: 100%; height: auto; border: 1px solid #e2e8f0; }}
  figcaption {{ font-size: 12px; color: #475569; text-align: left; margin-top: 6px; }}
  ol.refs {{ padding-left: 20px; font-size: 12.5px; color: #334155; }}
</style>
</head>
<body>
  <h1>{_rich_html(f'{species} {fam} 基因家族全基因组鉴定与演化调控特征分析' if lang == 'zh' else f'Genome-Wide Identification and Evolutionary Characterization of the {fam} Gene Family in {species}')}</h1>
  <div class="meta">GeneKin v{__version__} · {html.escape(str(draft.get('mode', '')))} · {datetime.now().strftime('%Y-%m-%d %H:%M')}</div>
  <table>
    <thead><tr><th>{'模块' if lang == 'zh' else 'Module'}</th><th>{'核心指标' if lang == 'zh' else 'Metric'}</th><th>{'统计结果' if lang == 'zh' else 'Value'}</th></tr></thead>
    <tbody>{rows_html}</tbody>
  </table>
  <h2>{'2. 材料与方法（Materials & Methods）' if lang == 'zh' else '2. Materials and Methods'}</h2>
  {_sec_html(str(draft.get('methods', '')))}
  <h2>{'3. 结果（Results）' if lang == 'zh' else '3. Results'}</h2>
  {_sec_html(str(draft.get('results', '')))}
  {figs_html}
  <h2>{'参考文献（References）' if lang == 'zh' else 'References'}</h2>
  <ol class="refs">{refs_html}</ol>
</body>
</html>
"""
    out_path.write_text(doc, encoding="utf-8")
    return out_path


def export_manuscript_bibtex(draft: dict[str, Any], out_path: Path) -> Path:
    """导出纯 BibTeX (.bib) 核心参考文献库。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(str(draft.get("bibtex", "")).strip() + "\n", encoding="utf-8")
    return out_path
