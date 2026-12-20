"""GeneKin FastAPI 主应用（REST + WebSocket，桌面单机与远程 Linux 同构）。"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from genekin import __version__
from genekin.ai.client import assemble_grounded_context, interpret_with_ai
from genekin.config import Settings, get_settings
from genekin.contracts.ai import AIInterpretRequest, AIInterpretResponse, AIProviderConfig
from genekin.contracts.pipeline import DAGRunStatus, PipelineEvent, StepId
from genekin.contracts.plot import PlotSpec, build_default_plot_specs
from genekin.contracts.workspace import (
    FileChecksum,
    InputAsset,
    ProjectCreateRequest,
    ProjectMetadata,
    ProjectSummary,
)
from genekin.engine.dag_runner import DAGRunner, STEP_SPECS, compute_file_hashes
from genekin.engine.tool_detector import ToolInfo, detect_all_tools
from genekin.exports import (
    build_manuscript_draft,
    export_apple_hig_html_report,
    export_project_excel,
    export_ro_crate_metadata,
)
from genekin.modules.pangenome import run_pangenome_analysis
from genekin.plotting import (
    render_composite_figure,
    render_kaks_figure,
    render_pangenome_figure,
    render_promoter_figure,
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


def _locate_demo_assets() -> list[InputAsset]:
    """定位仓库内置的拟南芥 TAIR10 WRKY 公开示范集。"""
    repo_root = Path(__file__).resolve().parents[4]
    demo_dir = repo_root / "examples" / "atwrky_tair10"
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
        return {
            "status": "ok",
            "service": "genekin-backend",
            "version": __version__,
            "data_dir": str(cfg.data_dir),
        }

    @app.get("/system/tools", response_model=list[ToolInfo])
    async def list_tools() -> list[ToolInfo]:
        return await asyncio.to_thread(detect_all_tools)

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
        "fig3_circos": ("M6_synteny", "synteny_plot_data.json"),
        "fig5_kaks": ("M7_selection", "kaks_plot_data.json"),
        "fig6_promoter_expr": ("M8_promoter", "promoter_plot_data.json"),
    }

    @app.get("/projects/{project_id}/plots/{figure_id}/data")
    async def get_plot_data(project_id: str, figure_id: str) -> dict[str, Any]:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        target = _PLOT_DATA_MAP.get(figure_id)
        if target is None:
            return {"figure_id": figure_id, "ready": False}
        data_file = Path(project.workspace_dir) / "cache" / target[0] / target[1]
        if not data_file.is_file():
            return {"figure_id": figure_id, "ready": False}
        payload = json.loads(data_file.read_text(encoding="utf-8"))
        payload["ready"] = True
        return payload

    @app.post("/projects/{project_id}/plots/{figure_id}/export")
    async def export_plot(
        project_id: str,
        figure_id: str,
        fmt: str = Query(default="pdf", pattern="^(pdf|svg|png)$"),
    ) -> FileResponse:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        spec = store.get_plot_spec(project_id, figure_id)
        if spec is None:
            raise HTTPException(status_code=404, detail=f"PlotSpec not found: {figure_id}")
        target = _PLOT_DATA_MAP.get(figure_id)
        if target is None:
            raise HTTPException(status_code=400, detail=f"Export not yet supported for {figure_id}")
        data_file = Path(project.workspace_dir) / "cache" / target[0] / target[1]
        if not data_file.is_file():
            raise HTTPException(status_code=409, detail=f"Plot source data not ready for {figure_id}; run pipeline first.")
        plot_data = json.loads(data_file.read_text(encoding="utf-8"))
        out_path = Path(project.workspace_dir) / "plots" / f"{figure_id}.{fmt}"
        renderer_map = {
            "fig1_composite": render_composite_figure,
            "fig3_circos": render_synteny_figure,
            "fig5_kaks": render_kaks_figure,
            "fig6_promoter_expr": render_promoter_figure,
        }
        await asyncio.to_thread(renderer_map[figure_id], plot_data, spec, out_path, fmt)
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
        policy = req.provider.privacy_policy if req.provider else None
        context = (
            assemble_grounded_context(project, steps, scope=req.scope, privacy_policy=policy)
            if policy
            else assemble_grounded_context(project, steps, scope=req.scope)
        )
        response = await interpret_with_ai(context, req)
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

    @app.post("/projects/{project_id}/manuscript/draft")
    async def manuscript_draft_endpoint(
        project_id: str,
        req: ManuscriptDraftRequest,
    ) -> dict[str, Any]:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
        steps = store.get_step_runs(project_id)
        return await build_manuscript_draft(
            project=project,
            steps=steps,
            language=req.language,
            provider=req.provider,
        )

    @app.get("/pangenome/presets")
    async def pangenome_presets() -> dict[str, Any]:
        repo_root = Path(__file__).resolve().parents[4]
        manifest_path = repo_root / "examples" / "at_pangenome_27" / "manifest_27_accessions.tsv"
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
        fmt: str = Query(default="pdf", pattern="^(pdf|svg|png)$"),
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
