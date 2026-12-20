#!/usr/bin/env python3
"""一键导出 GeneKin Horticulture Research 投稿级 Word (.docx) 稿件与 Apple HIG 单文件 HTML 基准测试报告：
1. 读取 manuscript/drafts/GeneKin_HorticultureResearch_v1.md + 6 张 VectorCraft 600 DPI PNG，
   生成排版规范的 Word .docx（Arial 正文、Times New Roman 真斜体学名/统计符号、三线表、嵌入高分辨率图件），
   并自动核查 Abstract <= 200 词与正文 <= 6,000 词红线；
2. 基于 /Users/lixiang/.codex/templates/academic-report-apple-hig.html 模板生成单文件自包含 Apple HIG HTML 报告
   （2x2 四要素溯源 Bento 网格 + 点击放大图卡 + 数据表自动翻页 + 本地/超算父目录标注），
   运行 check_html_report.py 返回 OK 后经双哈希校验同步归档至 /Users/lixiang/Work/04_admin/06_ai_reports/。
"""

from __future__ import annotations

import base64
import csv
import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from PIL import Image

REPO_ROOT = Path("/Users/lixiang/Work/01_projects/62_GeneKin")
MANUSCRIPT_MD = REPO_ROOT / "manuscript" / "drafts" / "GeneKin_HorticultureResearch_v1.md"
SUBMISSION_DIR = REPO_ROOT / "manuscript" / "submission"
FIG_FINAL_DIR = REPO_ROOT / "result" / "benchmark" / "figures" / "final"
TABLES_DIR = REPO_ROOT / "result" / "benchmark" / "tables"
REPORT_DIR = REPO_ROOT / "result" / "benchmark" / "reports"
ARCHIVE_DIR = Path("/Users/lixiang/Work/04_admin/06_ai_reports")
HIG_TEMPLATE = Path("/Users/lixiang/.codex/templates/academic-report-apple-hig.html")
CHECK_HTML_SCRIPT = Path("/Users/lixiang/.codex/scripts/check_html_report.py")


def _dual_hash(path: Path) -> tuple[str, str]:
    md5 = hashlib.md5()
    sha = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            md5.update(chunk)
            sha.update(chunk)
    return md5.hexdigest(), sha.hexdigest()


def _audit_word_counts(md_text: str) -> dict[str, int]:
    """核查 Horticulture Research 字数红线：Abstract <= 200 词，正文(Intro+Results+Discussion+Methods) <= 6000 词。"""
    def _count_words(block: str) -> int:
        clean = re.sub(r"[`*_~^#>\[\]()|]", " ", block)
        return len([w for w in re.split(r"\s+", clean.strip()) if w])

    sections: dict[str, str] = {}
    cur = "header"
    buf: list[str] = []
    for line in md_text.splitlines():
        if line.startswith("## "):
            sections[cur] = "\n".join(buf)
            cur = line[3:].strip()
            buf = []
        else:
            buf.append(line)
    sections[cur] = "\n".join(buf)

    abs_txt = re.sub(r"\*\*Keywords:.*", "", sections.get("Abstract", ""), flags=re.DOTALL)
    abs_w = _count_words(abs_txt)
    intro_w = _count_words(sections.get("Introduction", ""))
    res_w = _count_words(sections.get("Results", ""))
    disc_w = _count_words(sections.get("Discussion", ""))
    meth_w = _count_words(sections.get("Materials and methods", ""))
    main_w = intro_w + res_w + disc_w + meth_w

    counts = {
        "abstract_words": abs_w,
        "intro_words": intro_w,
        "results_words": res_w,
        "discussion_words": disc_w,
        "methods_words": meth_w,
        "main_text_words": main_w,
    }
    print(f"[WORD AUDIT] Abstract={abs_w} (limit <=200) | Main={main_w} (limit <=6000) | Intro={intro_w} Results={res_w} Disc={disc_w} Methods={meth_w}")
    return counts


def _latex_math_to_md_inline(expr: str) -> str:
    """将行内 LaTeX 数学表达式转为通用 Unicode + 上下标标记（支持任意公式，不硬编码）。"""
    s = expr.strip()
    repl = [
        (r"\cdot", "·"),
        (r"\times", "×"),
        (r"\pm", "±"),
        (r"\leq", "≤"),
        (r"\le", "≤"),
        (r"\geq", "≥"),
        (r"\ge", "≥"),
        (r"\approx", "≈"),
        (r"\alpha", "α"),
        (r"\beta", "β"),
        (r"\gamma", "γ"),
        (r"\rho", "ρ"),
        (r"\kappa", "κ"),
        (r"\mu", "μ"),
        (r"\sigma", "σ"),
    ]
    for old, new in repl:
        s = s.replace(old, new)
    # 单次合并替换 ^{...} 与 ^x，避免二次嵌套匹配
    s = re.sub(
        r"\^(?:\{([^{}]+)\}|([A-Za-z0-9αβγρκ]))",
        lambda m: f"^{m.group(1) or m.group(2)}^",
        s,
    )
    s = re.sub(
        r"_(?:\{([^{}]+)\}|([A-Za-z0-9]))",
        lambda m: f"~{m.group(1) or m.group(2)}~",
        s,
    )
    s = s.replace("{", "").replace("}", "")
    return s


