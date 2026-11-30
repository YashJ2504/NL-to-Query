// Small pure helpers for displaying values, sorting and CSV export.

import type { MongoStage, Row } from "./types";

export function compactJson(value: unknown): string {
  try {
    return JSON.stringify(value) ?? String(value);
  } catch {
    return String(value);
  }
}

export function formatMs(ms: number): string {
  if (!Number.isFinite(ms)) return "–";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(ms < 10_000 ? 2 : 1)} s`;
}

export function formatCount(n: number): string {
  return Number.isFinite(n) ? n.toLocaleString("en-US") : "–";
}

/** Mongo pipeline shown the way you'd paste it into mongosh. */
export function formatMongo(collection: string | null, pipeline: MongoStage[] | null): string {
  const body = JSON.stringify(pipeline ?? [], null, 2);
  return `db.${collection ?? "<collection>"}.aggregate(${body})`;
}

/** Columns to show: the declared ones, plus any keys rows carry that weren't declared. */
export function resolveColumns(columns: string[] | undefined, rows: Row[]): string[] {
  const out = [...(columns ?? [])];
  const seen = new Set(out);
  for (const row of rows.slice(0, 50)) {
    for (const k of Object.keys(row ?? {})) {
      if (!seen.has(k)) {
        seen.add(k);
        out.push(k);
      }
    }
  }
  return out;
}

function rank(v: unknown): number {
  if (v === null || v === undefined) return 3;
  if (typeof v === "number" || typeof v === "bigint") return 0;
  if (typeof v === "boolean") return 1;
  return 2;
}

const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

/** Compare two cell values; nulls always sort last regardless of direction. */
export function compareCells(a: unknown, b: unknown, dir: "asc" | "desc"): number {
  const ra = rank(a);
  const rb = rank(b);
  if (ra === 3 || rb === 3) return ra === rb ? 0 : ra === 3 ? 1 : -1;
  let cmp: number;
  if (ra !== rb) cmp = ra - rb;
  else if (ra === 0) cmp = Number(a) - Number(b);
  else if (ra === 1) cmp = Number(a) - Number(b);
  else {
    const sa = typeof a === "string" ? a : compactJson(a);
    const sb = typeof b === "string" ? b : compactJson(b);
    cmp = collator.compare(sa, sb);
  }
  return dir === "asc" ? cmp : -cmp;
}

export function sortRows(rows: Row[], col: string | null, dir: "asc" | "desc"): Row[] {
  if (!col) return rows;
  return rows
    .map((row, i) => ({ row, i }))
    .sort((x, y) => compareCells(x.row?.[col], y.row?.[col], dir) || x.i - y.i)
    .map((x) => x.row);
}

function csvCell(v: unknown): string {
  if (v === null || v === undefined) return "";
  const s = typeof v === "object" ? compactJson(v) : String(v);
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function toCsv(columns: string[], rows: Row[]): string {
  const lines = [columns.map(csvCell).join(",")];
  for (const row of rows) lines.push(columns.map((c) => csvCell(row?.[c])).join(","));
  return lines.join("\r\n");
}

export function downloadText(filename: string, text: string, mime = "text/csv;charset=utf-8") {
  // BOM so Excel opens UTF-8 correctly.
  const blob = new Blob(["﻿", text], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
