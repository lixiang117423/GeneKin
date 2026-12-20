/** 同构 REST + WebSocket 客户端（无缝兼容本机 Sidecar 与远程 Linux 服务器）。 */

import type {
  AIInterpretResponse,
  AIProviderConfig,
  CompositePlotData,
  DAGRunStatus,
  PipelineEvent,
  PlotSpec,
  ProjectMetadata,
  ProjectSummary,
  StepId,
  StepSpec,
  ToolInfo,
} from "../types/contracts";

export class GeneKinApiClient {
  private baseUrl: string;

  constructor(baseUrl = "http://127.0.0.1:18421") {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
  }

  setBaseUrl(url: string): void {
    this.baseUrl = url.replace(/\/+$/, "");
  }

  getBaseUrl(): string {
    return this.baseUrl;
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const resp = await fetch(`${this.baseUrl}${path}`, {
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
      ...init,
    });
    if (!resp.ok) {
      const detail = await resp.text();
      throw new Error(`HTTP ${resp.status}: ${detail}`);
    }
    return (await resp.json()) as T;
  }

  health(): Promise<{ status: string; version: string; data_dir: string }> {
    return this.request("/health");
  }

  listTools(): Promise<ToolInfo[]> {
    return this.request("/system/tools");
  }

  getPipelineSpecs(): Promise<StepSpec[]> {
    return this.request("/pipeline/specs");
  }

  listProjects(): Promise<ProjectSummary[]> {
    return this.request("/projects");
  }

  createDemoProject(): Promise<ProjectMetadata> {
    return this.request("/projects", {
      method: "POST",
      body: JSON.stringify({
        name: "Arabidopsis thaliana WRKY (TAIR10 Demo)",
        species_name: "Arabidopsis thaliana",
        family_name: "WRKY",
        pfam_ids: ["PF03106"],
        mode: "plant",
        use_demo_dataset: true,
      }),
    });
  }

  createCustomProject(payload: {
    name: string;
    species_name: string;
    family_name: string;
    pfam_ids: string[];
    assets: Array<{ role: string; path: string }>;
  }): Promise<ProjectMetadata> {
    return this.request("/projects", {
      method: "POST",
      body: JSON.stringify({
        ...payload,
        mode: "plant",
        use_demo_dataset: false,
      }),
    });
  }

  getProject(projectId: string): Promise<ProjectMetadata> {
    return this.request(`/projects/${projectId}`);
  }

  getDag(projectId: string): Promise<DAGRunStatus> {
    return this.request(`/projects/${projectId}/dag`);
  }

  runPipeline(projectId: string, steps?: StepId[], force = false): Promise<DAGRunStatus> {
    return this.request(`/projects/${projectId}/run`, {
      method: "POST",
      body: JSON.stringify({ steps: steps ?? null, force }),
    });
  }

  listPlots(projectId: string): Promise<PlotSpec[]> {
    return this.request(`/projects/${projectId}/plots`);
  }

  patchPlot(projectId: string, figureId: string, patch: Record<string, unknown>): Promise<PlotSpec> {
    return this.request(`/projects/${projectId}/plots/${figureId}`, {
      method: "PATCH",
      body: JSON.stringify({ patch }),
    });
  }

  getPlotData(projectId: string, figureId: string): Promise<CompositePlotData> {
    return this.request(`/projects/${projectId}/plots/${figureId}/data`);
  }

  async downloadPlotExport(
    projectId: string,
    figureId: string,
    fmt: "pdf" | "svg" | "png"
  ): Promise<Blob> {
    const resp = await fetch(
      `${this.baseUrl}/projects/${projectId}/plots/${figureId}/export?fmt=${fmt}`,
      { method: "POST" }
    );
    if (!resp.ok) {
      throw new Error(`Export failed: HTTP ${resp.status}`);
    }
    return await resp.blob();
  }

  async downloadProjectExport(
    projectId: string,
    kind: "excel" | "ro-crate" | "html-report"
  ): Promise<Blob> {
    const resp = await fetch(`${this.baseUrl}/projects/${projectId}/exports/${kind}`, {
      method: "POST",
    });
    if (!resp.ok) {
      throw new Error(`Export ${kind} failed: HTTP ${resp.status}`);
    }
    return await resp.blob();
  }

  generateManuscriptDraft(
    projectId: string,
    language: "zh" | "en",
    provider?: AIProviderConfig
  ): Promise<{ mode: string; language: string; methods: string; results: string; bibtex: string }> {
    return this.request(`/projects/${projectId}/manuscript/draft`, {
      method: "POST",
      body: JSON.stringify({ language, provider: provider ?? null }),
    });
  }

  getPangenomePresets(): Promise<{
    paper: string;
    bioproject: string;
    total_manifest_accessions: number;
    default_local_dir: string;
    staged_assembly_count: number;
    staged_files: string[];
  }> {
    return this.request("/pangenome/presets");
  }

  runPangenome(
    projectId: string,
    payload: { input_dir: string; mode: "assemblies" | "proteomes" }
  ): Promise<{ summary: Record<string, unknown>; guardrails: Array<Record<string, unknown>> }> {
    return this.request(`/projects/${projectId}/pangenome/run`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  getPangenomeData(projectId: string): Promise<Record<string, unknown>> {
    return this.request(`/projects/${projectId}/pangenome/data`);
  }

  async downloadPangenomeExport(
    projectId: string,
    fmt: "pdf" | "svg" | "png"
  ): Promise<Blob> {
    const resp = await fetch(`${this.baseUrl}/projects/${projectId}/pangenome/export?fmt=${fmt}`, {
      method: "POST",
    });
    if (!resp.ok) {
      throw new Error(`Pangenome export failed: HTTP ${resp.status}`);
    }
    return await resp.blob();
  }

  interpretAI(
    projectId: string,
    scope: string,
    question: string,
    provider?: AIProviderConfig
  ): Promise<AIInterpretResponse> {
    return this.request(`/projects/${projectId}/ai/interpret`, {
      method: "POST",
      body: JSON.stringify({
        scope,
        question,
        language: "zh",
        provider: provider ?? null,
      }),
    });
  }

  subscribeProjectEvents(
    projectId: string,
    onEvent: (event: PipelineEvent) => void
  ): WebSocket {
    const wsBase = this.baseUrl.replace(/^http/, "ws");
    const ws = new WebSocket(`${wsBase}/ws/projects/${projectId}`);
    ws.onmessage = (evt) => {
      try {
        onEvent(JSON.parse(evt.data) as PipelineEvent);
      } catch {
        // 忽略非标准帧
      }
    };
    return ws;
  }
}