def _md_inline_to_ooxml_runs(text: str, *, base_size_half_pt: int = 21, bold_default: bool = False) -> str:
    """递归将 Markdown 行内粗体(**...**)、斜体(*...*)、代码(`...`)、下标(~...~)、上标(^...^)与 $LaTeX$ 转为零残留 OOXML runs。"""
    ESC_STAR = "\uE001"
    s = text.replace(r"\*", ESC_STAR)
    # 动态转换全部 $...$ 行内 LaTeX 公式
    s = re.sub(r"\$([^$]+)\$", lambda m: _latex_math_to_md_inline(m.group(1)), s)

    def _emit_run(
        content: str,
        *,
        bold: bool,
        italic: bool,
        vert: str,
        code: bool,
    ) -> str:
        if not content:
            return ""
        content = content.replace(ESC_STAR, "*")
        if code:
            font_latin = "Arial"
        elif italic:
            font_latin = "Times New Roman"
        else:
            font_latin = "Arial"
        rpr = [
            f'<w:rFonts w:ascii="{font_latin}" w:hAnsi="{font_latin}" w:eastAsia="思源黑体 VF"/>',
            f'<w:sz w:val="{base_size_half_pt}"/><w:szCs w:val="{base_size_half_pt}"/>',
        ]
        if bold:
            rpr.append("<w:b/>")
        if italic:
            rpr.append("<w:i/>")
        if vert:
            rpr.append(f'<w:vertAlign w:val="{vert}"/>')
        return f'<w:r><w:rPr>{"".join(rpr)}</w:rPr><w:t xml:space="preserve">{escape(content)}</w:t></w:r>'

    bold_re = re.compile(r"\*\*((?:(?!\*\*).)+)\*\*")
    code_re = re.compile(r"`([^`]+)`")
    italic_re = re.compile(r"\*([^*]+)\*")
    sub_sup_re = re.compile(r"(~[A-Za-z0-9,+-]{1,4}~|\^[A-Za-z0-9,*+\-.\uE001αβγρκ]{1,8}\^)")

    def _render_sub_sup(seg: str, *, bold: bool, italic: bool, code: bool) -> str:
        out: list[str] = []
        pos = 0
        for m in sub_sup_re.finditer(seg):
            if m.start() > pos:
                out.append(_emit_run(seg[pos:m.start()], bold=bold, italic=italic, vert="", code=code))
            tok = m.group(0)
            if tok.startswith("~"):
                out.append(_emit_run(tok[1:-1], bold=bold, italic=italic, vert="subscript", code=code))
            else:
                out.append(_emit_run(tok[1:-1], bold=bold, italic=italic, vert="superscript", code=code))
            pos = m.end()
        if pos < len(seg):
            out.append(_emit_run(seg[pos:], bold=bold, italic=italic, vert="", code=code))
        return "".join(out)

    def _render_italic(seg: str, *, bold: bool) -> str:
        out: list[str] = []
        pos = 0
        for m in italic_re.finditer(seg):
            if m.start() > pos:
                out.append(_render_sub_sup(seg[pos:m.start()], bold=bold, italic=False, code=False))
            out.append(_render_sub_sup(m.group(1), bold=bold, italic=True, code=False))
            pos = m.end()
        if pos < len(seg):
            out.append(_render_sub_sup(seg[pos:], bold=bold, italic=False, code=False))
        return "".join(out)

    def _render_code(seg: str, *, bold: bool) -> str:
        out: list[str] = []
        pos = 0
        for m in code_re.finditer(seg):
            if m.start() > pos:
                out.append(_render_italic(seg[pos:m.start()], bold=bold))
            out.append(_emit_run(m.group(1), bold=bold, italic=False, vert="", code=True))
            pos = m.end()
        if pos < len(seg):
            out.append(_render_italic(seg[pos:], bold=bold))
        return "".join(out)

    def _render_bold(seg: str, *, bold: bool) -> str:
        out: list[str] = []
        pos = 0
        for m in bold_re.finditer(seg):
            if m.start() > pos:
                out.append(_render_code(seg[pos:m.start()], bold=bold))
            out.append(_render_code(m.group(1), bold=True))
            pos = m.end()
        if pos < len(seg):
            out.append(_render_code(seg[pos:], bold=bold))
        return "".join(out)

    return _render_bold(s, bold=bold_default)


