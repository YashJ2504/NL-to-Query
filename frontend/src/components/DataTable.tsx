"use client";

import { ArrowDown, ArrowUp, ArrowUpDown, Download } from "lucide-react";
import { useMemo, useState } from "react";
import { compactJson, downloadText, resolveColumns, sortRows, toCsv } from "@/lib/format";
import type { Row } from "@/lib/types";
import { cx, EmptyNote } from "./ui";

function Cell({ value }: { value: unknown }) {
  if (value === null || value === undefined) {
    return <span className="text-zinc-400 italic">null</span>;
  }
  if (typeof value === "object") {
    const s = compactJson(value);
    return (
      <span className="block max-w-[28rem] truncate font-mono text-xs text-zinc-600 dark:text-zinc-300" title={s}>
        {s}
      </span>
    );
  }
  if (typeof value === "boolean") {
    return <span className="font-mono text-xs">{String(value)}</span>;
  }
  const s = String(value);
  return (
    <span className="block max-w-[28rem] truncate" title={s.length > 60 ? s : undefined}>
      {s}
    </span>
  );
}

export function DataTable({
  columns: declared,
  rows,
  rowCount,
  truncated,
  filename,
}: {
  columns: string[];
  rows: Row[];
  rowCount: number;
  truncated: boolean;
  filename: string;
}) {
  const [sort, setSort] = useState<{ col: string | null; dir: "asc" | "desc" }>({
    col: null,
    dir: "asc",
  });
  const columns = useMemo(() => resolveColumns(declared, rows), [declared, rows]);
  const sorted = useMemo(() => sortRows(rows, sort.col, sort.dir), [rows, sort]);
  const numeric = useMemo(() => {
    const out = new Set<string>();
    for (const c of columns) {
      const sample = rows.slice(0, 20).map((r) => r?.[c]).filter((v) => v !== null && v !== undefined);
      if (sample.length && sample.every((v) => typeof v === "number")) out.add(c);
    }
    return out;
  }, [columns, rows]);

  function toggle(col: string) {
    setSort((s) =>
      s.col !== col ? { col, dir: "asc" } : s.dir === "asc" ? { col, dir: "desc" } : { col: null, dir: "asc" },
    );
  }

  const shown = rows.length;
  const total = Math.max(rowCount, shown);

  return (
    <div className="min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs text-zinc-500 dark:text-zinc-400">
        <span>
          {truncated ? (
            <>
              <span className="font-medium text-amber-700 dark:text-amber-400">
                Showing first {shown.toLocaleString("en-US")}
              </span>
              {total > shown ? ` of ${total.toLocaleString("en-US")} rows` : " rows (result was truncated)"}
            </>
          ) : (
            `${shown.toLocaleString("en-US")} row${shown === 1 ? "" : "s"}`
          )}
          {sort.col && (
            <>
              {" · sorted by "}
              <code className="font-mono">{sort.col}</code> {sort.dir}
            </>
          )}
        </span>
        {rows.length > 0 && (
          <button
            type="button"
            onClick={() => downloadText(filename, toCsv(columns, sorted))}
            className="inline-flex items-center gap-1 rounded-md border border-zinc-200 px-2 py-1 text-zinc-600 hover:bg-zinc-100 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-800"
          >
            <Download aria-hidden className="size-3.5" />
            CSV
          </button>
        )}
      </div>
      {rows.length === 0 ? (
        <div className="px-3 pb-3">
          <EmptyNote>The query ran successfully but returned no rows.</EmptyNote>
        </div>
      ) : (
        <div className="max-h-[28rem] overflow-auto border-t border-zinc-200 dark:border-zinc-800">
          <table className="min-w-full border-separate border-spacing-0 text-sm">
            <thead>
              <tr>
                {columns.map((c) => {
                  const active = sort.col === c;
                  const SortIcon = !active ? ArrowUpDown : sort.dir === "asc" ? ArrowUp : ArrowDown;
                  return (
                    <th
                      key={c}
                      scope="col"
                      aria-sort={active ? (sort.dir === "asc" ? "ascending" : "descending") : "none"}
                      className="sticky top-0 z-10 border-b border-zinc-200 bg-zinc-100 p-0 text-left font-medium whitespace-nowrap text-zinc-700 dark:border-zinc-800 dark:bg-zinc-800 dark:text-zinc-200"
                    >
                      <button
                        type="button"
                        onClick={() => toggle(c)}
                        className={cx(
                          "flex w-full items-center gap-1 px-3 py-2 hover:bg-zinc-200/70 dark:hover:bg-zinc-700/60",
                          numeric.has(c) && "justify-end",
                        )}
                      >
                        <span className="font-mono text-xs">{c}</span>
                        <SortIcon
                          aria-hidden
                          className={cx("size-3 shrink-0", active ? "text-violet-600 dark:text-violet-400" : "text-zinc-400")}
                        />
                      </button>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {sorted.map((row, i) => (
                <tr key={i} className="odd:bg-white even:bg-zinc-50/70 hover:bg-violet-50/50 dark:odd:bg-zinc-900 dark:even:bg-zinc-900/40 dark:hover:bg-violet-950/20">
                  {columns.map((c) => (
                    <td
                      key={c}
                      className={cx(
                        "border-b border-zinc-100 px-3 py-1.5 whitespace-nowrap dark:border-zinc-800/70",
                        numeric.has(c) && "text-right tabular-nums",
                      )}
                    >
                      <Cell value={row?.[c]} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
