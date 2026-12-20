"""Milestone 0 后端核心契约、DAG 断点续跑、拟南芥 WRKY 金标准与 AI 隐私护栏测试。"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genekin.ai.client import AIPrivacyViolationError, assert_no_raw_sequences
from genekin.api.app import create_app
from genekin.config import Settings


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    settings = Settings(data_dir=tmp_path / "genekin_data")
    app = create_app(settings=settings)
    return TestClient(app)


def test_health_tools_and_pipeline_specs(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    specs = client.get("/pipeline/specs")
    assert specs.status_code == 200
    step_ids = [s["step_id"] for s in specs.json()]
    assert step_ids == ["M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8", "M9"]

    tools = client.get("/system/tools")
    assert tools.status_code == 200
    tool_ids = {t["tool_id"] for t in tools.json()}
    assert {"hmmsearch", "mafft", "iqtree", "diamond"}.issubset(tool_ids)


def test_atwrky_demo_end_to_end_dag_plot_and_ai(client: TestClient) -> None:
    # 1. 创建拟南芥 TAIR10 WRKY 公开示范项目
    create_resp = client.post(
        "/projects",
        json={
            "name": "AtWRKY TAIR10 Golden Test",
            "species_name": "Arabidopsis thaliana",
            "family_name": "WRKY",
            "pfam_ids": ["PF03106"],
            "use_demo_dataset": True,
        },
    )
    assert create_resp.status_code == 200
    proj = create_resp.json()
    project_id = proj["project_id"]
    assert len(proj["assets"]) == 3

    # 2. 首次一键运行全部 9 步
    run_resp = client.post(f"/projects/{project_id}/run", json={"force": False})
    assert run_resp.status_code == 200
    dag = run_resp.json()
    assert dag["overall_status"] == "completed"

    by_step = {s["step_id"]: s for s in dag["steps"]}
    # 金标准校验：拟南芥 TAIR10 WRKY 规范蛋白数为 72
    assert by_step["M1"]["summary"]["canonical_sequences"] == 72
    assert by_step["M3"]["summary"]["protein_count"] == 72
    assert 4.0 <= by_step["M3"]["summary"]["pi_mean"] <= 10.5
    m1_cache_key = by_step["M1"]["cache_key"]
    m1_finished_first = by_step["M1"]["finished_at"]

    # 3. 断点续跑校验：不改参数再跑一次应命中缓存不重算
    rerun_resp = client.post(f"/projects/{project_id}/run", json={"force": False})
    assert rerun_resp.status_code == 200
    rerun_by_step = {s["step_id"]: s for s in rerun_resp.json()["steps"]}
    assert rerun_by_step["M1"]["cache_key"] == m1_cache_key
    assert rerun_by_step["M1"]["finished_at"] == m1_finished_first

    # 4. 交互式 PlotSpec 增量修改与持久化校验
    plots_resp = client.get(f"/projects/{project_id}/plots")
    assert plots_resp.status_code == 200
    assert len(plots_resp.json()) == 6

    patch_resp = client.patch(
        f"/projects/{project_id}/plots/fig1_composite",
        json={"patch": {"palette_name": "nature", "canvas": {"preset": "single_column", "width_mm": 85.0}}},
    )
    assert patch_resp.status_code == 200
    patched = patch_resp.json()
    assert patched["palette_name"] == "nature"
    assert patched["canvas"]["width_mm"] == 85.0

    # 5. AI 零幻觉离线确定性解读校验（锚定真实 72 条基因数据）
    ai_resp = client.post(
        f"/projects/{project_id}/ai/interpret",
        json={"scope": "global", "question": "", "language": "zh"},
    )
    assert ai_resp.status_code == 200
    ai_data = ai_resp.json()
    assert ai_data["mode"] == "offline_deterministic_fallback"
    citation_map = {c["ref_id"]: c["value"] for c in ai_data["citations"]}
    assert citation_map["M1.canonical_sequences"] == 72
    assert len(ai_data["candidate_genes"]) == 3


def test_ai_privacy_guardrail_blocks_raw_sequences() -> None:
    safe_payload = {"species": "Arabidopsis thaliana", "canonical_sequences": 72, "top_gene": "AT1G80840.1"}
    assert_no_raw_sequences(safe_payload)

    leaked_payload = {
        "gene": "AT1G80840.1",
        "sequence": "MEYTSLVDHPSQNLKWRKYGQKVTKDNPCPRAYYRCTMAPGCPVRKQVQRCSEDMSILITTYEGTHNHPLP",
    }
    with pytest.raises(AIPrivacyViolationError):
        assert_no_raw_sequences(leaked_payload)