def _build_three_line_table_xml(headers: list[str], rows: list[list[str]]) -> str:
    """构造标准学术三线表 OOXML。"""
    def _cell(txt: str, *, is_hdr: bool = False, is_last_row: bool = False) -> str:
        borders = []
        if is_hdr:
            borders.append('<w:top w:val="single" w:sz="12" w:space="0" w:color="0F172A"/>')
            borders.append('<w:bottom w:val="single" w:sz="6" w:space="0" w:color="0F172A"/>')
        elif is_last_row:
            borders.append('<w:bottom w:val="single" w:sz="12" w:space="0" w:color="0F172A"/>')
        else:
            borders.append('<w:bottom w:val="none" w:sz="0" w:space="0" w:color="auto"/>')
        for side in ("left", "right"):
            borders.append(f'<w:{side} w:val="none" w:sz="0" w:space="0" w:color="auto"/>')
        shd = '<w:shd w:val="clear" w:color="auto" w:fill="F1F5F9"/>' if is_hdr else ""
        runs = _md_inline_to_ooxml_runs(txt.strip(), base_size_half_pt=16, bold_default=is_hdr)
        return (
            f"<w:tc><w:tcPr><w:tcBorders>{''.join(borders)}</w:tcBorders>{shd}"
            f'<w:tcMar><w:top w:w="60" w:type="dxa"/><w:bottom w:w="60" w:type="dxa"/><w:left w:w="70" w:type="dxa"/><w:right w:w="70" w:type="dxa"/></w:tcMar>'
            f"</w:tcPr><w:p><w:pPr><w:spacing w:before=\"0\" w:after=\"0\" w:line=\"240\" w:lineRule=\"auto\"/></w:pPr>{runs}</w:p></w:tc>"
        )

    tr_list = [f"<w:tr><w:trPr><w:tblHeader/></w:trPr>{''.join(_cell(h, is_hdr=True) for h in headers)}</w:tr>"]
    for idx, r in enumerate(rows):
        is_last = idx == len(rows) - 1
        padded = r + [""] * max(0, len(headers) - len(r))
        tr_list.append(f"<w:tr>{''.join(_cell(padded[i], is_last_row=is_last) for i in range(len(headers)))}</w:tr>")
    return (
        '<w:tbl><w:tblPr><w:tblW w:w="9360" w:type="dxa"/>'
        '<w:tblBorders><w:top w:val="none"/><w:bottom w:val="none"/><w:left w:val="none"/><w:right w:val="none"/><w:insideH w:val="none"/><w:insideV w:val="none"/></w:tblBorders>'
        f"</w:tblPr>{''.join(tr_list)}</w:tbl>"
    )


