"""零外部依赖纯 Python OOXML PowerPoint（.pptx）出版级图表导出器。

严格遵循学术汇报字体规范：
- 英文与数字：Arial (`a:latin`)
- 中文：思源黑体 VF (`a:ea`)
- 物种拉丁学名与统计符号：Times New Roman 斜体 (`i="1"`)
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from PIL import Image

from genekin import __version__
from genekin.contracts.pipeline import StepId, StepRunRecord
from genekin.contracts.workspace import ProjectMetadata
from genekin.exports.svg_to_pptx import CompiledSvgDrawing, compile_svg_to_pptx_group

# 标准 16:9 宽屏幻灯片尺寸（13.333 in × 7.5 in，单位 EMU: 1 in = 914400 EMU）
SLIDE_W_EMU = 12_192_000
SLIDE_H_EMU = 6_858_000


@dataclass(slots=True)
class SlideFigureItem:
    """单张待写入 PPT 幻灯片的图表定义（优先使用 svg_path 编译为原生可编辑矢量形状与文本框）。"""

    title: str
    subtitle: str
    image_path: Path
    caption: str
    svg_path: Path | None = None


def _xml_escape(text: str) -> str:
    return escape(text, {'"': "&quot;", "'": "&apos;"})


def _styled_runs_xml(
    text: str,
    *,
    species_name: str = "",
    size_pt: float = 14.0,
    bold: bool = False,
    color: str = "111827",
) -> str:
    """生成符合 Arial + 思源黑体 VF + 拉丁学名斜体规范的 DrawingML <a:r> 序列。"""
    sz = int(round(size_pt * 100))
    b_attr = ' b="1"' if bold else ""

    # 识别需要斜体渲染的片段：物种拉丁学名、*斜体标记*
    patterns: list[str] = [r"\*([^*]+)\*"]
    if species_name.strip():
        patterns.append(rf"({re.escape(species_name.strip())})")
    combined = re.compile("|".join(patterns))

    runs: list[str] = []
    pos = 0
    for m in combined.finditer(text):
        if m.start() > pos:
            plain = text[pos : m.start()]
            runs.append(
                f'<a:r><a:rPr lang="zh-CN" sz="{sz}"{b_attr} dirty="0">'
                f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
                f'<a:latin typeface="Arial"/><a:ea typeface="思源黑体 VF"/>'
                f"</a:rPr><a:t>{_xml_escape(plain)}</a:t></a:r>"
            )
        italic_txt = m.group(1) if m.group(1) is not None else m.group(0)
        runs.append(
            f'<a:r><a:rPr lang="en-US" sz="{sz}"{b_attr} i="1" dirty="0">'
            f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
            f'<a:latin typeface="Times New Roman"/><a:ea typeface="思源黑体 VF"/>'
            f"</a:rPr><a:t>{_xml_escape(italic_txt)}</a:t></a:r>"
        )
        pos = m.end()

    if pos < len(text) or not runs:
        tail = text[pos:]
        runs.append(
            f'<a:r><a:rPr lang="zh-CN" sz="{sz}"{b_attr} dirty="0">'
            f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
            f'<a:latin typeface="Arial"/><a:ea typeface="思源黑体 VF"/>'
            f"</a:rPr><a:t>{_xml_escape(tail)}</a:t></a:r>"
        )
    return "".join(runs)


def _textbox_xml(
    shape_id: int,
    name: str,
    x: int,
    y: int,
    cx: int,
    cy: int,
    paragraphs: list[tuple[str, float, bool, str, str]],
    *,
    species_name: str = "",
    fill_hex: str | None = None,
    border_hex: str | None = None,
) -> str:
    """构建原生可编辑 PPT 文本框（paragraphs: [(text, pt, bold, color, align)]）。"""
    fill_xml = (
        f'<a:solidFill><a:srgbClr val="{fill_hex}"/></a:solidFill>'
        if fill_hex
        else "<a:noFill/>"
    )
    ln_xml = (
        f'<a:ln w="9525"><a:solidFill><a:srgbClr val="{border_hex}"/></a:solidFill></a:ln>'
        if border_hex
        else "<a:ln><a:noFill/></a:ln>"
    )
    p_xml_list: list[str] = []
    for txt, pt, bold, col, align in paragraphs:
        runs = _styled_runs_xml(txt, species_name=species_name, size_pt=pt, bold=bold, color=col)
        p_xml_list.append(
            f'<a:p><a:pPr algn="{align}"/><a:defRPr/>{runs}</a:p>'
        )
    return (
        "<p:sp>"
        "<p:nvSpPr>"
        f'<p:cNvPr id="{shape_id}" name="{_xml_escape(name)}"/>'
        '<p:cNvSpPr txBox="1"/>'
        "<p:nvPr/>"
        "</p:nvSpPr>"
        "<p:spPr>"
        f'<a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        f"{fill_xml}{ln_xml}"
        "</p:spPr>"
        "<p:txBody>"
        '<a:bodyPr wrap="square" lIns="91440" tIns="45720" rIns="91440" bIns="45720" anchor="ctr"/>'
        "<a:lstStyle/>"
        + "".join(p_xml_list)
        + "</p:txBody>"
        "</p:sp>"
    )


def _rect_xml(shape_id: int, name: str, x: int, y: int, cx: int, cy: int, fill_hex: str) -> str:
    return (
        "<p:sp>"
        "<p:nvSpPr>"
        f'<p:cNvPr id="{shape_id}" name="{_xml_escape(name)}"/>'
        "<p:cNvSpPr/><p:nvPr/>"
        "</p:nvSpPr>"
        "<p:spPr>"
        f'<a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        f'<a:solidFill><a:srgbClr val="{fill_hex}"/></a:solidFill>'
        "<a:ln><a:noFill/></a:ln>"
        "</p:spPr>"
        "</p:sp>"
    )


def _picture_xml(shape_id: int, name: str, rel_id: str, x: int, y: int, cx: int, cy: int) -> str:
    return (
        "<p:pic>"
        "<p:nvPicPr>"
        f'<p:cNvPr id="{shape_id}" name="{_xml_escape(name)}"/>'
        '<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr>'
        "<p:nvPr/>"
        "</p:nvPicPr>"
        "<p:blipFill>"
        f'<a:blip r:embed="{rel_id}"/>'
        "<a:stretch><a:fillRect/></a:stretch>"
        "</p:blipFill>"
        "<p:spPr>"
        f'<a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        "</p:spPr>"
        "</p:pic>"
    )


def _fit_image_box(
    img_path: Path,
    box_x: int,
    box_y: int,
    box_w: int,
    box_h: int,
) -> tuple[int, int, int, int]:
    """保持原始纵横比将高清图表严格居中嵌入目标画布矩形。"""
    with Image.open(img_path) as im:
        pw, ph = im.size
    pw = max(1, pw)
    ph = max(1, ph)
    scale = min(box_w / pw, box_h / ph)
    w = int(round(pw * scale))
    h = int(round(ph * scale))
    x = box_x + (box_w - w) // 2
    y = box_y + (box_h - h) // 2
    return x, y, w, h


def _wrap_slide_xml(shapes_xml: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        "<p:cSld>"
        '<p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
        "<p:spTree>"
        "<p:nvGrpSpPr>"
        '<p:cNvPr id="1" name=""/>'
        "<p:cNvGrpSpPr/><p:nvPr/>"
        "</p:nvGrpSpPr>"
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        f"{shapes_xml}"
        "</p:spTree>"
        "</p:cSld>"
        '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>'
        "</p:sld>"
    )


def _build_figure_slide_xml(
    item: SlideFigureItem,
    species_name: str,
    img_rel_id: str,
) -> tuple[str, Path | None, list[tuple[str, bytes, str]]]:
    """构建单张图表幻灯片：存在矢量 SVG 时编译为原生可编辑 DrawingML 形状与活文本框，否则回退位图嵌入。"""
    svg_src: Path | None = None
    if item.svg_path is not None and item.svg_path.is_file():
        svg_src = item.svg_path
    elif item.image_path.is_file() and item.image_path.suffix.lower() == ".svg":
        svg_src = item.image_path

    extra_media: list[tuple[str, bytes, str]] = []
    raster_img: Path | None = None

    if svg_src is not None:
        compiled: CompiledSvgDrawing = compile_svg_to_pptx_group(
            svg_src,
            box_x=365_000,
            box_y=1_040_000,
            box_w=11_462_000,
            box_h=4_940_000,
            start_shape_id=20,
            rel_id_prefix="rIdSvgImg",
            group_name="EditableVectorFigure",
        )
        figure_xml = compiled.group_xml
        extra_media = compiled.embedded_images
        sub_text = (
            f"{item.subtitle}   ·   Editable native PowerPoint vector ({compiled.vector_shape_count} shapes, {compiled.editable_text_count} text boxes — Ungroup to edit)"
        )
    else:
        img_x, img_y, img_w, img_h = _fit_image_box(
            item.image_path,
            box_x=365_000,
            box_y=1_060_000,
            box_w=11_462_000,
            box_h=4_900_000,
        )
        figure_xml = _picture_xml(6, "FigureImage", img_rel_id, img_x, img_y, img_w, img_h)
        raster_img = item.image_path
        sub_text = item.subtitle

    shapes = [
        _rect_xml(2, "TopAccentBar", 0, 0, SLIDE_W_EMU, 82_000, "14664B"),
        _textbox_xml(
            3,
            "SlideTitle",
            365_000,
            165_000,
            11_462_000,
            460_000,
            [(item.title, 22.0, True, "0F172A", "l")],
            species_name=species_name,
        ),
        _textbox_xml(
            4,
            "SlideSubtitle",
            365_000,
            615_000,
            11_462_000,
            290_000,
            [(sub_text, 11.0, False, "64748B", "l")],
            species_name=species_name,
        ),
        _rect_xml(5, "HeaderDivider", 365_000, 945_000, 11_462_000, 14_000, "E2E8F0"),
        figure_xml,
        _textbox_xml(
            7,
            "CaptionBox",
            365_000,
            6_040_000,
            11_462_000,
            620_000,
            [(item.caption, 11.5, False, "334155", "l")],
            species_name=species_name,
            fill_hex="F8FAFC",
            border_hex="E2E8F0",
        ),
    ]
    return _wrap_slide_xml("".join(shapes)), raster_img, extra_media


def _build_cover_slide_xml(
    project: ProjectMetadata,
    kpi_cards: list[tuple[str, str]],
) -> str:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    shapes = [
        _rect_xml(2, "CoverAccentLeft", 0, 0, 220_000, SLIDE_H_EMU, "14664B"),
        _textbox_xml(
            3,
            "CoverBadge",
            680_000,
            880_000,
            4_200_000,
            340_000,
            [(f"GeneKin v{__version__} · Publication Figure Deck", 12.5, True, "14664B", "l")],
        ),
        _textbox_xml(
            4,
            "CoverTitle",
            680_000,
            1_380_000,
            10_800_000,
            1_280_000,
            [
                (
                    f"{project.species_name} {project.family_name} Gene Family",
                    36.0,
                    True,
                    "0F172A",
                    "l",
                ),
                (
                    "Genome-Wide Identification, Evolutionary & Regulatory Atlas",
                    22.0,
                    False,
                    "475569",
                    "l",
                ),
            ],
            species_name=project.species_name,
        ),
        _rect_xml(5, "CoverRule", 680_000, 2_900_000, 2_200_000, 42_000, "14664B"),
        _textbox_xml(
            6,
            "CoverMeta",
            680_000,
            3_120_000,
            10_500_000,
            420_000,
            [
                (
                    f"Project: {project.name}   |   Pfam: {', '.join(project.pfam_ids) or 'Custom HMM'}   |   Generated: {now_str}",
                    13.0,
                    False,
                    "64748B",
                    "l",
                )
            ],
            species_name=project.species_name,
        ),
    ]

    # 底部 4 个关键指标卡（原生可编辑卡片）
    card_w = 2_520_000
    card_gap = 240_000
    base_x = 680_000
    base_y = 4_250_000
    for idx, (label, val) in enumerate(kpi_cards[:4]):
        cx = base_x + idx * (card_w + card_gap)
        shapes.append(
            _textbox_xml(
                10 + idx,
                f"KpiCard_{idx + 1}",
                cx,
                base_y,
                card_w,
                1_500_000,
                [
                    (label, 12.0, False, "64748B", "ctr"),
                    (val, 21.0, True, "14664B", "ctr"),
                ],
                fill_hex="F8FAFC",
                border_hex="CBD5E1",
            )
        )
    return _wrap_slide_xml("".join(shapes))


def _write_pptx_package(
    out_path: Path,
    slides: list[tuple[str, Path | None, list[tuple[str, bytes, str]]]],
) -> Path:
    """将全部幻灯片 XML、原生矢量元素与可选媒体打包为合法 OOXML .pptx ZIP 文件。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    n_slides = len(slides)

    slide_overrides = "".join(
        f'<Override PartName="/ppt/slides/slide{i}.xml" '
        f'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
        for i in range(1, n_slides + 1)
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        '<Default Extension="jpeg" ContentType="image/jpeg"/>'
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>'
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
        '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
        f"{slide_overrides}"
        "</Types>"
    )

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
        "</Relationships>"
    )

    sld_id_list = "".join(
        f'<p:sldId id="{255 + i}" r:id="rId{i + 2}"/>' for i in range(1, n_slides + 1)
    )
    presentation_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        f"<p:sldIdLst>{sld_id_list}</p:sldIdLst>"
        f'<p:sldSz cx="{SLIDE_W_EMU}" cy="{SLIDE_H_EMU}"/>'
        '<p:notesSz cx="6858000" cy="9144000"/>'
        "</p:presentation>"
    )

    pres_rels_items = [
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>',
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="theme/theme1.xml"/>',
    ]
    for i in range(1, n_slides + 1):
        pres_rels_items.append(
            f'<Relationship Id="rId{i + 2}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>'
        )
    presentation_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(pres_rels_items)
        + "</Relationships>"
    )

    slide_master_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        "</p:spTree></p:cSld>"
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
        'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
        "</p:sldMaster>"
    )
    slide_master_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
        "</Relationships>"
    )

    slide_layout_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="blank" preserve="1">'
        '<p:cSld name="Blank"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        "</p:spTree></p:cSld>"
        '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>'
        "</p:sldLayout>"
    )
    slide_layout_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
        "</Relationships>"
    )

    theme_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="GeneKin Academic">'
        "<a:themeElements>"
        '<a:clrScheme name="GeneKin">'
        '<a:dk1><a:srgbClr val="0F172A"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>'
        '<a:dk2><a:srgbClr val="334155"/></a:dk2><a:lt2><a:srgbClr val="F8FAFC"/></a:lt2>'
        '<a:accent1><a:srgbClr val="14664B"/></a:accent1><a:accent2><a:srgbClr val="0072B2"/></a:accent2>'
        '<a:accent3><a:srgbClr val="D62728"/></a:accent3><a:accent4><a:srgbClr val="E69F00"/></a:accent4>'
        '<a:accent5><a:srgbClr val="009E73"/></a:accent5><a:accent6><a:srgbClr val="CC79A7"/></a:accent6>'
        '<a:hlink><a:srgbClr val="0066CC"/></a:hlink><a:folHlink><a:srgbClr val="5C2E7A"/></a:folHlink>'
        "</a:clrScheme>"
        '<a:fontScheme name="GeneKinFonts">'
        '<a:majorFont><a:latin typeface="Arial"/><a:ea typeface="思源黑体 VF"/><a:cs typeface="Arial"/></a:majorFont>'
        '<a:minorFont><a:latin typeface="Arial"/><a:ea typeface="思源黑体 VF"/><a:cs typeface="Arial"/></a:minorFont>'
        "</a:fontScheme>"
        '<a:fmtScheme name="GeneKinFmt">'
        '<a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>'
        '<a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
        "<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>"
        '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst>'
        "</a:fmtScheme>"
        "</a:themeElements>"
        "</a:theme>"
    )

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("ppt/presentation.xml", presentation_xml)
        zf.writestr("ppt/_rels/presentation.xml.rels", presentation_rels)
        zf.writestr("ppt/slideMasters/slideMaster1.xml", slide_master_xml)
        zf.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", slide_master_rels)
        zf.writestr("ppt/slideLayouts/slideLayout1.xml", slide_layout_xml)
        zf.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", slide_layout_rels)
        zf.writestr("ppt/theme/theme1.xml", theme_xml)

        for idx, (slide_xml, img_path, extra_media) in enumerate(slides, start=1):
            zf.writestr(f"ppt/slides/slide{idx}.xml", slide_xml)
            rels = [
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
            ]
            if img_path is not None and img_path.is_file():
                media_name = f"image{idx}.png"
                zf.write(img_path, f"ppt/media/{media_name}")
                rels.append(
                    f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/{media_name}"/>'
                )
            for m_i, (rid, raw_bytes, ext) in enumerate(extra_media, start=1):
                media_name = f"svg_s{idx}_img{m_i}.{ext}"
                zf.writestr(f"ppt/media/{media_name}", raw_bytes)
                rels.append(
                    f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/{media_name}"/>'
                )
            slide_rels = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + "".join(rels)
                + "</Relationships>"
            )
            zf.writestr(f"ppt/slides/_rels/slide{idx}.xml.rels", slide_rels)

    return out_path


