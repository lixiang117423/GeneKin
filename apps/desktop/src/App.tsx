import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  CheckCircle2,
  ChevronRight,
  Cpu,
  FlaskConical,
  FolderOpen,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Play,
  ShieldCheck,
  Sparkles,
  Wrench,
} from "lucide-react";
import { open as openFileDialog } from "@tauri-apps/plugin-dialog";
import { GeneKinApiClient } from "./api/client";
import { CompositeFigureCanvas } from "./components/CompositeFigureCanvas";
import { ExtraFigurePanel } from "./components/ExtraFigurePanel";
import { PangenomePanel } from "./components/PangenomePanel";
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
} from "./types/contracts";

const PALETTES: Record<string, Record<string, string>> = {
  okabe_ito: {
    "Group I": "#0072B2",
    "Group II": "#E69F00",
    "Group III": "#009E73",
    "Group IV": "#CC79A7",
    Control: "#999999",
  },
  plant_fifty: {
    "Group I": "#0B3D2E",
    "Group II": "#1E8E63",
    "Group III": "#3FA97E",
    "Group IV": "#6B3E1E",
    Control: "#999999",
  },
  nature: {
    "Group I": "#780018",
    "Group II": "#CC0044",
    "Group III": "#14664B",
    "Group IV": "#4A2C17",
    Control: "#999999",
  },
};

const PROVIDER_PRESETS: Record<string, { base_url: string; model: string }> = {
  deepseek: { base_url: "https://api.deepseek.com/v1", model: "deepseek-chat" },
  qwen: {
    base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1",
    model: "qwen-plus",
  },
  openai: { base_url: "https://api.openai.com/v1", model: "gpt-4o-mini" },
  siliconflow: {
    base_url: "https://api.siliconflow.cn/v1",
    model: "deepseek-ai/DeepSeek-V3",
  },
  ollama: { base_url: "http://127.0.0.1:11434/v1", model: "qwen2.5:14b" },
};

