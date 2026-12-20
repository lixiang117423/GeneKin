/** 同构 REST + WebSocket 客户端（无缝兼容本机 Sidecar 与远程 Linux 服务器）。 */

import type {
  AIChatMessage,
  AIChatResponse,
  AIInterpretResponse,
  AIModelListResponse,
  AIProviderConfig,
  AIProviderPreset,
  AISettingsPublicView,
  AISettingsUpdatePayload,
  AITestConnectionResponse,
  CompositePlotData,
  DAGRunStatus,
  ManuscriptExportFormat,
  PipelineEvent,
  PlotExportFormat,
  PlotSpec,
  ProjectMetadata,
  ProjectSummary,
  ProviderProtocol,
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

  health(): Promise<{
    status: string;
    version: string;
    data_dir: string;
    runtime_mode?: "bundled" | "dev";
    bundled_bin_dir?: string | null;
  }> {
    return this.request("/health");
  }

  listTools(): Promise<ToolInfo[]> {
    return this.request("/system/tools");
  }

  getAIProviderPresets(): Promise<AIProviderPreset[]> {
    return this.request("/settings/ai/providers");
  }

  getAISettings(): Promise<AISettingsPublicView> {
    return this.request("/settings/ai");
  }

  updateAISettings(payload: AISettingsUpdatePayload): Promise<AISettingsPublicView> {
    return this.request("/settings/ai", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  }

  testAISettings(payload: {
    provider_name: string;
    protocol?: ProviderProtocol;
    base_url?: string;
    model?: string;
    api_key?: string;
  }): Promise<AITestConnectionResponse> {
    return this.request("/settings/ai/test", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  fetchAIModels(payload: {
    provider_name: string;
    protocol?: ProviderProtocol;
    base_url?: string;
    api_key?: string;
  }): Promise<AIModelListResponse> {
    return this.request("/settings/ai/models", {
      method: "POST",
      body: JSON.stringify(payload),
    });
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

  deleteProject(projectId: string): Promise<{ deleted: boolean; project_id: string }> {
    return this.request(`/projects/${projectId}`, { method: "DELETE" });
  }

  attachAsset(projectId: string, role: string, path: string): Promise<ProjectMetadata> {
    return this.request(`/projects/${projectId}/assets`, {
      method: "POST",
      body: JSON.stringify({ role, path }),
    });
  }

  getStepTable(
    projectId: string,
    stepId: string
  ): Promise<{ step_id: string; columns: string[]; rows: Array<Record<string, string>> }> {
    return this.request(`/projects/${projectId}/steps/${stepId}/table`);
  }

  getPlotPreviewUrl(projectId: string, figureId: string, cacheKey?: string | number): string {
    const q = cacheKey !== undefined ? `?v=${encodeURIComponent(String(cacheKey))}` : "";
    return `${this.baseUrl}/projects/${projectId}/plots/${figureId}/preview${q}`;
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
    fmt: PlotExportFormat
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
    kind: "excel" | "ro-crate" | "html-report" | "figures-pptx"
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

  async exportManuscript(
    projectId: string,
    payload: {
      format: ManuscriptExportFormat;
      language: "zh" | "en";
      include_figures?: boolean;
      methods?: string;
      results?: string;
      bibtex?: string;
      mode?: string;
    }
  ): Promise<Blob> {
    const resp = await fetch(`${this.baseUrl}/projects/${projectId}/manuscript/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!resp.ok) {
      throw new Error(`Manuscript export (${payload.format}) failed: HTTP ${resp.status}`);
    }
    return await resp.blob();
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
    fmt: PlotExportFormat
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
    provider?: AIProviderConfig,
    language: "zh" | "en" = "zh"
  ): Promise<AIInterpretResponse> {
    return this.request(`/projects/${projectId}/ai/interpret`, {
      method: "POST",
      body: JSON.stringify({
        scope,
        question,
        language,
        provider: provider ?? null,
      }),
    });
  }

  chatAI(
    projectId: string,
    payload: {
      question: string;
      scope: string;
      language: "zh" | "en";
      history: AIChatMessage[];
      provider?: AIProviderConfig | null;
    }
  ): Promise<AIChatResponse> {
    return this.request(`/projects/${projectId}/ai/chat`, {
      method: "POST",
      body: JSON.stringify({
        ...payload,
        provider: payload.provider ?? null,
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
