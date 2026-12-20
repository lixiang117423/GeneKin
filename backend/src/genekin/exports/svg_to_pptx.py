"""零外部依赖 Matplotlib SVG → 原生可编辑 PowerPoint DrawingML (<p:sp> + 活文本框) 编译器。

将任意 GeneKin 矢量 SVG（`svg.fonttype = "none"`）直接编译为 PowerPoint 原生可编辑矢量对象：
- 每条路径/柱形/扇区/共线性弧线/散点标记 → 原生 `<p:sp>` (`<a:custGeom>`)，可自由选中改色、改粗细、移动或删除；
- 每个坐标轴标题/刻度/基因名/图例标签 → 原生 `<p:sp txBox="1">` 活文本框（Arial + 思源黑体 VF + 拉丁斜体 Times New Roman），支持双击直接改字与调字号；
- 整体封装为单一 `<p:grpSp>` 分组，用户既可整体缩放排版，也可右键“取消组合”逐元素精修，无需 Adobe Illustrator。
"""

from __future__ import annotations

import base64
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

EMU_PER_PT = 12_700.0
_XLINK_HREF = "{http://www.w3.org/1999/xlink}href"

_NAMED_COLORS: dict[str, str] = {
    "black": "000000",
    "white": "FFFFFF",
    "red": "FF0000",
    "green": "008000",
    "blue": "0000FF",
    "gray": "808080",
    "grey": "808080",
    "orange": "FFA500",
    "yellow": "FFFF00",
    "purple": "800080",
    "cyan": "00FFFF",
    "magenta": "FF00FF",
    "silver": "C0C0C0",
    "navy": "000080",
    "teal": "008080",
}

