import { useState } from "react";
import { Download } from "lucide-react";
import { getDict, type UiLang } from "../i18n";
import type {
  CompositeGeneRow,
  CompositePlotData,
  PlotExportFormat,
  PlotSpec,
} from "../types/contracts";

interface CompositeFigureCanvasProps {
  lang: UiLang;
  spec: PlotSpec;
  data: CompositePlotData | null;
  onSwitchPalette: (paletteName: string) => void;
  onSwitchWidth: (preset: "single_column" | "double_column") => void;
  onBootstrapChange: (threshold: number) => void;
  onExport: (fmt: PlotExportFormat) => Promise<void>;
}

export function CompositeFigureCanvas({
  lang,
  spec,
  data,
  onSwitchPalette,
  onSwitchWidth,
  onBootstrapChange,
  onExport,
}: CompositeFigureCanvasProps) {
  const t = getDict(lang);
  const [hoveredRow, setHoveredRow] = useState<CompositeGeneRow | null>(null);
  const [exporting, setExporting] = useState<string | null>(null);

  const handleExport = async (fmt: PlotExportFormat) => {
    setExporting(fmt);
    try {
      await onExport(fmt);
    } finally {
      setExporting(null);
    }
  };

  const rows = data?.rows ?? [];
  const edges = data?.tree_layout?.edges ?? [];
  const internalNodes = data?.tree_layout?.internal_nodes ?? [];
  const maxProt = Math.max(1, data?.max_protein_length ?? 1);
  const maxGene = Math.max(1, data?.max_gene_length ?? 1);

  const rowH = 15;
  const topPad = 38;
  const bottomPad = 24;
  const svgHeight = Math.max(260, topPad + rows.length * rowH + bottomPad);
  const svgWidth = 920;

  const treeX0 = 16;
  const treeW = 240;
  const labelX0 = 268;
  const domX0 = 380;
  const domW = 240;
  const geneX0 = 648;
  const geneW = 252;

  return (
    <div className="space-y-3 rounded-xl p-4 surface-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold">{spec.title}</h2>
          <div className="text-xs tabular-nums" style={{ color: "var(--text-secondary)" }}>
            {spec.canvas.width_mm} × {spec.canvas.height_mm} mm · {spec.canvas.dpi} DPI ·{" "}
            {spec.typography.latin_font} · {rows.length} {t.membersUnit}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {(["okabe_ito", "plant_fifty", "nature"] as const).map((pal) => (
            <button
              key={pal}
              type="button"
              onClick={() => onSwitchPalette(pal)}
              className="rounded-md px-2 py-1 text-xs surface-card"
              style={{
                borderColor: spec.palette_name === pal ? "var(--accent)" : undefined,
                color: spec.palette_name === pal ? "var(--accent)" : undefined,
              }}
            >
              {pal}
            </button>
          ))}
          <button
            type="button"
            onClick={() => onSwitchWidth("single_column")}
            className="rounded-md px-2 py-1 text-xs surface-card"
          >
            {t.singleColBtn}
          </button>
          <button
            type="button"
            onClick={() => onSwitchWidth("double_column")}
            className="rounded-md px-2 py-1 text-xs surface-card"
          >
            {t.doubleColBtn}
          </button>
          <label className="flex items-center gap-1 rounded-md px-2 py-1 text-xs surface-card tabular-nums">
            <span>{t.bootstrapLabel}{spec.bootstrap_threshold}</span>
            <input
              type="range"
              min={0}
              max={100}
              step={5}
              value={spec.bootstrap_threshold}
              onChange={(e) => onBootstrapChange(Number(e.target.value))}
              className="w-16"
            />
          </label>
          {(["pdf", "svg", "png", "pptx"] as const).map((fmt) => (
            <button
              key={fmt}
              type="button"
              disabled={!data?.ready || exporting !== null}
              onClick={() => void handleExport(fmt)}
              className="flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium text-white disabled:opacity-40"
              style={{ backgroundColor: fmt === "pptx" ? "#B45309" : "var(--accent)" }}
            >
              <Download size={12} />
              {exporting === fmt ? "..." : fmt.toUpperCase()}
            </button>
          ))}
        </div>
      </div>

      {hoveredRow && (
        <div
          className="flex flex-wrap items-center gap-3 rounded-lg px-3 py-1.5 text-xs tabular-nums"
          style={{ backgroundColor: "var(--bg-subtle)" }}
        >
          <span className="font-mono font-semibold">{hoveredRow.renamed_id}</span>
          <span>({hoveredRow.raw_gene_id})</span>
          <span>Chr: {hoveredRow.chrom}</span>
          <span>{hoveredRow.group}</span>
          <span>{t.proteinLabel}: {hoveredRow.protein_length} aa</span>
          <span>{t.domainLabel}: {hoveredRow.domains.length}{t.domainUnit ? ` ${t.domainUnit}` : ""}</span>
          <span>{t.exonLabel}: {hoveredRow.exon_count}</span>
        </div>
      )}

      {!data?.ready || rows.length === 0 ? (
        <div
          className="rounded-lg p-6 text-center text-xs"
          style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-secondary)" }}
        >
          {t.compositeEmptyHint}
        </div>
      ) : (
        <div className="max-h-[600px] overflow-auto rounded-lg bg-white p-3 text-slate-900">
          <svg width={svgWidth} height={svgHeight} viewBox={`0 0 ${svgWidth} ${svgHeight}`}>
            {/* 轨道标题 */}
            <text x={treeX0} y={20} fontSize="11" fontWeight="700" fontFamily="Arial">
              Phylogeny (ML)
            </text>
            <text x={labelX0} y={20} fontSize="11" fontWeight="700" fontFamily="Arial">
              Member
            </text>
            <text x={domX0} y={20} fontSize="11" fontWeight="700" fontFamily="Arial">
              Pfam Domains (max {maxProt} aa)
            </text>
            <text x={geneX0} y={20} fontSize="11" fontWeight="700" fontFamily="Arial">
              Gene Structure 5&apos;→3&apos; (max {maxGene} bp)
            </text>

            {/* 进化树枝 */}
            {edges.map((e, idx) => {
              const color =
                spec.group_colors[e.group] ??
                (e.group === "Group IV" ? "#CC79A7" : "#475569");
              const x1 = treeX0 + e.x1 * treeW;
              const x2 = treeX0 + e.x2 * treeW;
              const y1 = topPad + e.y1 * rowH;
              const y2 = topPad + e.y2 * rowH;
              return (
                <path
                  key={idx}
                  d={`M ${x1} ${y1} L ${x1} ${y2} L ${x2} ${y2}`}
                  fill="none"
                  stroke={color}
                  strokeWidth={1.1}
                />
              );
            })}

            {/* 高支持率节点圆点 */}
            {internalNodes
              .filter((n) => n.support >= spec.bootstrap_threshold)
              .map((n, idx) => (
                <circle
                  key={idx}
                  cx={treeX0 + n.x * treeW}
                  cy={topPad + n.y * rowH}
                  r={2.2}
                  fill="#1f2937"
                >
                  <title>Support: {n.support}%</title>
                </circle>
              ))}

            {/* 逐行基因：色带 + 标签 + 结构域 + 外显子/UTR */}
            {rows.map((row) => {
              const y = topPad + row.row_index * rowH;
              const color =
                spec.group_colors[row.group] ??
                (row.group === "Group IV" ? "#CC79A7" : "#0072B2");
              const isHover = hoveredRow?.renamed_id === row.renamed_id;
              return (
                <g
                  key={row.renamed_id}
                  onMouseEnter={() => setHoveredRow(row)}
                  onMouseLeave={() => setHoveredRow(null)}
                  style={{ cursor: "pointer" }}
                >
                  {isHover && (
                    <rect
                      x={labelX0 - 4}
                      y={y - rowH / 2}
                      width={svgWidth - labelX0}
                      height={rowH}
                      fill="rgba(0,102,204,0.08)"
                    />
                  )}
                  <rect x={labelX0} y={y - 5} width={6} height={10} fill={color} rx={1} />
                  <text
                    x={labelX0 + 10}
                    y={y + 3.5}
                    fontSize="9.5"
                    fontFamily="Arial"
                    fill="#111827"
                  >
                    {row.renamed_id}
                  </text>

                  {/* 蛋白骨架与结构域 */}
                  <line
                    x1={domX0}
                    y1={y}
                    x2={domX0 + (row.protein_length / maxProt) * domW}
                    y2={y}
                    stroke="#cbd5e1"
                    strokeWidth={1.4}
                  />
                  {row.domains.map((d, dIdx) => {
                    const dx = domX0 + (d.env_from / maxProt) * domW;
                    const dw = Math.max(4, ((d.env_to - d.env_from) / maxProt) * domW);
                    return (
                      <rect
                        key={dIdx}
                        x={dx}
                        y={y - 4.5}
                        width={dw}
                        height={9}
                        rx={2}
                        fill={color}
                      />
                    );
                  })}

                  {/* 基因骨架、UTR 与 CDS 外显子 */}
                  {row.gene_length > 0 && (
                    <>
                      <line
                        x1={geneX0}
                        y1={y}
                        x2={geneX0 + (row.gene_length / maxGene) * geneW}
                        y2={y}
                        stroke="#94a3b8"
                        strokeWidth={1.2}
                      />
                      {row.utr.map((u, uIdx) => (
                        <rect
                          key={`u-${uIdx}`}
                          x={geneX0 + (u.start / maxGene) * geneW}
                          y={y - 2.5}
                          width={Math.max(2, ((u.end - u.start) / maxGene) * geneW)}
                          height={5}
                          fill="#94a3b8"
                        />
                      ))}
                      {row.cds.map((c, cIdx) => (
                        <rect
                          key={`c-${cIdx}`}
                          x={geneX0 + (c.start / maxGene) * geneW}
                          y={y - 4.5}
                          width={Math.max(2.5, ((c.end - c.start) / maxGene) * geneW)}
                          height={9}
                          fill={color}
                        />
                      ))}
                    </>
                  )}
                </g>
              );
            })}
          </svg>
        </div>
      )}
    </div>
  );
}
