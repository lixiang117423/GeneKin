"""规范科研 Excel 汇总表导出器（低饱和配色、冻结首行、开启筛选、不合并单元格、附字段说明 Sheet）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from genekin.contracts.workspace import ProjectMetadata

_HEADER_FILL = PatternFill(start_color="E8EEF5", end_color="E8EEF5", fill_type="solid")
_HEADER_FONT = Font(name="Arial", size=10, bold=True, color="1D1D1F")
_BODY_FONT = Font(name="Arial", size=10, color="1D1D1F")
_THIN = Side(border_style="thin", color="D1D5DB")
_CELL_BORDER = Border(bottom=_THIN)


def _read_tsv(path: Path) -> tuple[list[str], list[list[Any]]]:
    if not path.is_file():
        return [], []
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        return [], []
    header = lines[0].split("\t")
    rows: list[list[Any]] = []
    for ln in lines[1:]:
        vals: list[Any] = []
        for raw in ln.split("\t"):
            try:
                if raw == "":
                    vals.append("")
                elif "." in raw or "e" in raw.lower():
                    vals.append(float(raw))
                else:
                    vals.append(int(raw))
            except ValueError:
                vals.append(raw)
        rows.append(vals)
    return header, rows


def _write_styled_sheet(wb: Workbook, title: str, header: list[str], rows: list[list[Any]]) -> None:
    ws = wb.create_sheet(title=title[:31])
    ws.append(header)
    for cell in ws[1]:
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="left", vertical="center")
        cell.border = _CELL_BORDER
    for row in rows:
        ws.append(row)
    for r_idx in range(2, len(rows) + 2):
        for cell in ws[r_idx]:
            cell.font = _BODY_FONT
            cell.border = _CELL_BORDER

    ws.freeze_panes = "A2"
    if header:
        last_col = get_column_letter(len(header))
        ws.auto_filter.ref = f"A1:{last_col}{max(1, len(rows) + 1)}"
        for col_idx in range(1, len(header) + 1):
            col_letter = get_column_letter(col_idx)
            max_len = max(
                [len(str(header[col_idx - 1]))]
                + [len(str(r[col_idx - 1])) for r in rows[:200] if col_idx - 1 < len(r)]
            )
            ws.column_dimensions[col_letter].width = min(42, max(12, max_len + 3))


def export_project_excel(project: ProjectMetadata, out_path: Path) -> Path:
    """汇总 M2/M3/M6/M7/M8/M9 全部真实结果表为单一规范多 Sheet Excel 工作簿。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ws_dir = Path(project.workspace_dir)
    wb = Workbook()
    # 移除默认空白页
    wb.remove(wb.active)

    # Sheet 1：说明表（元数据与列名字典）
    guide_header = ["Sheet", "Field / Metric", "Description"]
    guide_rows: list[list[Any]] = [
        ["Project", "project_name", project.name],
        ["Project", "species_name", project.species_name],
        ["Project", "family_name", project.family_name],
        ["Project", "pfam_ids", ", ".join(project.pfam_ids)],
        ["M2_Members", "renamed_id", "按染色体物理顺序重命名后的规范家族编号（G3 全局唯一锚点）"],
        ["M2_Members", "best_coverage", "Pfam HMM 比对覆盖度（G2 护栏默认要求 >= 45%）"],
        ["M3_Properties", "instability_index", "蛋白不稳定系数（>40 提示序列预测不稳定）"],
        ["M3_Properties", "gravy", "总平均亲水性（负值表示亲水蛋白）"],
        ["M6_Synteny", "dup_type", "基因复制模式：WGD_Segmental / TD / PD / DSD"],
        ["M7_KaKs", "ka_ks", "Nei-Gojobori (1986) JC 校正非同义/同义替换比（<1 纯化选择，>1 正选择）"],
        ["M7_KaKs", "saturated", "G5 护栏：Ks > 2.0 标记为替换饱和失真对"],
        ["M8_Promoters", "Light/Hormone/Stress/Development", "上游 2 kb 掩蔽后四大生物学功能类顺式元件计数"],
        ["M9_Expression", "regime", "旁系表达演化四分类：Balanced / Dominance / Specialized / Diverged"],
    ]
    _write_styled_sheet(wb, "说明", guide_header, guide_rows)

    tables = (
        ("M2_Members", ws_dir / "cache" / "M2_identify" / "id_map.tsv"),
        ("M3_Properties", ws_dir / "cache" / "M3_properties" / "physicochemical_properties.tsv"),
        ("M6_Synteny", ws_dir / "cache" / "M6_synteny" / "synteny_pairs.tsv"),
        ("M7_KaKs", ws_dir / "cache" / "M7_selection" / "kaks_results.tsv"),
        ("M8_Promoters", ws_dir / "cache" / "M8_promoter" / "promoter_cis_elements.tsv"),
        ("M9_Expression", ws_dir / "cache" / "M9_expression" / "paralog_expression_divergence.tsv"),
    )
    for sheet_name, tsv_path in tables:
        header, rows = _read_tsv(tsv_path)
        if header:
            _write_styled_sheet(wb, sheet_name, header, rows)

    wb.save(str(out_path))
    return out_path
