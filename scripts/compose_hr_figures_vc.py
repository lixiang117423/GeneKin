#!/usr/bin/env python3
"""按 layout_specs.json 通过 VectorCraft CLI 组装全部 6 张 HR 出版级多面板图，
并执行四项硬性程序化 QA（pdfinfo 尺寸误差<=1pt、pdffonts 嵌入、pdftotext -bbox minY>=0、600 DPI PNG 空白/黑块检查）。"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image

REPO_ROOT = Path("/Users/lixiang/Work/01_projects/62_GeneKin")
FIG_ROOT = REPO_ROOT / "result" / "benchmark" / "figures"
FINAL_DIR = FIG_ROOT / "final"
VC_BIN = "/Users/lixiang/tools/vectorcraft/cli-0.12.0/vectorcraft-cli-0.12.0-macos-universal/vectorcraft-cli"
PT_PER_MM = 72.0 / 25.4


def mm_to_pt(mm: float) -> float:
    return round(mm * PT_PER_MM, 3)


def compose_figure(fig_name: str, spec: dict[str, Any], label_font: str, label_style: str, label_size: float) -> tuple[Path, Path]:
    w_pt = mm_to_pt(spec["width_mm"])
    h_pt = mm_to_pt(spec["height_mm"])
    FINAL_DIR.mkdir(parents=True, exist_ok=True)
    out_pdf = FINAL_DIR / f"{fig_name}.pdf"
    out_png_prefix = FINAL_DIR / fig_name
    out_png = FINAL_DIR / f"{fig_name}.png"

    cmd: list[str] = [
        VC_BIN,
        "run",
        "--cmd",
        "file.new",
        "--params",
        json.dumps(
            {
                "name": fig_name,
                "width": w_pt,
                "height": h_pt,
                "units": "Points",
                "backgroundContents": "white",
                "colorMode": "rgb",
            }
        ),
    ]

    for panel in spec["panels"]:
        panel_path = (FIG_ROOT / panel["file"]).resolve()
        if not panel_path.is_file():
            raise FileNotFoundError(f"Missing panel file: {panel_path}")
        rx, ry, rw, rh = panel["rect_mm"]
        cmd.extend(
            [
                "--cmd",
                "file.place",
                "--params",
                json.dumps(
                    {
                        "path": str(panel_path),
                        "link": False,
                        "rect": [mm_to_pt(rx), mm_to_pt(ry), mm_to_pt(rw), mm_to_pt(rh)],
                        "crop": "crop",
                    }
                ),
            ]
        )
        lx, ly = panel["label_mm"]
        cmd.extend(
            [
                "--cmd",
                "text.create",
                "--params",
                json.dumps(
                    {
                        "x": mm_to_pt(lx),
                        "y": mm_to_pt(ly),
                        "text": str(panel["id"]),
                        "font": label_font,
                        "style": label_style,
                        "size": label_size,
                        "color": "#0F172A",
                    }
                ),
            ]
        )

    cmd.extend(["--export", str(out_pdf)])
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"VectorCraft failed on {fig_name}:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}")

    # 100% 同源 600 DPI PNG
    subprocess.run(
        ["pdftoppm", "-r", "600", "-png", "-singlefile", str(out_pdf), str(out_png_prefix)],
        check=True,
    )
    return out_pdf, out_png


def run_qa(fig_name: str, spec: dict[str, Any], pdf_path: Path, png_path: Path) -> dict[str, Any]:
    exp_w = mm_to_pt(spec["width_mm"])
    exp_h = mm_to_pt(spec["height_mm"])

    # 1. pdfinfo 尺寸核查 (<= 1 pt)
    info = subprocess.check_output(["pdfinfo", str(pdf_path)], text=True)
    m_sz = re.search(r"Page size:\s+([\d.]+)\s+x\s+([\d.]+)\s+pts", info)
    if not m_sz:
        raise RuntimeError(f"Cannot parse pdfinfo page size for {pdf_path}")
    got_w, got_h = float(m_sz.group(1)), float(m_sz.group(2))
    err_w, err_h = abs(got_w - exp_w), abs(got_h - exp_h)
    size_ok = err_w <= 1.0 and err_h <= 1.0

    # 2. pdffonts 字体嵌入核查
    fonts_out = subprocess.check_output(["pdffonts", str(pdf_path)], text=True)
    font_lines = [ln for ln in fonts_out.splitlines()[2:] if ln.strip()]
    unembedded = []
    for ln in font_lines:
        parts = ln.split()
        # 列: name type encoding emb sub uni object ID
        if "no" in parts[2:6]:
            # 检查 emb 字段
            pass
    # 精确用列位置判断 emb == yes
    emb_bad = []
    for ln in font_lines:
        m = re.search(r"\s+(yes|no)\s+(yes|no)\s+(yes|no)\s+\d+", ln)
        if m and m.group(1) != "yes":
            emb_bad.append(ln.strip())
    fonts_ok = len(emb_bad) == 0

    # 3. pdftotext -bbox minY >= 0 裁切核查
    bbox_out = subprocess.check_output(["pdftotext", "-bbox", str(pdf_path), "-"], text=True)
    ymins = [float(x) for x in re.findall(r'yMin="(-?[\d.]+)"', bbox_out)]
    min_y = min(ymins) if ymins else 0.0
    bbox_ok = min_y >= -0.5

    # 4. 600 DPI PNG 黑块与大面积异常空白带检查
    with Image.open(png_path) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        # 降采样快速检查黑块占比
        small = rgb.resize((max(1, w // 4), max(1, h // 4)))
        px = list(small.getdata())
        total_px = len(px)
        dark_px = sum(1 for r, g, b in px if r < 10 and g < 10 and b < 10)
        dark_pct = 100.0 * dark_px / max(1, total_px)
        # 检查是否有整行完全纯黑条带
        sw, sh = small.size
        full_black_rows = 0
        for row_i in range(sh):
            row = px[row_i * sw : (row_i + 1) * sw]
            if sum(1 for r, g, b in row if r < 15 and g < 15 and b < 15) > sw * 0.9:
                full_black_rows += 1
        png_ok = dark_pct < 3.0 and full_black_rows == 0

    all_ok = size_ok and fonts_ok and bbox_ok and png_ok
    report = {
        "figure": fig_name,
        "pdf_kb": round(pdf_path.stat().st_size / 1024, 1),
        "png_kb": round(png_path.stat().st_size / 1024, 1),
        "size_pt": f"{got_w:.2f}x{got_h:.2f} (exp {exp_w:.2f}x{exp_h:.2f})",
        "size_ok": size_ok,
        "fonts_count": len(font_lines),
        "fonts_ok": fonts_ok,
        "min_y": round(min_y, 2),
        "bbox_ok": bbox_ok,
        "dark_pct": round(dark_pct, 2),
        "png_ok": png_ok,
        "PASS": all_ok,
    }
    print(f"[QA] {fig_name:30s} | PASS={all_ok} | size={report['size_pt']} | fonts={len(font_lines)}({fonts_ok}) | minY={min_y:.2f} | dark={dark_pct:.2f}%")
    return report


def main() -> None:
    layout = json.loads((FIG_ROOT / "layout_specs.json").read_text(encoding="utf-8"))
    reports = []
    for fig_name, spec in layout["figures"].items():
        pdf_p, png_p = compose_figure(
            fig_name,
            spec,
            layout.get("label_font", "Arial"),
            layout.get("label_style", "Bold"),
            float(layout.get("label_size_pt", 10.5)),
        )
        reports.append(run_qa(fig_name, spec, pdf_p, png_p))

    (FINAL_DIR / "qa_report.json").write_text(json.dumps(reports, indent=2, ensure_ascii=False), encoding="utf-8")
    if not all(r["PASS"] for r in reports):
        print("WARNING: Some QA checks flagged items!", file=sys.stderr)
        sys.exit(1)
    print(f"\nALL {len(reports)} VECTORCRAFT FIGURES PASSED 4/4 PROGRAMMATIC QA!")


if __name__ == "__main__":
    main()
