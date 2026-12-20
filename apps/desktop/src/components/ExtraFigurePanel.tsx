import { useState } from "react";
import { Download } from "lucide-react";

interface ExtraFigurePanelProps {
  figureId: "fig3_circos" | "fig5_kaks" | "fig6_promoter_expr";
  title: string;
  data: Record<string, unknown> | null;
  onExport: (figureId: string, fmt: "pdf" | "svg" | "png") => Promise<void>;
}

export function ExtraFigurePanel({ figureId, title, data, onExport }: ExtraFigurePanelProps) {
  const [busy, setBusy] = useState<string | null>(null);
  const ready = Boolean(data?.ready);

  const trigger = async (fmt: "pdf" | "svg" | "png") => {
    setBusy(fmt);
    try {
      await onExport(figureId, fmt);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-3 rounded-xl p-4 surface-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold">{title}</h2>
          <p className="text-xs" style={{ color: "var(--text-secondary)" }}>
            基于 PlotSpec 毫米尺寸协议渲染真矢量出版图（Arial TrueType 嵌入）
          </p>
        </div>
        <div className="flex items-center gap-1.5">
          {(["pdf", "svg", "png"] as const).map((fmt) => (
            <button
              key={fmt}
              type="button"
              disabled={!ready || busy !== null}
              onClick={() => void trigger(fmt)}
              className="flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium text-white disabled:opacity-40"
              style={{ backgroundColor: "var(--accent)" }}
            >
              <Download size={12} />
              {busy === fmt ? "..." : fmt.toUpperCase()}
            </button>
          ))}
        </div>
      </div>

      {!ready ? (
        <div
          className="rounded-lg p-6 text-center text-xs"
          style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-secondary)" }}
        >
          请先运行「一键 9 步流水线」生成该图源数据。
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
          {figureId === "fig3_circos" &&
            Object.entries((data?.member_mode_counts as Record<string, number>) ?? {}).map(([k, v]) => (
              <div key={k} className="rounded-lg p-3" style={{ backgroundColor: "var(--bg-subtle)" }}>
                <div className="text-[11px]" style={{ color: "var(--text-secondary)" }}>{k}</div>
                <div className="mt-1 text-base font-semibold tabular-nums">{v}</div>
              </div>
            ))}
          {figureId === "fig5_kaks" && (
            <>
              <div className="rounded-lg p-3" style={{ backgroundColor: "var(--bg-subtle)" }}>
                <div className="text-[11px]" style={{ color: "var(--text-secondary)" }}>有效 Ka/Ks 中位数</div>
                <div className="mt-1 text-base font-semibold tabular-nums">{String(data?.kaks_median ?? "-")}</div>
              </div>
              <div className="rounded-lg p-3" style={{ backgroundColor: "var(--bg-subtle)" }}>
                <div className="text-[11px]" style={{ color: "var(--text-secondary)" }}>WGD 锚定 Ks 中位数</div>
                <div className="mt-1 text-base font-semibold tabular-nums">{String(data?.wgd_ks_median ?? "-")}</div>
              </div>
              <div className="rounded-lg p-3" style={{ backgroundColor: "var(--bg-subtle)" }}>
                <div className="text-[11px]" style={{ color: "var(--text-secondary)" }}>评估同源对总数</div>
                <div className="mt-1 text-base font-semibold tabular-nums">
                  {Array.isArray(data?.pairs) ? data.pairs.length : 0}
                </div>
              </div>
            </>
          )}
          {figureId === "fig6_promoter_expr" &&
            Object.entries((data?.category_totals as Record<string, number>) ?? {}).map(([k, v]) => (
              <div key={k} className="rounded-lg p-3" style={{ backgroundColor: "var(--bg-subtle)" }}>
                <div className="text-[11px]" style={{ color: "var(--text-secondary)" }}>{k} 元件数</div>
                <div className="mt-1 text-base font-semibold tabular-nums">{v}</div>
              </div>
            ))}
        </div>
      )}
    </div>
  );
}
