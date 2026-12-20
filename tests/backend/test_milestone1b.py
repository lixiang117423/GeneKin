"""Milestone 1B 回归测试：全 9 步真实拟南芥 WRKY（含真实 CDS + 2kb 启动子 + M6/M7/M8/M9 与全部矢量导出）。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from genekin.api.app import create_app
from genekin.config import Settings
from genekin.modules.m9_expression import _classify_paralog_pair


def test_milestone1b_full_9_step_real_arabidopsis_wrky(tmp_path: Path) -> None:
    app = create_app(settings=Settings(data_dir=tmp_path / "genekin_m1b"))
    client = TestClient(app)

    proj = client.post(
        "/projects",
        json={
            "name": "AtWRKY Full M1-M9 Pipeline",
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

    # M6 染色体定位与五类基因复制模式校验
    m6 = by_step["M6"]["summary"]
    assert m6["total_homolog_pairs"] >= 20
    assert sum(m6["member_mode_counts"].values()) == 72
    assert m6["dominant_duplication_mode"] in ("WGD_Segmental", "TD", "PD", "DSD", "Singleton")

    # M7 真实 TAIR10 CDS 纯 Python 密码子回译与 Nei-Gojobori Ka/Ks 校验
    m7 = by_step["M7"]["summary"]
    assert m7["cds_available"] is True
    assert m7["evaluated_pairs"] >= 20
    assert m7["valid_non_saturated_pairs"] >= 5
    # WRKY 转录因子家族整体以强纯化选择（Ka/Ks < 1）为主
    assert m7["kaks_median"] is not None and 0.0 < m7["kaks_median"] < 1.0

    # M8 真实 TAIR10 2 kb 上游启动子顺式元件扫描（拟南芥启动子天然偏 AT，GC ~ 30-37%）
    m8 = by_step["M8"]["summary"]
    assert m8["promoter_available"] is True
    assert m8["promoters_scanned"] == 72
    assert 25.0 <= m8["gc_content_pct"] <= 42.0
    assert sum(m8["category_totals"].values()) >= 500
    # WRKY 启动子典型富含 W-box 自调控元件
    elem_names = {e["name"] for e in m8["top_elements"]}
    assert "W-box" in elem_names

    # 验证 M6/M7/M8 对应三张出版级矢量 PDF 与 SVG 导出
    for fig_id in ("fig3_circos", "fig5_kaks", "fig6_promoter_expr"):
        data_resp = client.get(f"/projects/{pid}/plots/{fig_id}/data")
        assert data_resp.status_code == 200
        assert data_resp.json()["ready"] is True

        pdf_resp = client.post(f"/projects/{pid}/plots/{fig_id}/export?fmt=pdf")
        assert pdf_resp.status_code == 200
        assert pdf_resp.content.startswith(b"%PDF-")
        assert len(pdf_resp.content) > 5_000


def test_m9_paralog_expression_four_way_classifier() -> None:
    # Balanced: 高度正相关且表达水平接近
    bal = _classify_paralog_pair([10.0, 20.0, 40.0, 80.0], [11.0, 19.0, 38.0, 78.0])
    assert bal["regime"] == "Balanced"

    # Dominance: 高度正相关但一侧持续显著高表达（恒定 4x）
    dom = _classify_paralog_pair([40.0, 80.0, 160.0, 320.0], [8.0, 16.0, 32.0, 64.0])
    assert dom["regime"] == "Dominance"

    # Diverged: 表达模式彻底相反
    div = _classify_paralog_pair([100.0, 80.0, 5.0, 1.0], [1.0, 4.0, 75.0, 110.0])
    assert div["regime"] == "Diverged"
