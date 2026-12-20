"""GeneKin FastAPI 主应用（REST + WebSocket，桌面单机与远程 Linux 同构）。"""

from __future__ import annotations

import asyncio
import csv
import json
import os
import sys
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from genekin import __version__
from genekin.ai.catalog import set_catalog_cache_dir
from genekin.ai.client import (
    assemble_grounded_context,
    fetch_provider_models,
    interpret_with_ai,
    test_provider_connection,
)
from genekin.ai.providers import AIProviderPreset, get_provider_preset, infer_protocol, list_provider_presets
from genekin.ai.qa_engine import answer_analysis_question
from genekin.config import Settings, get_settings
from genekin.contracts.ai import (
    AIChatRequest,
    AIChatResponse,
    AIInterpretRequest,
    AIInterpretResponse,
    AIModelListRequest,
    AIModelListResponse,
    AIProviderConfig,
    AISettingsPublicView,
    AISettingsUpdateRequest,
    AITestConnectionRequest,
    AITestConnectionResponse,
)
from genekin.contracts.pipeline import DAGRunStatus, PipelineEvent, StepId
from genekin.contracts.plot import CanvasSpec, FigureType, PlotSpec, build_default_plot_specs
from genekin.contracts.workspace import (
    FileChecksum,
    InputAsset,
    ProjectCreateRequest,
    ProjectMetadata,
    ProjectSummary,
)
from genekin.engine.dag_runner import DAGRunner, STEP_SPECS, compute_file_hashes
from genekin.engine.tool_detector import ToolInfo, detect_all_tools, get_bundled_bin_dir
from genekin.exports import (
    SlideFigureItem,
    build_manuscript_draft,
    export_apple_hig_html_report,
    export_figure_to_pptx,
    export_manuscript_bibtex,
    export_manuscript_docx,
    export_manuscript_html,
    export_manuscript_latex,
    export_manuscript_markdown,
    export_project_excel,
    export_project_figures_deck_pptx,
    export_ro_crate_metadata,
)
from genekin.modules.pangenome import run_pangenome_analysis
from genekin.plotting import (
    render_composite_figure,
    render_kaks_figure,
    render_pangenome_figure,
    render_phylo_figure,
    render_promoter_figure,
    render_properties_figure,
    render_synteny_figure,
)
from genekin.storage.sqlite_store import SQLiteStore


class RunPipelineRequest(BaseModel):
    """触发全流程或单步重跑请求。"""

    steps: list[StepId] | None = None
    force: bool = False


class PlotSpecPatchRequest(BaseModel):
    """交互式修图或自然语言控图增量更新。"""

    patch: dict[str, Any] = Field(default_factory=dict)


class ManuscriptDraftRequest(BaseModel):
    """中英文论文 Methods & Results 草稿生成请求。"""

    language: str = Field(default="zh", pattern="^(zh|en)$")
    provider: AIProviderConfig | None = None


class ManuscriptExportRequest(BaseModel):
    """多格式论文初稿导出请求（Word .docx / Markdown .md / LaTeX .tex / HTML .html / BibTeX .bib）。"""

    format: str = Field(default="docx", pattern="^(docx|md|tex|html|bib)$")
    language: str = Field(default="zh", pattern="^(zh|en)$")
    include_figures: bool = True
    methods: str | None = None
    results: str | None = None
    bibtex: str | None = None
    mode: str | None = None


class PangenomeRunRequest(BaseModel):
    """V2 泛基因家族分析请求。"""

    input_dir: str = Field(min_length=1)
    mode: str = Field(default="assemblies", pattern="^(assemblies|proteomes)$")
    min_pident: float = Field(default=55.0, ge=20.0, le=100.0)
    min_cov: float = Field(default=0.45, ge=0.1, le=1.0)


