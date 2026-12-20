"""自包含打包运行时（GENEKIN_BUNDLED_BIN / GENEKIN_EXAMPLES_DIR）优先级与解析测试。"""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genekin.api.app import _locate_examples_root, create_app
from genekin.config import Settings
from genekin.engine.tool_detector import detect_all_tools, resolve_executable


def test_bundled_bin_takes_precedence_over_system(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_bin = tmp_path / "bundled_bin"
    fake_bin.mkdir()
    fake_mafft = fake_bin / ("mafft.bat" if os.name == "nt" else "mafft")
    fake_mafft.write_text("#!/bin/sh\necho 'v7.526-bundled-test'\n", encoding="utf-8")
    if os.name != "nt":
        fake_mafft.chmod(fake_mafft.stat().st_mode | stat.S_IXUSR)

    monkeypatch.setenv("GENEKIN_BUNDLED_BIN", str(fake_bin))

    exe, source = resolve_executable(("mafft",))
    assert exe == str(fake_mafft)
    assert source == "bundled"

    tools = {t.tool_id: t for t in detect_all_tools()}
    assert tools["mafft"].available is True
    assert tools["mafft"].source == "bundled"
    assert tools["mafft"].executable == str(fake_mafft)
    assert tools["hmmsearch"].available is True
    assert {"makeblastdb", "blastp", "tblastn", "rpsblast"}.issubset(tools.keys())


def test_examples_root_and_health_runtime_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_examples = tmp_path / "bundled_examples"
    fake_examples.mkdir()
    fake_bin = tmp_path / "bundled_bin"
    fake_bin.mkdir()

    monkeypatch.setenv("GENEKIN_EXAMPLES_DIR", str(fake_examples))
    monkeypatch.setenv("GENEKIN_BUNDLED_BIN", str(fake_bin))
    monkeypatch.setenv("GENEKIN_RUNTIME_MODE", "bundled")

    assert _locate_examples_root() == fake_examples

    app = create_app(settings=Settings(data_dir=tmp_path / "data"))
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["runtime_mode"] == "bundled"
    assert body["bundled_bin_dir"] == str(fake_bin)


def test_workspace_delete_full_tables_all_6_figure_previews_and_full_manuscript(
    tmp_path: Path,
) -> None:
    app = create_app(settings=Settings(data_dir=tmp_path / "data_full"))
    client = TestClient(app)

    proj = client.post(
        "/projects",
        json={
            "name": "Full QA AtWRKY",
            "species_name": "Arabidopsis thaliana",
            "family_name": "WRKY",
            "pfam_ids": ["PF03106"],
            "use_demo_dataset": True,
        },
    ).json()
    pid = proj["project_id"]

    dag = client.post(f"/projects/{pid}/run", json={"force": False}).json()
    assert dag["overall_status"] == "completed"

    # 1. 全量数据表 API 校验（不再截断到 15 条）
    for sid, expected_min in (("M2", 72), ("M3", 72), ("M6", 80), ("M7", 80), ("M8", 72)):
        resp = client.get(f"/projects/{pid}/steps/{sid}/table")
        assert resp.status_code == 200
        tbl = resp.json()
        assert len(tbl["columns"]) >= 5
        assert len(tbl["rows"]) >= expected_min, (sid, len(tbl["rows"]))

    # 2. 全部 6 张出版图实时预览（PNG）与 PDF 导出校验
    for fid in (
        "fig_m3_properties",
        "fig2_phylo",
        "fig1_composite",
        "fig3_circos",
        "fig5_kaks",
        "fig6_promoter_expr",
    ):
        prev = client.get(f"/projects/{pid}/plots/{fid}/preview")
        assert prev.status_code == 200, (fid, prev.text)
        assert prev.headers["content-type"].startswith("image/png")
        assert len(prev.content) > 5000, (fid, len(prev.content))

        exp = client.post(f"/projects/{pid}/plots/{fid}/export?fmt=pdf")
        assert exp.status_code == 200, (fid, exp.text)
        assert len(exp.content) > 5000

    # 3. 多小节中英文论文初稿与 7 条核验 BibTeX 校验
    for lang in ("zh", "en"):
        draft = client.post(f"/projects/{pid}/manuscript/draft", json={"language": lang}).json()
        for heading in ("2.1", "2.2", "2.3", "2.4", "2.5"):
            assert heading in draft["methods"], (lang, heading)
        for heading in ("3.1", "3.2", "3.3", "3.4", "3.5", "3.6"):
            assert heading in draft["results"], (lang, heading)
        assert "isolated subprocess" not in draft["methods"]
        assert "G1 护栏" not in draft["methods"]
        assert draft["bibtex"].count("@article{") == 7

    # 4. 工作区删除校验
    del_resp = client.delete(f"/projects/{pid}")
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True
    assert client.get("/projects").json() == []

