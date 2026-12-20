import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  Check,
  CheckCircle2,
  ChevronRight,
  Copy,
  Cpu,
  Download,
  FileText,
  FolderOpen,
  Languages,
  Layers,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Play,
  Settings,
  ShieldCheck,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { open as openFileDialog } from "@tauri-apps/plugin-dialog";
import { GeneKinApiClient } from "./api/client";
import { AiCopilotPanel, type ChatTurnItem } from "./components/AiCopilotPanel";
import { CompositeFigureCanvas } from "./components/CompositeFigureCanvas";
import { ExtraFigurePanel, type RenderedFigureId } from "./components/ExtraFigurePanel";
import { PangenomePanel } from "./components/PangenomePanel";
import { SettingsModal } from "./components/SettingsModal";
import { StepDataTable } from "./components/StepDataTable";
import { getDict, loadInitialLang, localizeGuardrail, saveUiLang, STEP_DESC_EN, type UiLang } from "./i18n";
import type {
  AIInterpretResponse,
  AIProviderPreset,
  AISettingsPublicView,
  CompositePlotData,
  DAGRunStatus,
  ManuscriptExportFormat,
  PipelineEvent,
  PlotExportFormat,
  PlotSpec,
  ProjectMetadata,
  ProjectSummary,
  StepId,
  StepSpec,
  ToolInfo,
} from "./types/contracts";

type ActiveView = StepId | "PAN" | "DELIVER";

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

const STEP_FIGURE_MAP: Partial<Record<StepId, RenderedFigureId>> = {
  M2: "fig_m3_properties",
  M3: "fig_m3_properties",
  M4: "fig2_phylo",
  M6: "fig3_circos",
  M7: "fig5_kaks",
  M8: "fig6_promoter_expr",
};

const STEP_WITH_TABLE = new Set<StepId>(["M2", "M3", "M6", "M7", "M8", "M9"]);