export default function App() {
  const [backendUrl, setBackendUrl] = useState("http://127.0.0.1:18421");
  const api = useMemo(() => new GeneKinApiClient(backendUrl), [backendUrl]);

  const [connected, setConnected] = useState(false);
  const [backendVersion, setBackendVersion] = useState<string>("");
  const [specs, setSpecs] = useState<StepSpec[]>([]);
  const [tools, setTools] = useState<ToolInfo[]>([]);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [activeProject, setActiveProject] = useState<ProjectMetadata | null>(null);
  const [dag, setDag] = useState<DAGRunStatus | null>(null);
  const [plots, setPlots] = useState<PlotSpec[]>([]);
  const [compositeData, setCompositeData] = useState<CompositePlotData | null>(null);
  const [extraPlotData, setExtraPlotData] = useState<Record<string, Record<string, unknown>>>({});
  const [activeFigureId, setActiveFigureId] = useState<
    "fig1_composite" | "fig3_circos" | "fig5_kaks" | "fig6_promoter_expr"
  >("fig1_composite");
  const [showCustomForm, setShowCustomForm] = useState(false);
  const [customForm, setCustomForm] = useState({
    name: "",
    species_name: "Arabidopsis thaliana",
    family_name: "WRKY",
    pfam_id: "PF03106",
    protein_fasta: "",
    gff3: "",
    hmm_profile: "",
    cds_fasta: "",
    promoter_fasta: "",
    expression_matrix: "",
  });

  const [selectedStep, setSelectedStep] = useState<StepId>("M1");
  const [centerTab, setCenterTab] = useState<
    "overview" | "canvas" | "table" | "pangenome" | "deliver" | "tools"
  >("overview");
  const [draftLang, setDraftLang] = useState<"zh" | "en">("zh");
  const [manuscriptDraft, setManuscriptDraft] = useState<{
    mode: string;
    language: string;
    methods: string;
    results: string;
    bibtex: string;
  } | null>(null);
  const [draftLoading, setDraftLoading] = useState(false);
  const [leftOpen, setLeftOpen] = useState(true);
  const [rightOpen, setRightOpen] = useState(true);
  const [running, setRunning] = useState(false);
  const [events, setEvents] = useState<PipelineEvent[]>([]);

  const [aiResult, setAiResult] = useState<AIInterpretResponse | null>(null);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiQuestion, setAiQuestion] = useState("");
  const [provider, setProvider] = useState<AIProviderConfig>({
    provider_name: "deepseek",
    base_url: PROVIDER_PRESETS.deepseek.base_url,
    model: PROVIDER_PRESETS.deepseek.model,
    api_key: "",
    temperature: 0.2,
    privacy_policy: "strict_summary",
  });

  const wsRef = useRef<WebSocket | null>(null);

  const bootstrap = useCallback(async () => {
    try {
      const h = await api.health();
      setConnected(true);
      setBackendVersion(h.version);
      const [specList, toolList, projList] = await Promise.all([
        api.getPipelineSpecs(),
        api.listTools(),
        api.listProjects(),
      ]);
      setSpecs(specList);
      setTools(toolList);
      setProjects(projList);
    } catch {
      setConnected(false);
    }
  }, [api]);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  // 桌面版冷启动时 Rust Sidecar 约需 1-2 秒拉起 FastAPI，未连接期间自动轻量重试
  useEffect(() => {
    if (connected) return;
    const timer = window.setInterval(() => {
      void bootstrap();
    }, 1000);
    return () => window.clearInterval(timer);
  }, [connected, bootstrap]);

  const pickFile = async (
    field: "protein_fasta" | "gff3" | "hmm_profile" | "cds_fasta" | "promoter_fasta" | "expression_matrix",
    extensions: string[]
  ) => {
    try {
      const selected = await openFileDialog({
        multiple: false,
        filters: [{ name: field, extensions }],
      });
      if (typeof selected === "string" && selected) {
        setCustomForm((f) => ({ ...f, [field]: selected }));
      }
    } catch {
      // 浏览器调试模式不支持 Tauri 原生对话框时保持手动输入可用
    }
  };

  const selectProject = useCallback(
    async (projectId: string) => {
      const [meta, dagState, plotList, plotData, fig3, fig5, fig6] = await Promise.all([
        api.getProject(projectId),
        api.getDag(projectId),
        api.listPlots(projectId),
        api.getPlotData(projectId, "fig1_composite"),
        api.getPlotData(projectId, "fig3_circos"),
        api.getPlotData(projectId, "fig5_kaks"),
        api.getPlotData(projectId, "fig6_promoter_expr"),
      ]);
      setActiveProject(meta);
      setDag(dagState);
      setPlots(plotList);
      setCompositeData(plotData);
      setExtraPlotData({
        fig3_circos: fig3 as unknown as Record<string, unknown>,
        fig5_kaks: fig5 as unknown as Record<string, unknown>,
        fig6_promoter_expr: fig6 as unknown as Record<string, unknown>,
      });
      setAiResult(null);

      if (wsRef.current) {
        wsRef.current.close();
      }
      wsRef.current = api.subscribeProjectEvents(projectId, (ev) => {
        setEvents((prev) => [ev, ...prev].slice(0, 60));
      });
    },
    [api]
  );

  const handleCreateDemo = async () => {
    const created = await api.createDemoProject();
    await bootstrap();
    await selectProject(created.project_id);
  };

  const handleCreateCustom = async () => {
    const assets: Array<{ role: string; path: string }> = [];
    const pairs: Array<[string, string]> = [
      ["protein_fasta", customForm.protein_fasta],
      ["gff3", customForm.gff3],
      ["hmm_profile", customForm.hmm_profile],
      ["cds_fasta", customForm.cds_fasta],
      ["promoter_fasta", customForm.promoter_fasta],
      ["expression_matrix", customForm.expression_matrix],
    ];
    for (const [role, p] of pairs) {
      if (p.trim()) assets.push({ role, path: p.trim() });
    }
    const created = await api.createCustomProject({
      name: customForm.name.trim() || `${customForm.species_name} ${customForm.family_name}`,
      species_name: customForm.species_name.trim(),
      family_name: customForm.family_name.trim(),
      pfam_ids: customForm.pfam_id.trim() ? [customForm.pfam_id.trim()] : [],
      assets,
    });
    setShowCustomForm(false);
    await bootstrap();
    await selectProject(created.project_id);
  };

  const handleRunAll = async (force = false) => {
    if (!activeProject) return;
    setRunning(true);
    try {
      const result = await api.runPipeline(activeProject.project_id, undefined, force);
      setDag(result);
      const [updatedProjects, plotData, fig3, fig5, fig6] = await Promise.all([
        api.listProjects(),
        api.getPlotData(activeProject.project_id, "fig1_composite"),
        api.getPlotData(activeProject.project_id, "fig3_circos"),
        api.getPlotData(activeProject.project_id, "fig5_kaks"),
        api.getPlotData(activeProject.project_id, "fig6_promoter_expr"),
      ]);
      setProjects(updatedProjects);
      setCompositeData(plotData);
      setExtraPlotData({
        fig3_circos: fig3 as unknown as Record<string, unknown>,
        fig5_kaks: fig5 as unknown as Record<string, unknown>,
        fig6_promoter_expr: fig6 as unknown as Record<string, unknown>,
      });
      const aiResp = await api.interpretAI(activeProject.project_id, "global", "", provider);
      setAiResult(aiResp);
    } finally {
      setRunning(false);
    }
  };

  const handleInterpret = async () => {
    if (!activeProject) return;
    setAiLoading(true);
    try {
      const resp = await api.interpretAI(
        activeProject.project_id,
        selectedStep,
        aiQuestion,
        provider
      );
      setAiResult(resp);
      if (resp.tool_actions && resp.tool_actions.length > 0) {
        const refreshedPlots = await api.listPlots(activeProject.project_id);
        setPlots(refreshedPlots);
      }
    } finally {
      setAiLoading(false);
    }
  };

  const handleSwitchPalette = async (paletteName: string) => {
    if (!activeProject || plots.length === 0) return;
    const primary = plots[0];
    const updated = await api.patchPlot(activeProject.project_id, primary.figure_id, {
      palette_name: paletteName,
      group_colors: PALETTES[paletteName] ?? primary.group_colors,
    });
    setPlots((prev) => prev.map((p) => (p.figure_id === updated.figure_id ? updated : p)));
  };

  const handleSwitchWidthPreset = async (preset: "single_column" | "double_column") => {
    if (!activeProject || plots.length === 0) return;
    const primary = plots[0];
    const width_mm = preset === "single_column" ? 85 : 175;
    const updated = await api.patchPlot(activeProject.project_id, primary.figure_id, {
      canvas: { preset, width_mm },
    });
    setPlots((prev) => prev.map((p) => (p.figure_id === updated.figure_id ? updated : p)));
  };

  const handleBootstrapChange = async (threshold: number) => {
    if (!activeProject || plots.length === 0) return;
    const primary = plots[0];
    const updated = await api.patchPlot(activeProject.project_id, primary.figure_id, {
      bootstrap_threshold: threshold,
    });
    setPlots((prev) => prev.map((p) => (p.figure_id === updated.figure_id ? updated : p)));
  };

  const handleExportPlotById = async (figureId: string, fmt: "pdf" | "svg" | "png") => {
    if (!activeProject) return;
    const blob = await api.downloadPlotExport(activeProject.project_id, figureId, fmt);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${activeProject.family_name}_${figureId}.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleExportPlot = async (fmt: "pdf" | "svg" | "png") => {
    if (plots.length === 0) return;
    await handleExportPlotById(plots[0].figure_id, fmt);
  };

  const handleExportBundleItem = async (kind: "excel" | "ro-crate" | "html-report") => {
    if (!activeProject) return;
    const blob = await api.downloadProjectExport(activeProject.project_id, kind);
    const extMap = {
      excel: `${activeProject.family_name}_summary.xlsx`,
      "ro-crate": "ro-crate-metadata.json",
      "html-report": `${activeProject.family_name}_report.html`,
    };
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = extMap[kind];
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleGenerateDraft = async () => {
    if (!activeProject) return;
    setDraftLoading(true);
    try {
      const res = await api.generateManuscriptDraft(activeProject.project_id, draftLang, provider);
      setManuscriptDraft(res);
    } finally {
      setDraftLoading(false);
    }
  };

  const activeStepRecord = dag?.steps.find((s) => s.step_id === selectedStep) ?? null;
  const activeSpec = specs.find((s) => s.step_id === selectedStep) ?? null;
  const primaryPlot = plots[0] ?? null;
  const m3PreviewRows =
    (dag?.steps.find((s) => s.step_id === "M3")?.summary?.table_preview as
      | Array<Record<string, unknown>>
      | undefined) ?? [];

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden text-sm">
      {/* 顶部简洁工具栏 */}
      <header
        className="flex h-12 shrink-0 items-center justify-between px-4"
        style={{
          backgroundColor: "var(--bg-surface)",
          borderBottom: "1px solid var(--border-hairline)",
        }}
      >
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => setLeftOpen((v) => !v)}
            className="rounded-md p-1.5 hover:opacity-80"
            title="折叠/展开左侧流水线栏"
          >
            {leftOpen ? <PanelLeftClose size={17} /> : <PanelLeftOpen size={17} />}
          </button>
          <div className="flex items-center gap-2 font-semibold tracking-tight">
            <FlaskConical size={18} style={{ color: "var(--accent)" }} />
            <span>GeneKin</span>
            <span
              className="rounded px-1.5 py-0.5 text-[11px] font-medium"
              style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent)" }}
            >
              v{backendVersion || "0.1.0"}
            </span>
          </div>
          {activeProject && (
            <span className="text-xs" style={{ color: "var(--text-secondary)" }}>
              <ChevronRight size={13} className="inline" /> {activeProject.name}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs surface-card">
            <span
              className="inline-block h-2 w-2 rounded-full"
              style={{ backgroundColor: connected ? "var(--ok)" : "var(--danger)" }}
            />
            <input
              value={backendUrl}
              onChange={(e) => setBackendUrl(e.target.value)}
              onBlur={() => void bootstrap()}
              className="w-44 bg-transparent text-xs outline-none tabular-nums"
              title="本机或远程 Linux FastAPI 地址"
            />
          </div>
          {activeProject && (
            <button
              type="button"
              disabled={running}
              onClick={() => void handleRunAll(false)}
              className="flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
              style={{ backgroundColor: "var(--accent)" }}
            >
              <Play size={13} />
              {running ? "流水线运行中..." : "一键运行 9 步流水线"}
            </button>
          )}
          <button
            type="button"
            onClick={() => setRightOpen((v) => !v)}
            className="rounded-md p-1.5 hover:opacity-80"
            title="折叠/展开右侧 AI 解读抽屉"
          >
            {rightOpen ? <PanelRightClose size={17} /> : <PanelRightOpen size={17} />}
          </button>
        </div>
      </header>

      {/* 三栏主工作台 */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        {/* 左栏：项目与 M1-M9 DAG 导航 */}
        {leftOpen && (
          <aside
            className="flex w-68 shrink-0 flex-col justify-between overflow-y-auto p-3"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderRight: "1px solid var(--border-hairline)",
            }}
          >
            <div className="space-y-4">
              <div>
                <div className="mb-2 flex items-center justify-between gap-1">
                  <span className="text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>
                    项目工作区
                  </span>
                  <div className="flex gap-1">
                    <button
                      type="button"
                      onClick={() => setShowCustomForm((v) => !v)}
                      disabled={!connected}
                      className="rounded-md px-2 py-1 text-xs surface-card disabled:opacity-40"
                    >
                      + 自定义
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleCreateDemo()}
                      disabled={!connected}
                      className="rounded-md px-2 py-1 text-xs font-medium text-white disabled:opacity-40"
                      style={{ backgroundColor: "var(--accent)" }}
                    >
                      WRKY 示例
                    </button>
                  </div>
                </div>
                {showCustomForm && (
                  <div className="mb-2 space-y-1.5 rounded-lg p-2 text-xs surface-card">
                    <input
                      value={customForm.name}
                      onChange={(e) => setCustomForm((f) => ({ ...f, name: e.target.value }))}
                      placeholder="项目名称"
                      className="w-full rounded px-2 py-1 surface-card"
                    />
                    <div className="grid grid-cols-2 gap-1">
                      <input
                        value={customForm.species_name}
                        onChange={(e) => setCustomForm((f) => ({ ...f, species_name: e.target.value }))}
                        placeholder="物种拉丁名"
                        className="rounded px-2 py-1 surface-card"
                      />
                      <input
                        value={customForm.family_name}
                        onChange={(e) => setCustomForm((f) => ({ ...f, family_name: e.target.value }))}
                        placeholder="家族名"
                        className="rounded px-2 py-1 surface-card"
                      />
                    </div>
                    {(
                      [
                        ["protein_fasta", "蛋白 FASTA (必需)", ["fa", "faa", "fasta"]],
                        ["gff3", "GFF3 注释 (可选)", ["gff3", "gff"]],
                        ["hmm_profile", "Pfam HMM (可选)", ["hmm"]],
                        ["cds_fasta", "CDS FASTA (M7 可选)", ["fna", "fa", "fasta"]],
                        ["promoter_fasta", "2kb 启动子 (M8 可选)", ["fna", "fa", "fasta"]],
                        ["expression_matrix", "TPM 表达矩阵 (M9 可选)", ["tsv", "csv", "txt"]],
                      ] as const
                    ).map(([field, placeholder, exts]) => (
                      <div key={field} className="flex items-center gap-1">
                        <input
                          value={customForm[field]}
                          onChange={(e) =>
                            setCustomForm((f) => ({ ...f, [field]: e.target.value }))
                          }
                          placeholder={placeholder}
                          className="min-w-0 flex-1 rounded px-2 py-1 surface-card"
                        />
                        <button
                          type="button"
                          onClick={() => void pickFile(field, [...exts])}
                          className="shrink-0 rounded px-1.5 py-1 surface-card hover:opacity-80"
                          title="打开系统文件选择器"
                        >
                          <FolderOpen size={12} />
                        </button>
                      </div>
                    ))}
                    <button
                      type="button"
                      onClick={() => void handleCreateCustom()}
                      className="w-full rounded-md py-1 font-medium text-white"
                      style={{ backgroundColor: "var(--accent)" }}
                    >
                      创建并载入项目
                    </button>
                  </div>
                )}
                <div className="space-y-1">
                  {projects.length === 0 ? (
                    <p className="rounded-lg p-2.5 text-xs" style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-secondary)" }}>
                      点击上方按钮一键载入拟南芥 TAIR10 WRKY 72 基因公开示范集。
                    </p>
                  ) : (
                    projects.map((p) => (
                      <button
                        key={p.project_id}
                        type="button"
                        onClick={() => void selectProject(p.project_id)}
                        className="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs transition"
                        style={{
                          backgroundColor:
                            activeProject?.project_id === p.project_id
                              ? "var(--accent-soft)"
                              : "transparent",
                        }}
                      >
                        <div className="truncate font-medium">{p.name}</div>
                        <span className="ml-2 shrink-0 tabular-nums" style={{ color: "var(--text-secondary)" }}>
                          {p.completed_steps}/{p.total_steps}
                        </span>
                      </button>
                    ))
                  )}
                </div>
              </div>

              <div>
                <div className="mb-2 text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>
                  DAG 流水线（M1–M9）
                </div>
                <div className="space-y-1">
                  {specs.map((spec) => {
                    const rec = dag?.steps.find((s) => s.step_id === spec.step_id);
                    const status = rec?.status ?? "pending";
                    const active = selectedStep === spec.step_id;
                    return (
                      <button
                        key={spec.step_id}
                        type="button"
                        onClick={() => setSelectedStep(spec.step_id)}
                        className="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs"
                        style={{
                          backgroundColor: active ? "var(--accent-soft)" : "transparent",
                        }}
                      >
                        <div className="min-w-0">
                          <div className="font-medium">
                            <span className="mr-1.5 font-mono text-[11px]" style={{ color: "var(--accent)" }}>
                              {spec.step_id}
                            </span>
                            {spec.title}
                          </div>
                          {rec?.duration_sec != null && (
                            <div className="text-[11px] tabular-nums" style={{ color: "var(--text-secondary)" }}>
                              {rec.duration_sec}s
                            </div>
                          )}
                        </div>
                        <span
                          className="ml-2 shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-medium"
                          style={{
                            color:
                              status === "completed"
                                ? "var(--ok)"
                                : status === "failed"
                                  ? "var(--danger)"
                                  : "var(--text-secondary)",
                          }}
                        >
                          {status === "completed" ? (
                            <CheckCircle2 size={14} />
                          ) : (
                            status
                          )}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>

            <button
              type="button"
              onClick={() => setCenterTab("tools")}
              className="mt-4 flex items-center justify-between rounded-lg px-3 py-2 text-xs surface-card"
            >
              <span className="flex items-center gap-1.5 font-medium">
                <Wrench size={14} />
                引擎合规体检
              </span>
              <span className="tabular-nums" style={{ color: "var(--text-secondary)" }}>
                {tools.filter((t) => t.available).length}/{tools.length}
              </span>
            </button>
          </aside>
        )}

        {/* 中栏：主工作区与交互画布 */}
        <main className="flex min-w-0 flex-1 flex-col overflow-hidden p-4">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex gap-1 rounded-lg p-1 surface-card">
              {(
                [
                  ["overview", "模块概览与质控"],
                  ["canvas", "交互画布 (PlotSpec)"],
                  ["table", "三线数据表"],
                  ["pangenome", "泛基因组 (V2)"],
                  ["deliver", "一键交付 & 写作"],
                  ["tools", "本地生信引擎"],
                ] as const
              ).map(([tabId, label]) => (
                <button
                  key={tabId}
                  type="button"
                  onClick={() => setCenterTab(tabId)}
                  className="rounded-md px-3 py-1 text-xs font-medium transition"
                  style={{
                    backgroundColor: centerTab === tabId ? "var(--accent-soft)" : "transparent",
                    color: centerTab === tabId ? "var(--accent)" : "var(--text-secondary)",
                  }}
                >
                  {label}
                </button>
              ))}
            </div>
            {activeSpec && (
              <div className="text-xs" style={{ color: "var(--text-secondary)" }}>
                {activeSpec.step_id} · {activeSpec.title_en}
              </div>
            )}
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto space-y-4">
            {!connected && (
              <div className="rounded-xl p-4 surface-card">
                <div className="font-semibold" style={{ color: "var(--danger)" }}>
                  尚未连接到 GeneKin FastAPI 后端（{backendUrl}）
                </div>
                <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
                  开发态请在终端运行 <code>uv run --directory backend python -m genekin</code>，或在顶部栏填写远程 Linux 服务器地址。
                </p>
              </div>
            )}

            {centerTab === "overview" && (
              <div className="space-y-4">
                {!activeProject ? (
                  <div className="rounded-2xl p-8 text-center surface-card">
                    <FlaskConical size={32} className="mx-auto mb-3" style={{ color: "var(--accent)" }} />
                    <h1 className="text-lg font-semibold">欢迎使用 GeneKin 一站式基因家族工作台</h1>
                    <p className="mx-auto mt-2 max-w-lg text-xs leading-relaxed" style={{ color: "var(--text-secondary)" }}>
                      确定性引擎算真相 + 软件内交互直接出图 + AI 读真数据零幻觉解读。点击下方按钮加载公开拟南芥 TAIR10 WRKY 72 基因示范集，立即体验一键流水线。
                    </p>
                    <button
                      type="button"
                      disabled={!connected}
                      onClick={() => void handleCreateDemo()}
                      className="mt-4 rounded-lg px-4 py-2 text-xs font-medium text-white disabled:opacity-40"
                      style={{ backgroundColor: "var(--accent)" }}
                    >
                      立即加载拟南芥 WRKY 示范项目
                    </button>
                  </div>
                ) : (
                  <>
                    <div className="rounded-xl p-4 surface-card">
                      <div className="flex items-center justify-between">
                        <div>
                          <h2 className="text-sm font-semibold">
                            {activeSpec?.step_id}: {activeSpec?.title}
                          </h2>
                          <p className="mt-0.5 text-xs" style={{ color: "var(--text-secondary)" }}>
                            {activeSpec?.description}
                          </p>
                        </div>
                        <span className="rounded-md px-2 py-1 text-xs font-mono" style={{ backgroundColor: "var(--bg-subtle)" }}>
                          status: {activeStepRecord?.status ?? "pending"}
                        </span>
                      </div>

                      {activeStepRecord && activeStepRecord.guardrails.length > 0 && (
                        <div className="mt-3 space-y-2">
                          {activeStepRecord.guardrails.map((g) => (
                            <div
                              key={g.guardrail_id}
                              className="rounded-lg p-3 text-xs"
                              style={{ backgroundColor: "var(--bg-subtle)" }}
                            >
                              <div className="flex items-center gap-1.5 font-semibold">
                                <ShieldCheck size={14} style={{ color: g.level === "pass" ? "var(--ok)" : "var(--warn)" }} />
                                [{g.guardrail_id}] {g.title}
                              </div>
                              <p className="mt-1">{g.summary}</p>
                              {g.actionable_hint && (
                                <p className="mt-1" style={{ color: "var(--text-secondary)" }}>
                                  建议：{g.actionable_hint}
                                </p>
                              )}
                            </div>
                          ))}
                        </div>
                      )}

                      {activeStepRecord && Object.keys(activeStepRecord.summary).length > 0 && (
                        <div className="mt-3 grid grid-cols-2 gap-2 md:grid-cols-4">
                          {Object.entries(activeStepRecord.summary)
                            .filter(([, v]) => typeof v !== "object")
                            .slice(0, 8)
                            .map(([k, v]) => (
                              <div
                                key={k}
                                className="rounded-lg p-2.5"
                                style={{ backgroundColor: "var(--bg-subtle)" }}
                              >
                                <div className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
                                  {k}
                                </div>
                                <div className="mt-0.5 truncate text-sm font-semibold tabular-nums">
                                  {String(v)}
                                </div>
                              </div>
                            ))}
                        </div>
                      )}
                    </div>

                    <div className="rounded-xl p-4 surface-card">
                      <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold">
                        <Activity size={14} style={{ color: "var(--accent)" }} />
                        实时 WebSocket 事件流
                      </div>
                      <div className="max-h-40 space-y-1 overflow-y-auto font-mono text-[11px]" style={{ color: "var(--text-secondary)" }}>
                        {events.length === 0 ? (
                          <div>等待流水线事件...</div>
                        ) : (
                          events.map((e, i) => (
                            <div key={`${e.timestamp}-${i}`}>
                              [{e.event_type}] {e.message}
                            </div>
                          ))
                        )}
                      </div>
                    </div>
                  </>
                )}
              </div>
            )}

            {centerTab === "canvas" && primaryPlot && (
              <div className="space-y-3">
                <div className="flex flex-wrap gap-1.5">
                  {(
                    [
                      ["fig1_composite", "Fig 1 五合一主图"],
                      ["fig3_circos", "Fig 3 染色体与复制"],
                      ["fig5_kaks", "Fig 5 Ka/Ks 与 Ks"],
                      ["fig6_promoter_expr", "Fig 6 启动子元件"],
                    ] as const
                  ).map(([fid, label]) => (
                    <button
                      key={fid}
                      type="button"
                      onClick={() => setActiveFigureId(fid)}
                      className="rounded-lg px-3 py-1.5 text-xs font-medium surface-card"
                      style={{
                        borderColor: activeFigureId === fid ? "var(--accent)" : undefined,
                        color: activeFigureId === fid ? "var(--accent)" : "var(--text-secondary)",
                      }}
                    >
                      {label}
                    </button>
                  ))}
                </div>

                {activeFigureId === "fig1_composite" ? (
                  <CompositeFigureCanvas
                    spec={primaryPlot}
                    data={compositeData}
                    onSwitchPalette={(pal) => void handleSwitchPalette(pal)}
                    onSwitchWidth={(preset) => void handleSwitchWidthPreset(preset)}
                    onBootstrapChange={(v) => void handleBootstrapChange(v)}
                    onExport={handleExportPlot}
                  />
                ) : (
                  <ExtraFigurePanel
                    figureId={activeFigureId}
                    title={
                      plots.find((p) => p.figure_id === activeFigureId)?.title ?? activeFigureId
                    }
                    data={extraPlotData[activeFigureId] ?? null}
                    onExport={handleExportPlotById}
                  />
                )}
              </div>
            )}

            {centerTab === "table" && (
              <div className="rounded-xl p-4 surface-card">
                <h2 className="mb-3 text-sm font-semibold">M3 家族蛋白理化性质表（前 15 条预览）</h2>
                {m3PreviewRows.length === 0 ? (
                  <p className="text-xs" style={{ color: "var(--text-secondary)" }}>
                    请先点击右上角「一键运行 9 步流水线」生成真实理化计算结果。
                  </p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full border-collapse text-left text-xs tabular-nums">
                      <thead>
                        <tr style={{ borderBottom: "1px solid var(--border-hairline)" }}>
                          <th className="py-2 pr-3">Gene ID</th>
                          <th className="py-2 pr-3">Length (aa)</th>
                          <th className="py-2 pr-3">MW (kDa)</th>
                          <th className="py-2 pr-3">pI</th>
                          <th className="py-2 pr-3">Instability</th>
                          <th className="py-2 pr-3">GRAVY</th>
                        </tr>
                      </thead>
                      <tbody>
                        {m3PreviewRows.map((row) => (
                          <tr
                            key={String(row.gene_id)}
                            style={{ borderBottom: "1px solid var(--border-hairline)" }}
                          >
                            <td className="py-1.5 pr-3 font-mono">{String(row.gene_id)}</td>
                            <td className="py-1.5 pr-3">{String(row.length_aa)}</td>
                            <td className="py-1.5 pr-3">{String(row.mw_kda)}</td>
                            <td className="py-1.5 pr-3">{String(row.pi)}</td>
                            <td className="py-1.5 pr-3">{String(row.instability_index)}</td>
                            <td className="py-1.5 pr-3">{String(row.gravy)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}

            {centerTab === "pangenome" && (
              <PangenomePanel
                api={api}
                projectId={activeProject?.project_id ?? null}
                familyName={activeProject?.family_name ?? "GeneFamily"}
              />
            )}

            {centerTab === "deliver" && (
              <div className="space-y-4">
                <div className="rounded-xl p-4 surface-card">
                  <h2 className="text-sm font-semibold">一键导出科研交付包</h2>
                  <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
                    全部文件在本地生成，支持直接审阅、投稿附件提交与可复现归档。
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={!activeProject}
                      onClick={() => void handleExportBundleItem("html-report")}
                      className="rounded-lg px-3 py-2 text-xs font-medium text-white disabled:opacity-40"
                      style={{ backgroundColor: "var(--accent)" }}
                    >
                      下载 Apple HIG 离线 HTML 报告
                    </button>
                    <button
                      type="button"
                      disabled={!activeProject}
                      onClick={() => void handleExportBundleItem("excel")}
                      className="rounded-lg px-3 py-2 text-xs font-medium surface-card disabled:opacity-40"
                    >
                      下载规范多 Sheet Excel 汇总表
                    </button>
                    <button
                      type="button"
                      disabled={!activeProject}
                      onClick={() => void handleExportBundleItem("ro-crate")}
                      className="rounded-lg px-3 py-2 text-xs font-medium surface-card disabled:opacity-40"
                    >
                      下载 RO-Crate v1.1 溯源清单
                    </button>
                  </div>
                </div>

                <div className="rounded-xl p-4 surface-card space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h2 className="text-sm font-semibold">论文 Materials &amp; Methods / Results 初稿生成</h2>
                      <p className="text-xs" style={{ color: "var(--text-secondary)" }}>
                        严格锚定后端真实统计值；已填 API Key 时自动启用学术润色。
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <select
                        value={draftLang}
                        onChange={(e) => setDraftLang(e.target.value as "zh" | "en")}
                        className="rounded-md px-2 py-1 text-xs surface-card"
                      >
                        <option value="zh">中文初稿</option>
                        <option value="en">English Draft</option>
                      </select>
                      <button
                        type="button"
                        disabled={!activeProject || draftLoading}
                        onClick={() => void handleGenerateDraft()}
                        className="rounded-lg px-3 py-1.5 text-xs font-medium text-white disabled:opacity-40"
                        style={{ backgroundColor: "var(--accent)" }}
                      >
                        {draftLoading ? "生成中..." : "一键生成段落"}
                      </button>
                    </div>
                  </div>

                  {manuscriptDraft && (
                    <div className="space-y-3 text-xs leading-relaxed">
                      <div className="rounded-lg p-3" style={{ backgroundColor: "var(--bg-subtle)" }}>
                        <div className="mb-1 flex items-center justify-between font-semibold">
                          <span>Materials &amp; Methods</span>
                          <span className="font-mono text-[10px]" style={{ color: "var(--text-secondary)" }}>
                            {manuscriptDraft.mode}
                          </span>
                        </div>
                        <p>{manuscriptDraft.methods}</p>
                      </div>
                      <div className="rounded-lg p-3" style={{ backgroundColor: "var(--bg-subtle)" }}>
                        <div className="mb-1 font-semibold">Results</div>
                        <p>{manuscriptDraft.results}</p>
                      </div>
                      <div className="rounded-lg p-3 font-mono text-[11px]" style={{ backgroundColor: "var(--bg-subtle)" }}>
                        <div className="mb-1 font-sans font-semibold">BibTeX Core References</div>
                        <pre className="whitespace-pre-wrap">{manuscriptDraft.bibtex}</pre>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            )}

            {centerTab === "tools" && (
              <div className="rounded-xl p-4 surface-card">
                <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold">
                  <Cpu size={15} style={{ color: "var(--accent)" }} />
                  本机生信工具探测与许可证三层隔离状态
                </h2>
                <div className="space-y-2">
                  {tools.map((t) => (
                    <div
                      key={t.tool_id}
                      className="flex items-center justify-between rounded-lg p-2.5 text-xs"
                      style={{ backgroundColor: "var(--bg-subtle)" }}
                    >
                      <div>
                        <div className="font-semibold">
                          {t.display_name}
                          <span className="ml-2 rounded px-1.5 py-0.5 text-[10px] font-mono surface-card">
                            {t.license_zone.toUpperCase()} · {t.spdx_license}
                          </span>
                        </div>
                        <div className="mt-0.5 text-[11px]" style={{ color: "var(--text-secondary)" }}>
                          {t.available ? `${t.executable} · ${t.version ?? ""}` : t.fallback_note || "未检测到"}
                        </div>
                      </div>
                      <span
                        className="font-medium"
                        style={{ color: t.available ? "var(--ok)" : "var(--warn)" }}
                      >
                        {t.available ? "已就绪" : "内置降级"}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </main>

        {/* 右栏：可折叠 AI 科研副驾 */}
        {rightOpen && (
          <aside
            className="flex w-84 shrink-0 flex-col overflow-y-auto p-3"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderLeft: "1px solid var(--border-hairline)",
            }}
          >
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-1.5 font-semibold">
                <Sparkles size={15} style={{ color: "var(--accent)" }} />
                AI 零幻觉科研解读
              </div>
              <span
                className="rounded px-1.5 py-0.5 text-[10px]"
                style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent)" }}
              >
                隐私脱敏已开启
              </span>
            </div>

            {/* OpenAI 兼容模型精简配置 */}
            <div className="mb-3 space-y-2 rounded-xl p-2.5 text-xs" style={{ backgroundColor: "var(--bg-subtle)" }}>
              <div className="flex items-center justify-between">
                <span className="font-medium">OpenAI 兼容服务商</span>
                <select
                  value={provider.provider_name}
                  onChange={(e) => {
                    const name = e.target.value;
                    const preset = PROVIDER_PRESETS[name];
                    setProvider((prev) => ({
                      ...prev,
                      provider_name: name,
                      base_url: preset?.base_url ?? prev.base_url,
                      model: preset?.model ?? prev.model,
                    }));
                  }}
                  className="rounded px-1.5 py-0.5 text-xs surface-card"
                >
                  <option value="deepseek">DeepSeek</option>
                  <option value="qwen">通义千问 (Qwen)</option>
                  <option value="openai">OpenAI</option>
                  <option value="siliconflow">硅基流动</option>
                  <option value="ollama">本地 Ollama (/v1)</option>
                </select>
              </div>
              <input
                value={provider.model}
                onChange={(e) => setProvider((p) => ({ ...p, model: e.target.value }))}
                placeholder="Model name"
                className="w-full rounded px-2 py-1 text-xs surface-card"
              />
              <input
                type="password"
                value={provider.api_key}
                onChange={(e) => setProvider((p) => ({ ...p, api_key: e.target.value }))}
                placeholder="API Key（留空自动启用本地确定性解读）"
                className="w-full rounded px-2 py-1 text-xs surface-card"
              />
            </div>

            <div className="mb-3 flex gap-1.5">
              <input
                value={aiQuestion}
                onChange={(e) => setAiQuestion(e.target.value)}
                placeholder="提问或指令，如：解读当前结果与优先验证基因"
                className="min-w-0 flex-1 rounded-lg px-2.5 py-1.5 text-xs surface-card"
              />
              <button
                type="button"
                disabled={!activeProject || aiLoading}
                onClick={() => void handleInterpret()}
                className="shrink-0 rounded-lg px-3 py-1.5 text-xs font-medium text-white disabled:opacity-40"
                style={{ backgroundColor: "var(--accent)" }}
              >
                {aiLoading ? "解读中..." : "解读"}
              </button>
            </div>

            {aiResult ? (
              <div className="space-y-3 text-xs leading-relaxed">
                <div className="rounded-xl p-3 surface-card">
                  <div className="mb-1 flex items-center justify-between text-[11px]" style={{ color: "var(--text-secondary)" }}>
                    <span>核心结论</span>
                    <span className="font-mono">{aiResult.mode}</span>
                  </div>
                  <p>{aiResult.summary}</p>
                </div>

                {aiResult.citations.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {aiResult.citations.map((c) => (
                      <span
                        key={c.ref_id}
                        className="rounded-md px-2 py-1 text-[11px] tabular-nums"
                        style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent)" }}
                      >
                        {c.label}: {String(c.value)}
                      </span>
                    ))}
                  </div>
                )}

                <div className="rounded-xl p-3 surface-card">
                  <div className="mb-1.5 font-semibold">关键发现（锚定源数据）</div>
                  <ul className="list-disc space-y-1 pl-4">
                    {aiResult.key_findings.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </div>

                {aiResult.candidate_genes.length > 0 && (
                  <div className="rounded-xl p-3 surface-card">
                    <div className="mb-1.5 font-semibold">优先关注候选基因</div>
                    <div className="space-y-1.5">
                      {aiResult.candidate_genes.map((g) => (
                        <div key={g.gene_id} className="rounded p-2" style={{ backgroundColor: "var(--bg-subtle)" }}>
                          <div className="font-mono font-semibold">{g.gene_id}</div>
                          <div style={{ color: "var(--text-secondary)" }}>{g.reason}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="rounded-xl p-3 surface-card">
                  <div className="mb-1 font-semibold">方法学边界与局限</div>
                  <ul className="list-disc space-y-1 pl-4" style={{ color: "var(--text-secondary)" }}>
                    {aiResult.limitations.map((lim, idx) => (
                      <li key={idx}>{lim}</li>
                    ))}
                  </ul>
                </div>
              </div>
            ) : (
              <div className="rounded-xl p-4 text-xs leading-relaxed" style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-secondary)" }}>
                运行流水线后，AI 将严格基于后端真实统计 JSON 生成可溯源解读，绝不编造数值或上传原始基因组序列。
              </div>
            )}
          </aside>
        )}
      </div>
    </div>
  );
}