class ConnectionHub:
    """按 project_id 管理 WebSocket 订阅连接的事件广播中心。"""

    def __init__(self) -> None:
        self._sockets: dict[str, set[WebSocket]] = defaultdict(set)

    async def connect(self, project_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self._sockets[project_id].add(ws)

    def disconnect(self, project_id: str, ws: WebSocket) -> None:
        self._sockets[project_id].discard(ws)

    async def broadcast(self, event: PipelineEvent) -> None:
        dead: list[WebSocket] = []
        payload = event.model_dump_json()
        for ws in list(self._sockets.get(event.project_id, ())):
            try:
                await ws.send_text(payload)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self._sockets[event.project_id].discard(ws)


def _locate_examples_root() -> Path:
    """定位内置示范数据集根目录（优先打包资源目录，其次开发态仓库 examples/）。"""
    env_dir = os.environ.get("GENEKIN_EXAMPLES_DIR")
    if env_dir:
        p = Path(env_dir).expanduser()
        if p.is_dir():
            return p
    exe = Path(sys.executable).resolve()
    for parent in exe.parents[:4]:
        cand = parent / "examples"
        if cand.is_dir():
            return cand
    return Path(__file__).resolve().parents[4] / "examples"


def _locate_demo_assets() -> list[InputAsset]:
    """定位内置的拟南芥 TAIR10 WRKY 公开示范集。"""
    demo_dir = _locate_examples_root() / "atwrky_tair10"
    assets: list[InputAsset] = []
    mappings = (
        ("protein_fasta", demo_dir / "AtWRKY_TAIR10_proteins.faa"),
        ("gff3", demo_dir / "AtWRKY_TAIR10_genes.gff3"),
        ("hmm_profile", demo_dir / "PF03106_WRKY.hmm"),
        ("cds_fasta", demo_dir / "AtWRKY_TAIR10_cds.fna"),
        ("promoter_fasta", demo_dir / "AtWRKY_TAIR10_promoters_2kb.fna"),
    )
    for role, file_path in mappings:
        if file_path.is_file():
            hashes = compute_file_hashes(file_path)
            assets.append(
                InputAsset(
                    role=role,
                    path=str(file_path),
                    checksum=FileChecksum(**hashes),
                )
            )
    return assets


def create_app(settings: Settings | None = None) -> FastAPI:
    """工厂函数构建 FastAPI 实例，便于测试隔离注入临时 data_dir。"""
    cfg = settings or get_settings()
    cfg.ensure_dirs()
    set_catalog_cache_dir(cfg.data_dir / "cache")
    store = SQLiteStore(cfg.db_path)
    runner = DAGRunner(store)
    hub = ConnectionHub()

    app = FastAPI(
        title="GeneKin Local-First Bioinformatics API",
        version=__version__,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.settings = cfg
    app.state.store = store
    app.state.runner = runner
    app.state.hub = hub

    @app.get("/health")
    async def health() -> dict[str, Any]:
        bundled_bin = get_bundled_bin_dir()
        runtime_mode = os.environ.get(
            "GENEKIN_RUNTIME_MODE",
            "bundled" if bundled_bin is not None else "dev",
        )
        return {
            "status": "ok",
            "service": "genekin-backend",
            "version": __version__,
            "data_dir": str(cfg.data_dir),
            "runtime_mode": runtime_mode,
            "bundled_bin_dir": str(bundled_bin) if bundled_bin is not None else None,
        }

    @app.get("/system/tools", response_model=list[ToolInfo])
    async def list_tools() -> list[ToolInfo]:
        return await asyncio.to_thread(detect_all_tools)

    @app.get("/settings/ai/providers", response_model=list[AIProviderPreset])
    async def get_ai_provider_presets() -> list[AIProviderPreset]:
        return list_provider_presets()

    @app.get("/settings/ai", response_model=AISettingsPublicView)
    async def get_ai_settings() -> AISettingsPublicView:
        return store.get_ai_settings_public()

    @app.put("/settings/ai", response_model=AISettingsPublicView)
    async def update_ai_settings(req: AISettingsUpdateRequest) -> AISettingsPublicView:
        store.update_ai_settings(req)
        return store.get_ai_settings_public()

    @app.post("/settings/ai/test", response_model=AITestConnectionResponse)
    async def test_ai_settings(req: AITestConnectionRequest) -> AITestConnectionResponse:
        pid = req.provider_name.strip().lower()
        stored = store.get_ai_settings_stored()
        saved = stored.providers.get(pid)
        preset = get_provider_preset(pid)
        base_url = (
            (req.base_url or "").strip()
            or (saved.base_url if saved else "")
            or (preset.base_url if preset else "")
        )
        model = (
            (req.model or "").strip()
            or (saved.model if saved else "")
            or (preset.default_model if preset else "")
        )
        api_key = (req.api_key or "").strip() or (saved.api_key if saved else "")
        protocol = infer_protocol(
            pid,
            base_url,
            req.protocol or (saved.protocol if saved else None),
        )
        cfg_obj = AIProviderConfig(
            provider_name=pid,
            protocol=protocol,
            base_url=base_url,
            model=model,
            api_key=api_key,
            temperature=stored.temperature,
            privacy_policy=stored.privacy_policy,
        )
        return await test_provider_connection(cfg_obj)

    @app.post("/settings/ai/models", response_model=AIModelListResponse)
    async def list_ai_provider_models(req: AIModelListRequest) -> AIModelListResponse:
        pid = req.provider_name.strip().lower()
        stored = store.get_ai_settings_stored()
        saved = stored.providers.get(pid)
        preset = get_provider_preset(pid)
        base_url = (
            (req.base_url or "").strip()
            or (saved.base_url if saved else "")
            or (preset.base_url if preset else "")
        )
        model = (saved.model if saved else "") or (preset.default_model if preset else "")
        api_key = (req.api_key or "").strip() or (saved.api_key if saved else "")
        protocol = infer_protocol(
            pid,
            base_url,
            req.protocol or (saved.protocol if saved else None),
        )
        cfg_obj = AIProviderConfig(
            provider_name=pid,
            protocol=protocol,
            base_url=base_url,
            model=model,
            api_key=api_key,
            temperature=stored.temperature,
            privacy_policy=stored.privacy_policy,
        )
        return await fetch_provider_models(cfg_obj)

    @app.get("/pipeline/specs")
    async def get_pipeline_specs() -> list[dict[str, Any]]:
        return [spec.model_dump() for spec in STEP_SPECS]

    @app.get("/projects", response_model=list[ProjectSummary])
    async def list_projects() -> list[ProjectSummary]:
        return store.list_projects()

    @app.post("/projects", response_model=ProjectMetadata)
    async def create_project(req: ProjectCreateRequest) -> ProjectMetadata:
        project_id = f"proj_{uuid.uuid4().hex[:10]}"
        workspace_dir = cfg.projects_root / project_id
        for sub in ("inputs", "cache", "plots", "ai", "exports"):
            (workspace_dir / sub).mkdir(parents=True, exist_ok=True)

        assets = list(req.assets)
        pfam_ids = list(req.pfam_ids)
        if req.use_demo_dataset:
            assets = _locate_demo_assets()
            if not pfam_ids:
                pfam_ids = ["PF03106"]

        project = ProjectMetadata(
            project_id=project_id,
            name=req.name,
            species_name=req.species_name,
            family_name=req.family_name,
            pfam_ids=pfam_ids,
            mode=req.mode,
            workspace_dir=str(workspace_dir),
            assets=assets,
        )
        store.save_project(project)
        for spec in build_default_plot_specs(project.family_name):
            store.save_plot_spec(project_id, spec)
        (workspace_dir / "project.json").write_text(
            project.model_dump_json(indent=2),
            encoding="utf-8",
        )
        return project

    @app.get("/projects/{project_id}", response_model=ProjectMetadata)
    async def get_project(project_id: str) -> ProjectMetadata:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        return project

    @app.delete("/projects/{project_id}")
    async def delete_project(project_id: str) -> dict[str, Any]:
        deleted = store.delete_project(project_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        return {"deleted": True, "project_id": project_id}

    class AttachAssetRequest(BaseModel):
        role: str
        path: str

    @app.post("/projects/{project_id}/assets", response_model=ProjectMetadata)
    async def attach_project_asset(project_id: str, req: AttachAssetRequest) -> ProjectMetadata:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        p = Path(req.path).expanduser()
        checksum = FileChecksum(**compute_file_hashes(p)) if p.is_file() else None
        remaining = [a for a in project.assets if a.role != req.role]
        remaining.append(InputAsset(role=req.role, path=str(p), checksum=checksum))
        project.assets = remaining
        store.save_project(project)
        return project

    _STEP_TABLE_MAP: dict[str, tuple[str, str]] = {
        "M2": ("M2_identify", "id_map.tsv"),
        "M3": ("M3_properties", "physicochemical_properties.tsv"),
        "M6": ("M6_synteny", "synteny_pairs.tsv"),
        "M7": ("M7_selection", "kaks_results.tsv"),
        "M8": ("M8_promoter", "promoter_cis_elements.tsv"),
        "M9": ("M9_expression", "expression_tau.tsv"),
    }

    @app.get("/projects/{project_id}/steps/{step_id}/table")
    async def get_step_table(project_id: str, step_id: str) -> dict[str, Any]:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        target = _STEP_TABLE_MAP.get(step_id.upper())
        if target is None:
            return {"step_id": step_id, "columns": [], "rows": []}
        tsv_path = Path(project.workspace_dir) / "cache" / target[0] / target[1]
        if not tsv_path.is_file():
            return {"step_id": step_id, "columns": [], "rows": []}
        with tsv_path.open("r", encoding="utf-8") as fh:
            reader = csv.DictReader(fh, delimiter="\t")
            columns = list(reader.fieldnames or [])
            rows = [dict(r) for r in reader]
        return {"step_id": step_id, "columns": columns, "rows": rows}

    @app.get("/projects/{project_id}/dag", response_model=DAGRunStatus)
    async def get_project_dag(project_id: str) -> DAGRunStatus:
        if store.get_project(project_id) is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        return runner.get_dag_status(project_id)

    @app.post("/projects/{project_id}/run", response_model=DAGRunStatus)
    async def run_project_pipeline(project_id: str, req: RunPipelineRequest) -> DAGRunStatus:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        return await runner.run_pipeline(
            project=project,
            target_steps=req.steps,
            force=req.force,
            publish=hub.broadcast,
        )

    @app.get("/projects/{project_id}/plots", response_model=list[PlotSpec])
    async def list_project_plots(project_id: str) -> list[PlotSpec]:
        if store.get_project(project_id) is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        return store.list_plot_specs(project_id)

    @app.patch("/projects/{project_id}/plots/{figure_id}", response_model=PlotSpec)
    async def patch_plot_spec(
        project_id: str,
        figure_id: str,
        req: PlotSpecPatchRequest,
    ) -> PlotSpec:
        updated = store.update_plot_spec_patch(project_id, figure_id, req.patch)
        if updated is None:
            raise HTTPException(status_code=404, detail=f"PlotSpec not found: {figure_id}")
        return updated

    _PLOT_DATA_MAP: dict[str, tuple[str, str]] = {
        "fig1_composite": ("M5_structure", "composite_data.json"),
        "fig2_phylo": ("M5_structure", "composite_data.json"),
        "fig3_circos": ("M6_synteny", "synteny_plot_data.json"),
        "fig5_kaks": ("M7_selection", "kaks_plot_data.json"),
        "fig6_promoter_expr": ("M8_promoter", "promoter_plot_data.json"),
    }

    def _load_figure_payload(project: ProjectMetadata, figure_id: str) -> dict[str, Any] | None:
        ws = Path(project.workspace_dir)
        if figure_id == "fig_m3_properties":
            tsv_path = ws / "cache" / "M3_properties" / "physicochemical_properties.tsv"
            sum_path = ws / "cache" / "M3_properties" / "physicochemical_summary.json"
            if not tsv_path.is_file():
                return None
            rows: list[dict[str, Any]] = []
            with tsv_path.open("r", encoding="utf-8") as fh:
                for row in csv.DictReader(fh, delimiter="\t"):
                    rows.append(
                        {
                            "gene_id": row["gene_id"],
                            "length_aa": int(float(row["length_aa"])),
                            "mw_kda": float(row["mw_kda"]),
                            "pi": float(row["pi"]),
                            "instability_index": float(row["instability_index"]),
                            "stable": row["stable"].lower() == "true",
                            "gravy": float(row["gravy"]),
                        }
                    )
            summary = json.loads(sum_path.read_text(encoding="utf-8")) if sum_path.is_file() else {}
            steps_map = store.get_step_runs(project.project_id)
            m2_sum = steps_map[StepId.M2_IDENTIFY].summary if StepId.M2_IDENTIFY in steps_map else {}
            return {
                "figure_id": figure_id,
                "ready": True,
                "rows": rows,
                "chrom_distribution": m2_sum.get("chrom_distribution", {}),
                "summary": summary,
            }
        target = _PLOT_DATA_MAP.get(figure_id)
        if target is None:
            return None
        data_file = ws / "cache" / target[0] / target[1]
        if not data_file.is_file():
            return None
        payload = json.loads(data_file.read_text(encoding="utf-8"))
        payload["ready"] = True
        return payload

    def _resolve_plot_spec(project: ProjectMetadata, figure_id: str) -> PlotSpec | None:
        spec = store.get_plot_spec(project.project_id, figure_id)
        if spec is not None:
            return spec
        if figure_id == "fig_m3_properties":
            return PlotSpec(
                figure_id="fig_m3_properties",
                figure_type=FigureType.KAKS_DIST,
                title=f"{project.family_name} Chromosomal Counts & Protein Physicochemical Profile",
                canvas=CanvasSpec(preset="double_column", width_mm=175.0, height_mm=78.0),
            )
        return None

    def _render_figure_to_file(
        figure_id: str,
        plot_data: dict[str, Any],
        spec: PlotSpec,
        out_path: Path,
        fmt: str,
        *,
        preview_dpi: int | None = None,
    ) -> Path:
        if figure_id == "fig1_composite":
            if preview_dpi is not None:
                preview_spec = spec.model_copy(deep=True)
                preview_spec.canvas.dpi = preview_dpi
                return render_composite_figure(plot_data, preview_spec, out_path, fmt)
            return render_composite_figure(plot_data, spec, out_path, fmt)
        renderer_map = {
            "fig_m3_properties": render_properties_figure,
            "fig2_phylo": render_phylo_figure,
            "fig3_circos": render_synteny_figure,
            "fig5_kaks": render_kaks_figure,
            "fig6_promoter_expr": render_promoter_figure,
        }
        fn = renderer_map.get(figure_id)
        if fn is None:
            raise HTTPException(status_code=400, detail=f"Rendering not supported for {figure_id}")
        return fn(plot_data, spec, out_path, fmt, preview_dpi=preview_dpi)

    @app.get("/projects/{project_id}/plots/{figure_id}/data")
    async def get_plot_data(project_id: str, figure_id: str) -> dict[str, Any]:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        payload = _load_figure_payload(project, figure_id)
        if payload is None:
            return {"figure_id": figure_id, "ready": False}
        return payload

    @app.get("/projects/{project_id}/plots/{figure_id}/preview")
    async def preview_plot(project_id: str, figure_id: str) -> FileResponse:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        spec = _resolve_plot_spec(project, figure_id)
        if spec is None:
            raise HTTPException(status_code=404, detail=f"PlotSpec not found: {figure_id}")
        plot_data = _load_figure_payload(project, figure_id)
        if plot_data is None:
            raise HTTPException(status_code=409, detail=f"Plot source data not ready for {figure_id}; run pipeline first.")
        out_path = Path(project.workspace_dir) / "plots" / f"{figure_id}_preview.png"
        await asyncio.to_thread(
            _render_figure_to_file,
            figure_id,
            plot_data,
            spec,
            out_path,
            "png",
            preview_dpi=220,
        )
        return FileResponse(
            path=str(out_path),
            media_type="image/png",
            headers={"Cache-Control": "no-store"},
        )

    def _figure_caption_meta(
        project: ProjectMetadata,
        steps: dict[StepId, StepRunRecord],
        figure_id: str,
    ) -> tuple[str, str]:
        """为单图 PPTX 或论文 Word 插图生成准确溯源图题与简明图注。"""
        m2 = steps[StepId.M2_IDENTIFY].summary if StepId.M2_IDENTIFY in steps else {}
        m3 = steps[StepId.M3_PROPERTIES].summary if StepId.M3_PROPERTIES in steps else {}
        m4 = steps[StepId.M4_PHYLOGENY].summary if StepId.M4_PHYLOGENY in steps else {}
        m5 = steps[StepId.M5_STRUCTURE].summary if StepId.M5_STRUCTURE in steps else {}
        m6 = steps[StepId.M6_SYNTENY].summary if StepId.M6_SYNTENY in steps else {}
        m7 = steps[StepId.M7_SELECTION].summary if StepId.M7_SELECTION in steps else {}
        m8 = steps[StepId.M8_PROMOTER].summary if StepId.M8_PROMOTER in steps else {}
        sp = project.species_name
        fam = project.family_name
        mapping: dict[str, tuple[str, str]] = {
            "fig_m3_properties": (
                f"{fam} Chromosomal Counts & Physicochemical Profile",
                f"{sp} {fam} ({m2.get('confirmed_count', '-')} members): length {m3.get('length_aa_min', '-')}–{m3.get('length_aa_max', '-')} aa, mean pI = {m3.get('pi_mean', '-')}, mean GRAVY = {m3.get('gravy_mean', '-')}.",
            ),
            "fig2_phylo": (
                f"{fam} Maximum-Likelihood Phylogeny & Subfamilies",
                f"{sp} {fam} ML tree ({m4.get('tree_engine', 'FastTree 2')}, {m4.get('trimmed_columns', '-')} trimmed sites, {m4.get('high_support_nodes_pct', '-')}% nodes with support ≥ 70%).",
            ),
            "fig1_composite": (
                f"{fam} Phylogeny, Conserved Domains & Exon-Intron Structure",
                f"Integrated 5'→3' gene structure ({m5.get('min_exons', '-')}–{m5.get('max_exons', '-')} exons), Pfam domains ({', '.join(project.pfam_ids) or 'HMM'}), and ML phylogeny across {m2.get('confirmed_count', '-')} {sp} {fam} members.",
            ),
            "fig3_circos": (
                f"{fam} Intraspecific Synteny & Gene Duplication (TBtools Style)",
                f"TBtools-style intraspecific synteny and gene density atlas for {sp} {fam}: {m6.get('total_homolog_pairs', '-')} homologous pairs, dominant mode = {str(m6.get('dominant_duplication_mode', '-')).replace('_', '/')}.",
            ),
            "fig5_kaks": (
                f"{fam} Ka/Ks Selection Pressure & Ks Saturation Analysis",
                f"Nei-Gojobori JC-corrected Ka/Ks across {sp} {fam} paralogs: median valid Ka/Ks = {m7.get('kaks_median', '-')}, WGD anchor median Ks = {m7.get('wgd_anchor_ks_median', '-')}, saturated (Ks > 2.0) pairs = {m7.get('saturated_pairs', '-')}.",
            ),
            "fig6_promoter_expr": (
                f"{fam} Upstream 2 kb Promoter Cis-Regulatory Elements",
                f"Promoter cis-element enrichment across {m8.get('promoters_scanned', m2.get('confirmed_count', '-'))} {sp} {fam} genes (empirical GC = {m8.get('gc_content_pct', '-')}%, repeat-masked {m8.get('masked_pct', '-')}%).",
            ),
        }
        return mapping.get(figure_id, (f"{fam} {figure_id}", f"{sp} {fam} figure generated by GeneKin v{__version__}."))

    def _collect_project_rendered_figures(
        project: ProjectMetadata,
        steps: dict[StepId, StepRunRecord],
        *,
        dpi: int = 300,
        fmt: str = "png",
    ) -> list[tuple[str, str, Path, str]]:
        """渲染并收集项目全部已就绪图件，返回 [(figure_id, title, file_path, caption), ...]。"""
        order = (
            "fig_m3_properties",
            "fig2_phylo",
            "fig1_composite",
            "fig3_circos",
            "fig5_kaks",
            "fig6_promoter_expr",
        )
        out: list[tuple[str, str, Path, str]] = []
        plots_dir = Path(project.workspace_dir) / "plots"
        plots_dir.mkdir(parents=True, exist_ok=True)
        ext = fmt.lower()
        for fid in order:
            plot_data = _load_figure_payload(project, fid)
            spec = _resolve_plot_spec(project, fid)
            if plot_data is None or spec is None:
                continue
            fig_path = plots_dir / (f"{fid}_deck.svg" if ext == "svg" else f"{fid}_deck_{dpi}dpi.png")
            _render_figure_to_file(fid, plot_data, spec, fig_path, ext, preview_dpi=dpi if ext == "png" else None)
            title, caption = _figure_caption_meta(project, steps, fid)
            out.append((fid, title, fig_path, caption))

        pan_json = Path(project.workspace_dir) / "cache" / "V2_pangenome" / "pangenome_plot_data.json"
        if pan_json.is_file():
            pan_data = json.loads(pan_json.read_text(encoding="utf-8"))
            specs = store.list_plot_specs(project.project_id)
            base_spec = specs[0] if specs else build_default_plot_specs(project.family_name)[0]
            pan_path = plots_dir / ("v2_pangenome_atlas_deck.svg" if ext == "svg" else f"v2_pangenome_atlas_deck_{dpi}dpi.png")
            render_pangenome_figure(pan_data, base_spec, pan_path, ext)
            out.append(
                (
                    "v2_pangenome_atlas",
                    f"{project.family_name} Pan-Genome PAV / CNV & Heaps Openness",
                    pan_path,
                    f"Cross-accession PAV/CNV matrix and Heaps law openness curve for {project.species_name} {project.family_name}.",
                )
            )
        return out

    @app.post("/projects/{project_id}/plots/{figure_id}/export")
    async def export_plot(
        project_id: str,
        figure_id: str,
        fmt: str = Query(default="pdf", pattern="^(pdf|svg|png|pptx)$"),
    ) -> FileResponse:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        spec = _resolve_plot_spec(project, figure_id)
        if spec is None:
            raise HTTPException(status_code=404, detail=f"PlotSpec not found: {figure_id}")
        plot_data = _load_figure_payload(project, figure_id)
        if plot_data is None:
            raise HTTPException(status_code=409, detail=f"Plot source data not ready for {figure_id}; run pipeline first.")
        if fmt == "pptx":
            svg_path = Path(project.workspace_dir) / "plots" / f"{figure_id}_pptx_src.svg"
            out_path = Path(project.workspace_dir) / "plots" / f"{figure_id}.pptx"
            steps = store.get_step_runs(project_id)
            title, caption = _figure_caption_meta(project, steps, figure_id)
            await asyncio.to_thread(
                _render_figure_to_file,
                figure_id,
                plot_data,
                spec,
                svg_path,
                "svg",
            )
            await asyncio.to_thread(
                export_figure_to_pptx,
                svg_path,
                out_path,
                title=title,
                subtitle=f"{project.species_name} · {project.family_name} · GeneKin v{__version__}",
                caption=caption,
                species_name=project.species_name,
                svg_path=svg_path,
            )
            return FileResponse(
                path=str(out_path),
                media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                filename=f"{project.family_name}_{figure_id}.pptx",
            )
        out_path = Path(project.workspace_dir) / "plots" / f"{figure_id}.{fmt}"
        await asyncio.to_thread(_render_figure_to_file, figure_id, plot_data, spec, out_path, fmt)
        media_map = {
            "pdf": "application/pdf",
            "svg": "image/svg+xml",
            "png": "image/png",
        }
        return FileResponse(
            path=str(out_path),
            media_type=media_map[fmt],
            filename=f"{project.family_name}_{figure_id}.{fmt}",
        )

    @app.post("/projects/{project_id}/ai/interpret", response_model=AIInterpretResponse)
    async def ai_interpret(project_id: str, req: AIInterpretRequest) -> AIInterpretResponse:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        steps = store.get_step_runs(project_id)
        effective_provider = store.resolve_effective_provider(req.provider)
        eff_req = req.model_copy(update={"provider": effective_provider})
        policy = effective_provider.privacy_policy if effective_provider else None
        context = (
            assemble_grounded_context(project, steps, scope=req.scope, privacy_policy=policy)
            if policy
            else assemble_grounded_context(project, steps, scope=req.scope)
        )
        response = await interpret_with_ai(context, eff_req)
        for action in response.tool_actions:
            if action.get("tool") == "update_plot_spec" and isinstance(action.get("patch"), dict):
                store.update_plot_spec_patch(
                    project_id,
                    str(action.get("figure_id", "fig1_composite")),
                    action["patch"],
                )
        return response

    @app.post("/projects/{project_id}/ai/chat", response_model=AIChatResponse)
    async def ai_chat(project_id: str, req: AIChatRequest) -> AIChatResponse:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        steps = store.get_step_runs(project_id)
        plots = store.list_plot_specs(project_id)
        effective_provider = store.resolve_effective_provider(req.provider)
        response = await answer_analysis_question(project, steps, req, effective_provider, plots=plots)
        for action in response.tool_actions:
            if action.get("tool") == "update_plot_spec" and isinstance(action.get("patch"), dict):
                store.update_plot_spec_patch(
                    project_id,
                    str(action.get("figure_id", "fig1_composite")),
                    action["patch"],
                )
        return response

    @app.post("/projects/{project_id}/exports/excel")
    async def export_excel_endpoint(project_id: str) -> FileResponse:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        out_path = Path(project.workspace_dir) / "exports" / f"{project.family_name}_summary.xlsx"
        await asyncio.to_thread(export_project_excel, project, out_path)
        return FileResponse(
            path=str(out_path),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=out_path.name,
        )

    @app.post("/projects/{project_id}/exports/ro-crate")
    async def export_ro_crate_endpoint(project_id: str) -> FileResponse:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        steps = store.get_step_runs(project_id)
        out_path = Path(project.workspace_dir) / "exports" / "ro-crate-metadata.json"
        await asyncio.to_thread(export_ro_crate_metadata, project, steps, out_path)
        return FileResponse(
            path=str(out_path),
            media_type="application/ld+json",
            filename=out_path.name,
        )

    @app.post("/projects/{project_id}/exports/html-report")
    async def export_html_report_endpoint(project_id: str) -> FileResponse:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        steps = store.get_step_runs(project_id)
        specs = {s.figure_id: s for s in store.list_plot_specs(project_id)}
        out_path = Path(project.workspace_dir) / "exports" / f"{project.family_name}_report.html"
        await asyncio.to_thread(export_apple_hig_html_report, project, steps, specs, out_path)
        return FileResponse(
            path=str(out_path),
            media_type="text/html; charset=utf-8",
            filename=out_path.name,
        )

    @app.post("/projects/{project_id}/exports/figures-pptx")
    async def export_figures_pptx_deck_endpoint(project_id: str) -> FileResponse:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        steps = store.get_step_runs(project_id)
        rendered = await asyncio.to_thread(_collect_project_rendered_figures, project, steps, fmt="svg")
        if not rendered:
            raise HTTPException(status_code=409, detail="No figures are ready yet; please run the pipeline first.")
        slide_items = [
            SlideFigureItem(
                title=title,
                subtitle=f"{project.species_name} · {project.family_name} · GeneKin v{__version__}",
                image_path=svg_path,
                caption=caption,
                svg_path=svg_path,
            )
            for _, title, svg_path, caption in rendered
        ]
        out_path = Path(project.workspace_dir) / "exports" / f"{project.family_name}_figures_deck.pptx"
        await asyncio.to_thread(export_project_figures_deck_pptx, project, steps, slide_items, out_path)
        return FileResponse(
            path=str(out_path),
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            filename=out_path.name,
        )

    @app.post("/projects/{project_id}/manuscript/draft")
    async def manuscript_draft_endpoint(
        project_id: str,
        req: ManuscriptDraftRequest,
    ) -> dict[str, Any]:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        steps = store.get_step_runs(project_id)
        effective_provider = store.resolve_effective_provider(req.provider)
        return await build_manuscript_draft(
            project=project,
            steps=steps,
            language=req.language,
            provider=effective_provider,
        )

    @app.post("/projects/{project_id}/manuscript/export")
    async def manuscript_export_endpoint(
        project_id: str,
        req: ManuscriptExportRequest,
    ) -> FileResponse:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        steps = store.get_step_runs(project_id)
        if req.methods and req.results:
            base = await build_manuscript_draft(project=project, steps=steps, language=req.language, provider=None)
            draft = {
                "mode": req.mode or "edited_or_polished",
                "language": req.language,
                "methods": req.methods,
                "results": req.results,
                "bibtex": req.bibtex or base["bibtex"],
            }
        else:
            draft = await build_manuscript_draft(project=project, steps=steps, language=req.language, provider=None)

        figures: list[tuple[str, Path, str]] = []
        if req.include_figures and req.format in ("docx", "html"):
            rendered = await asyncio.to_thread(_collect_project_rendered_figures, project, steps, dpi=220)
            figures = [
                (f"Figure {idx}" if req.language == "en" else f"图 {idx}", png_path, f"{title}. {caption}")
                for idx, (_, title, png_path, caption) in enumerate(rendered, start=1)
            ]

        exports_dir = Path(project.workspace_dir) / "exports"
        stem = f"{project.family_name}_manuscript_{req.language}"
        if req.format == "docx":
            out_path = exports_dir / f"{stem}.docx"
            await asyncio.to_thread(export_manuscript_docx, project, steps, draft, out_path, figures=figures)
            media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        elif req.format == "tex":
            out_path = exports_dir / f"{stem}.tex"
            await asyncio.to_thread(export_manuscript_latex, project, steps, draft, out_path)
            media = "application/x-tex; charset=utf-8"
        elif req.format == "html":
            out_path = exports_dir / f"{stem}.html"
            await asyncio.to_thread(export_manuscript_html, project, steps, draft, out_path, figures=figures)
            media = "text/html; charset=utf-8"
        elif req.format == "bib":
            out_path = exports_dir / f"{stem}.bib"
            await asyncio.to_thread(export_manuscript_bibtex, draft, out_path)
            media = "application/x-bibtex; charset=utf-8"
        else:
            out_path = exports_dir / f"{stem}.md"
            await asyncio.to_thread(export_manuscript_markdown, project, steps, draft, out_path)
            media = "text/markdown; charset=utf-8"

        return FileResponse(path=str(out_path), media_type=media, filename=out_path.name)

    @app.get("/pangenome/presets")
    async def pangenome_presets() -> dict[str, Any]:
        manifest_path = _locate_examples_root() / "at_pangenome_27" / "manifest_27_accessions.tsv"
        local_asm_dir = Path.home() / "Downloads" / "GeneKin" / "arabidopsis_pangenome_27" / "assemblies"
        staged_files = (
            sorted(p.name for p in local_asm_dir.glob("*.fna"))
            if local_asm_dir.is_dir()
            else []
        )
        total_manifest = 0
        if manifest_path.is_file():
            total_manifest = max(0, len(manifest_path.read_text(encoding="utf-8").splitlines()) - 1)
        return {
            "paper": "Igolkina et al. (2025), Nature Genetics, DOI: 10.1038/s41588-025-02293-0",
            "bioproject": "PRJEB73474",
            "total_manifest_accessions": total_manifest,
            "default_local_dir": str(local_asm_dir),
            "staged_assembly_count": len(staged_files),
            "staged_files": staged_files,
        }

    @app.post("/projects/{project_id}/pangenome/run")
    async def run_project_pangenome(
        project_id: str,
        req: PangenomeRunRequest,
    ) -> dict[str, Any]:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        out_dir = Path(project.workspace_dir) / "cache" / "V2_pangenome"
        try:
            summary, guardrails, artifacts = await asyncio.to_thread(
                run_pangenome_analysis,
                project,
                Path(req.input_dir),
                out_dir,
                req.mode,
                req.min_pident,
                req.min_cov,
            )
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "summary": summary,
            "guardrails": [g.model_dump() for g in guardrails],
            "artifacts": artifacts,
        }

    @app.get("/projects/{project_id}/pangenome/data")
    async def get_project_pangenome_data(project_id: str) -> dict[str, Any]:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        plot_json = Path(project.workspace_dir) / "cache" / "V2_pangenome" / "pangenome_plot_data.json"
        if not plot_json.is_file():
            return {"ready": False}
        payload = json.loads(plot_json.read_text(encoding="utf-8"))
        payload["ready"] = True
        return payload

    @app.post("/projects/{project_id}/pangenome/export")
    async def export_project_pangenome_plot(
        project_id: str,
        fmt: str = Query(default="pdf", pattern="^(pdf|svg|png|pptx)$"),
    ) -> FileResponse:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        plot_json = Path(project.workspace_dir) / "cache" / "V2_pangenome" / "pangenome_plot_data.json"
        if not plot_json.is_file():
            raise HTTPException(status_code=409, detail="Pangenome analysis has not been executed yet.")
        data = json.loads(plot_json.read_text(encoding="utf-8"))
        specs = store.list_plot_specs(project_id)
        base_spec = specs[0] if specs else build_default_plot_specs(project.family_name)[0]
        if fmt == "pptx":
            svg_path = Path(project.workspace_dir) / "plots" / "v2_pangenome_atlas_pptx_src.svg"
            out_path = Path(project.workspace_dir) / "plots" / "v2_pangenome_atlas.pptx"
            await asyncio.to_thread(render_pangenome_figure, data, base_spec, svg_path, "svg")
            await asyncio.to_thread(
                export_figure_to_pptx,
                svg_path,
                out_path,
                title=f"{project.family_name} Pan-Genome PAV / CNV & Heaps Openness",
                subtitle=f"{project.species_name} · {project.family_name} · GeneKin v{__version__}",
                caption="Cross-accession PAV/CNV copy-number atlas and Heaps law openness curve.",
                species_name=project.species_name,
                svg_path=svg_path,
            )
            return FileResponse(
                path=str(out_path),
                media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                filename=f"{project.family_name}_pangenome_atlas.pptx",
            )
        out_path = Path(project.workspace_dir) / "plots" / f"v2_pangenome_atlas.{fmt}"
        await asyncio.to_thread(render_pangenome_figure, data, base_spec, out_path, fmt)
        media_map = {
            "pdf": "application/pdf",
            "svg": "image/svg+xml",
            "png": "image/png",
        }
        return FileResponse(
            path=str(out_path),
            media_type=media_map[fmt],
            filename=f"{project.family_name}_pangenome_atlas.{fmt}",
        )

    @app.websocket("/ws/projects/{project_id}")
    async def project_ws(ws: WebSocket, project_id: str) -> None:
        await hub.connect(project_id, ws)
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            hub.disconnect(project_id, ws)

    return app


app = create_app()