export default function App() {
  const [backendUrl, setBackendUrl] = useState("http://127.0.0.1:18421");
  const api = useMemo(() => new GeneKinApiClient(backendUrl), [backendUrl]);

  const [connected, setConnected] = useState(false);
  const [booting, setBooting] = useState(true);
  const [runtimeMode, setRuntimeMode] = useState<"bundled" | "dev">("bundled");
  const [showEndpointMenu, setShowEndpointMenu] = useState(false);
  const [showEngineModal, setShowEngineModal] = useState(false);
  const [showSettingsModal, setShowSettingsModal] = useState(false);
  const [endpointDraft, setEndpointDraft] = useState("http://127.0.0.1:18421");
  const [backendVersion, setBackendVersion] = useState<string>("");

  const [specs, setSpecs] = useState<StepSpec[]>([]);
  const [tools, setTools] = useState<ToolInfo[]>([]);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [activeProject, setActiveProject] = useState<ProjectMetadata | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const [dag, setDag] = useState<DAGRunStatus | null>(null);
  const [plots, setPlots] = useState<PlotSpec[]>([]);
  const [compositeData, setCompositeData] = useState<CompositePlotData | null>(null);
  const [plotRevision, setPlotRevision] = useState<number>(1);
  const [stepTables, setStepTables] = useState<
    Record<string, { columns: string[]; rows: Array<Record<string, string>> }>
  >({});

  const [showCustomForm, setShowCustomForm] = useState(false);
  const [customForm, setCustomForm] = useState({
    name: "",
    species_name: "Arabidopsis thaliana",
    family_name: "WRKY",
    pfam_id: "PF03106",
    genome_scope: "single" as "single" | "multi",
    protein_fasta: "",
    gff3: "",
    hmm_profile: "",
    cds_fasta: "",
    promoter_fasta: "",
    expression_matrix: "",
    pangenome_dir: "",
  });

  const [activeView, setActiveView] = useState<ActiveView>("M1");
  const [lang, setLang] = useState<UiLang>(loadInitialLang);
  const t = useMemo(() => getDict(lang), [lang]);
  const [draftLang, setDraftLang] = useState<"zh" | "en">(loadInitialLang);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const handleToggleLang = (next: UiLang) => {
    setLang(next);
    setDraftLang(next);
    saveUiLang(next);
    if (activeProject && manuscriptDraft && manuscriptDraft.language !== next) {
      void api
        .generateManuscriptDraft(activeProject.project_id, next)
        .then((res) => setManuscriptDraft(res))
        .catch(() => {});
    }
    if (activeProject && aiResult && aiResult.mode === "offline_deterministic_fallback") {
      const scope = activeView === "DELIVER" || activeView === "PAN" ? "global" : activeView;
      void api
        .interpretAI(activeProject.project_id, scope, "", undefined, next)
        .then((res) => setAiResult(res))
        .catch(() => {});
    }
  };

  const [manuscriptDraft, setManuscriptDraft] = useState<{
    mode: string;
    language: string;
    methods: string;
    results: string;
    bibtex: string;
  } | null>(null);
  const [draftLoading, setDraftLoading] = useState(false);
  const [exportingManuscriptFmt, setExportingManuscriptFmt] = useState<ManuscriptExportFormat | null>(null);
  const [includeManuscriptFigures, setIncludeManuscriptFigures] = useState(true);
  const [exportingDeck, setExportingDeck] = useState(false);
  const [leftOpen, setLeftOpen] = useState(true);
  const [rightOpen, setRightOpen] = useState(true);
  const [running, setRunning] = useState(false);
  const [m9Busy, setM9Busy] = useState(false);
  const [events, setEvents] = useState<PipelineEvent[]>([]);

  const [aiPresets, setAiPresets] = useState<AIProviderPreset[]>([]);
  const [aiSettings, setAiSettings] = useState<AISettingsPublicView | null>(null);
  const [aiResult, setAiResult] = useState<AIInterpretResponse | null>(null);
  const [aiLoading, setAiLoading] = useState(false);
  const [chatTurns, setChatTurns] = useState<ChatTurnItem[]>([]);
  const [chatLoading, setChatLoading] = useState(false);

  const wsRef = useRef<WebSocket | null>(null);

  const bootstrap = useCallback(async () => {
    try {
      const h = await api.health();
      setConnected(true);
      setBooting(false);
      setBackendVersion(h.version);
      if (h.runtime_mode === "bundled" || h.runtime_mode === "dev") {
        setRuntimeMode(h.runtime_mode);
      }
      const [specList, toolList, projList, presetList, savedAi] = await Promise.all([
        api.getPipelineSpecs(),
        api.listTools(),
        api.listProjects(),
        api.getAIProviderPresets(),
        api.getAISettings(),
      ]);
      setSpecs(specList);
      setTools(toolList);
      setProjects(projList);
      setAiPresets(presetList);
      setAiSettings(savedAi);
    } catch {
      setConnected(false);
    }
  }, [api]);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  useEffect(() => {
    if (connected) return;
    const bootTimer = window.setTimeout(() => setBooting(false), 8000);
    const timer = window.setInterval(() => {
      void bootstrap();
    }, 1000);
    return () => {
      window.clearTimeout(bootTimer);
      window.clearInterval(timer);
    };
  }, [connected, bootstrap]);

  const isLocalBackend = /^https?:\/\/(127\.0\.0\.1|localhost)(:\d+)?\/?$/i.test(backendUrl.trim());
  const engineStatusLabel = connected
    ? isLocalBackend
      ? runtimeMode === "bundled"
        ? t.engineBundledReady
        : t.engineLocalReady
      : t.engineRemoteReady
    : booting
      ? t.engineStarting
      : t.engineOffline;

  const pangenomeAssetPath = useMemo(() => {
    const asset = activeProject?.assets.find((a) => a.role === "pangenome_dir");
    return asset?.path ?? "";
  }, [activeProject]);

  const isMultiGenomeProject = Boolean(pangenomeAssetPath);

  const loadStepTable = useCallback(
    async (projectId: string, stepId: StepId) => {
      if (!STEP_WITH_TABLE.has(stepId)) return;
      try {
        const res = await api.getStepTable(projectId, stepId);
        setStepTables((prev) => ({
          ...prev,
          [stepId]: { columns: res.columns, rows: res.rows },
        }));
      } catch {
        // 忽略尚未生成表的步骤
      }
    },
    [api]
  );

  const selectProject = useCallback(
    async (projectId: string) => {
      const [meta, dagState, plotList, plotData] = await Promise.all([
        api.getProject(projectId),
        api.getDag(projectId),
        api.listPlots(projectId),
        api.getPlotData(projectId, "fig1_composite"),
      ]);
      setActiveProject(meta);
      setDag(dagState);
      setPlots(plotList);
      setCompositeData(plotData);
      setStepTables({});
      setManuscriptDraft(null);
      setAiResult(null);
      setChatTurns([]);
      setPlotRevision((v) => v + 1);

      const hasPan = meta.assets.some((a) => a.role === "pangenome_dir");
      setActiveView((prev) => (prev === "PAN" && !hasPan ? "M1" : prev));

      // 预加载当前已完成模块的表格
      const completedWithTables = dagState.steps
        .filter((s) => s.status === "completed" && STEP_WITH_TABLE.has(s.step_id))
        .map((s) => s.step_id);
      await Promise.all(completedWithTables.map((sid) => loadStepTable(projectId, sid)));

      if (wsRef.current) {
        wsRef.current.close();
      }
      wsRef.current = api.subscribeProjectEvents(projectId, (ev) => {
        setEvents((prev) => [ev, ...prev].slice(0, 60));
      });
    },
    [api, loadStepTable]
  );

  // 自动选中首个工作区项目（若存在且未选中）
  useEffect(() => {
    if (!activeProject && projects.length > 0 && connected) {
      void selectProject(projects[0].project_id);
    }
  }, [activeProject, projects, connected, selectProject]);

  const pickFile = async (
    field:
      | "protein_fasta"
      | "gff3"
      | "hmm_profile"
      | "cds_fasta"
      | "promoter_fasta"
      | "expression_matrix",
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
      // 浏览器模式忽略原生对话框
    }
  };

  const pickPangenomeDir = async () => {
    try {
      const selected = await openFileDialog({ directory: true, multiple: false });
      if (typeof selected === "string" && selected) {
        setCustomForm((f) => ({
          ...f,
          genome_scope: "multi",
          pangenome_dir: selected,
        }));
      }
    } catch {
      // 浏览器模式忽略原生对话框
    }
  };

  const handleCreateDemo = async () => {
    // 防止反复点击产生多个同名重复 WRKY 示例项目
    const existingDemo = projects.find((p) => p.name.includes("TAIR10 Demo"));
    if (existingDemo) {
      await selectProject(existingDemo.project_id);
      return;
    }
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
    if (customForm.pangenome_dir.trim()) {
      assets.push({ role: "pangenome_dir", path: customForm.pangenome_dir.trim() });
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

  const handleDeleteProject = async (projectId: string) => {
    await api.deleteProject(projectId);
    setConfirmDeleteId(null);
    const updatedList = await api.listProjects();
    setProjects(updatedList);
    if (activeProject?.project_id === projectId) {
      setActiveProject(null);
      setDag(null);
      setPlots([]);
      setCompositeData(null);
      setStepTables({});
      setAiResult(null);
      setManuscriptDraft(null);
      if (updatedList.length > 0) {
        await selectProject(updatedList[0].project_id);
      }
    }
  };

  const handleAttachPangenomeToCurrent = async () => {
    if (!activeProject) return;
    try {
      const selected = await openFileDialog({ directory: true, multiple: false });
      if (typeof selected === "string" && selected) {
        const updated = await api.attachAsset(activeProject.project_id, "pangenome_dir", selected);
        setActiveProject(updated);
        setActiveView("PAN");
      }
    } catch {
      // 浏览器模式忽略
    }
  };

  const handleAttachExpressionAndRunM9 = async () => {
    if (!activeProject) return;
    try {
      const selected = await openFileDialog({
        multiple: false,
        filters: [{ name: "expression_matrix", extensions: ["tsv", "csv", "txt"] }],
      });
      if (typeof selected !== "string" || !selected) return;
      setM9Busy(true);
      const updated = await api.attachAsset(activeProject.project_id, "expression_matrix", selected);
      setActiveProject(updated);
      const result = await api.runPipeline(activeProject.project_id, ["M9"], true);
      setDag(result);
      await loadStepTable(activeProject.project_id, "M9");
    } finally {
      setM9Busy(false);
    }
  };

  const handleRunAll = async (force = false) => {
    if (!activeProject) return;
    setRunning(true);
    try {
      const result = await api.runPipeline(activeProject.project_id, undefined, force);
      setDag(result);
      const [updatedProjects, plotData] = await Promise.all([
        api.listProjects(),
        api.getPlotData(activeProject.project_id, "fig1_composite"),
      ]);
      setProjects(updatedProjects);
      setCompositeData(plotData);
      setPlotRevision((v) => v + 1);
      await Promise.all(
        (["M2", "M3", "M6", "M7", "M8", "M9"] as StepId[]).map((sid) =>
          loadStepTable(activeProject.project_id, sid)
        )
      );
      const scope = activeView === "DELIVER" || activeView === "PAN" ? "global" : activeView;
      const aiResp = await api.interpretAI(activeProject.project_id, scope, "", undefined, lang);
      setAiResult(aiResp);
    } finally {
      setRunning(false);
    }
  };

  const handleInterpret = async () => {
    if (!activeProject) return;
    setAiLoading(true);
    try {
      const scope = activeView === "DELIVER" || activeView === "PAN" ? "global" : activeView;
      const resp = await api.interpretAI(activeProject.project_id, scope, "", undefined, lang);
      setAiResult(resp);
      if (resp.tool_actions && resp.tool_actions.length > 0) {
        const refreshedPlots = await api.listPlots(activeProject.project_id);
        setPlots(refreshedPlots);
        setPlotRevision((v) => v + 1);
      }
    } finally {
      setAiLoading(false);
    }
  };

  const handleAskQuestion = async (question: string) => {
    if (!activeProject) return;
    const scope = activeView === "DELIVER" || activeView === "PAN" ? "global" : activeView;
    const history = chatTurns.map((turn) => ({ role: turn.role, content: turn.content }));
    const userTurn: ChatTurnItem = {
      id: `u_${Date.now()}`,
      role: "user",
      content: question,
    };
    setChatTurns((prev) => [...prev, userTurn]);
    setChatLoading(true);
    try {
      const resp = await api.chatAI(activeProject.project_id, {
        question,
        scope,
        language: lang,
        history,
      });
      setChatTurns((prev) => [
        ...prev,
        {
          id: `a_${Date.now()}`,
          role: "assistant",
          content: resp.answer,
          mode: resp.mode,
          provider_used: resp.provider_used,
          model_used: resp.model_used,
          citations: resp.citations,
          warning: resp.warning,
        },
      ]);
      if (resp.tool_actions && resp.tool_actions.length > 0) {
        const refreshedPlots = await api.listPlots(activeProject.project_id);
        setPlots(refreshedPlots);
        setPlotRevision((v) => v + 1);
      }
    } catch (err) {
      setChatTurns((prev) => [
        ...prev,
        {
          id: `err_${Date.now()}`,
          role: "assistant",
          content: err instanceof Error ? err.message : String(err),
          mode: "local_grounded_qa",
        },
      ]);
    } finally {
      setChatLoading(false);
    }
  };

  const handleSwitchSyntenyStyle = async (style: "tbtools_circos" | "tbtools_linear") => {
    if (!activeProject) return;
    const updated = await api.patchPlot(activeProject.project_id, "fig3_circos", {
      extra: { synteny_style: style },
    });
    setPlots((prev) => prev.map((p) => (p.figure_id === updated.figure_id ? updated : p)));
    setPlotRevision((v) => v + 1);
  };

  const handleSwitchPalette = async (paletteName: string) => {
    if (!activeProject || plots.length === 0) return;
    const primary = plots[0];
    const updated = await api.patchPlot(activeProject.project_id, primary.figure_id, {
      palette_name: paletteName,
      group_colors: PALETTES[paletteName] ?? primary.group_colors,
    });
    setPlots((prev) => prev.map((p) => (p.figure_id === updated.figure_id ? updated : p)));
    setPlotRevision((v) => v + 1);
  };

  const handleSwitchWidthPreset = async (preset: "single_column" | "double_column") => {
    if (!activeProject || plots.length === 0) return;
    const primary = plots[0];
    const width_mm = preset === "single_column" ? 85 : 175;
    const updated = await api.patchPlot(activeProject.project_id, primary.figure_id, {
      canvas: { preset, width_mm },
    });
    setPlots((prev) => prev.map((p) => (p.figure_id === updated.figure_id ? updated : p)));
    setPlotRevision((v) => v + 1);
  };

  const handleBootstrapChange = async (threshold: number) => {
    if (!activeProject || plots.length === 0) return;
    const primary = plots[0];
    const updated = await api.patchPlot(activeProject.project_id, primary.figure_id, {
      bootstrap_threshold: threshold,
    });
    setPlots((prev) => prev.map((p) => (p.figure_id === updated.figure_id ? updated : p)));
    setPlotRevision((v) => v + 1);
  };

  const handleExportPlotById = async (figureId: string, fmt: PlotExportFormat) => {
    if (!activeProject) return;
    const blob = await api.downloadPlotExport(activeProject.project_id, figureId, fmt);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${activeProject.family_name}_${figureId}.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleExportPlot = async (fmt: PlotExportFormat) => {
    if (plots.length === 0) return;
    await handleExportPlotById(plots[0].figure_id, fmt);
  };

  const handleExportBundleItem = async (
    kind: "excel" | "ro-crate" | "html-report" | "figures-pptx"
  ) => {
    if (!activeProject) return;
    if (kind === "figures-pptx") setExportingDeck(true);
    try {
      const blob = await api.downloadProjectExport(activeProject.project_id, kind);
      const extMap = {
        excel: `${activeProject.family_name}_summary.xlsx`,
        "ro-crate": "ro-crate-metadata.json",
        "html-report": `${activeProject.family_name}_report.html`,
        "figures-pptx": `${activeProject.family_name}_figures_deck.pptx`,
      };
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = extMap[kind];
      a.click();
      URL.revokeObjectURL(url);
    } finally {
      if (kind === "figures-pptx") setExportingDeck(false);
    }
  };

  const handleGenerateDraft = async () => {
    if (!activeProject) return;
    setDraftLoading(true);
    try {
      const res = await api.generateManuscriptDraft(activeProject.project_id, draftLang);
      setManuscriptDraft(res);
    } finally {
      setDraftLoading(false);
    }
  };

  const copyText = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey(null), 1800);
    } catch {
      // 忽略剪贴板权限拒绝
    }
  };

  const handleExportManuscript = async (fmt: ManuscriptExportFormat) => {
    if (!activeProject) return;
    setExportingManuscriptFmt(fmt);
    try {
      const targetLang = (manuscriptDraft?.language as "zh" | "en" | undefined) ?? draftLang;
      const blob = await api.exportManuscript(activeProject.project_id, {
        format: fmt,
        language: targetLang,
        include_figures: includeManuscriptFigures,
        methods: manuscriptDraft?.methods,
        results: manuscriptDraft?.results,
        bibtex: manuscriptDraft?.bibtex,
        mode: manuscriptDraft?.mode,
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${activeProject.family_name}_manuscript_${targetLang}.${fmt}`;
      a.click();
      URL.revokeObjectURL(url);
    } finally {
      setExportingManuscriptFmt(null);
    }
  };

  const activeStepId: StepId | null =
    activeView !== "PAN" && activeView !== "DELIVER" ? activeView : null;
  const activeStepRecord = activeStepId
    ? dag?.steps.find((s) => s.step_id === activeStepId) ?? null
    : null;
  const activeSpec = activeStepId
    ? specs.find((s) => s.step_id === activeStepId) ?? null
    : null;
  const primaryPlot = plots[0] ?? null;

  const figureTitleForStep = (fid: RenderedFigureId): string => {
    switch (fid) {
      case "fig_m3_properties":
        return t.figM3Title;
      case "fig2_phylo":
        return t.figPhyloTitle;
      case "fig3_circos":
        return t.figSyntenyTitle;
      case "fig5_kaks":
        return t.figKaksTitle;
      case "fig6_promoter_expr":
        return t.figPromoterTitle;
    }
  };

  const tableTitleForStep = (sid: StepId): string => {
    switch (sid) {
      case "M2":
        return t.m2TableTitle;
      case "M3":
        return t.m3TableTitle;
      case "M6":
        return t.m6TableTitle;
      case "M7":
        return t.m7TableTitle;
      case "M8":
        return t.m8TableTitle;
      case "M9":
        return t.m9TableTitle;
      default:
        return sid;
    }
  };

  const isFigureReadyForStep = (sid: StepId): boolean => {
    if (!dag) return false;
    const statusOf = (id: StepId) => dag.steps.find((s) => s.step_id === id)?.status === "completed";
    if (sid === "M2" || sid === "M3") return statusOf("M3");
    if (sid === "M4") return statusOf("M5");
    if (sid === "M5") return statusOf("M5");
    if (sid === "M6") return statusOf("M6");
    if (sid === "M7") return statusOf("M7");
    if (sid === "M8") return statusOf("M8");
    return false;
  };

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden text-sm">
      {/* 顶部极简 Apple 风格工具栏 */}
      <header
        className="flex h-12 shrink-0 items-center justify-between px-4"
        style={{
          backgroundColor: "var(--bg-surface)",
          borderBottom: "1px solid var(--border-hairline)",
        }}
      >
        <div className="flex min-w-0 items-center gap-3">
          <button
            type="button"
            onClick={() => setLeftOpen((v) => !v)}
            className="rounded-md p-1.5 hover:opacity-80"
            title={t.toggleLeftSidebar}
          >
            {leftOpen ? <PanelLeftClose size={17} /> : <PanelLeftOpen size={17} />}
          </button>
          <div className="flex shrink-0 items-center gap-2 font-semibold tracking-tight">
            <img src="/genekin-icon.png" alt="GeneKin" className="h-6 w-6 rounded-md object-contain" />
            <span>GeneKin</span>
            <span
              className="rounded px-1.5 py-0.5 text-[11px] font-medium"
              style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent)" }}
            >
              v{backendVersion || "0.7.0"}
            </span>
          </div>
          {activeProject && (
            <div className="flex min-w-0 items-center gap-1.5 text-xs" style={{ color: "var(--text-secondary)" }}>
              <ChevronRight size={13} className="shrink-0" />
              <span className="truncate font-medium" style={{ color: "var(--text-primary)" }}>
                {activeProject.name}
              </span>
              <span
                className="shrink-0 rounded px-1.5 py-0.5 text-[10px]"
                style={{ backgroundColor: "var(--bg-subtle)" }}
              >
                {isMultiGenomeProject ? t.multiGenomeBadge : t.singleGenomeBadge}
              </span>
            </div>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setShowSettingsModal(true)}
              className="flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs surface-card hover:opacity-90"
              title={t.settingsModalTitle}
            >
              <Settings size={13} style={{ color: "var(--accent)" }} />
              <span className="whitespace-nowrap font-medium">{t.settingsBtn}</span>
              <span
                className="inline-block h-1.5 w-1.5 rounded-full"
                style={{
                  backgroundColor: aiSettings?.configured ? "var(--ok)" : "#94A3B8",
                }}
              />
            </button>
          </div>

          <div
            className="flex items-center rounded-lg p-0.5 text-[11px] surface-card"
            role="group"
            aria-label="Language switch"
          >
            <Languages size={12} className="mx-1.5" style={{ color: "var(--text-secondary)" }} />
            {(
              [
                ["zh", "中文"],
                ["en", "EN"],
              ] as const
            ).map(([code, label]) => (
              <button
                key={code}
                type="button"
                onClick={() => handleToggleLang(code)}
                className="rounded-md px-2 py-0.5 font-medium transition"
                style={{
                  backgroundColor: lang === code ? "var(--accent)" : "transparent",
                  color: lang === code ? "#FFFFFF" : "var(--text-secondary)",
                }}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="relative">
            <button
              type="button"
              onClick={() => {
                setEndpointDraft(backendUrl);
                setShowEndpointMenu((v) => !v);
              }}
              className="flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs surface-card hover:opacity-90"
              title={t.backendUrlTitle}
            >
              <span
                className="inline-block h-2 w-2 rounded-full"
                style={{
                  backgroundColor: connected
                    ? "var(--ok)"
                    : booting
                      ? "var(--warn)"
                      : "var(--danger)",
                }}
              />
              <span className="whitespace-nowrap font-medium">{engineStatusLabel}</span>
            </button>

            {showEndpointMenu && (
              <div
                className="absolute right-0 top-9 z-40 w-80 space-y-2.5 rounded-xl p-3 text-xs shadow-lg surface-card"
                style={{ backgroundColor: "var(--bg-surface)" }}
              >
                <div className="font-semibold">{t.computeNodeTitle}</div>
                <p className="text-[11px] leading-relaxed" style={{ color: "var(--text-secondary)" }}>
                  {t.computeNodeDesc}
                </p>
                <input
                  value={endpointDraft}
                  onChange={(e) => setEndpointDraft(e.target.value)}
                  className="w-full rounded-lg px-2.5 py-1.5 font-mono text-xs surface-card"
                  placeholder="http://127.0.0.1:18421"
                />
                <div className="flex items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      const localDefault = "http://127.0.0.1:18421";
                      setEndpointDraft(localDefault);
                      setActiveProject(null);
                      setDag(null);
                      setPlots([]);
                      setCompositeData(null);
                      setStepTables({});
                      setAiResult(null);
                      setManuscriptDraft(null);
                      setBackendUrl(localDefault);
                      setShowEndpointMenu(false);
                    }}
                    className="rounded-md px-2 py-1 text-[11px] surface-card hover:opacity-80"
                  >
                    {t.resetLocalEngineBtn}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      const next = endpointDraft.trim() || "http://127.0.0.1:18421";
                      setActiveProject(null);
                      setDag(null);
                      setPlots([]);
                      setCompositeData(null);
                      setStepTables({});
                      setAiResult(null);
                      setManuscriptDraft(null);
                      setBackendUrl(next);
                      setShowEndpointMenu(false);
                    }}
                    className="rounded-md px-2.5 py-1 text-[11px] font-medium text-white"
                    style={{ backgroundColor: "var(--accent)" }}
                  >
                    {t.applyEndpointBtn}
                  </button>
                </div>
                <div className="border-t pt-2" style={{ borderColor: "var(--border-hairline)" }}>
                  <button
                    type="button"
                    onClick={() => {
                      setShowEndpointMenu(false);
                      setShowEngineModal(true);
                    }}
                    className="flex w-full items-center justify-between rounded-md px-2 py-1.5 text-[11px] hover:opacity-80"
                    style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-secondary)" }}
                  >
                    <span className="flex items-center gap-1.5">
                      <Cpu size={12} />
                      {t.viewEngineDetailsBtn}
                    </span>
                    <span className="tabular-nums">
                      {tools.filter((item) => item.available).length}/{tools.length}
                    </span>
                  </button>
                </div>
              </div>
            )}
          </div>

          {activeProject && (
            <button
              type="button"
              disabled={running}
              onClick={() => void handleRunAll(false)}
              className="flex items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
              style={{ backgroundColor: "var(--accent)" }}
            >
              <Play size={13} />
              {running ? t.runningBtn : t.runAllBtn}
            </button>
          )}
          <button
            type="button"
            onClick={() => setRightOpen((v) => !v)}
            className="rounded-md p-1.5 hover:opacity-80"
            title={t.toggleRightSidebar}
          >
            {rightOpen ? <PanelRightClose size={17} /> : <PanelRightOpen size={17} />}
          </button>
        </div>
      </header>

      {/* 三栏主工作台：左栏唯一驱动中栏内容 */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        {/* 左栏：工作区 + 每一步独立分析模块 + 导出与写作 */}
        {leftOpen && (
          <aside
            className="flex w-72 shrink-0 flex-col justify-between overflow-y-auto p-3"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderRight: "1px solid var(--border-hairline)",
            }}
          >
            <div className="space-y-4">
              {/* 工作区列表（带删除功能 + 单/多基因组新建） */}
              <div>
                <div className="mb-2 flex items-center justify-between gap-1">
                  <span className="text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>
                    {t.workspaceTitle}
                  </span>
                  <div className="flex gap-1">
                    <button
                      type="button"
                      onClick={() => setShowCustomForm((v) => !v)}
                      disabled={!connected}
                      className="rounded-md px-2 py-1 text-xs surface-card disabled:opacity-40"
                    >
                      {t.customBtn}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleCreateDemo()}
                      disabled={!connected}
                      className="rounded-md px-2 py-1 text-xs font-medium text-white disabled:opacity-40"
                      style={{ backgroundColor: "var(--accent)" }}
                    >
                      {t.demoBtn}
                    </button>
                  </div>
                </div>

                {showCustomForm && (
                  <div className="mb-2 space-y-1.5 rounded-lg p-2.5 text-xs surface-card">
                    {/* 单基因组 vs 多基因组（泛基因组）选择 */}
                    <div className="grid grid-cols-2 gap-1 rounded-md p-0.5" style={{ backgroundColor: "var(--bg-subtle)" }}>
                      {(
                        [
                          ["single", t.singleGenomeMode],
                          ["multi", t.multiGenomeMode],
                        ] as const
                      ).map(([scopeVal, label]) => (
                        <button
                          key={scopeVal}
                          type="button"
                          onClick={() => setCustomForm((f) => ({ ...f, genome_scope: scopeVal }))}
                          className="rounded py-1 text-[11px] font-medium transition"
                          style={{
                            backgroundColor:
                              customForm.genome_scope === scopeVal ? "var(--accent)" : "transparent",
                            color:
                              customForm.genome_scope === scopeVal ? "#FFFFFF" : "var(--text-secondary)",
                          }}
                        >
                          {label}
                        </button>
                      ))}
                    </div>

                    <input
                      value={customForm.name}
                      onChange={(e) => setCustomForm((f) => ({ ...f, name: e.target.value }))}
                      placeholder={t.projectNamePlaceholder}
                      className="w-full rounded px-2 py-1 surface-card"
                    />
                    <div className="grid grid-cols-2 gap-1">
                      <input
                        value={customForm.species_name}
                        onChange={(e) => setCustomForm((f) => ({ ...f, species_name: e.target.value }))}
                        placeholder={t.speciesPlaceholder}
                        className="rounded px-2 py-1 surface-card"
                      />
                      <input
                        value={customForm.family_name}
                        onChange={(e) => setCustomForm((f) => ({ ...f, family_name: e.target.value }))}
                        placeholder={t.familyPlaceholder}
                        className="rounded px-2 py-1 surface-card"
                      />
                    </div>

                    {(
                      [
                        ["protein_fasta", t.proteinFastaPlaceholder, ["fa", "faa", "fasta"]],
                        ["gff3", t.gff3Placeholder, ["gff3", "gff"]],
                        ["hmm_profile", t.hmmPlaceholder, ["hmm"]],
                        ["cds_fasta", t.cdsPlaceholder, ["fna", "fa", "fasta"]],
                        ["promoter_fasta", t.promoterPlaceholder, ["fna", "fa", "fasta"]],
                        ["expression_matrix", t.exprPlaceholder, ["tsv", "csv", "txt"]],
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
                          title={t.pickFileTitle}
                        >
                          <FolderOpen size={12} />
                        </button>
                      </div>
                    ))}

                    {customForm.genome_scope === "multi" && (
                      <div className="flex items-center gap-1">
                        <input
                          value={customForm.pangenome_dir}
                          onChange={(e) =>
                            setCustomForm((f) => ({ ...f, pangenome_dir: e.target.value }))
                          }
                          placeholder={t.pangenomeDirPlaceholder}
                          className="min-w-0 flex-1 rounded px-2 py-1 surface-card"
                        />
                        <button
                          type="button"
                          onClick={() => void pickPangenomeDir()}
                          className="shrink-0 rounded px-1.5 py-1 surface-card hover:opacity-80"
                          title={t.pickFolderTitle}
                        >
                          <FolderOpen size={12} />
                        </button>
                      </div>
                    )}

                    <button
                      type="button"
                      onClick={() => void handleCreateCustom()}
                      className="w-full rounded-md py-1.5 font-medium text-white"
                      style={{ backgroundColor: "var(--accent)" }}
                    >
                      {t.createAndLoadBtn}
                    </button>
                  </div>
                )}

                <div className="space-y-1">
                  {projects.length === 0 ? (
                    <p
                      className="rounded-lg p-2.5 text-xs"
                      style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-secondary)" }}
                    >
                      {t.emptyProjectsHint}
                    </p>
                  ) : (
                    projects.map((p) => {
                      const isSelected = activeProject?.project_id === p.project_id;
                      const isConfirming = confirmDeleteId === p.project_id;
                      return (
                        <div
                          key={p.project_id}
                          className="group flex items-center justify-between gap-1 rounded-lg px-2 py-1.5 text-xs transition"
                          style={{
                            backgroundColor: isSelected ? "var(--accent-soft)" : "transparent",
                          }}
                        >
                          <button
                            type="button"
                            onClick={() => void selectProject(p.project_id)}
                            className="flex min-w-0 flex-1 items-center justify-between text-left"
                          >
                            <span className="truncate font-medium">{p.name}</span>
                            <span
                              className="ml-1.5 shrink-0 text-[11px] tabular-nums"
                              style={{ color: "var(--text-secondary)" }}
                            >
                              {p.completed_steps}/{p.total_steps}
                            </span>
                          </button>

                          {isConfirming ? (
                            <div className="flex shrink-0 items-center gap-1">
                              <button
                                type="button"
                                onClick={() => void handleDeleteProject(p.project_id)}
                                className="rounded px-1.5 py-0.5 text-[10px] font-medium text-white"
                                style={{ backgroundColor: "var(--danger)" }}
                              >
                                {t.confirmDeleteBtn}
                              </button>
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteId(null)}
                                className="rounded px-1 py-0.5 text-[10px] surface-card"
                              >
                                {t.cancelBtn}
                              </button>
                            </div>
                          ) : (
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteId(p.project_id)}
                              className="shrink-0 rounded p-1 opacity-55 transition hover:opacity-100"
                              style={{ color: "var(--text-secondary)" }}
                              title={t.deleteProjectTitle}
                            >
                              <Trash2 size={12} />
                            </button>
                          )}
                        </div>
                      );
                    })
                  )}
                </div>
              </div>

              {/* 分析模块导航：每点击一个步骤，中栏立刻展示该步骤专属结果、图与表 */}
              <div>
                <div className="mb-2 text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>
                  {t.dagTitle}
                </div>
                <div className="space-y-1">
                  {specs.map((spec) => {
                    const rec = dag?.steps.find((s) => s.step_id === spec.step_id);
                    const status = rec?.status ?? "pending";
                    const active = activeView === spec.step_id;
                    return (
                      <button
                        key={spec.step_id}
                        type="button"
                        onClick={() => setActiveView(spec.step_id)}
                        className="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs transition"
                        style={{
                          backgroundColor: active ? "var(--accent-soft)" : "transparent",
                        }}
                      >
                        <div className="min-w-0">
                          <div className="truncate font-medium">
                            <span
                              className="mr-1.5 font-mono text-[11px]"
                              style={{ color: "var(--accent)" }}
                            >
                              {spec.step_id}
                            </span>
                            {lang === "en" ? spec.title_en : spec.title}
                          </div>
                          {rec?.duration_sec != null && (
                            <div
                              className="text-[11px] tabular-nums"
                              style={{ color: "var(--text-secondary)" }}
                            >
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
                          {status === "completed" ? <CheckCircle2 size={14} /> : status}
                        </span>
                      </button>
                    );
                  })}

                  {/* 多基因组项目自动呈现泛基因家族模块；单基因组项目不强行占位 */}
                  {isMultiGenomeProject && (
                    <button
                      type="button"
                      onClick={() => setActiveView("PAN")}
                      className="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs transition"
                      style={{
                        backgroundColor: activeView === "PAN" ? "var(--accent-soft)" : "transparent",
                      }}
                    >
                      <span className="flex items-center gap-1.5 font-medium">
                        <Layers size={13} style={{ color: "var(--accent)" }} />
                        {t.panModuleTitle}
                      </span>
                    </button>
                  )}
                </div>
              </div>
            </div>

            {/* 左侧底部唯一全局入口：导出报告与论文写作（+ 单基因组项目可选追加多基因组） */}
            <div className="mt-4 space-y-1.5 border-t pt-3" style={{ borderColor: "var(--border-hairline)" }}>
              {activeProject && !isMultiGenomeProject && (
                <button
                  type="button"
                  onClick={() => void handleAttachPangenomeToCurrent()}
                  className="flex w-full items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[11px] hover:opacity-80"
                  style={{ color: "var(--text-secondary)" }}
                >
                  <Layers size={12} />
                  <span className="truncate">{t.enablePangenomeBtn}</span>
                </button>
              )}
              <button
                type="button"
                onClick={() => setActiveView("DELIVER")}
                className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-xs font-medium transition"
                style={{
                  backgroundColor:
                    activeView === "DELIVER" ? "var(--accent)" : "var(--bg-subtle)",
                  color: activeView === "DELIVER" ? "#FFFFFF" : "var(--text-primary)",
                }}
              >
                <span className="flex items-center gap-1.5">
                  <FileText size={14} />
                  {t.deliverSidebarBtn}
                </span>
                <ChevronRight size={13} />
              </button>
            </div>
          </aside>
        )}

        {/* 中栏：严格与左侧当前选中的模块 1:1 对应 */}
        <main className="flex min-w-0 flex-1 flex-col overflow-y-auto p-4">
          <div className="mx-auto w-full max-w-5xl space-y-4">
            {!connected && (
              <div className="rounded-xl p-4 surface-card">
                <div
                  className="font-semibold"
                  style={{ color: booting ? "var(--accent)" : "var(--danger)" }}
                >
                  {booting
                    ? t.startingBannerTitle
                    : `${t.backendDisconnectedTitle}${isLocalBackend ? "" : ` (${backendUrl})`}`}
                </div>
                <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
                  {booting ? t.startingBannerDesc : t.backendDisconnectedHint}
                </p>
              </div>
            )}

            {!activeProject ? (
              <div className="rounded-2xl p-8 text-center surface-card">
                <img
                  src="/genekin-icon.png"
                  alt="GeneKin"
                  className="mx-auto mb-3 h-14 w-14 object-contain"
                />
                <h1 className="text-lg font-semibold">{t.welcomeTitle}</h1>
                <p
                  className="mx-auto mt-2 max-w-lg text-xs leading-relaxed"
                  style={{ color: "var(--text-secondary)" }}
                >
                  {t.welcomeDesc}
                </p>
                <button
                  type="button"
                  disabled={!connected}
                  onClick={() => void handleCreateDemo()}
                  className="mt-4 rounded-lg px-4 py-2 text-xs font-medium text-white disabled:opacity-40"
                  style={{ backgroundColor: "var(--accent)" }}
                >
                  {t.loadDemoBtn}
                </button>
              </div>
            ) : activeView === "PAN" ? (
              <PangenomePanel
                lang={lang}
                api={api}
                projectId={activeProject.project_id}
                familyName={activeProject.family_name}
                initialDir={pangenomeAssetPath}
              />
            ) : activeView === "DELIVER" ? (
              <div className="space-y-4">
                <div className="rounded-xl p-4 surface-card">
                  <h2 className="text-sm font-semibold">{t.deliverTitle}</h2>
                  <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
                    {t.deliverDesc}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => void handleExportBundleItem("html-report")}
                      className="rounded-lg px-3 py-2 text-xs font-medium text-white"
                      style={{ backgroundColor: "var(--accent)" }}
                    >
                      {t.downloadHtmlBtn}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleExportBundleItem("excel")}
                      className="rounded-lg px-3 py-2 text-xs font-medium surface-card"
                    >
                      {t.downloadExcelBtn}
                    </button>
                    <button
                      type="button"
                      disabled={exportingDeck}
                      onClick={() => void handleExportBundleItem("figures-pptx")}
                      className="rounded-lg px-3 py-2 text-xs font-medium text-white disabled:opacity-40"
                      style={{ backgroundColor: "#B45309" }}
                    >
                      {exportingDeck ? "..." : t.downloadPptxDeckBtn}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleExportBundleItem("ro-crate")}
                      className="rounded-lg px-3 py-2 text-xs font-medium surface-card"
                    >
                      {t.downloadRoCrateBtn}
                    </button>
                  </div>
                </div>

                <div className="space-y-3 rounded-xl p-4 surface-card">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h2 className="text-sm font-semibold">{t.manuscriptTitle}</h2>
                      <p className="text-xs" style={{ color: "var(--text-secondary)" }}>
                        {t.manuscriptDesc}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <select
                        value={draftLang}
                        onChange={(e) => setDraftLang(e.target.value as "zh" | "en")}
                        className="rounded-md px-2 py-1 text-xs surface-card"
                      >
                        <option value="zh">{t.draftLangZh}</option>
                        <option value="en">{t.draftLangEn}</option>
                      </select>
                      <button
                        type="button"
                        disabled={draftLoading}
                        onClick={() => void handleGenerateDraft()}
                        className="rounded-lg px-3 py-1.5 text-xs font-medium text-white disabled:opacity-40"
                        style={{ backgroundColor: "var(--accent)" }}
                      >
                        {draftLoading ? t.generatingBtn : t.generateDraftBtn}
                      </button>
                    </div>
                  </div>

                  {/* 多格式论文初稿导出栏（Word .docx 优先，含 Markdown / LaTeX / HTML / BibTeX） */}
                  <div
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg p-2.5 text-xs"
                    style={{ backgroundColor: "var(--bg-subtle)" }}
                  >
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        disabled={exportingManuscriptFmt !== null}
                        onClick={() => void handleExportManuscript("docx")}
                        className="flex items-center gap-1 rounded-md px-3 py-1.5 text-xs font-medium text-white disabled:opacity-40"
                        style={{ backgroundColor: "#1D4ED8" }}
                      >
                        <Download size={12} />
                        {exportingManuscriptFmt === "docx" ? "..." : t.exportWordBtn}
                      </button>
                      {(
                        [
                          ["md", t.exportMdBtn],
                          ["tex", t.exportTexBtn],
                          ["html", t.exportHtmlDraftBtn],
                          ["bib", t.exportBibBtn],
                        ] as const
                      ).map(([fmt, label]) => (
                        <button
                          key={fmt}
                          type="button"
                          disabled={exportingManuscriptFmt !== null}
                          onClick={() => void handleExportManuscript(fmt)}
                          className="flex items-center gap-1 rounded-md px-2.5 py-1.5 text-xs surface-card hover:opacity-85 disabled:opacity-40"
                        >
                          <Download size={11} />
                          {exportingManuscriptFmt === fmt ? "..." : label}
                        </button>
                      ))}
                    </div>
                    <label
                      className="flex cursor-pointer items-center gap-1.5 text-[11px]"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      <input
                        type="checkbox"
                        checked={includeManuscriptFigures}
                        onChange={(e) => setIncludeManuscriptFigures(e.target.checked)}
                      />
                      {t.includeFiguresLabel}
                    </label>
                  </div>

                  {manuscriptDraft && (
                    <div className="space-y-3 text-xs leading-relaxed">
                      {(
                        [
                          ["methods", "Materials & Methods", manuscriptDraft.methods],
                          ["results", "Results", manuscriptDraft.results],
                        ] as const
                      ).map(([sectionKey, heading, content]) => (
                        <div
                          key={sectionKey}
                          className="rounded-lg p-3.5"
                          style={{ backgroundColor: "var(--bg-subtle)" }}
                        >
                          <div className="mb-2 flex items-center justify-between font-semibold">
                            <span>{heading}</span>
                            <div className="flex items-center gap-2">
                              {sectionKey === "methods" && (
                                <span
                                  className="font-mono text-[10px] font-normal"
                                  style={{ color: "var(--text-secondary)" }}
                                >
                                  {manuscriptDraft.mode}
                                </span>
                              )}
                              <button
                                type="button"
                                onClick={() => void copyText(sectionKey, content)}
                                className="flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-normal surface-card hover:opacity-80"
                              >
                                {copiedKey === sectionKey ? <Check size={11} /> : <Copy size={11} />}
                                {copiedKey === sectionKey ? t.copiedBtn : t.copyBtn}
                              </button>
                            </div>
                          </div>
                          <div className="whitespace-pre-wrap leading-6">{content}</div>
                        </div>
                      ))}

                      <div
                        className="rounded-lg p-3.5 font-mono text-[11px]"
                        style={{ backgroundColor: "var(--bg-subtle)" }}
                      >
                        <div className="mb-2 flex items-center justify-between font-sans text-xs font-semibold">
                          <span>BibTeX Core References</span>
                          <button
                            type="button"
                            onClick={() => void copyText("bibtex", manuscriptDraft.bibtex)}
                            className="flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-normal surface-card hover:opacity-80"
                          >
                            {copiedKey === "bibtex" ? <Check size={11} /> : <Copy size={11} />}
                            {copiedKey === "bibtex" ? t.copiedBtn : t.copyBtn}
                          </button>
                        </div>
                        <pre className="max-h-72 overflow-auto whitespace-pre-wrap">
                          {manuscriptDraft.bibtex}
                        </pre>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            ) : (
              /* M1–M9 单模块专属视图：指标 + 护栏 + 专属出版图 + 专属可检索全量表 */
              activeStepId && (
                <div className="space-y-4">
                  {/* 模块标题、说明、护栏与核心指标 */}
                  <div className="rounded-xl p-4 surface-card">
                    <div className="flex items-center justify-between gap-2">
                      <div>
                        <h2 className="text-sm font-semibold">
                          {activeSpec?.step_id}:{" "}
                          {lang === "en" ? activeSpec?.title_en : activeSpec?.title}
                        </h2>
                        <p className="mt-0.5 text-xs" style={{ color: "var(--text-secondary)" }}>
                          {lang === "en" && activeSpec
                            ? STEP_DESC_EN[activeSpec.step_id] ?? activeSpec.description
                            : activeSpec?.description}
                        </p>
                      </div>
                      <span
                        className="shrink-0 rounded-md px-2 py-1 font-mono text-xs"
                        style={{ backgroundColor: "var(--bg-subtle)" }}
                      >
                        {t.statusLabel}: {activeStepRecord?.status ?? "pending"}
                      </span>
                    </div>

                    {activeStepRecord && activeStepRecord.guardrails.length > 0 && (
                      <div className="mt-3 space-y-2">
                        {activeStepRecord.guardrails.map((g) => {
                          const lg = localizeGuardrail(g, lang);
                          return (
                            <div
                              key={g.guardrail_id}
                              className="rounded-lg p-3 text-xs"
                              style={{ backgroundColor: "var(--bg-subtle)" }}
                            >
                              <div className="flex items-center gap-1.5 font-semibold">
                                <ShieldCheck
                                  size={14}
                                  style={{
                                    color: g.level === "pass" ? "var(--ok)" : "var(--warn)",
                                  }}
                                />
                                [{g.guardrail_id}] {lg.title}
                              </div>
                              <p className="mt-1">{lg.summary}</p>
                              {lg.actionable_hint && (
                                <p className="mt-1" style={{ color: "var(--text-secondary)" }}>
                                  {t.suggestionPrefix}
                                  {lg.actionable_hint}
                                </p>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}

                    {activeStepRecord && Object.keys(activeStepRecord.summary).length > 0 ? (
                      <div className="mt-3 grid grid-cols-2 gap-2 md:grid-cols-4">
                        {Object.entries(activeStepRecord.summary)
                          .filter(
                            ([k, v]) =>
                              typeof v !== "object" &&
                              !k.endsWith("_path") &&
                              !k.endsWith("_fasta") &&
                              !k.endsWith("_faa")
                          )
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
                    ) : (
                      <div
                        className="mt-3 rounded-lg p-3 text-xs"
                        style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-secondary)" }}
                      >
                        {t.m1NotRunHint}
                      </div>
                    )}
                  </div>

                  {/* M5 专属交互式五合一多轨出版画布 */}
                  {activeStepId === "M5" && primaryPlot && (
                    <CompositeFigureCanvas
                      lang={lang}
                      spec={primaryPlot}
                      data={compositeData}
                      onSwitchPalette={(pal) => void handleSwitchPalette(pal)}
                      onSwitchWidth={(preset) => void handleSwitchWidthPreset(preset)}
                      onBootstrapChange={(v) => void handleBootstrapChange(v)}
                      onExport={handleExportPlot}
                    />
                  )}

                  {/* M2 / M3 / M4 / M6 / M7 / M8 各自专属真实渲染高清出版图 */}
                  {STEP_FIGURE_MAP[activeStepId] && (
                    <ExtraFigurePanel
                      lang={lang}
                      figureId={STEP_FIGURE_MAP[activeStepId]!}
                      title={figureTitleForStep(STEP_FIGURE_MAP[activeStepId]!)}
                      ready={isFigureReadyForStep(activeStepId)}
                      previewUrl={
                        isFigureReadyForStep(activeStepId)
                          ? api.getPlotPreviewUrl(
                              activeProject.project_id,
                              STEP_FIGURE_MAP[activeStepId]!,
                              plotRevision
                            )
                          : null
                      }
                      toolbarExtra={
                        activeStepId === "M6" ? (
                          <div
                            className="flex items-center rounded-md p-0.5 text-[11px] surface-card"
                            role="group"
                          >
                            {(
                              [
                                ["tbtools_circos", t.syntenyStyleCircos],
                                ["tbtools_linear", t.syntenyStyleLinear],
                              ] as const
                            ).map(([styleVal, lbl]) => {
                              const synSpec = plots.find((p) => p.figure_id === "fig3_circos");
                              const curStyle =
                                String(synSpec?.extra?.synteny_style ?? "tbtools_circos");
                              const active = curStyle === styleVal;
                              return (
                                <button
                                  key={styleVal}
                                  type="button"
                                  disabled={!isFigureReadyForStep("M6")}
                                  onClick={() => void handleSwitchSyntenyStyle(styleVal)}
                                  className="rounded px-2 py-0.5 font-medium transition disabled:opacity-40"
                                  style={{
                                    backgroundColor: active ? "var(--accent)" : "transparent",
                                    color: active ? "#FFFFFF" : "var(--text-secondary)",
                                  }}
                                >
                                  {lbl}
                                </button>
                              );
                            })}
                          </div>
                        ) : undefined
                      }
                      onExport={handleExportPlotById}
                    />
                  )}

                  {/* M9 未上传表达矩阵时提供一键追加入口 */}
                  {activeStepId === "M9" &&
                    !activeStepRecord?.summary?.expression_available && (
                      <div className="rounded-xl p-5 text-center surface-card">
                        <Upload
                          size={24}
                          className="mx-auto mb-2"
                          style={{ color: "var(--accent)" }}
                        />
                        <h3 className="text-sm font-semibold">{t.m9MissingTitle}</h3>
                        <p
                          className="mx-auto mt-1 max-w-lg text-xs leading-relaxed"
                          style={{ color: "var(--text-secondary)" }}
                        >
                          {t.m9MissingDesc}
                        </p>
                        <button
                          type="button"
                          disabled={m9Busy}
                          onClick={() => void handleAttachExpressionAndRunM9()}
                          className="mt-3 rounded-lg px-3.5 py-1.5 text-xs font-medium text-white disabled:opacity-40"
                          style={{ backgroundColor: "var(--accent)" }}
                        >
                          {m9Busy ? t.runningM9Btn : t.attachExprBtn}
                        </button>
                      </div>
                    )}

                  {/* M2 / M3 / M6 / M7 / M8 / M9 专属全量可搜索分页明细表 */}
                  {STEP_WITH_TABLE.has(activeStepId) && stepTables[activeStepId] && (
                    <StepDataTable
                      lang={lang}
                      title={tableTitleForStep(activeStepId)}
                      columns={stepTables[activeStepId].columns}
                      rows={stepTables[activeStepId].rows}
                    />
                  )}

                  {/* M1 专属实时运行事件流 */}
                  {activeStepId === "M1" && (
                    <div className="rounded-xl p-4 surface-card">
                      <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold">
                        <Activity size={14} style={{ color: "var(--accent)" }} />
                        {t.wsStreamTitle}
                      </div>
                      <div
                        className="max-h-48 space-y-1 overflow-y-auto font-mono text-[11px]"
                        style={{ color: "var(--text-secondary)" }}
                      >
                        {events.length === 0 ? (
                          <div>{t.wsWaiting}</div>
                        ) : (
                          events.map((e, i) => (
                            <div key={`${e.timestamp}-${i}`}>
                              [{e.event_type}] {e.message}
                            </div>
                          ))
                        )}
                      </div>
                    </div>
                  )}
                </div>
              )
            )}
          </div>
        </main>

        {/* 右栏：可折叠 AI 科研副驾（智能结果问答 + 模块深度解读） */}
        {rightOpen && (
          <AiCopilotPanel
            lang={lang}
            scope={activeView === "DELIVER" || activeView === "PAN" ? "global" : activeView}
            familyName={activeProject?.family_name ?? "WRKY"}
            projectReady={Boolean(activeProject)}
            aiSettings={aiSettings}
            chatTurns={chatTurns}
            chatLoading={chatLoading}
            briefResult={aiResult}
            briefLoading={aiLoading}
            onOpenSettings={() => setShowSettingsModal(true)}
            onAskQuestion={handleAskQuestion}
            onClearChat={() => setChatTurns([])}
            onRefreshBrief={handleInterpret}
          />
        )}
      </div>

      {/* 全局持久化 AI 设置弹窗 */}
      <SettingsModal
        lang={lang}
        open={showSettingsModal}
        api={api}
        presets={aiPresets}
        settings={aiSettings}
        onClose={() => setShowSettingsModal(false)}
        onSaved={(updated) => setAiSettings(updated)}
      />

      {/* 底层引擎与许可详情次级弹窗（仅从顶部状态胶囊进入，不打扰主导航） */}
      {showEngineModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-6"
          onClick={() => setShowEngineModal(false)}
        >
          <div
            className="max-h-[82vh] w-full max-w-2xl overflow-y-auto rounded-2xl p-5 shadow-2xl surface-card"
            style={{ backgroundColor: "var(--bg-surface)" }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-3 flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-sm font-semibold">
                <Cpu size={15} style={{ color: "var(--accent)" }} />
                {t.toolsPanelTitle}
              </h2>
              <button
                type="button"
                onClick={() => setShowEngineModal(false)}
                className="rounded-md p-1 hover:opacity-80"
                title={t.closeBtn}
              >
                <X size={16} />
              </button>
            </div>
            <div className="space-y-2">
              {tools.map((tool) => (
                <div
                  key={tool.tool_id}
                  className="flex items-center justify-between gap-3 rounded-lg p-2.5 text-xs"
                  style={{ backgroundColor: "var(--bg-subtle)" }}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-y-1 font-semibold">
                      <span>{tool.display_name}</span>
                      <span className="ml-2 rounded px-1.5 py-0.5 font-mono text-[10px] surface-card">
                        {tool.license_zone.toUpperCase()} · {tool.spdx_license}
                      </span>
                      {tool.source === "bundled" && (
                        <span
                          className="ml-1.5 rounded px-1.5 py-0.5 text-[10px] font-medium"
                          style={{ backgroundColor: "rgba(30, 142, 99, 0.14)", color: "var(--ok)" }}
                        >
                          {t.badgeBundled}
                        </span>
                      )}
                      {tool.source === "system" && (
                        <span className="ml-1.5 rounded px-1.5 py-0.5 text-[10px] surface-card">
                          {t.badgeSystem}
                        </span>
                      )}
                    </div>
                    <div
                      className="mt-0.5 break-all text-[11px]"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      {tool.available
                        ? `${tool.executable} · ${tool.version ?? ""}`
                        : tool.fallback_note || t.toolNotDetected}
                    </div>
                  </div>
                  <span
                    className="shrink-0 whitespace-nowrap font-medium"
                    style={{ color: tool.available ? "var(--ok)" : "var(--warn)" }}
                  >
                    {tool.available ? t.toolReady : t.toolFallback}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
