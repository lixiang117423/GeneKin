"""GeneKin 本地确定性 MCP Server（标准 JSON-RPC 2.0 over stdio，供外部 AI Agent 零幻觉调用）。

启动方式：
    uv run --directory backend python -m genekin.mcp_server
"""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from pathlib import Path
from typing import Any

from genekin import __version__
from genekin.ai.client import assemble_grounded_context
from genekin.api.app import _locate_demo_assets
from genekin.config import Settings, get_settings
from genekin.contracts.pipeline import StepId
from genekin.contracts.plot import build_default_plot_specs
from genekin.contracts.workspace import ProjectMetadata
from genekin.engine.dag_runner import DAGRunner
from genekin.engine.tool_detector import detect_all_tools
from genekin.modules.pangenome import run_pangenome_analysis
from genekin.exports import (
    build_manuscript_draft,
    export_apple_hig_html_report,
    export_project_excel,
    export_ro_crate_metadata,
)
from genekin.storage.sqlite_store import SQLiteStore

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "genekin_detect_tools",
        "description": "Detect installed bioinformatics tools, versions, and 3-tier license zones.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "genekin_create_demo_project",
        "description": "Create a GeneKin workspace preloaded with public Arabidopsis thaliana TAIR10 WRKY (72 genes).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "default": "AtWRKY MCP Demo"},
            },
        },
    },
    {
        "name": "genekin_run_pipeline",
        "description": "Execute GeneKin M1-M9 deterministic DAG pipeline with cache-key resume and 7 QC guardrails.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id"],
            "properties": {
                "project_id": {"type": "string"},
                "force": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "genekin_get_grounded_context",
        "description": "Return privacy-sanitized AIGroundedContext JSON (zero raw sequences) with evidence citations.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id"],
            "properties": {
                "project_id": {"type": "string"},
                "scope": {"type": "string", "default": "global"},
            },
        },
    },
    {
        "name": "genekin_export_bundle",
        "description": "Export styled Excel summary workbook, RO-Crate v1.1 metadata, and Apple HIG single-file HTML report.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id"],
            "properties": {
                "project_id": {"type": "string"},
            },
        },
    },
    {
        "name": "genekin_generate_manuscript",
        "description": "Generate deterministic Chinese or English Materials & Methods and Results grounded in real tables.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id"],
            "properties": {
                "project_id": {"type": "string"},
                "language": {"type": "string", "enum": ["zh", "en"], "default": "en"},
            },
        },
    },
    {
        "name": "genekin_run_pangenome",
        "description": "Run V2 pan-genome gene family PAV, Heaps openness, CNV, and internal-stop analysis across multi-accession assemblies or proteomes.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id", "input_dir"],
            "properties": {
                "project_id": {"type": "string"},
                "input_dir": {"type": "string"},
                "mode": {"type": "string", "enum": ["assemblies", "proteomes"], "default": "assemblies"},
            },
        },
    },
]


class GeneKinMCPServer:
    """无额外重依赖的纯 Python MCP JSON-RPC 2.0 分发器。"""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.settings.ensure_dirs()
        self.store = SQLiteStore(self.settings.db_path)
        self.runner = DAGRunner(self.store)

    async def handle_request(self, req: dict[str, Any]) -> dict[str, Any] | None:
        method = req.get("method", "")
        req_id = req.get("id")
        params = req.get("params") or {}

        if method == "notifications/initialized":
            return None

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "genekin-mcp", "version": __version__},
                },
            }

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}}

        if method == "tools/call":
            name = str(params.get("name", ""))
            args = params.get("arguments") or {}
            try:
                data = await self._dispatch_tool(name, args)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [
                            {"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}
                        ]
                    },
                }
            except Exception as exc:  # noqa: BLE001
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "isError": True,
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                    },
                }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    async def _dispatch_tool(self, name: str, args: dict[str, Any]) -> Any:
        if name == "genekin_detect_tools":
            return [t.model_dump() for t in detect_all_tools()]

        if name == "genekin_create_demo_project":
            pid = f"proj_{uuid.uuid4().hex[:10]}"
            ws = self.settings.projects_root / pid
            for sub in ("inputs", "cache", "plots", "ai", "exports"):
                (ws / sub).mkdir(parents=True, exist_ok=True)
            project = ProjectMetadata(
                project_id=pid,
                name=str(args.get("name") or "AtWRKY MCP Demo"),
                species_name="Arabidopsis thaliana",
                family_name="WRKY",
                pfam_ids=["PF03106"],
                workspace_dir=str(ws),
                assets=_locate_demo_assets(),
            )
            self.store.save_project(project)
            for spec in build_default_plot_specs(project.family_name):
                self.store.save_plot_spec(pid, spec)
            return project.model_dump(mode="json")

        pid = str(args.get("project_id", ""))
        project = self.store.get_project(pid)
        if project is None:
            raise ValueError(f"Project not found: {pid}")

        if name == "genekin_run_pipeline":
            dag = await self.runner.run_pipeline(project, force=bool(args.get("force", False)))
            return {
                "project_id": pid,
                "overall_status": dag.overall_status.value,
                "steps": {s.step_id.value: s.status.value for s in dag.steps},
            }

        steps = self.store.get_step_runs(pid)
        if name == "genekin_get_grounded_context":
            ctx = assemble_grounded_context(project, steps, scope=str(args.get("scope") or "global"))
            return ctx.model_dump(mode="json")

        if name == "genekin_export_bundle":
            exp_dir = Path(project.workspace_dir) / "exports"
            excel_path = export_project_excel(project, exp_dir / f"{project.family_name}_summary.xlsx")
            crate_path = export_ro_crate_metadata(project, steps, exp_dir / "ro-crate-metadata.json")
            specs = {s.figure_id: s for s in self.store.list_plot_specs(pid)}
            html_path = export_apple_hig_html_report(
                project, steps, specs, exp_dir / f"{project.family_name}_report.html"
            )
            return {
                "excel_path": str(excel_path),
                "ro_crate_path": str(crate_path),
                "html_report_path": str(html_path),
            }

        if name == "genekin_generate_manuscript":
            lang = str(args.get("language") or "en")
            return await build_manuscript_draft(project, steps, language=lang)

        if name == "genekin_run_pangenome":
            input_dir = Path(str(args["input_dir"]))
            mode = str(args.get("mode") or "assemblies")
            out_dir = Path(project.workspace_dir) / "cache" / "V2_pangenome"
            summary, guardrails, _ = run_pangenome_analysis(project, input_dir, out_dir, mode=mode)
            return {
                "summary": summary,
                "guardrails": [g.model_dump() for g in guardrails],
            }

        raise ValueError(f"Unknown tool: {name}")


async def _serve_stdio() -> None:
    server = GeneKinMCPServer()
    loop = asyncio.get_running_loop()
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        req = json.loads(line)
        resp = await server.handle_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    await asyncio.sleep(0)
    _ = loop


if __name__ == "__main__":
    asyncio.run(_serve_stdio())
