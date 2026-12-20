"""Milestone 2 回归测试：规范 Excel、RO-Crate v1.1、Apple HIG 单文件 HTML 报告、中英文论文草稿与本地 MCP Server。"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from genekin.api.app import create_app
from genekin.config import Settings
from genekin.mcp_server import GeneKinMCPServer


def test_milestone2_exports_excel_rocrate_html_and_manuscript(tmp_path: Path) -> None:
    app = create_app(settings=Settings(data_dir=tmp_path / "genekin_m2"))
    client = TestClient(app)

    proj = client.post(
        "/projects",
        json={
            "name": "AtWRKY Milestone 2 Delivery",
            "species_name": "Arabidopsis thaliana",
            "family_name": "WRKY",
            "pfam_ids": ["PF03106"],
            "use_demo_dataset": True,
        },
    ).json()
    pid = proj["project_id"]
    dag = client.post(f"/projects/{pid}/run", json={"force": False}).json()
    assert dag["overall_status"] == "completed"

    # 1. 规范 Excel 多 Sheet 汇总表校验
    xlsx_resp = client.post(f"/projects/{pid}/exports/excel")
    assert xlsx_resp.status_code == 200
    xlsx_path = tmp_path / "summary.xlsx"
    xlsx_path.write_bytes(xlsx_resp.content)
    wb = load_workbook(xlsx_path)
    assert {"说明", "M2_Members", "M3_Properties", "M6_Synteny", "M7_KaKs", "M8_Promoters"}.issubset(
        set(wb.sheetnames)
    )
    assert wb["M2_Members"].freeze_panes == "A2"
    assert wb["M2_Members"].max_row == 73  # 1 表头 + 72 基因

    # 2. RO-Crate v1.1 溯源清单校验
    crate_resp = client.post(f"/projects/{pid}/exports/ro-crate")
    assert crate_resp.status_code == 200
    crate = json.loads(crate_resp.content.decode("utf-8"))
    assert crate["@context"] == "https://w3id.org/ro/crate/1.1/context"
    assert any(node.get("@id") == "#genekin-software" for node in crate["@graph"])

    # 3. Apple HIG 单文件离线 HTML 报告校验 + 官方质检脚本验收
    html_resp = client.post(f"/projects/{pid}/exports/html-report")
    assert html_resp.status_code == 200
    html_path = tmp_path / "AtWRKY_report.html"
    html_path.write_bytes(html_resp.content)
    html_text = html_path.read_text(encoding="utf-8")
    assert "data:image/png;base64," in html_text
    assert 'data-paginate="true"' in html_text
    checker = Path("/Users/lixiang/.codex/scripts/check_html_report.py")
    if checker.is_file():
        proc = subprocess.run(
            ["/Users/lixiang/miniforge3/envs/python/bin/python3", str(checker), str(html_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert "OK" in proc.stdout

    # 4. 中英文论文 Methods & Results 草稿校验
    for lang in ("zh", "en"):
        draft_resp = client.post(f"/projects/{pid}/manuscript/draft", json={"language": lang})
        assert draft_resp.status_code == 200
        draft = draft_resp.json()
        assert "72" in draft["results"]
        assert "WRKY" in draft["methods"]
        assert "@article{" in draft["bibtex"]


@pytest.mark.asyncio
async def test_milestone2_mcp_server_protocol_and_tools(tmp_path: Path) -> None:
    server = GeneKinMCPServer(settings=Settings(data_dir=tmp_path / "genekin_mcp"))

    init = await server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init is not None
    assert init["result"]["serverInfo"]["name"] == "genekin-mcp"

    listed = await server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert listed is not None
    tool_names = {t["name"] for t in listed["result"]["tools"]}
    assert {
        "genekin_detect_tools",
        "genekin_create_demo_project",
        "genekin_run_pipeline",
        "genekin_get_grounded_context",
        "genekin_export_bundle",
        "genekin_generate_manuscript",
    }.issubset(tool_names)

    created = await server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "genekin_create_demo_project", "arguments": {"name": "MCP WRKY"}},
        }
    )
    proj_payload = json.loads(created["result"]["content"][0]["text"])
    pid = proj_payload["project_id"]

    ran = await server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "genekin_run_pipeline", "arguments": {"project_id": pid}},
        }
    )
    run_payload = json.loads(ran["result"]["content"][0]["text"])
    assert run_payload["overall_status"] == "completed"

    ctx_resp = await server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "genekin_get_grounded_context", "arguments": {"project_id": pid}},
        }
    )
    ctx_payload = json.loads(ctx_resp["result"]["content"][0]["text"])
    assert ctx_payload["facts"]["M2"]["confirmed_count"] == 72

    bundle_resp = await server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {"name": "genekin_export_bundle", "arguments": {"project_id": pid}},
        }
    )
    bundle = json.loads(bundle_resp["result"]["content"][0]["text"])
    assert Path(bundle["excel_path"]).is_file()
    assert Path(bundle["ro_crate_path"]).is_file()
    assert Path(bundle["html_report_path"]).is_file()