def export_figure_to_pptx(
    image_path: Path,
    out_path: Path,
    *,
    title: str,
    subtitle: str,
    caption: str,
    species_name: str = "",
    svg_path: Path | None = None,
) -> Path:
    """将单张出版图导出为原生可编辑 16:9 PowerPoint (.pptx) 幻灯片（传入 SVG 时全元素转为可编辑矢量形状与活文本框）。"""
    item = SlideFigureItem(
        title=title,
        subtitle=subtitle,
        image_path=image_path,
        caption=caption,
        svg_path=svg_path,
    )
    slide_xml, raster_img, extra_media = _build_figure_slide_xml(item, species_name=species_name, img_rel_id="rId2")
    return _write_pptx_package(out_path, [(slide_xml, raster_img, extra_media)])


def export_project_figures_deck_pptx(
    project: ProjectMetadata,
    steps: dict[StepId, StepRunRecord],
    figure_items: list[SlideFigureItem],
    out_path: Path,
) -> Path:
    """将整个基因家族项目的封面与全部已完成出版图一键打包为多页原生可编辑矢量 .pptx 汇报演示文稿。"""
    m2 = steps[StepId.M2_IDENTIFY].summary if StepId.M2_IDENTIFY in steps else {}
    m6 = steps[StepId.M6_SYNTENY].summary if StepId.M6_SYNTENY in steps else {}
    m7 = steps[StepId.M7_SELECTION].summary if StepId.M7_SELECTION in steps else {}
    m8 = steps[StepId.M8_PROMOTER].summary if StepId.M8_PROMOTER in steps else {}

    dom_raw = str(m6.get("dominant_duplication_mode", "—"))
    dom_display = "WGD / Seg" if dom_raw == "WGD_Segmental" else dom_raw.replace("_", "/")
    gc_val = m8.get("gc_content_pct") if m8.get("promoter_available") else None
    kpis = [
        ("Confirmed Members", str(m2.get("confirmed_count", "—"))),
        ("Dominant Duplication", dom_display),
        ("Median Ka/Ks", str(m7.get("kaks_median", "—"))),
        ("Promoter GC%", f"{gc_val}%" if gc_val is not None else "N/A"),
    ]
    slides: list[tuple[str, Path | None, list[tuple[str, bytes, str]]]] = [
        (_build_cover_slide_xml(project, kpis), None, []),
    ]
    for item in figure_items:
        has_src = (item.svg_path is not None and item.svg_path.is_file()) or item.image_path.is_file()
        if has_src:
            slide_xml, raster_img, extra_media = _build_figure_slide_xml(
                item, species_name=project.species_name, img_rel_id="rId2"
            )
            slides.append((slide_xml, raster_img, extra_media))
    return _write_pptx_package(out_path, slides)
