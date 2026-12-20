import { useEffect, useState, type ReactNode } from "react";
import { Download, Maximize2, X } from "lucide-react";
import { getDict, type UiLang } from "../i18n";
import type { PlotExportFormat } from "../types/contracts";

export type RenderedFigureId =
  | "fig_m3_properties"
  | "fig2_phylo"
  | "fig3_circos"
  | "fig5_kaks"
  | "fig6_promoter_expr";

interface ExtraFigurePanelProps {
  lang: UiLang;
  figureId: RenderedFigureId;
  title: string;
  previewUrl: string | null;
  ready: boolean;
  toolbarExtra?: ReactNode;
  onExport: (figureId: string, fmt: PlotExportFormat) => Promise<void>;
}

export function ExtraFigurePanel({
  lang,
  figureId,
  title,
  previewUrl,
  ready,
  toolbarExtra,
  onExport,
}: ExtraFigurePanelProps) {
  const t = getDict(lang);
  const [busy, setBusy] = useState<string | null>(null);
  const [zoomed, setZoomed] = useState(false);
  const [imgError, setImgError] = useState(false);
  const [imgLoading, setImgLoading] = useState(true);

  useEffect(() => {
    setImgError(false);
    setImgLoading(Boolean(ready && previewUrl));
  }, [previewUrl, figureId, ready]);

  const trigger = async (fmt: PlotExportFormat) => {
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
          <h3 className="text-sm font-semibold">{title}</h3>
          <p className="text-xs" style={{ color: "var(--text-secondary)" }}>
            {t.extraFigSubtitle}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {toolbarExtra}
          {ready && previewUrl && !imgError && (
            <button
              type="button"
              onClick={() => setZoomed(true)}
              className="flex items-center gap-1 rounded-md px-2 py-1 text-xs surface-card hover:opacity-80"
              title={t.zoomFigureBtn}
            >
              <Maximize2 size={12} />
              {t.zoomFigureBtn}
            </button>
          )}
          {(["pdf", "svg", "png", "pptx"] as const).map((fmt) => (
            <button
              key={fmt}
              type="button"
              disabled={!ready || busy !== null}
              onClick={() => void trigger(fmt)}
              className="flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium text-white disabled:opacity-40"
              style={{ backgroundColor: fmt === "pptx" ? "#B45309" : "var(--accent)" }}
            >
              <Download size={12} />
              {busy === fmt ? "..." : fmt.toUpperCase()}
            </button>
          ))}
        </div>
      </div>

      {!ready || !previewUrl ? (
        <div
          className="rounded-lg p-6 text-center text-xs"
          style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-secondary)" }}
        >
          {t.extraFigEmptyHint}
        </div>
      ) : imgError ? (
        <div
          className="rounded-lg p-6 text-center text-xs"
          style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-secondary)" }}
        >
          {t.figurePreviewLoadingError}
        </div>
      ) : (
        <div
          onClick={() => setZoomed(true)}
          className="relative cursor-zoom-in overflow-hidden rounded-lg border bg-white p-2"
          style={{ borderColor: "var(--border-hairline)", minHeight: "220px" }}
          title={t.zoomFigureBtn}
        >
          {imgLoading && (
            <div
              className="absolute inset-0 flex items-center justify-center bg-white/90 text-xs"
              style={{ color: "var(--text-secondary)" }}
            >
              {lang === "en" ? "Rendering figure..." : "正在渲染图表..."}
            </div>
          )}
          <img
            key={previewUrl}
            src={previewUrl}
            alt={title}
            onLoad={() => setImgLoading(false)}
            onError={() => {
              setImgLoading(false);
              setImgError(true);
            }}
            className="mx-auto max-h-[540px] w-full object-contain"
          />
        </div>
      )}

      {zoomed && previewUrl && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-6"
          onClick={() => setZoomed(false)}
        >
          <div
            className="relative max-h-[92vh] max-w-[92vw] overflow-auto rounded-2xl bg-white p-4 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              type="button"
              onClick={() => setZoomed(false)}
              className="absolute right-3 top-3 rounded-full bg-slate-900/80 p-1.5 text-white hover:bg-slate-900"
            >
              <X size={16} />
            </button>
            <img src={previewUrl} alt={title} className="max-h-[84vh] w-auto object-contain" />
          </div>
        </div>
      )}
    </div>
  );
}
