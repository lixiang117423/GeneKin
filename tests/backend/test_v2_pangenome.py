"""V2 泛基因家族回归测试：Heaps 定律拟合、多品系蛋白库模式与真实拟南芥 PRJEB73474 DNA 组装实跑验证。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from genekin.api.app import create_app
from genekin.config import Settings
from genekin.modules.pangenome import _fit_heaps_law


def test_heaps_law_fitter_open_vs_conserved() -> None:
    accs = ["A1", "A2", "A3", "A4"]
    conserved = {f"G{i}": {a: 1 for a in accs} for i in range(10)}
    res_closed = _fit_heaps_law(conserved, accs, n_perm=10)
    assert res_closed["alpha"] == 0.0
    assert res_closed["openness"] == "closed_or_conserved"

    open_mat = {
        "G1": {"A1": 1, "A2": 1, "A3": 1, "A4": 1},
        "G2": {"A1": 1, "A2": 0, "A3": 0, "A4": 0},
        "G3": {"A1": 0, "A2": 1, "A3": 0, "A4": 0},
        "G4": {"A1": 0, "A2": 0, "A3": 1, "A4": 0},
        "G5": {"A1": 0, "A2": 0, "A3": 0, "A4": 1},
    }
    res_open = _fit_heaps_law(open_mat, accs, n_perm=20)
    assert res_open["alpha"] > 0.2
    assert res_open["openness"] == "open"


def test_v2_pangenome_real_arabidopsis_prjeb73474_assemblies(tmp_path: Path) -> None:
    asm_dir = Path("/Users/lixiang/Downloads/GeneKin/arabidopsis_pangenome_27/assemblies")
    if not asm_dir.is_dir() or len(list(asm_dir.glob("*.fna"))) < 2:
        return  # 外置大基因组未下载时自动跳过

    app = create_app(settings=Settings(data_dir=tmp_path / "genekin_v2_pan"))
    client = TestClient(app)

    presets = client.get("/pangenome/presets").json()
    assert presets["bioproject"] == "PRJEB73474"
    assert presets["total_manifest_accessions"] == 27
    assert presets["staged_assembly_count"] >= 3

    proj = client.post(
        "/projects",
        json={
            "name": "AtWRKY V2 Pangenome Real Check",
            "species_name": "Arabidopsis thaliana",
            "family_name": "WRKY",
            "pfam_ids": ["PF03106"],
            "use_demo_dataset": True,
        },
    ).json()
    pid = proj["project_id"]
    # 仅需先跑 M1 + M2 生成参考 AtWRKY1..72 蛋白
    client.post(f"/projects/{pid}/run", json={"steps": ["M1", "M2"], "force": False})

    pan_resp = client.post(
        f"/projects/{pid}/pangenome/run",
        json={"input_dir": str(asm_dir), "mode": "assemblies"},
    )
    assert pan_resp.status_code == 200
    summary = pan_resp.json()["summary"]
    assert summary["n_accessions"] >= 3
    assert summary["reference_family_size"] == 72
    assert summary["pav_classes"]["Core"] >= 50

    # 验证双联泛基因家族矢量 PDF 导出
    pdf_resp = client.post(f"/projects/{pid}/pangenome/export?fmt=pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF-")
    assert len(pdf_resp.content) > 10_000

    # 验证 AI 零幻觉上下文已自动纳入 V2_pangenome 锚点
    ai_resp = client.post(
        f"/projects/{pid}/ai/interpret",
        json={"scope": "V2_pangenome", "question": "", "language": "zh"},
    ).json()
    citation_ids = {c["ref_id"] for c in ai_resp["citations"]}
    assert "V2.pangenome_accessions" in citation_ids
    assert "V2.heaps_alpha" in citation_ids
