import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  CheckCircle2,
  ChevronRight,
  Cpu,
  FlaskConical,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Play,
  ShieldCheck,
  Sparkles,
  Wrench,
} from "lucide-react";
import { GeneKinApiClient } from "./api/client";
import type {
  AIInterpretResponse,
  AIProviderConfig,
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
    Control: "#999999",
  },
  plant_fifty: {
    "Group I": "#0B3D2E",
    "Group II": "#1E8E63",
    "Group III": "#3FA97E",
    Control: "#999999",
  },
  nature: {
    "Group I": "#780018",
    "Group II": "#CC0044",
    "Group III": "#14664B",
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

  const [selectedStep, setSelectedStep] = useState<StepId>("M1");
  const [centerTab, setCenterTab] = useState<"overview" | "canvas" | "table" | "tools">("overview");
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

  const selectProject = useCallback(
    async (projectId: string) => {
      const [meta, dagState, plotList] = await Promise.all([
        api.getProject(projectId),
        api.getDag(projectId),
        api.listPlots(projectId),
      ]);
      setActiveProject(meta);
      setDag(dagState);
      setPlots(plotList);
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

  const handleRunAll = async (force = false) => {
    if (!activeProject) return;
    setRunning(true);
    try {
      const result = await api.runPipeline(activeProject.project_id, undefined, force);
      setDag(result);
      const updatedProjects = await api.listProjects();
      setProjects(updatedProjects);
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
                <div className="mb-2 flex items-center justify-between">
                  <span className="text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>
                    项目工作区
                  </span>
                  <button
                    type="button"
                    onClick={() => void handleCreateDemo()}
                    disabled={!connected}
                    className="rounded-md px-2 py-1 text-xs font-medium text-white disabled:opacity-40"
                    style={{ backgroundColor: "var(--accent)" }}
                  >
                    + 拟南芥 WRKY 示例
                  </button>
                </div>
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
              <div className="rounded-xl p-4 surface-card space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-semibold">{primaryPlot.title}</h2>
                    <div className="text-xs tabular-nums" style={{ color: "var(--text-secondary)" }}>
                      {primaryPlot.canvas.width_mm} × {primaryPlot.canvas.height_mm} mm · {primaryPlot.canvas.dpi} DPI · {primaryPlot.typography.latin_font}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {(["okabe_ito", "plant_fifty", "nature"] as const).map((pal) => (
                      <button
                        key={pal}
                        type="button"
                        onClick={() => void handleSwitchPalette(pal)}
                        className="rounded-md px-2 py-1 text-xs surface-card"
                        style={{
                          borderColor: primaryPlot.palette_name === pal ? "var(--accent)" : undefined,
                          color: primaryPlot.palette_name === pal ? "var(--accent)" : undefined,
                        }}
                      >
                        {pal}
                      </button>
                    ))}
                    <button
                      type="button"
                      onClick={() => void handleSwitchWidthPreset("single_column")}
                      className="rounded-md px-2 py-1 text-xs surface-card"
                    >
                      单栏 85mm
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleSwitchWidthPreset("double_column")}
                      className="rounded-md px-2 py-1 text-xs surface-card"
                    >
                      双栏 175mm
                    </button>
                  </div>
                </div>

                {/* 声明式 PlotSpec 实时 SVG 预览画布 */}
                <div className="overflow-x-auto rounded-lg bg-white p-4 text-slate-900">
                  <svg viewBox="0 0 760 220" className="w-full max-w-3xl">
                    <text x="12" y="22" fontSize="13" fontWeight="600" fontFamily="Arial">
                      {primaryPlot.title} ({primaryPlot.canvas.width_mm} mm)
                    </text>
                    {Object.entries(primaryPlot.group_colors).map(([group, color], idx) => {
                      const y = 48 + idx * 38;
                      return (
                        <g key={group}>
                          <line x1="20" y1={y + 8} x2="110" y2={y + 8} stroke="#475569" strokeWidth="1.5" />
                          <circle cx="110" cy={y + 8} r="4" fill={color} />
                          <text x="122" y={y + 12} fontSize="11" fontFamily="Arial">
                            {group}
                          </text>
                          <rect x="220" y={y} width="120" height="16" rx="3" fill={color} opacity="0.88" />
                          <text x="228" y={y + 12} fontSize="10" fill="#ffffff" fontFamily="Arial">
                            WRKY Domain (PF03106)
                          </text>
                          <line x1="380" y1={y + 8} x2="660" y2={y + 8} stroke="#94a3b8" strokeWidth="1.5" />
                          <rect x="395" y={y + 2} width="55" height="12" fill={color} />
                          <rect x="480" y={y + 2} width="78" height="12" fill={color} />
                          <rect x="585" y={y + 2} width="45" height="12" fill={color} />
                        </g>
                      );
                    })}
                  </svg>
                </div>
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
