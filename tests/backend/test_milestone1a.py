"""Milestone 1A 回归测试：M2 pyhmmer 鉴定重命名 + M4 MAFFT/FastTree 建树 + M5 坐标对齐与 PDF/SVG/PNG 矢量导出 + AI 控图。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from genekin.api.app import create_app
from genekin.config import Settings


def test_milestone1a_real_wrky_pipeline_and_vector_exports(tmp_path: Path) -> None:
    app = create_app(settings=Settings(data_dir=tmp_path / "genekin_m1a"))
    client = TestClient(app)

    proj = client.post(
        "/projects",
        json={
            "name": "AtWRKY Milestone 1A Real Pipeline",
            "species_name": "Arabidopsis thaliana",
            "family_name": "WRKY",
            "pfam_ids": ["PF03106"],
            "use_demo_dataset": True,
        },
    ).json()
    pid = proj["project_id"]

    dag = client.post(f"/projects/{pid}/run", json={"force": False}).json()
    assert dag["overall_status"] == "completed"
    by_step = {s["step_id"]: s for s in dag["steps"]}

    # M2 校验：pyhmmer --cut_ga 确权全部 72 个 WRKY，且含典型 Group I 双 WRKY 结构域成员
    m2 = by_step["M2"]["summary"]
    assert m2["threshold_mode"] == "cut_ga"
    assert m2["confirmed_count"] == 72
    assert m2["multi_domain_count"] >= 10
    assert m2["rename_prefix"] == "AtWRKY"
    assert sum(m2["chrom_distribution"].values()) == 72

    # M4 校验：MAFFT + 修剪 + FastTree 真实建树，72 个叶节点完整保留
    m4 = by_step["M4"]["summary"]
    assert m4["sequence_count"] == 72
    assert m4["trimmed_columns"] >= 30
    assert sum(m4["group_counts"].values()) == 72

    # M5 校验：前后端共享 composite_data.json，72 个基因均成功关联 GFF3 外显子结构
    m5 = by_step["M5"]["summary"]
    assert m5["aligned_leaves"] == 72
    assert m5["matched_gene_structures"] == 72
    assert m5["min_exons"] >= 1

    # 前端交互数据接口校验
    plot_data = client.get(f"/projects/{pid}/plots/fig1_composite/data").json()
    assert plot_data["ready"] is True
    assert len(plot_data["rows"]) == 72
    assert plot_data["rows"][0]["renamed_id"].startswith("AtWRKY")
    assert len(plot_data["tree_layout"]["edges"]) >= 100

    # AI 自然语言控图校验（无需外发请求即可完成确定性 PlotSpec Patch）
    ai_ctrl = client.post(
        f"/projects/{pid}/ai/interpret",
        json={
            "scope": "fig1_composite",
            "question": "把配色改成 nature 风格，切换为单栏 85mm，隐藏支持率低于 80 的节点",
            "language": "zh",
        },
    ).json()
    assert len(ai_ctrl["tool_actions"]) == 1
    plots_after = client.get(f"/projects/{pid}/plots").json()
    fig1 = next(p for p in plots_after if p["figure_id"] == "fig1_composite")
    assert fig1["palette_name"] == "nature"
    assert fig1["canvas"]["width_mm"] == 85.0
    assert fig1["bootstrap_threshold"] == 80.0

    # 出版级矢量 PDF / SVG / PNG 导出校验
    pdf_resp = client.post(f"/projects/{pid}/plots/fig1_composite/export?fmt=pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF-")
    assert len(pdf_resp.content) > 10_000

    svg_resp = client.post(f"/projects/{pid}/plots/fig1_composite/export?fmt=svg")
    assert svg_resp.status_code == 200
    assert b"<svg" in svg_resp.content
    assert b"AtWRKY1" in svg_resp.content

    png_resp = client.post(f"/projects/{pid}/plots/fig1_composite/export?fmt=png")
    assert png_resp.status_code == 200
    assert png_resp.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(png_resp.content) > 20_000
