"""v0.7.0 全量核心新特性回归测试：
1. AI 持久化设置（一次保存、重启复用、多供应商独立记忆、密钥脱敏不泄露）
2. 15+ AI 供应商与 OpenAI / Anthropic / Gemini 三协议路由
3. 基于真实分析结果的零幻觉多轮问答（含“本次分析一共鉴定到多少个WRKY”与定点基因查询）
4. TBtools 风格种内共线性圈图（Circos）与双排线性共线性图（Linear）
5. 单图与全套汇报 PPTX（.pptx）原生导出与字体验证
6. 多格式论文初稿导出（Word .docx / Markdown .md / LaTeX .tex / HTML .html / BibTeX .bib）
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from genekin.ai.client import OpenAICompatibleClient
from genekin.api.app import create_app
from genekin.config import Settings
from genekin.contracts.ai import AIProviderConfig


@pytest.fixture(scope="module")
def v07_env(tmp_path_factory: pytest.TempPathFactory) -> tuple[TestClient, str, Path]:
    """构建隔离临时目录并在真实拟南芥 TAIR10 WRKY 72 基因集上跑通全流程。"""
    data_dir = tmp_path_factory.mktemp("genekin_v07")
    app = create_app(Settings(data_dir=data_dir))
    client = TestClient(app)

    create_resp = client.post(
        "/projects",
        json={
            "name": "AtWRKY v0.7.0 Test",
            "species_name": "Arabidopsis thaliana",
            "family_name": "WRKY",
            "pfam_ids": ["PF03106"],
            "mode": "plant",
            "use_demo_dataset": True,
        },
    )
    assert create_resp.status_code == 200
    project_id = create_resp.json()["project_id"]

    run_resp = client.post(f"/projects/{project_id}/run", json={})
    assert run_resp.status_code == 200
    assert run_resp.json()["overall_status"] == "completed"
    return client, project_id, data_dir


def test_ai_settings_persistence_and_15_providers(v07_env: tuple[TestClient, str, Path]) -> None:
    client, project_id, data_dir = v07_env

    # 1. 验证内置 >= 15 家主流供应商
    presets_resp = client.get("/settings/ai/providers")
    assert presets_resp.status_code == 200
    presets = presets_resp.json()
    ids = {p["provider_id"] for p in presets}
    assert len(presets) >= 15
    for must_have in (
        "deepseek",
        "qwen",
        "zhipu",
        "moonshot",
        "doubao",
        "siliconflow",
        "minimax",
        "openai",
        "anthropic",
        "gemini",
        "openrouter",
        "groq",
        "xai",
        "ollama",
        "custom",
    ):
        assert must_have in ids

    # 2. 保存 DeepSeek 密钥后再保存 Anthropic 密钥，验证各自独立记忆且脱敏返回
    r1 = client.put(
        "/settings/ai",
        json={
            "active_provider": "deepseek",
            "temperature": 0.3,
            "providers": {
                "deepseek": {
                    "base_url": "https://api.deepseek.com/v1",
                    "model": "deepseek-chat",
                    "api_key": "sk-deepseek-secret-9999",
                }
            },
        },
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["configured"] is True
    assert body1["active_provider"] == "deepseek"
    assert body1["providers"]["deepseek"]["has_api_key"] is True
    assert body1["providers"]["deepseek"]["masked_api_key"] == "sk-d...9999"
    assert "sk-deepseek-secret-9999" not in json.dumps(body1)

    r2 = client.put(
        "/settings/ai",
        json={
            "active_provider": "anthropic",
            "providers": {
                "anthropic": {
                    "model": "claude-sonnet-4-20250514",
                    "api_key": "sk-ant-secret-8888",
                }
            },
        },
    )
    assert r2.status_code == 200
    assert r2.json()["providers"]["deepseek"]["has_api_key"] is True
    assert r2.json()["providers"]["anthropic"]["has_api_key"] is True
    assert r2.json()["active_protocol"] == "anthropic"

    # 3. 模拟重启：用同一 data_dir 重新实例化 FastAPI 应用，验证密钥持久存在
    fresh_app = create_app(Settings(data_dir=data_dir))
    fresh_client = TestClient(fresh_app)
    after_restart = fresh_client.get("/settings/ai").json()
    assert after_restart["active_provider"] == "anthropic"
    assert after_restart["configured"] is True
    assert after_restart["providers"]["deepseek"]["has_api_key"] is True
    assert after_restart["providers"]["anthropic"]["has_api_key"] is True

    # 4. 更新模型但不传 api_key，原密钥保持不变；传 clear_api_key=True 才清除
    keep_resp = fresh_client.put(
        "/settings/ai",
        json={"providers": {"anthropic": {"model": "claude-3-7-sonnet-latest"}}},
    ).json()
    assert keep_resp["providers"]["anthropic"]["has_api_key"] is True
    assert keep_resp["providers"]["anthropic"]["model"] == "claude-3-7-sonnet-latest"

    # 5. 验证项目 RO-Crate 导出绝对不会泄露任何已保存的 API Key
    crate = fresh_client.post(f"/projects/{project_id}/exports/ro-crate")
    assert crate.status_code == 200
    assert "sk-deepseek-secret-9999" not in crate.text
    assert "sk-ant-secret-8888" not in crate.text

    # 清理密钥恢复本地模式，便于后续离线问答测试
    cleared = fresh_client.put(
        "/settings/ai",
        json={
            "active_provider": "deepseek",
            "providers": {
                "deepseek": {"clear_api_key": True},
                "anthropic": {"clear_api_key": True},
            },
        },
    ).json()
    assert cleared["configured"] is False
    assert cleared["providers"]["deepseek"]["has_api_key"] is False


@pytest.mark.asyncio
async def test_multi_protocol_llm_client_routing(monkeypatch: pytest.MonkeyPatch) -> None:
    """验证 OpenAI-Compatible、Anthropic 原生与 Google Gemini 原生三种协议的请求构造与解析。"""
    captured: list[dict[str, Any]] = []

    async def fake_post(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        captured.append({"url": url, "headers": kwargs.get("headers", {}), "json": kwargs.get("json", {}), "params": kwargs.get("params", {})})
        req = httpx.Request("POST", url)
        if "anthropic" in url:
            payload = {"content": [{"type": "text", "text": '```json\n{"answer":"72 WRKY genes"}\n```'}]}
        elif ":generateContent" in url:
            payload = {"candidates": [{"content": {"parts": [{"text": '{"answer":"72 WRKY genes"}'}]}}]}
        else:
            payload = {"choices": [{"message": {"content": '<think>check</think>{"answer":"72 WRKY genes"}'}}]}
        return httpx.Response(200, request=req, json=payload)

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    # OpenAI compatible (DeepSeek)
    c1 = OpenAICompatibleClient(
        AIProviderConfig(
            provider_name="deepseek",
            protocol="openai_compatible",
            base_url="https://api.deepseek.com/v1",
            model="deepseek-chat",
            api_key="sk-test",
        )
    )
    res1 = await c1.chat_json("sys", "hello")
    assert res1["answer"] == "72 WRKY genes"
    assert captured[-1]["url"].endswith("/chat/completions")
    assert captured[-1]["headers"]["Authorization"] == "Bearer sk-test"

    # Anthropic native
    c2 = OpenAICompatibleClient(
        AIProviderConfig(
            provider_name="anthropic",
            protocol="anthropic",
            base_url="https://api.anthropic.com/v1",
            model="claude-sonnet-4-20250514",
            api_key="sk-ant-test",
        )
    )
    res2 = await c2.chat_json("sys", "hello")
    assert res2["answer"] == "72 WRKY genes"
    assert captured[-1]["url"].endswith("/messages")
    assert captured[-1]["headers"]["x-api-key"] == "sk-ant-test"

    # Gemini native
    c3 = OpenAICompatibleClient(
        AIProviderConfig(
            provider_name="gemini",
            protocol="gemini",
            base_url="https://generativelanguage.googleapis.com/v1beta",
            model="gemini-2.5-flash",
            api_key="AIza-test",
        )
    )
    res3 = await c3.chat_json("sys", "hello")
    assert res3["answer"] == "72 WRKY genes"
    assert ":generateContent" in captured[-1]["url"]
    assert captured[-1]["params"]["key"] == "AIza-test"


def test_grounded_qa_chat_answers_real_results(
    v07_env: tuple[TestClient, str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, project_id, _ = v07_env

    # 1. 精准测试用户原话提问：“本次分析一共鉴定到多少个WRKY”
    q1 = client.post(
        f"/projects/{project_id}/ai/chat",
        json={"question": "本次分析一共鉴定到多少个WRKY", "scope": "global", "language": "zh"},
    )
    assert q1.status_code == 200
    d1 = q1.json()
    assert d1["mode"] == "local_grounded_qa"
    assert "72" in d1["answer"]
    assert any(c["ref_id"] == "M2.confirmed_count" and c["value"] == 72 for c in d1["citations"])

    # 2. 定点基因查询：AtWRKY1
    q2 = client.post(
        f"/projects/{project_id}/ai/chat",
        json={"question": "AtWRKY1 的理化性质、蛋白长度和外显子数是什么？", "scope": "M3", "language": "zh"},
    )
    assert q2.status_code == 200
    d2 = q2.json()
    assert "AtWRKY1" in d2["answer"]
    assert len(d2["matched_genes"]) == 1
    assert d2["matched_genes"][0]["renamed_id"] == "AtWRKY1"
    assert d2["matched_genes"][0]["protein_length_aa"] > 0

    # 3. 提问复制模式 + Ka/Ks + 改图指令
    q3 = client.post(
        f"/projects/{project_id}/ai/chat",
        json={"question": "家族以哪种复制模式为主？另外把图配色改成 nature", "scope": "M6", "language": "zh"},
    )
    assert q3.status_code == 200
    d3 = q3.json()
    assert "WGD" in d3["answer"] or "DSD" in d3["answer"]
    assert d3["tool_actions"]
    assert d3["tool_actions"][0]["patch"]["palette_name"] == "nature"

    # 4. 保存持久化 Key 后，不传 provider 即可自动走 live_llm 问答
    client.put(
        "/settings/ai",
        json={
            "active_provider": "deepseek",
            "providers": {"deepseek": {"api_key": "sk-mock-live-key", "model": "deepseek-chat"}},
        },
    )

    async def fake_live_post(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        req = httpx.Request("POST", url)
        return httpx.Response(
            200,
            request=req,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"answer": "本次分析在 Arabidopsis thaliana 中共鉴定到 72 个 WRKY 家族成员。"},
                                ensure_ascii=False,
                            )
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_live_post)
    q4 = client.post(
        f"/projects/{project_id}/ai/chat",
        json={"question": "本次分析一共鉴定到多少个WRKY？", "scope": "global", "language": "zh"},
    )
    assert q4.status_code == 200
    d4 = q4.json()
    assert d4["mode"] == "live_llm"
    assert d4["provider_used"] == "deepseek"
    assert "72" in d4["answer"]

    # 5. 验证空内容 / null content 永不返回空白气泡（自动回退本地零幻觉引擎）+ 全项目档案（版本/参数/护栏/染色体明细）
    async def fake_empty_post(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        req = httpx.Request("POST", url)
        # 检查发往大模型的载荷中包含全量项目档案（软件版本、参数、染色体成员列表、启动子元件排行）
        sent_body = kwargs.get("json", {})
        sent_text = json.dumps(sent_body, ensure_ascii=False)
        assert "project_dossier" in sent_text
        assert "software_environment" in sent_text
        assert "pipeline_steps_audit" in sent_text
        assert "genes_by_chrom" in sent_text
        assert "member_catalog_rows" in sent_text
        return httpx.Response(
            200,
            request=req,
            json={"choices": [{"message": {"content": None, "reasoning_content": "thinking..."}}]},
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_empty_post)
    q5 = client.post(
        f"/projects/{project_id}/ai/chat",
        json={"question": "每条染色体上分别有多少个这个家族的基因啊？用了什么软件版本？", "scope": "global", "language": "zh"},
    )
    assert q5.status_code == 200
    d5 = q5.json()
    assert d5["mode"] == "local_grounded_qa"
    assert d5["warning"]
    assert len(d5["answer"].strip()) > 30
    assert "Chr1" in d5["answer"] and "Chr5" in d5["answer"]
    assert "GeneKin" in d5["answer"]

    # 6. 验证纯 Markdown + ```plot_patch``` 围栏提取与正文剥离
    async def fake_md_patch_post(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        req = httpx.Request("POST", url)
        md_reply = (
            "## 染色体分布\n\n| 染色体 | 基因数 |\n|---|---|\n| Chr1 | 16 |\n\n"
            "```plot_patch\n{\"palette_name\":\"plant_fifty\",\"bootstrap_threshold\":80}\n```"
        )
        return httpx.Response(
            200,
            request=req,
            json={"choices": [{"message": {"content": md_reply}}]},
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_md_patch_post)
    q6 = client.post(
        f"/projects/{project_id}/ai/chat",
        json={"question": "展示各染色体基因数并切换植物配色", "scope": "global", "language": "zh"},
    )
    assert q6.status_code == 200
    d6 = q6.json()
    assert d6["mode"] == "live_llm"
    assert "plot_patch" not in d6["answer"]
    assert "| Chr1 | 16 |" in d6["answer"]
    assert d6["tool_actions"]
    assert d6["tool_actions"][0]["patch"]["palette_name"] == "plant_fifty"
    assert d6["tool_actions"][0]["patch"]["bootstrap_threshold"] == 80.0

    # 清理 mock key
    client.put("/settings/ai", json={"providers": {"deepseek": {"clear_api_key": True}}})


def test_tbtools_synteny_circos_and_linear_exports(
    v07_env: tuple[TestClient, str, Path],
) -> None:
    client, project_id, _ = v07_env

    # 验证 M6 绘图数据含真实基因密度窗口与共线性连线
    syn_data = client.get(f"/projects/{project_id}/plots/fig3_circos/data").json()
    assert syn_data["ready"] is True
    assert "gene_density" in syn_data
    assert len(syn_data["gene_density"]) >= 5
    assert len(syn_data["links"]) > 0

    # 1. 默认 TBtools Circos 圈图（PDF / SVG / PNG / PPTX）
    for fmt in ("pdf", "svg", "png", "pptx"):
        r = client.post(f"/projects/{project_id}/plots/fig3_circos/export?fmt={fmt}")
        assert r.status_code == 200
        assert len(r.content) > 2000

    # 2. 切换至 TBtools 双排线性共线性图并验证渲染
    patch_r = client.patch(
        f"/projects/{project_id}/plots/fig3_circos",
        json={"patch": {"extra": {"synteny_style": "tbtools_linear"}}},
    )
    assert patch_r.status_code == 200
    assert patch_r.json()["extra"]["synteny_style"] == "tbtools_linear"
    lin_png = client.post(f"/projects/{project_id}/plots/fig3_circos/export?fmt=png")
    assert lin_png.status_code == 200
    assert lin_png.content.startswith(b"\x89PNG")

    # 切回默认 TBtools Circos
    client.patch(
        f"/projects/{project_id}/plots/fig3_circos",
        json={"patch": {"extra": {"synteny_style": "tbtools_circos"}}},
    )


def test_pptx_single_and_full_deck_exports(
    v07_env: tuple[TestClient, str, Path],
    tmp_path: Path,
) -> None:
    client, project_id, _ = v07_env

    # 1. 单图 PPTX
    single_resp = client.post(f"/projects/{project_id}/plots/fig1_composite/export?fmt=pptx")
    assert single_resp.status_code == 200
    single_path = tmp_path / "single_fig1.pptx"
    single_path.write_bytes(single_resp.content)
    with zipfile.ZipFile(single_path, "r") as zf:
        names = set(zf.namelist())
        assert "ppt/presentation.xml" in names
        assert "ppt/slides/slide1.xml" in names
        assert "ppt/media/image1.png" not in names  # 纯原生可编辑矢量形状，非位图贴图
        slide1_xml = zf.read("ppt/slides/slide1.xml").decode("utf-8")
        root1 = ET.fromstring(slide1_xml)
        assert "EditableVectorFigure" in slide1_xml
        assert len(root1.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/main}custGeom")) >= 50
        assert len([e for e in root1.findall(".//{http://schemas.openxmlformats.org/presentationml/2006/main}cNvSpPr") if e.attrib.get("txBox") == "1"]) >= 20
        assert 'typeface="Arial"' in slide1_xml
        assert 'typeface="思源黑体 VF"' in slide1_xml
        assert 'typeface="Times New Roman"' in slide1_xml

    # 2. 全套汇报 PPTX Deck（封面 + 6 张核心原生矢量图）
    deck_resp = client.post(f"/projects/{project_id}/exports/figures-pptx")
    assert deck_resp.status_code == 200
    deck_path = tmp_path / "all_figures_deck.pptx"
    deck_path.write_bytes(deck_resp.content)
    with zipfile.ZipFile(deck_path, "r") as zf:
        slides = sorted(n for n in zf.namelist() if n.startswith("ppt/slides/slide") and n.endswith(".xml"))
        assert len(slides) == 7  # 1 封面 + 6 核心出版图
        for idx_s, s in enumerate(slides, start=1):
            s_xml = zf.read(s).decode("utf-8")
            s_root = ET.fromstring(s_xml)
            if idx_s >= 2:
                assert "EditableVectorFigure" in s_xml
                assert len(s_root.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/main}custGeom")) >= 20


def test_manuscript_multi_format_exports_including_word(
    v07_env: tuple[TestClient, str, Path],
    tmp_path: Path,
) -> None:
    client, project_id, _ = v07_env

    # 1. Word (.docx) 含高清配图 + 三线表 + 真斜体
    docx_resp = client.post(
        f"/projects/{project_id}/manuscript/export",
        json={"format": "docx", "language": "zh", "include_figures": True},
    )
    assert docx_resp.status_code == 200
    docx_path = tmp_path / "WRKY_manuscript_zh.docx"
    docx_path.write_bytes(docx_resp.content)
    with zipfile.ZipFile(docx_path, "r") as zf:
        names = set(zf.namelist())
        assert "word/document.xml" in names
        assert "word/styles.xml" in names
        media = [n for n in names if n.startswith("word/media/")]
        assert len(media) >= 4
        doc_xml = zf.read("word/document.xml").decode("utf-8")
        ET.fromstring(doc_xml)
        assert "72" in doc_xml
        assert "Arabidopsis thaliana" in doc_xml
        assert "思源黑体 VF" in doc_xml
        assert "Times New Roman" in doc_xml
        assert "<w:i/>" in doc_xml
        assert "TODO" not in doc_xml and "TBD" not in doc_xml

    # 2. Markdown (.md)
    md_resp = client.post(
        f"/projects/{project_id}/manuscript/export",
        json={"format": "md", "language": "en", "include_figures": False},
    )
    assert md_resp.status_code == 200
    assert "## Materials & Methods" in md_resp.text
    assert "72" in md_resp.text

    # 3. LaTeX (.tex)
    tex_resp = client.post(
        f"/projects/{project_id}/manuscript/export",
        json={"format": "tex", "language": "en", "include_figures": False},
    )
    assert tex_resp.status_code == 200
    assert r"\documentclass" in tex_resp.text
    assert r"\textit{Arabidopsis thaliana}" in tex_resp.text
    assert r"\begin{thebibliography}" in tex_resp.text

    # 4. 可打印 HTML (.html)
    html_resp = client.post(
        f"/projects/{project_id}/manuscript/export",
        json={"format": "html", "language": "zh", "include_figures": True},
    )
    assert html_resp.status_code == 200
    assert "data:image/png;base64," in html_resp.text
    assert "<em>Arabidopsis thaliana</em>" in html_resp.text

    # 5. BibTeX (.bib)
    bib_resp = client.post(
        f"/projects/{project_id}/manuscript/export",
        json={"format": "bib", "language": "en"},
    )
    assert bib_resp.status_code == 200
    assert "@article{eddy2011hmmer" in bib_resp.text


def test_auto_fetch_provider_models_all_protocols(
    v07_env: tuple[TestClient, str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 Magpie 风格模型拉取：models.dev 规范命名、未带版本 URL 探测、分页、过滤非对话模型、Gemini 配对与密钥复用。"""
    import genekin.ai.catalog as catalog_mod

    client, _, _ = v07_env
    # 重置进程级 catalog 缓存，保证测试确定性
    monkeypatch.setattr(catalog_mod, "_CATALOG_MEM", None)
    monkeypatch.setattr(catalog_mod, "_CATALOG_MEM_AT", 0.0)
    monkeypatch.setattr(catalog_mod, "_LAST_FETCH_FAIL_AT", 0.0)

    mock_models_dev = {
        "deepseek": {
            "models": {
                "deepseek-flash": {
                    "name": "DeepSeek V4.1 Flash 1214",
                    "release_date": "2026-12-14",
                    "modalities": {"output": ["text"]},
                },
                "deepseek-v4-pro": {
                    "name": "DeepSeek V4 Pro",
                    "release_date": "2026-08-13",
                    "modalities": {"output": ["text"]},
                },
            }
        }
    }

    async def fake_get(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        req = httpx.Request("GET", url)
        headers = kwargs.get("headers", {})
        if "models.dev/api.json" in url:
            return httpx.Response(200, request=req, json=mock_models_dev)
        if "anthropic" in url:
            assert headers.get("x-api-key") == "sk-ant-models"
            assert headers.get("anthropic-version") == "2023-06-01"
            if "after_id=claude-opus-5-5" in url:
                return httpx.Response(
                    200,
                    request=req,
                    json={
                        "data": [{"id": "claude-haiku-5-5", "display_name": "Claude Haiku 5.5"}],
                        "has_more": False,
                    },
                )
            return httpx.Response(
                200,
                request=req,
                json={
                    "data": [
                        {"id": "claude-sonnet-5-5", "display_name": "Claude Sonnet 5.5"},
                        {"id": "claude-opus-5-5", "display_name": "Claude Opus 5.5"},
                    ],
                    "has_more": True,
                    "last_id": "claude-opus-5-5",
                },
            )
        if "generativelanguage.googleapis.com" in url:
            assert headers.get("x-goog-api-key") == "AIza-models"
            if "pageToken=p2" in url:
                return httpx.Response(
                    200,
                    request=req,
                    json={
                        "models": [
                            {
                                "name": "models/gemini-4-neon",
                                "displayName": "Gemini 4 Neon",
                                "supportedGenerationMethods": ["generateContent"],
                            }
                        ]
                    },
                )
            return httpx.Response(
                200,
                request=req,
                json={
                    "models": [
                        {
                            "name": "models/gemini-helium",
                            "displayName": "Gemini Helium",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                        {
                            "name": "models/text-embedding-004",
                            "displayName": "Text Embedding 004",
                            "supportedGenerationMethods": ["embedContent"],
                        },
                        {
                            "name": "models/gemini-2.5-flash-preview-tts",
                            "displayName": "Gemini TTS",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                    ],
                    "nextPageToken": "p2",
                },
            )
        assert headers.get("Authorization") == "Bearer sk-saved-ds"
        return httpx.Response(
            200,
            request=req,
            json={
                "data": [
                    {"id": "deepseek-v4-pro"},
                    {"id": "deepseek-flash"},
                    {"id": "text-embedding-3-large"},
                    {"id": "whisper-1"},
                ]
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    # 1. 无密钥时返回 models.dev 官方目录（最新日期优先）
    r_empty = client.post("/settings/ai/models", json={"provider_name": "deepseek"})
    assert r_empty.status_code == 200
    b_empty = r_empty.json()
    assert b_empty["ok"] is False
    assert b_empty["source"] == "catalog_sync"
    assert b_empty["models"][:2] == ["deepseek-flash", "deepseek-v4-pro"]
    assert b_empty["model_items"][0]["name"] == "DeepSeek V4.1 Flash 1214"

    # 2. 保存 DeepSeek 密钥并传未带 /v1 的根地址，验证自动探测 /v1/models、过滤非对话模型与补全规范名称
    client.put("/settings/ai", json={"providers": {"deepseek": {"api_key": "sk-saved-ds"}}})
    r_ds = client.post(
        "/settings/ai/models",
        json={"provider_name": "deepseek", "base_url": "https://api.deepseek.com"},
    )
    assert r_ds.status_code == 200
    d_ds = r_ds.json()
    assert d_ds["ok"] is True
    assert d_ds["source"] == "live_api"
    assert d_ds["models"] == ["deepseek-flash", "deepseek-v4-pro"]
    assert d_ds["default_model"] == "deepseek-flash"
    assert d_ds["model_items"][0]["name"] == "DeepSeek V4.1 Flash 1214"
    assert "text-embedding-3-large" not in d_ds["models"]
    assert "whisper-1" not in d_ds["models"]

    # 3. Anthropic 原生：验证 has_more + last_id 自动翻页与 display_name 保留
    r_ant = client.post(
        "/settings/ai/models",
        json={"provider_name": "anthropic", "api_key": "sk-ant-models"},
    )
    assert r_ant.status_code == 200
    d_ant = r_ant.json()
    assert d_ant["ok"] is True
    assert set(d_ant["models"]) == {"claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"}
    ant_names = {item["id"]: item["name"] for item in d_ant["model_items"]}
    assert ant_names["claude-sonnet-5-5"] == "Claude Sonnet 5.5"

    # 4. Google Gemini（即使用户按默认 openai_compatible + /v1beta/openai 配置，也自动配对原生 /v1beta/models + 分页 + 剥离 models/ + 过滤 embedding/TTS）
    r_gem = client.post(
        "/settings/ai/models",
        json={
            "provider_name": "gemini",
            "protocol": "openai_compatible",
            "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
            "api_key": "AIza-models",
        },
    )
    assert r_gem.status_code == 200
    d_gem = r_gem.json()
    assert d_gem["ok"] is True
    assert set(d_gem["models"]) == {"gemini-helium", "gemini-4-neon"}
    assert "text-embedding-004" not in d_gem["models"]
    assert "gemini-2.5-flash-preview-tts" not in d_gem["models"]
    assert all(not m.startswith("models/") for m in d_gem["models"])

    # 清理测试密钥
    client.put("/settings/ai", json={"providers": {"deepseek": {"clear_api_key": True}}})


def test_non_arabidopsis_ensembl_and_refseq_id_mapping(tmp_path: Path) -> None:
    """验证非拟南芥基因组（Ensembl/RAP-DB 水稻 Os01t...-01 与 RefSeq XP_...）的 M1 去冗余与 M2 坐标映射。"""
    from genekin.engine.dag_runner import _build_gff3_tx_to_gene_map, _infer_gene_key
    from genekin.modules.m2_identify import _parse_gff3_loci, _resolve_locus

    gff = tmp_path / "rice_and_refseq.gff3"
    gff.write_text(
        "##gff-version 3\n"
        "##sequence-region 1 1 43270923\n"
        "1\tRAP\tgene\t2983\t10815\t.\t+\t.\tID=gene:Os01g0100100;gene_id=Os01g0100100\n"
        "1\tRAP\tmRNA\t2983\t10815\t.\t+\t.\tID=transcript:Os01t0100100-01;Parent=gene:Os01g0100100\n"
        "1\tRAP\tmRNA\t3100\t10815\t.\t+\t.\tID=transcript:Os01t0100100-02;Parent=gene:Os01g0100100\n"
        "2\tRefSeq\tgene\t5000\t9000\t.\t-\t.\tID=gene-LOC100;Name=LOC100\n"
        "2\tRefSeq\tmRNA\t5000\t9000\t.\t-\t.\tID=rna-XM_001.1;Parent=gene-LOC100\n"
        "2\tRefSeq\tCDS\t5200\t8800\t.\t-\t0\tID=cds-XP_001.1;Parent=rna-XM_001.1;protein_id=XP_001.1\n",
        encoding="utf-8",
    )

    tx_map = _build_gff3_tx_to_gene_map(gff)
    assert _infer_gene_key("Os01t0100100-01", "Os01t0100100-01 gene:Os01g0100100", tx_map) == "Os01g0100100"
    assert _infer_gene_key("Os01t0100100-02", "Os01t0100100-02 gene:Os01g0100100", tx_map) == "Os01g0100100"
    assert _infer_gene_key("XP_001.1", "XP_001.1 protein", tx_map) == "gene-LOC100"

    loci = _parse_gff3_loci(gff)
    tx1, g1, loc1 = _resolve_locus("Os01t0100100-01", loci)
    assert tx1 == "Os01t0100100-01"
    assert g1 == "Os01g0100100"
    assert loc1 is not None and loc1.chrom == "1" and loc1.start == 2983

    tx2, g2, loc2 = _resolve_locus("XP_001.1", loci)
    assert tx2 == "XP_001.1"
    assert loc2 is not None and loc2.chrom == "2" and loc2.start == 5000