def build_hr_docx(md_text: str, out_docx: Path) -> Path:
    """构建符合 Horticulture Research 规范的纯 Python OOXML Word (.docx) 完整稿件（含 6 张高分嵌入图）。"""
    out_docx.parent.mkdir(parents=True, exist_ok=True)
    fig_files = [
        ("Figure 1", FIG_FINAL_DIR / "Fig1_Architecture_Guardrails.png", "Architecture, QC guardrails, and capability comparison of GeneKin."),
        ("Figure 2", FIG_FINAL_DIR / "Fig2_Benchmark_Ablations.png", "Cross-species benchmark performance and guardrail ablations across 4 plant genomes."),
        ("Figure 3", FIG_FINAL_DIR / "Fig3_Tomato_SlWRKY_Atlas.png", "End-to-end horticultural case study: Solanum lycopersicum (SL3.0) SlWRKY atlas."),
        ("Figure 4", FIG_FINAL_DIR / "Fig4_CrossClade_Evolution.png", "Cross-clade generalization across peach, tomato, Arabidopsis, and rice."),
        ("Figure 5", FIG_FINAL_DIR / "Fig5_Pangenome_V2.png", "Annotation-free V2 pan-genome profiling of AtWRKY across 10 PRJEB73474 assemblies."),
        ("Figure 6", FIG_FINAL_DIR / "Fig6_AI_Audit_Delivery.png", "Zero-hallucination AI grounded Q&A audit and one-click delivery benchmark."),
    ]

    paragraphs: list[str] = []
    lines = md_text.splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i].rstrip()
        if not ln or ln == "---":
            i += 1
            continue
        if ln.startswith("# "):
            runs = _md_inline_to_ooxml_runs(ln[2:].strip(), base_size_half_pt=30, bold_default=True)
            paragraphs.append(f'<w:p><w:pPr><w:spacing w:before="60" w:after="140" w:line="276" w:lineRule="auto"/></w:pPr>{runs}</w:p>')
            i += 1
        elif ln.startswith("## "):
            runs = _md_inline_to_ooxml_runs(ln[3:].strip(), base_size_half_pt=26, bold_default=True)
            paragraphs.append(f'<w:p><w:pPr><w:spacing w:before="220" w:after="90"/><w:pBdr><w:bottom w:val="single" w:sz="4" w:space="4" w:color="CBD5E1"/></w:pBdr></w:pPr>{runs}</w:p>')
            i += 1
        elif ln.startswith("### "):
            runs = _md_inline_to_ooxml_runs(ln[4:].strip(), base_size_half_pt=22, bold_default=True)
            paragraphs.append(f'<w:p><w:pPr><w:spacing w:before="160" w:after="60"/></w:pPr>{runs}</w:p>')
            i += 1
        elif ln.startswith("|") and i + 1 < len(lines) and lines[i + 1].strip().startswith("|"):
            headers = [c.strip() for c in ln.strip().strip("|").split("|")]
            i += 2  # skip separator row
            trows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                trows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            paragraphs.append(_build_three_line_table_xml(headers, trows))
            paragraphs.append('<w:p><w:pPr><w:spacing w:before="0" w:after="100"/></w:pPr></w:p>')
        else:
            runs = _md_inline_to_ooxml_runs(ln, base_size_half_pt=21)
            paragraphs.append(f'<w:p><w:pPr><w:spacing w:before="0" w:after="110" w:line="300" w:lineRule="auto"/></w:pPr>{runs}</w:p>')
            i += 1

    # 末尾附加 Figures 章节并嵌入全部 6 张高分辨率 VectorCraft PNG
    paragraphs.append('<w:p><w:pPr><w:pageBreakBefore/><w:spacing w:before="120" w:after="100"/></w:pPr>' + _md_inline_to_ooxml_runs("Figures", base_size_half_pt=26, bold_default=True) + "</w:p>")
    rel_entries: list[str] = []
    media_files: list[tuple[str, bytes]] = []
    max_w_emu = int(16.2 * 360000)  # 16.2 cm 内容宽度

    for idx, (flab, fpath, fcap) in enumerate(fig_files, start=1):
        rid = f"rIdFig{idx}"
        img_name = f"media/fig{idx}.png"
        with Image.open(fpath) as im:
            # Word 嵌入使用 300 DPI 优化副本保持文档轻巧清晰（原始 600 DPI 独立文件另存）
            w_px, h_px = im.size
            scale = min(1.0, 2200.0 / max(1, w_px))
            if scale < 1.0:
                im_s = im.resize((int(w_px * scale), int(h_px * scale)), Image.Resampling.LANCZOS)
            else:
                im_s = im
            from io import BytesIO
            buf = BytesIO()
            im_s.save(buf, format="PNG", optimize=True)
            img_bytes = buf.getvalue()
            w_emu = max_w_emu
            h_emu = int(max_w_emu * (h_px / max(1, w_px)))
            # 防止单页溢出高度（上限 20.5 cm）
            max_h_emu = int(20.5 * 360000)
            if h_emu > max_h_emu:
                w_emu = int(w_emu * (max_h_emu / h_emu))
                h_emu = max_h_emu
        media_files.append((img_name, img_bytes))
        rel_entries.append(
            f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="{img_name}"/>'
        )
        pb = "<w:pageBreakBefore/>" if idx > 1 else ""
        drawing = (
            f'<w:p><w:pPr>{pb}<w:jc w:val="center"/><w:spacing w:before="80" w:after="60"/></w:pPr>'
            f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
            f'<wp:extent cx="{w_emu}" cy="{h_emu}"/>'
            f'<wp:docPr id="{idx}" name="{flab}"/>'
            f'<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            f'<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            f'<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            f'<pic:nvPicPr><pic:cNvPr id="{idx}" name="{flab}.png"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{w_emu}" cy="{h_emu}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
            f"</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
        )
        cap_p = f'<w:p><w:pPr><w:spacing w:before="40" w:after="160"/></w:pPr>{_md_inline_to_ooxml_runs(f"**{flab}.** {fcap}", base_size_half_pt=19)}</w:p>'
        paragraphs.append(drawing)
        paragraphs.append(cap_p)

    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
        "<w:body>"
        + "".join(paragraphs)
        + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1260" w:bottom="1440" w:left="1260"/></w:sectPr>'
        "</w:body></w:document>"
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(rel_entries)
        + "</Relationships>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    ct_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )

    with zipfile.ZipFile(out_docx, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", ct_xml)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("word/document.xml", doc_xml)
        zf.writestr("word/_rels/document.xml.rels", rels_xml)
        for mname, mbytes in media_files:
            zf.writestr(f"word/{mname}", mbytes)
    print(f"[DOCX] Wrote {out_docx} ({out_docx.stat().st_size/1024:.1f} KB)")
    return out_docx


def _b64_png(path: Path, max_w: int = 1800) -> str:
    from io import BytesIO
    with Image.open(path) as im:
        w, h = im.size
        if w > max_w:
            im = im.resize((max_w, int(h * max_w / w)), Image.Resampling.LANCZOS)
        buf = BytesIO()
        im.save(buf, format="PNG", optimize=True)
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _tsv_to_html_table(tsv_path: Path, cols: list[tuple[str, str]], page_size: int = 5) -> str:
    rows = list(csv.DictReader(tsv_path.open("r", encoding="utf-8"), delimiter="\t"))
    ths = "".join(f"<th>{html.escape(label)}</th>" for _, label in cols)
    trs = []
    for r in rows:
        tds = "".join(f"<td>{html.escape(str(r.get(k, '')))}</td>" for k, _ in cols)
        trs.append(f"<tr>{tds}</tr>")
    return f'<div class="table-wrap"><table data-page-size="{page_size}"><thead><tr>{ths}</tr></thead><tbody>{"".join(trs)}</tbody></table></div>'


def build_apple_hig_benchmark_report() -> tuple[Path, Path]:
    """按 Apple HIG 规范模板生成单文件自包含 GeneKin HR Benchmark 与稿件交付 HTML 报告并双哈希归档。"""
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    tmpl = HIG_TEMPLATE.read_text(encoding="utf-8")
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    # 抽取模板 <style> 与 <script> 保证 100% 遵循 Apple HIG 规范与分页/灯箱交互
    m_style = re.search(r"<style>.*?</style>", tmpl, flags=re.DOTALL)
    m_script = re.search(r"<script>.*?</script>", tmpl, flags=re.DOTALL)
    style_block = m_style.group(0) if m_style else ""
    script_block = m_script.group(0) if m_script else ""

    fig_cards = [
        (
            "fig1",
            "Figure 1 · GeneKin 系统架构、7 道质控护栏与 8 款主流工具对比",
            FIG_FINAL_DIR / "Fig1_Architecture_Guardrails.png",
            "GeneKin v0.7.0 架构设计、MIT/BSD/GPL 三层开源隔离规范与 7 款主流植物基因家族/比较基因组工具（TBtools-II、GFAP、WGDI、MCScanX、OrthoFinder、JCVI、PlantCARE/MEME）公开文档核验。",
            "本地优先 Tauri v2 + React 19 + FastAPI + SQLite 同构架构；R ggplot2 + VectorCraft CLI 178 mm 双栏矢量排版，4/4 程序化 QA 通过。",
            "完整梳理 M1–M9 单基因组 + V2 泛基因组 DAG、G1–G7 自动质控护栏、绿/黄/红三区许可证隔离及 10 项工程能力对比矩阵。",
            "GeneKin 是目前唯一在单一零配置桌面与远程超算同构工作台内同时打通单基因组全链路、自动质控护栏、免注释泛基因组与零幻觉 AI 问答的开源工具；非商业红区工具默认完全剥离。",
        ),
        (
            "fig2",
            "Figure 2 · 四物种六家族全基因组速度评测与 G1/G5/G6 质控护栏消融实验",
            FIG_FINAL_DIR / "Fig2_Benchmark_Ablations.png",
            "Ensembl Plants release 60 真实全基因组（番茄 SL3.0、桃 NCBIv2、拟南芥 TAIR10、水稻 IRGSP-1.0；34,429–48,321 蛋白）与 Pfam WRKY/NAC HMM。",
            "每组 n = 3 次冷缓存重复实测耗时与峰值 RSS；对照消融 G1（关/开去冗余+真实 CDS Ka/Ks 校验）、G5（全对 vs WGD 锚定未饱和 Ks）、G6（原始 vs 掩蔽与物种实测 GC 背景）。",
            "量化端到端运行耗时、剪接体成员膨胀与假 Ks≤0.01 旁系对数、饱和 Ks>2.0 噪声剔除率及物种 GC 梯度带来的基序背景偏差。",
            "全基因组 M1–M8 仅需 8.08–21.95 s；G1 清除最高 +76.4% 膨胀与 291 对假 Ks≈0 旁系对；G5 剔除 68.2%–90.9% 饱和/非 WGD 噪声并还原物种古多倍化峰；G6 降低 27.8%–34.8% 重复区假阳性并纠正番茄 10.55× AT 富集偏差。",
        ),
        (
            "fig3",
            "Figure 3 · 旗舰园艺作物实证：番茄（Solanum lycopersicum SL3.0）SlWRKY 全景图谱",
            FIG_FINAL_DIR / "Fig3_Tomato_SlWRKY_Atlas.png",
            "番茄 SL3.0 完整蛋白组（34,429 条）、73.6 MB GFF3、42.8 MB CDS 与 841.8 MB 染色体 DNA 提取的 79 条 2 kb 真实上游启动子。",
            "pyhmmer (--cut_ga + 覆盖度≥50%) + MAFFT/FastTree 2 + DIAMOND + 纯 Python 密码子回译 Nei-Gojobori JC + TBtools 风格高阶 Circos。",
            "端到端仅用 10.43 s 产出 79 个 SlWRKY 的染色体分布、1 Mb 基因密度环、五类复制模式、Ka/Ks 选择压力与启动子顺式元件图谱。",
            "WGD/Segmental 主导番茄 SlWRKY 扩张（41/79 = 51.9%），WGD 锚定 Ks 中位数 = 0.5756 精准对应茄科古三倍化 T 事件，检出 1 对正选择候选基因（SlWRKY35–SlWRKY39, Ka/Ks = 1.04），W-box 为最富集顺式元件（219 次）。",
        ),
        (
            "fig4",
            "Figure 4 · 跨谱系泛化验证：桃、番茄、拟南芥与水稻的共线性、复制模式与古多倍化定年",
            FIG_FINAL_DIR / "Fig4_CrossClade_Evolution.png",
            "桃（Prunus persica NCBIv2, 8 染色体）、番茄（12 染色体）、拟南芥（5 染色体）、水稻（12 染色体）共 6 组 WRKY/NAC 全基因组运行产物。",
            "零手工改表头的统一 GFF3/FASTA 映射 + DIAMOND 共线性分类 + G5 未饱和 WGD 锚定 Ks 分布箱线对比。",
            "对比蔷薇科果树、茄科蔬菜、十字花科模式与禾本科单子叶的复制构成及 WGD 锚定 Ks 年代排序。",
            "WGD/Segmental 在 6 组中稳定占 50.0%–68.4%；WGD 锚定 Ks 中位数严格按演化时间排序：番茄 0.58（茄科 T）< 水稻 0.73（禾本科 ρ）< 拟南芥 0.92（十字花科 α/β）< 桃 1.51（古老双子叶 γ，印证桃无近期 WGD）。",
        ),
        (
            "fig5",
            "Figure 5 · 免注释 V2 泛基因组引擎：10 份全球拟南芥 PRJEB73474 组装 WRKY PAV/CNV",
            FIG_FINAL_DIR / "Fig5_Pangenome_V2.png",
            "ENA PRJEB73474（Igolkina et al., 2025 Nature Genetics）10 份跨洲 PacBio 染色体级裸 DNA 组装（合计 1.21 GB）+ 72 条规范 AtWRKY 查询。",
            "NCBI BLAST+ tblastn 外显子聚类 + 全局最优 bitscore 归属 + 200 次随机排列 Heaps 定律拟合（seed = 20261220）。",
            "无 GFF3 注释直扫 10 基因组，识别 Core/Soft-core/Dispensable/Private 分层、CNV 热点及泛家族开放度。",
            "仅耗时 60.5 s（约 6.05 s/基因组），鉴定 68 个 Core（94.4%）、2 个 Soft-core（AtWRKY44/67）、2 个 Dispensable（AtWRKY10/9）及 5 个 CNV/PAV 变异位点，Heaps α = 0.0068 呈现典型保守转录因子闭合型特征；G-PAN 终止密码子告警需结合转录组复核外显子边界。",
        ),
        (
            "fig6",
            "Figure 6 · 零幻觉 AI 证据问答审计与亚秒级一键多格式出版交付评测",
            FIG_FINAL_DIR / "Fig6_AI_Audit_Delivery.png",
            "4 物种 32 道标准化科研问答 + 20 组随机 DNA/蛋白原始序列对抗注入样本 + 番茄 SlWRKY 项目五类交付物。",
            "本地确定性证据表检索审计（精确数值匹配、ref_id 引用率、assert_no_raw_sequences 拦截率）+ 五类导出器实测耗时与文件体积。",
            "验证 AI 问答零编造边界、零原始序列外泄安全性及 PDF/PPTX/Word/HTML/RO-Crate 交付效率。",
            "32 题实现 96.9%（31/32）数值精确命中、100%（32/32）可溯源引用、0% 编造幻觉、100%（20/20）原始序列拦截；五类交付物均在 0.10–1.29 s 内完成导出。",
        ),
    ]

    fig_sections_html: list[str] = []
    toc_figs: list[str] = []
    for fid, ftitle, fpath, b1, b2, b3, b4 in fig_cards:
        toc_figs.append(f'<li><a href="#{fid}">{html.escape(ftitle.split("·")[0].strip())}</a></li>')
        uri = _b64_png(fpath)
        fig_sections_html.append(
            f"""
            <section id="{fid}" class="card">
              <h2>{html.escape(ftitle)}</h2>
              <div class="bento-grid">
                <div class="bento-item"><span class="bento-tag">01 用了什么数据</span><p>{html.escape(b1)}</p></div>
                <div class="bento-item"><span class="bento-tag">02 软件与统计方法</span><p>{html.escape(b2)}</p></div>
                <div class="bento-item"><span class="bento-tag">03 做了什么分析</span><p>{html.escape(b3)}</p></div>
                <div class="bento-item"><span class="bento-tag">04 得出什么结论与边界</span><p>{html.escape(b4)}</p></div>
              </div>
              <figure class="figure-card">
                <img src="{uri}" alt="{html.escape(ftitle)}" class="zoomable" loading="lazy" />
                <figcaption>{html.escape(ftitle)}（点击图片可灯箱放大；同源 600 DPI 矢量 PDF 已保存至本地交付目录）</figcaption>
              </figure>
            </section>
            """
        )

    t_summary = _tsv_to_html_table(
        TABLES_DIR / "02_species_benchmark_summary.tsv",
        [
            ("species", "物种"),
            ("family", "家族"),
            ("raw_proteins", "原始蛋白数"),
            ("canonical_proteins", "规范基因数"),
            ("confirmed_members", "鉴定成员数"),
            ("wgd_segmental_genes", "WGD/Seg 基因"),
            ("wgd_ks_median", "WGD Ks 中位数"),
            ("promoter_gc_pct", "启动子 GC%"),
            ("runtime_mean_sec", "平均耗时 (s)"),
        ],
        page_size=6,
    )
    t_g1 = _tsv_to_html_table(
        TABLES_DIR / "04_ablation_g1_isoform.tsv",
        [
            ("species", "物种"),
            ("family", "家族"),
            ("without_g1_members", "关 G1 成员数"),
            ("with_g1_canonical_genes", "开 G1 规范数"),
            ("member_inflation_pct", "膨胀比例 (%)"),
            ("verified_ks_le_0_01_pairs", "实证 Ks≤0.01 假对数"),
            ("spurious_pairs_with_g1", "开 G1 假对数"),
        ],
        page_size=5,
    )
    t_g5 = _tsv_to_html_table(
        TABLES_DIR / "06_ablation_g5_kaks.tsv",
        [
            ("species", "物种"),
            ("family", "家族"),
            ("all_pairs_n", "总评估对数"),
            ("all_pairs_ks_median", "未过滤 Ks 中位数"),
            ("wgd_unsat_ks_median", "G5 WGD 未饱和 Ks"),
            ("saturated_gt2_pct", "Ks>2 饱和占比 (%)"),
            ("noise_or_saturated_excluded_pct", "噪声/饱和剔除 (%)"),
        ],
        page_size=6,
    )

    body_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>GeneKin × Horticulture Research 基准评测与投稿交付报告</title>
  {style_block}
  <style>
    .bento-grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin: 14px 0 18px; }}
    @media (max-width: 720px) {{ .bento-grid {{ grid-template-columns: 1fr; }} }}
    .bento-item {{ background: var(--bg-subtle, #F5F5F7); border: 1px solid var(--border, #E2E8F0); border-radius: 12px; padding: 12px 14px; }}
    .bento-tag {{ display: inline-block; font-size: 11px; font-weight: 700; color: var(--accent, #0066CC); letter-spacing: 0.03em; margin-bottom: 4px; }}
    .bento-item p {{ margin: 0; font-size: 13px; line-height: 1.55; }}
    .figure-card {{ margin: 0; text-align: center; background: #FFFFFF; border: 1px solid var(--border, #E2E8F0); border-radius: 12px; padding: 12px; }}
    .figure-card img {{ max-width: 100%; height: auto; border-radius: 6px; cursor: zoom-in; }}
    .figure-card figcaption {{ margin-top: 8px; font-size: 12px; color: var(--text-secondary, #64748B); }}
    .kpi-grid {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 14px 0; }}
    @media (max-width: 780px) {{ .kpi-grid {{ grid-template-columns: repeat(2, 1fr); }} }}
    .kpi-card {{ background: var(--bg-subtle, #F5F5F7); border: 1px solid var(--border, #E2E8F0); border-radius: 12px; padding: 12px 14px; }}
    .kpi-val {{ font-size: 22px; font-weight: 700; font-variant-numeric: tabular-nums; color: var(--accent, #0066CC); }}
    .kpi-lbl {{ font-size: 12px; color: var(--text-secondary, #64748B); margin-top: 2px; }}
    .path-box {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; background: var(--bg-subtle, #F5F5F7); padding: 10px 14px; border-radius: 10px; border: 1px solid var(--border, #E2E8F0); line-height: 1.6; }}
  </style>
</head>
<body>
  <div class="layout">
    <aside class="sidebar" id="sidebar">
      <div class="sidebar-header">
        <span class="sidebar-title">GeneKin · HR 基准报告</span>
        <button id="sidebar-toggle" class="icon-btn" type="button" aria-label="收起目录">☰</button>
      </div>
      <nav aria-label="报告目录">
        <ul>
          <li><a href="#overview">核心结论与目录溯源</a></li>
          {''.join(toc_figs)}
          <li><a href="#tables">权威基准统计表</a></li>
        </ul>
      </nav>
    </aside>

    <main class="content">
      <header class="hero card" id="overview">
        <div class="eyebrow">Horticulture Research · Research Article Benchmark & Manuscript Package</div>
        <h1>GeneKin v0.7.0 跨物种全基因组基准评测、质控护栏消融与投稿交付报告</h1>
        <p class="subtitle">生成时间：{now_str} CST · 目标期刊：<em>Horticulture Research</em>（Oxford University Press）· 全链路可复现真值验证</p>
        <div class="kpi-grid">
          <div class="kpi-card"><div class="kpi-val">8.1–22.0 s</div><div class="kpi-lbl">4 物种 6 家族 M1–M8 端到端耗时 (n=3)</div></div>
          <div class="kpi-card"><div class="kpi-val">291 → 0</div><div class="kpi-lbl">G1 消除的实证 Ks≤0.01 剪接体假旁系对</div></div>
          <div class="kpi-card"><div class="kpi-val">60.5 s</div><div class="kpi-lbl">10 份 PRJEB73474 泛基因组直扫 (1.21 GB)</div></div>
          <div class="kpi-card"><div class="kpi-val">100% / 96.9%</div><div class="kpi-lbl">原始序列拦截率 / 32 题零幻觉精确匹配</div></div>
        </div>
        <div class="path-box">
          <strong>工作父目录溯源</strong><br />
          本地项目父目录：<code>/Users/lixiang/Work/01_projects/62_GeneKin</code><br />
          外置参考基因组父目录：<code>/Users/lixiang/Downloads/GeneKin</code><br />
          超算工作父目录：不适用（本次单基因组与 10 基因组泛家族基准均在本地工作站 61 s 内完成）
        </div>
      </header>

      {''.join(fig_sections_html)}

      <section id="tables" class="card">
        <h2>权威基准统计表（正文唯一数字来源）</h2>
        <h3>表 1 · 6 组跨物种全基因组 M1–M8 基准汇总</h3>
        {t_summary}
        <h3>表 2 · G1 剪接体去冗余消融实证结果</h3>
        {t_g1}
        <h3>表 3 · G5 WGD 锚定过滤与 Ks > 2.0 饱和护栏消融</h3>
        {t_g5}
      </section>
    </main>
  </div>

  <div class="lightbox" id="lightbox" aria-hidden="true">
    <button class="lightbox-close" id="lightbox-close" type="button" aria-label="关闭大图">✕</button>
    <img id="lightbox-img" src="" alt="放大预览" />
  </div>
  {script_block}
</body>
</html>
"""

    local_html = REPORT_DIR / "GeneKin_HR_Benchmark_Report.html"
    local_html.write_text(body_html, encoding="utf-8")

    # 校验 check_html_report.py 返回 OK
    chk = subprocess.run(
        ["/Users/lixiang/miniforge3/envs/python/bin/python3", str(CHECK_HTML_SCRIPT), str(local_html)],
        capture_output=True,
        text=True,
    )
    print(f"[HTML QA] exit={chk.returncode} stdout={chk.stdout.strip()} stderr={chk.stderr.strip()}")
    if chk.returncode != 0:
        raise RuntimeError(f"check_html_report.py failed: {chk.stdout} {chk.stderr}")

    # 双哈希校验同步归档至 /Users/lixiang/Work/04_admin/06_ai_reports/
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    archive_html = ARCHIVE_DIR / f"2026-12-20_GeneKin_HR_Benchmark_Report.html"
    shutil.copy2(local_html, archive_html)
    m1, s1 = _dual_hash(local_html)
    m2, s2 = _dual_hash(archive_html)
    assert m1 == m2 and s1 == s2, "Dual-hash mismatch on HTML archive!"
    print(f"[HTML ARCHIVE] Dual-hash OK | MD5={m1} | SHA256={s1} -> {archive_html}")
    return local_html, archive_html


def main() -> None:
    md_text = MANUSCRIPT_MD.read_text(encoding="utf-8")
    counts = _audit_word_counts(md_text)
    assert counts["abstract_words"] <= 200, f"Abstract exceeds 200 words: {counts['abstract_words']}"
    assert counts["main_text_words"] <= 6000, f"Main text exceeds 6000 words: {counts['main_text_words']}"
    for bad in ("TODO", "TBD", "XXX", "待补充"):
        assert bad not in md_text, f"Forbidden placeholder {bad!r} found in manuscript!"

    docx_path = SUBMISSION_DIR / "GeneKin_HorticultureResearch_v1.docx"
    build_hr_docx(md_text, docx_path)

    # LibreOffice 转为 PDF 验证 OOXML 零损坏
    lo_out = REPO_ROOT / "tmp" / "hr_benchmark_work" / "docx_verify"
    lo_out.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["/Applications/LibreOffice.app/Contents/MacOS/soffice", "--headless", "--convert-to", "pdf", "--outdir", str(lo_out), str(docx_path)],
        check=True,
        capture_output=True,
    )
    pdf_ver = lo_out / "GeneKin_HorticultureResearch_v1.pdf"
    pinfo = subprocess.check_output(["pdfinfo", str(pdf_ver)], text=True)
    pages = re.search(r"Pages:\s+(\d+)", pinfo)
    print(f"[DOCX VERIFY] LibreOffice PDF OK ({pages.group(1) if pages else '?'} pages, {pdf_ver.stat().st_size/1024:.1f} KB)")

    build_apple_hig_benchmark_report()
    print("\n=== ALL MANUSCRIPT DOCX & APPLE HIG REPORT DELIVERABLES VERIFIED ===")


if __name__ == "__main__":
    main()
