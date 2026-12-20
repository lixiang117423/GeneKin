import { useMemo, useState } from "react";
import { Search } from "lucide-react";
import { getDict, type UiLang } from "../i18n";

interface StepDataTableProps {
  lang: UiLang;
  title: string;
  columns: string[];
  rows: Array<Record<string, string>>;
  pageSize?: number;
}

export function StepDataTable({
  lang,
  title,
  columns,
  rows,
  pageSize = 10,
}: StepDataTableProps) {
  const t = getDict(lang);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const [showAll, setShowAll] = useState(false);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((row) =>
      columns.some((col) => String(row[col] ?? "").toLowerCase().includes(q))
    );
  }, [rows, columns, query]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const safePage = Math.min(page, totalPages - 1);
  const visibleRows = showAll
    ? filtered
    : filtered.slice(safePage * pageSize, (safePage + 1) * pageSize);

  if (columns.length === 0 || rows.length === 0) {
    return null;
  }

  return (
    <div className="space-y-2.5 rounded-xl p-4 surface-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h3 className="text-sm font-semibold">{title}</h3>
          <span
            className="rounded-md px-1.5 py-0.5 text-[11px] tabular-nums"
            style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-secondary)" }}
          >
            {filtered.length}/{rows.length}
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <div className="flex items-center gap-1 rounded-lg px-2 py-1 text-xs surface-card">
            <Search size={12} style={{ color: "var(--text-secondary)" }} />
            <input
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setPage(0);
              }}
              placeholder={t.tableFilterPlaceholder}
              className="w-36 bg-transparent text-xs outline-none"
            />
          </div>
          {filtered.length > pageSize && (
            <button
              type="button"
              onClick={() => setShowAll((v) => !v)}
              className="rounded-lg px-2 py-1 text-xs surface-card hover:opacity-80"
            >
              {showAll ? t.tablePaginateBtn : t.tableShowAllBtn}
            </button>
          )}
        </div>
      </div>

      <div className="max-h-[420px] overflow-auto">
        <table className="w-full border-collapse text-left text-xs tabular-nums">
          <thead>
            <tr style={{ borderBottom: "1px solid var(--border-hairline)" }}>
              {columns.map((col) => (
                <th
                  key={col}
                  className="sticky top-0 whitespace-nowrap py-2 pr-3 font-semibold"
                  style={{ backgroundColor: "var(--bg-surface)" }}
                >
                  {col}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visibleRows.map((row, idx) => (
              <tr
                key={`${safePage}-${idx}`}
                style={{ borderBottom: "1px solid var(--border-hairline)" }}
              >
                {columns.map((col) => (
                  <td
                    key={col}
                    className={`whitespace-nowrap py-1.5 pr-3 ${
                      col.includes("id") || col.startsWith("gene") ? "font-mono" : ""
                    }`}
                  >
                    {String(row[col] ?? "-")}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {!showAll && totalPages > 1 && (
        <div className="flex items-center justify-between pt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
          <span className="tabular-nums">
            {safePage + 1} / {totalPages}
          </span>
          <div className="flex gap-1.5">
            <button
              type="button"
              disabled={safePage === 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              className="rounded-md px-2 py-0.5 surface-card disabled:opacity-40"
            >
              {t.tablePrevBtn}
            </button>
            <button
              type="button"
              disabled={safePage >= totalPages - 1}
              onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
              className="rounded-md px-2 py-0.5 surface-card disabled:opacity-40"
            >
              {t.tableNextBtn}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