_PATH_TOKEN_RE = re.compile(r"[MmLlHhVvCcQqSsTtZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


@dataclass(slots=True)
class CompiledSvgDrawing:
    """SVG 编译产物：原生 DrawingML XML 片段、内嵌辅助位图列表（如有 imshow）与元素统计。"""

    group_xml: str
    embedded_images: list[tuple[str, bytes, str]]  # [(rel_id, png_bytes, ext)]
    vector_shape_count: int
    editable_text_count: int
    next_shape_id: int


def _xml_esc(text: str) -> str:
    return escape(text, {'"': "&quot;", "'": "&apos;"})


def _parse_style(el: ET.Element, inherited: dict[str, str]) -> dict[str, str]:
    style = dict(inherited)
    for k in (
        "fill",
        "fill-opacity",
        "stroke",
        "stroke-width",
        "stroke-opacity",
        "stroke-dasharray",
        "stroke-linecap",
        "stroke-linejoin",
        "opacity",
        "font-size",
        "font-weight",
        "font-style",
        "font-family",
        "text-anchor",
    ):
        v = el.attrib.get(k)
        if v is not None:
            style[k] = v.strip()
    raw_style = el.attrib.get("style", "")
    if raw_style:
        for item in raw_style.split(";"):
            if ":" in item:
                k, v = item.split(":", 1)
                style[k.strip().lower()] = v.strip()
    return style


def _parse_color(raw: str | None) -> str | None:
    if not raw:
        return None
    val = raw.strip().lower()
    if val in ("none", "transparent") or val.startswith("url("):
        return None
    if val.startswith("#"):
        hex_part = val[1:]
        if len(hex_part) == 3:
            return "".join(ch * 2 for ch in hex_part).upper()
        if len(hex_part) == 6:
            return hex_part.upper()
        if len(hex_part) == 8:
            return hex_part[:6].upper()
    if val.startswith("rgb(") and val.endswith(")"):
        nums = [int(round(float(x.strip()))) for x in val[4:-1].split(",")[:3]]
        return "".join(f"{max(0, min(255, n)):02X}" for n in nums)
    return _NAMED_COLORS.get(val)


def _parse_float(raw: str | None, default: float = 0.0) -> float:
    if not raw:
        return default
    m = re.match(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", raw.strip())
    return float(m.group(0)) if m else default


def _mat_mul(a: tuple[float, ...], b: tuple[float, ...]) -> tuple[float, ...]:
    """2D 仿射矩阵乘法 (a, b, c, d, e, f) 表示 [a c e; b d f; 0 0 1]。"""
    return (
        a[0] * b[0] + a[2] * b[1],
        a[1] * b[0] + a[3] * b[1],
        a[0] * b[2] + a[2] * b[3],
        a[1] * b[2] + a[3] * b[3],
        a[0] * b[4] + a[2] * b[5] + a[4],
        a[1] * b[4] + a[3] * b[5] + a[5],
    )


def _apply_mat(m: tuple[float, ...], x: float, y: float) -> tuple[float, float]:
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def _parse_transform(tf_str: str | None) -> tuple[float, ...]:
    mat = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    if not tf_str:
        return mat
    for fn, args_s in re.findall(r"([a-zA-Z]+)\s*\(([^)]*)\)", tf_str):
        vals = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", args_s)]
        fn_l = fn.lower()
        cur = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        if fn_l == "translate" and vals:
            tx = vals[0]
            ty = vals[1] if len(vals) > 1 else 0.0
            cur = (1.0, 0.0, 0.0, 1.0, tx, ty)
        elif fn_l == "scale" and vals:
            sx = vals[0]
            sy = vals[1] if len(vals) > 1 else sx
            cur = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif fn_l == "rotate" and vals:
            rad = math.radians(vals[0])
            c, s = math.cos(rad), math.sin(rad)
            if len(vals) >= 3:
                cx, cy = vals[1], vals[2]
                cur = _mat_mul(_mat_mul((1.0, 0.0, 0.0, 1.0, cx, cy), (c, s, -s, c, 0.0, 0.0)), (1.0, 0.0, 0.0, 1.0, -cx, -cy))
            else:
                cur = (c, s, -s, c, 0.0, 0.0)
        elif fn_l == "matrix" and len(vals) >= 6:
            cur = (vals[0], vals[1], vals[2], vals[3], vals[4], vals[5])
        mat = _mat_mul(mat, cur)
    return mat


def _parse_svg_path_d(d: str) -> list[tuple[str, list[tuple[float, float]]]]:
    """将 SVG path `d` 字符串解析为绝对坐标命令列表 [('M'|'L'|'C'|'Q'|'Z', [(x,y), ...])]。"""
    tokens = _PATH_TOKEN_RE.findall(d)
    cmds: list[tuple[str, list[tuple[float, float]]]] = []
    idx = 0
    n = len(tokens)
    cx = cy = 0.0
    sx = sy = 0.0
    prev_cmd = ""
    last_ctrl: tuple[float, float] | None = None

    def _next_f() -> float:
        nonlocal idx
        val = float(tokens[idx])
        idx += 1
        return val

    while idx < n:
        tok = tokens[idx]
        if tok.isalpha():
            cmd = tok
            idx += 1
        else:
            cmd = "L" if prev_cmd == "M" else ("l" if prev_cmd == "m" else prev_cmd)
        if not cmd:
            break

        if cmd in ("M", "m"):
            x, y = _next_f(), _next_f()
            if cmd == "m":
                x += cx
                y += cy
            cx, cy = x, y
            sx, sy = x, y
            cmds.append(("M", [(cx, cy)]))
            last_ctrl = None
        elif cmd in ("L", "l"):
            x, y = _next_f(), _next_f()
            if cmd == "l":
                x += cx
                y += cy
            cx, cy = x, y
            cmds.append(("L", [(cx, cy)]))
            last_ctrl = None
        elif cmd in ("H", "h"):
            x = _next_f()
            if cmd == "h":
                x += cx
            cx = x
            cmds.append(("L", [(cx, cy)]))
            last_ctrl = None
        elif cmd in ("V", "v"):
            y = _next_f()
            if cmd == "v":
                y += cy
            cy = y
            cmds.append(("L", [(cx, cy)]))
            last_ctrl = None
        elif cmd in ("C", "c"):
            x1, y1 = _next_f(), _next_f()
            x2, y2 = _next_f(), _next_f()
            x, y = _next_f(), _next_f()
            if cmd == "c":
                x1 += cx
                y1 += cy
                x2 += cx
                y2 += cy
                x += cx
                y += cy
            cmds.append(("C", [(x1, y1), (x2, y2), (x, y)]))
            last_ctrl = (x2, y2)
            cx, cy = x, y
        elif cmd in ("S", "s"):
            x2, y2 = _next_f(), _next_f()
            x, y = _next_f(), _next_f()
            if cmd == "s":
                x2 += cx
                y2 += cy
                x += cx
                y += cy
            if last_ctrl and prev_cmd in ("C", "c", "S", "s"):
                x1 = 2 * cx - last_ctrl[0]
                y1 = 2 * cy - last_ctrl[1]
            else:
                x1, y1 = cx, cy
            cmds.append(("C", [(x1, y1), (x2, y2), (x, y)]))
            last_ctrl = (x2, y2)
            cx, cy = x, y
        elif cmd in ("Q", "q"):
            x1, y1 = _next_f(), _next_f()
            x, y = _next_f(), _next_f()
            if cmd == "q":
                x1 += cx
                y1 += cy
                x += cx
                y += cy
            cmds.append(("Q", [(x1, y1), (x, y)]))
            last_ctrl = (x1, y1)
            cx, cy = x, y
        elif cmd in ("T", "t"):
            x, y = _next_f(), _next_f()
            if cmd == "t":
                x += cx
                y += cy
            if last_ctrl and prev_cmd in ("Q", "q", "T", "t"):
                x1 = 2 * cx - last_ctrl[0]
                y1 = 2 * cy - last_ctrl[1]
            else:
                x1, y1 = cx, cy
            cmds.append(("Q", [(x1, y1), (x, y)]))
            last_ctrl = (x1, y1)
            cx, cy = x, y
        elif cmd in ("Z", "z"):
            cmds.append(("Z", []))
            cx, cy = sx, sy
            last_ctrl = None
        else:
            break
        prev_cmd = cmd
    return cmds


def _alpha_tag(opacity: float) -> str:
    clamped = max(0.0, min(1.0, opacity))
    if clamped >= 0.995:
        return ""
    return f'<a:alpha val="{int(round(clamped * 100_000))}"/>'


def _dash_xml(dasharray: str | None) -> str:
    if not dasharray or dasharray.strip().lower() in ("none", "0"):
        return ""
    nums = [float(x) for x in re.findall(r"[\d.]+", dasharray)]
    if not nums:
        return ""
    if nums[0] <= 1.6:
        return '<a:prstDash val="sysDot"/>'
    if len(nums) >= 4:
        return '<a:prstDash val="dashDot"/>'
    return '<a:prstDash val="dash"/>'


def _build_freeform_sp_xml(
    shape_id: int,
    name: str,
    cmds: list[tuple[str, list[tuple[float, float]]]],
    mat: tuple[float, ...],
    *,
    min_x: float,
    min_y: float,
    scale: float,
    off_x: float,
    off_y: float,
    style: dict[str, str],
    clip_rect: tuple[float, float, float, float] | None = None,
) -> str | None:
    """将一条 SVG 路径编译为 PowerPoint 原生可编辑 <p:sp> (<a:custGeom>)。"""
    fill_hex = _parse_color(style.get("fill"))
    stroke_hex = _parse_color(style.get("stroke"))
    if fill_hex is None and stroke_hex is None:
        return None

    base_op = _parse_float(style.get("opacity"), 1.0)
    fill_op = base_op * _parse_float(style.get("fill-opacity"), 1.0)
    stroke_op = base_op * _parse_float(style.get("stroke-opacity"), 1.0)
    if fill_op <= 0.005:
        fill_hex = None
    if stroke_op <= 0.005:
        stroke_hex = None
    if fill_hex is None and stroke_hex is None:
        return None

    # 变换全部点到 SVG 根坐标系，并检查是否完全位于 clipRect 外
    svg_cmds: list[tuple[str, list[tuple[float, float]]]] = []
    all_svg_pts: list[tuple[float, float]] = []
    for op, pts in cmds:
        tpts = [_apply_mat(mat, x, y) for x, y in pts]
        svg_cmds.append((op, tpts))
        all_svg_pts.extend(tpts)
    if not all_svg_pts:
        return None

    if clip_rect is not None:
        cx0, cy0, cx1, cy1 = clip_rect
        px_min = min(p[0] for p in all_svg_pts)
        px_max = max(p[0] for p in all_svg_pts)
        py_min = min(p[1] for p in all_svg_pts)
        py_max = max(p[1] for p in all_svg_pts)
        if px_max < cx0 - 0.5 or px_min > cx1 + 0.5 or py_max < cy0 - 0.5 or py_min > cy1 + 0.5:
            return None

    # 映射到幻灯片 EMU 坐标
    emu_cmds: list[tuple[str, list[tuple[int, int]]]] = []
    all_emu: list[tuple[int, int]] = []
    for op, pts in svg_cmds:
        epts = [
            (int(round(off_x + (x - min_x) * scale)), int(round(off_y + (y - min_y) * scale)))
            for x, y in pts
        ]
        emu_cmds.append((op, epts))
        all_emu.extend(epts)

    x0 = min(p[0] for p in all_emu)
    y0 = min(p[1] for p in all_emu)
    x1 = max(p[0] for p in all_emu)
    y1 = max(p[1] for p in all_emu)
    cx = max(1, x1 - x0)
    cy = max(1, y1 - y0)

    # 生成 custGeom 路径命令
    path_parts: list[str] = []
    for op, pts in emu_cmds:
        if op == "M" and pts:
            path_parts.append(f'<a:moveTo><a:pt x="{pts[0][0] - x0}" y="{pts[0][1] - y0}"/></a:moveTo>')
        elif op == "L" and pts:
            path_parts.append(f'<a:lnTo><a:pt x="{pts[0][0] - x0}" y="{pts[0][1] - y0}"/></a:lnTo>')
        elif op == "C" and len(pts) == 3:
            p1, p2, p3 = pts
            path_parts.append(
                f'<a:cubicBezTo>'
                f'<a:pt x="{p1[0] - x0}" y="{p1[1] - y0}"/>'
                f'<a:pt x="{p2[0] - x0}" y="{p2[1] - y0}"/>'
                f'<a:pt x="{p3[0] - x0}" y="{p3[1] - y0}"/>'
                f"</a:cubicBezTo>"
            )
        elif op == "Q" and len(pts) == 2:
            p1, p2 = pts
            path_parts.append(
                f'<a:quadBezTo>'
                f'<a:pt x="{p1[0] - x0}" y="{p1[1] - y0}"/>'
                f'<a:pt x="{p2[0] - x0}" y="{p2[1] - y0}"/>'
                f"</a:quadBezTo>"
            )
        elif op == "Z":
            path_parts.append("<a:close/>")

    if not path_parts:
        return None

    fill_xml = (
        f'<a:solidFill><a:srgbClr val="{fill_hex}">{_alpha_tag(fill_op)}</a:srgbClr></a:solidFill>'
        if fill_hex is not None
        else "<a:noFill/>"
    )
    if stroke_hex is not None:
        sw_svg = _parse_float(style.get("stroke-width"), 0.8)
        sw_emu = max(3175, int(round(sw_svg * scale)))  # 至少 0.25 pt
        cap_raw = style.get("stroke-linecap", "").lower()
        cap_attr = ' cap="rnd"' if cap_raw == "round" else (' cap="sq"' if cap_raw == "square" else "")
        dash = _dash_xml(style.get("stroke-dasharray"))
        ln_xml = (
            f'<a:ln w="{sw_emu}"{cap_attr}>'
            f'<a:solidFill><a:srgbClr val="{stroke_hex}">{_alpha_tag(stroke_op)}</a:srgbClr></a:solidFill>'
            f"{dash}<a:round/></a:ln>"
        )
    else:
        ln_xml = "<a:ln><a:noFill/></a:ln>"

    return (
        "<p:sp>"
        "<p:nvSpPr>"
        f'<p:cNvPr id="{shape_id}" name="{_xml_esc(name)}"/>'
        "<p:cNvSpPr/><p:nvPr/>"
        "</p:nvSpPr>"
        "<p:spPr>"
        f'<a:xfrm><a:off x="{x0}" y="{y0}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        f'<a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/><a:rect l="l" t="t" r="r" b="b"/>'
        f'<a:pathLst><a:path w="{cx}" h="{cy}">{"".join(path_parts)}</a:path></a:pathLst></a:custGeom>'
        f"{fill_xml}{ln_xml}"
        "</p:spPr>"
        "</p:sp>"
    )


def _build_editable_text_sp_xml(
    shape_id: int,
    name: str,
    text: str,
    el: ET.Element,
    parent_mat: tuple[float, ...],
    *,
    min_x: float,
    min_y: float,
    scale: float,
    off_x: float,
    off_y: float,
    style: dict[str, str],
) -> str | None:
    """将 SVG <text> 精确编译为原生可编辑 PowerPoint 活文本框（含精确旋转中心与学术字体规范）。"""
    clean_txt = text.replace("\n", " ").strip()
    if not clean_txt:
        return None

    x = _parse_float(el.attrib.get("x"), 0.0)
    y = _parse_float(el.attrib.get("y"), 0.0)
    local_mat = _parse_transform(el.attrib.get("transform"))
    mat = _mat_mul(parent_mat, local_mat)

    # 提取旋转角度（顺时针，单位度）与锚点在 SVG 根坐标中的位置
    ax_svg, ay_svg = _apply_mat(mat, x, y)
    # 局部基向量 (1, 0) 经线性部分变换后的方向角即为文本旋转角
    rot_deg = math.degrees(math.atan2(mat[1], mat[0]))
    vec_scale = math.hypot(mat[0], mat[1]) or 1.0

    ax_emu = off_x + (ax_svg - min_x) * scale
    ay_emu = off_y + (ay_svg - min_y) * scale

    fs_svg = _parse_float(style.get("font-size"), 8.0) * vec_scale
    fs_emu = fs_svg * scale
    fs_pt = max(4.0, fs_emu / EMU_PER_PT)
    sz_hundredths = int(round(fs_pt * 100))

    fw = style.get("font-weight", "").lower()
    is_bold = fw in ("bold", "700", "800", "900", "600") or (_parse_float(fw, 400.0) >= 600.0)
    is_italic = style.get("font-style", "").lower() in ("italic", "oblique")
    fill_hex = _parse_color(style.get("fill")) or "0F172A"
    op = _parse_float(style.get("opacity"), 1.0) * _parse_float(style.get("fill-opacity"), 1.0)

    anchor = style.get("text-anchor", "start").lower()
    algn = "ctr" if anchor == "middle" else ("r" if anchor == "end" else "l")

    # 估算足够宽的文本框宽度并关闭自动换行 (wrap="none")，彻底杜绝 PPT 自动折行
    est_chars = sum(1.15 if ord(ch) > 127 else 0.64 for ch in clean_txt)
    bw = max(int(round(fs_emu * 1.4)), int(round(est_chars * fs_emu + fs_emu * 0.45)))
    bh = max(1, int(round(fs_emu * 1.28)))

    # 未旋转状态下，从 SVG 基线锚点 (ax, ay) 到文本框中心的偏移量
    dx = (bw * 0.5) if anchor == "start" else ((-bw * 0.5) if anchor == "end" else 0.0)
    dy = -0.34 * fs_emu

    # 绕锚点旋转该偏移量，使 PPT 绕中心旋转后基线锚点严格落回 (ax_emu, ay_emu)
    rad = math.radians(rot_deg)
    cx_rot = ax_emu + dx * math.cos(rad) - dy * math.sin(rad)
    cy_rot = ay_emu + dx * math.sin(rad) + dy * math.cos(rad)
    box_x = int(round(cx_rot - bw * 0.5))
    box_y = int(round(cy_rot - bh * 0.5))

    rot_ooxml = int(round((rot_deg % 360.0) * 60_000))
    rot_attr = f' rot="{rot_ooxml}"' if rot_ooxml != 0 else ""
    b_attr = ' b="1"' if is_bold else ""
    i_attr = ' i="1"' if is_italic else ""
    latin_font = "Times New Roman" if is_italic else "Arial"

    return (
        "<p:sp>"
        "<p:nvSpPr>"
        f'<p:cNvPr id="{shape_id}" name="{_xml_esc(name)}"/>'
        '<p:cNvSpPr txBox="1"/>'
        "<p:nvPr/>"
        "</p:nvSpPr>"
        "<p:spPr>"
        f'<a:xfrm{rot_attr}><a:off x="{box_x}" y="{box_y}"/><a:ext cx="{bw}" cy="{bh}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        "<a:noFill/><a:ln><a:noFill/></a:ln>"
        "</p:spPr>"
        "<p:txBody>"
        '<a:bodyPr wrap="none" lIns="0" tIns="0" rIns="0" bIns="0" anchor="ctr"/>'
        "<a:lstStyle/>"
        f'<a:p><a:pPr algn="{algn}"/>'
        f'<a:r><a:rPr lang="en-US" sz="{sz_hundredths}"{b_attr}{i_attr} dirty="0">'
        f'<a:solidFill><a:srgbClr val="{fill_hex}">{_alpha_tag(op)}</a:srgbClr></a:solidFill>'
        f'<a:latin typeface="{latin_font}"/><a:ea typeface="思源黑体 VF"/>'
        f"</a:rPr><a:t>{_xml_esc(clean_txt)}</a:t></a:r>"
        "</a:p>"
        "</p:txBody>"
        "</p:sp>"
    )


def compile_svg_to_pptx_group(
    svg_path: Path,
    *,
    box_x: int,
    box_y: int,
    box_w: int,
    box_h: int,
    start_shape_id: int = 20,
    rel_id_prefix: str = "rIdSvgImg",
    group_name: str = "EditableVectorFigure",
) -> CompiledSvgDrawing:
    """将 Matplotlib SVG 编译为可放入 PPT 幻灯片 <p:spTree> 的原生可编辑 <p:grpSp> XML。"""
    root = ET.parse(svg_path).getroot()

    vb_raw = root.attrib.get("viewBox", "")
    vb_nums = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)", vb_raw)]
    if len(vb_nums) == 4:
        min_x, min_y, vb_w, vb_h = vb_nums
    else:
        min_x, min_y = 0.0, 0.0
        vb_w = _parse_float(root.attrib.get("width"), 500.0)
        vb_h = _parse_float(root.attrib.get("height"), 360.0)
    vb_w = max(1.0, vb_w)
    vb_h = max(1.0, vb_h)

    scale = min(box_w / vb_w, box_h / vb_h)
    draw_w = int(round(vb_w * scale))
    draw_h = int(round(vb_h * scale))
    off_x = float(box_x + (box_w - draw_w) // 2)
    off_y = float(box_y + (box_h - draw_h) // 2)

    # 1. 收集所有 <defs> 内的可复用图元（如散点 marker <path id="...">）和 <clipPath> 矩形
    defs_by_id: dict[str, ET.Element] = {}
    clip_rects: dict[str, tuple[float, float, float, float]] = {}
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        el_id = el.attrib.get("id")
        if el_id:
            defs_by_id[el_id] = el
        if tag == "clipPath" and el_id:
            for ch in el:
                if ch.tag.split("}")[-1] == "rect":
                    rx = _parse_float(ch.attrib.get("x"), 0.0)
                    ry = _parse_float(ch.attrib.get("y"), 0.0)
                    rw = _parse_float(ch.attrib.get("width"), vb_w)
                    rh = _parse_float(ch.attrib.get("height"), vb_h)
                    clip_rects[el_id] = (rx, ry, rx + rw, ry + rh)
                    break

    shapes_xml: list[str] = []
    embedded_images: list[tuple[str, bytes, str]] = []
    shape_id = start_shape_id
    n_vec = 0
    n_txt = 0
    img_idx = 0

    def _is_full_canvas_white_bg(cmds: list[tuple[str, list[tuple[float, float]]]], style: dict[str, str]) -> bool:
        if _parse_color(style.get("fill")) != "FFFFFF" or _parse_color(style.get("stroke")) is not None:
            return False
        pts = [p for _, pl in cmds for p in pl]
        if len(pts) < 4:
            return False
        w_span = max(p[0] for p in pts) - min(p[0] for p in pts)
        h_span = max(p[1] for p in pts) - min(p[1] for p in pts)
        return w_span >= vb_w * 0.98 and h_span >= vb_h * 0.98

    def _walk(
        node: ET.Element,
        parent_mat: tuple[float, ...],
        parent_style: dict[str, str],
        active_clip: tuple[float, float, float, float] | None,
    ) -> None:
        nonlocal shape_id, n_vec, n_txt, img_idx
        tag = node.tag.split("}")[-1]
        if tag in ("defs", "metadata", "style", "clipPath", "title", "desc"):
            return

        cur_style = _parse_style(node, parent_style)
        cur_mat = _mat_mul(parent_mat, _parse_transform(node.attrib.get("transform")))

        cp_attr = node.attrib.get("clip-path", "")
        cur_clip = active_clip
        m_cp = re.search(r"url\(#([^)]+)\)", cp_attr)
        if m_cp and m_cp.group(1) in clip_rects:
            cur_clip = clip_rects[m_cp.group(1)]

        if tag == "path":
            d = node.attrib.get("d", "")
            if d:
                cmds = _parse_svg_path_d(d)
                if cmds and not _is_full_canvas_white_bg(cmds, cur_style):
                    sp = _build_freeform_sp_xml(
                        shape_id,
                        f"VectorShape_{n_vec + 1}",
                        cmds,
                        cur_mat,
                        min_x=min_x,
                        min_y=min_y,
                        scale=scale,
                        off_x=off_x,
                        off_y=off_y,
                        style=cur_style,
                        clip_rect=cur_clip,
                    )
                    if sp:
                        shapes_xml.append(sp)
                        shape_id += 1
                        n_vec += 1
            return

        if tag == "rect":
            rx = _parse_float(node.attrib.get("x"), 0.0)
            ry = _parse_float(node.attrib.get("y"), 0.0)
            rw = _parse_float(node.attrib.get("width"), 0.0)
            rh = _parse_float(node.attrib.get("height"), 0.0)
            if rw > 0 and rh > 0:
                cmds = [("M", [(rx, ry)]), ("L", [(rx + rw, ry)]), ("L", [(rx + rw, ry + rh)]), ("L", [(rx, ry + rh)]), ("Z", [])]
                if not _is_full_canvas_white_bg(cmds, cur_style):
                    sp = _build_freeform_sp_xml(
                        shape_id,
                        f"VectorRect_{n_vec + 1}",
                        cmds,
                        cur_mat,
                        min_x=min_x,
                        min_y=min_y,
                        scale=scale,
                        off_x=off_x,
                        off_y=off_y,
                        style=cur_style,
                        clip_rect=cur_clip,
                    )
                    if sp:
                        shapes_xml.append(sp)
                        shape_id += 1
                        n_vec += 1
            return

        if tag == "line":
            x1 = _parse_float(node.attrib.get("x1"), 0.0)
            y1 = _parse_float(node.attrib.get("y1"), 0.0)
            x2 = _parse_float(node.attrib.get("x2"), 0.0)
            y2 = _parse_float(node.attrib.get("y2"), 0.0)
            sp = _build_freeform_sp_xml(
                shape_id,
                f"VectorLine_{n_vec + 1}",
                [("M", [(x1, y1)]), ("L", [(x2, y2)])],
                cur_mat,
                min_x=min_x,
                min_y=min_y,
                scale=scale,
                off_x=off_x,
                off_y=off_y,
                style=cur_style,
                clip_rect=cur_clip,
            )
            if sp:
                shapes_xml.append(sp)
                shape_id += 1
                n_vec += 1
            return

        if tag == "use":
            href = node.attrib.get(_XLINK_HREF) or node.attrib.get("href") or ""
            ref_id = href.lstrip("#")
            target = defs_by_id.get(ref_id)
            if target is not None and target.tag.split("}")[-1] == "path":
                ux = _parse_float(node.attrib.get("x"), 0.0)
                uy = _parse_float(node.attrib.get("y"), 0.0)
                use_mat = _mat_mul(cur_mat, (1.0, 0.0, 0.0, 1.0, ux, uy))
                # 合并引用对象默认样式与 <use> 覆盖样式
                merged_style = _parse_style(target, cur_style)
                merged_style.update(_parse_style(node, {}))
                d = target.attrib.get("d", "")
                if d:
                    cmds = _parse_svg_path_d(d)
                    sp = _build_freeform_sp_xml(
                        shape_id,
                        f"VectorMarker_{n_vec + 1}",
                        cmds,
                        use_mat,
                        min_x=min_x,
                        min_y=min_y,
                        scale=scale,
                        off_x=off_x,
                        off_y=off_y,
                        style=merged_style,
                        clip_rect=cur_clip,
                    )
                    if sp:
                        shapes_xml.append(sp)
                        shape_id += 1
                        n_vec += 1
            return

        if tag == "text":
            full_text = "".join(node.itertext())
            sp = _build_editable_text_sp_xml(
                shape_id,
                f"TextLabel_{n_txt + 1}",
                full_text,
                node,
                parent_mat,
                min_x=min_x,
                min_y=min_y,
                scale=scale,
                off_x=off_x,
                off_y=off_y,
                style=cur_style,
            )
            if sp:
                shapes_xml.append(sp)
                shape_id += 1
                n_txt += 1
            return

        if tag == "image":
            href = node.attrib.get(_XLINK_HREF) or node.attrib.get("href") or ""
            m_data = re.match(r"data:image/(png|jpeg|jpg);base64,(.+)", href.replace("\n", ""), flags=re.I)
            if m_data:
                ext = "png" if m_data.group(1).lower() == "png" else "jpeg"
                raw_bytes = base64.b64decode(m_data.group(2))
                ix = _parse_float(node.attrib.get("x"), 0.0)
                iy = _parse_float(node.attrib.get("y"), 0.0)
                iw = _parse_float(node.attrib.get("width"), 0.0)
                ih = _parse_float(node.attrib.get("height"), 0.0)
                p0 = _apply_mat(cur_mat, ix, iy)
                p1 = _apply_mat(cur_mat, ix + iw, iy + ih)
                ex0 = int(round(off_x + (min(p0[0], p1[0]) - min_x) * scale))
                ey0 = int(round(off_y + (min(p0[1], p1[1]) - min_y) * scale))
                ecx = max(1, int(round(abs(p1[0] - p0[0]) * scale)))
                ecy = max(1, int(round(abs(p1[1] - p0[1]) * scale)))
                img_idx += 1
                rid = f"{rel_id_prefix}{img_idx}"
                embedded_images.append((rid, raw_bytes, ext))
                shapes_xml.append(
                    "<p:pic>"
                    f'<p:nvPicPr><p:cNvPr id="{shape_id}" name="RasterLayer_{img_idx}"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
                    f'<p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                    f'<p:spPr><a:xfrm><a:off x="{ex0}" y="{ey0}"/><a:ext cx="{ecx}" cy="{ecy}"/></a:xfrm>'
                    '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                    "</p:pic>"
                )
                shape_id += 1
            return

        for child in node:
            _walk(child, cur_mat, cur_style, cur_clip)

    _walk(root, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), {}, None)

    gx = int(round(off_x))
    gy = int(round(off_y))
    grp_id = shape_id
    shape_id += 1
    group_xml = (
        "<p:grpSp>"
        "<p:nvGrpSpPr>"
        f'<p:cNvPr id="{grp_id}" name="{_xml_esc(group_name)}"/>'
        "<p:cNvGrpSpPr/><p:nvPr/>"
        "</p:nvGrpSpPr>"
        "<p:grpSpPr>"
        f'<a:xfrm><a:off x="{gx}" y="{gy}"/><a:ext cx="{draw_w}" cy="{draw_h}"/>'
        f'<a:chOff x="{gx}" y="{gy}"/><a:chExt cx="{draw_w}" cy="{draw_h}"/></a:xfrm>'
        "</p:grpSpPr>"
        + "".join(shapes_xml)
        + "</p:grpSp>"
    )
    return CompiledSvgDrawing(
        group_xml=group_xml,
        embedded_images=embedded_images,
        vector_shape_count=n_vec,
        editable_text_count=n_txt,
        next_shape_id=shape_id,
    )
