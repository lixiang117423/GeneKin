import { useEffect, useState } from "react";
import { open as openFileDialog } from "@tauri-apps/plugin-dialog";
import { Download, FolderOpen, Layers, Play } from "lucide-react";
import type { GeneKinApiClient } from "../api/client";
import { getDict, type UiLang } from "../i18n";
import type { PlotExportFormat } from "../types/contracts";

interface PangenomePanelProps {
  lang: UiLang;
  api: GeneKinApiClient;
  projectId: string | null;
  familyName: string;
  initialDir?: string;
  onFinished?: () => Promise<void>;
}

interface PanGeneRow {
  gene_id: string;
  pav_class: string;
  presence_pct: number;
  min_cn: number;
  max_cn: number;
  has_cnv: boolean;
  internal_stop_accessions: string[];
  copy_numbers: Record<string, number>;
}

export function PangenomePanel({ lang, api, projectId, familyName, initialDir, onFinished }: PangenomePanelProps) {
  const t = getDict(lang);
  const [preset, setPreset] = useState<{
    paper: string;
    bioproject: string;
    total_manifest_accessions: number;
    default_local_dir: string;
    staged_assembly_count: number;
  } | null>(null);
  const [inputDir, setInputDir] = useState(initialDir ?? "");
  const [mode, setMode] = useState<"assemblies" | "proteomes">("assemblies");
  const [running, setRunning] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [panData, setPanData] = useState<Record<string, unknown> | null>(null);
  const [hoverCell, setHoverCell] = useState<string>("");

  useEffect(() => {
    if (initialDir) {
      setInputDir(initialDir);
    }
  }, [initialDir]);

  useEffect(() => {
    void api.getPangenomePresets().then((p) => {
      setPreset(p);
      setInputDir((prev) => prev || initialDir || p.default_local_dir);
    });
  }, [api, initialDir]);

  useEffect(() => {
    if (!projectId) {
      setPanData(null);
      return;
    }
    void api.getPangenomeData(projectId).then((d) => setPanData(d));
  }, [api, projectId]);

  const pickDirectory = async () => {
    try {
      const selected = await openFileDialog({ directory: true, multiple: false });
      if (typeof selected === "string" && selected) {
        setInputDir(selected);
      }
    } catch {
      // 浏览器模式忽略原生文件夹弹窗
    }
  };

  const handleRun = async () => {
    if (!projectId || !inputDir.trim()) return;
    setRunning(true);
    setErrorMsg(null);
    try {
      await api.runPangenome(projectId, { input_dir: inputDir.trim(), mode });
      const fresh = await api.getPangenomeData(projectId);
      setPanData(fresh);
      if (onFinished) await onFinished();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(false);
    }
  };

  const handleExport = async (fmt: PlotExportFormat) => {
    if (!projectId) return;
    const blob = await api.downloadPangenomeExport(projectId, fmt);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${familyName}_pangenome_atlas.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const ready = Boolean(panData?.ready);
  const accessions = (panData?.accessions as string[] | undefined) ?? [];
  const genes = (panData?.genes as PanGeneRow[] | undefined) ?? [];
  const pavClasses = (panData?.pav_classes as Record<string, number> | undefined) ?? {};
  const heaps = (panData?.heaps as { alpha?: number; openness?: string } | undefined) ?? {};
  const stopAlleles =
    (panData?.stop_alleles as Array<{ gene_id: string; accessions_with_internal_stop: string[] }> | undefined) ?? [];

  const cellColor = (cn: number) => {
    if (cn <= 0) return "#E5E7EB";
    if (cn === 1) return "#0072B2";
    if (cn === 2) return "#E69F00";
    return "#780018";
  };

  return (
    <div className="space-y-4">
      <div className="rounded-xl p-4 surface-card space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="flex items-center gap-1.5 text-sm font-semibold">
              <Layers size={15} style={{ color: "var(--accent)" }} />
              {t.panTitle}
            </h2>
            {preset && (
              <p className="mt-0.5 text-xs" style={{ color: "var(--text-secondary)" }}>
                {t.panBenchmarkPrefix}{preset.paper} ({preset.bioproject}, {t.panManifestLabel}{" "}
                {preset.total_manifest_accessions} {t.panAccessionsUnit}, {t.panStagedPrefix}{" "}
                <strong className="tabular-nums">{preset.staged_assembly_count}</strong> {t.panStagedSuffix})
              </p>
            )}
          </div>
          {ready && (
            <div className="flex items-center gap-1.5">
              {(["pdf", "svg", "png", "pptx"] as const).map((fmt) => (
                <button
                  key={fmt}
                  type="button"
                  onClick={() => void handleExport(fmt)}
                  className="flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium text-white"
                  style={{ backgroundColor: fmt === "pptx" ? "#B45309" : "var(--accent)" }}
                >
                  <Download size={12} />
                  {fmt.toUpperCase()}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select
            value={mode}
            onChange={(e) => setMode(e.target.value as "assemblies" | "proteomes")}
            className="rounded-lg px-2.5 py-1.5 surface-card"
          >
            <option value="assemblies">{t.panModeAssemblies}</option>
            <option value="proteomes">{t.panModeProteomes}</option>
          </select>
          <div className="flex min-w-[260px] flex-1 items-center gap-1">
            <input
              value={inputDir}
              onChange={(e) => setInputDir(e.target.value)}
              placeholder={t.panDirPlaceholder}
              className="min-w-0 flex-1 rounded-lg px-2.5 py-1.5 surface-card"
            />
            <button
              type="button"
              onClick={() => void pickDirectory()}
              className="rounded-lg px-2 py-1.5 surface-card hover:opacity-80"
              title={t.panPickDirTitle}
            >
              <FolderOpen size={14} />
            </button>
          </div>
          <button
            type="button"
            disabled={!projectId || running || !inputDir.trim()}
            onClick={() => void handleRun()}
            className="flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium text-white disabled:opacity-40"
            style={{ backgroundColor: "var(--accent)" }}
          >
            <Play size={13} />
            {running ? t.panRunningBtn : t.panRunBtn}
          </button>
        </div>

        {errorMsg && (
          <div className="rounded-lg p-2.5 text-xs" style={{ backgroundColor: "var(--bg-subtle)", color: "var(--danger)" }}>
            {errorMsg}
          </div>
        )}
      </div>

      {ready && (
        <>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-5">
            {(
              [
                [t.panCoreLabel, pavClasses.Core ?? 0],
                [t.panDispensableLabel, (pavClasses.Dispensable ?? 0) + (pavClasses["Soft-core"] ?? 0)],
                [t.panPrivateLabel, pavClasses.Private ?? 0],
                ["Heaps α", heaps.alpha ?? 0],
                [t.panStopLabel, stopAlleles.length],
              ] as const
            ).map(([label, val]) => (
              <div key={label} className="rounded-xl p-3 surface-card">
                <div className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
                  {label}
                </div>
                <div className="mt-1 text-base font-semibold tabular-nums">{String(val)}</div>
              </div>
            ))}
          </div>

          <div className="rounded-xl p-4 surface-card space-y-2">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold">
                {t.panHeatmapTitle} (n = {accessions.length} {t.panAccessionsShort} × {genes.length} {t.membersUnit})
              </span>
              <span className="tabular-nums" style={{ color: "var(--text-secondary)" }}>
                {hoverCell || t.panHoverHint}
              </span>
            </div>

            <div className="max-h-[420px] overflow-auto rounded-lg bg-white p-3 text-slate-900">
              <table className="w-full border-collapse text-[11px] tabular-nums">
                <thead>
                  <tr>
                    <th className="sticky top-0 bg-white py-1 pr-2 text-left">Gene</th>
                    <th className="sticky top-0 bg-white py-1 pr-2 text-left">Class</th>
                    {accessions.map((acc) => (
                      <th key={acc} className="sticky top-0 bg-white px-1 py-1 text-center font-mono">
                        {acc.split("_GCA")[0]}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {genes.map((g) => (
                    <tr key={g.gene_id}>
                      <td className="py-0.5 pr-2 font-mono">{g.gene_id}</td>
                      <td className="py-0.5 pr-2 text-slate-500">{g.pav_class}</td>
                      {accessions.map((acc) => {
                        const cn = g.copy_numbers[acc] ?? 0;
                        const hasStop = g.internal_stop_accessions.includes(acc);
                        return (
                          <td key={acc} className="px-0.5 py-0.5 text-center">
                            <div
                              onMouseEnter={() =>
                                setHoverCell(
                                  `${g.gene_id} @ ${acc.split("_GCA")[0]}: CN=${cn}${hasStop ? t.panInternalStopTag : ""}`
                                )
                              }
                              className="mx-auto flex h-4 w-9 items-center justify-center rounded text-[10px] font-semibold"
                              style={{
                                backgroundColor: cellColor(cn),
                                color: cn > 0 ? "#FFFFFF" : "#64748B",
                              }}
                            >
                              {cn}
                              {hasStop ? "*" : ""}
                            </div>
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
