"use client";

import { ChevronRight, History, Trash2 } from "lucide-react";
import type { HistoryEntry } from "@/lib/history";

function ago(at: number): string {
  if (!at) return "";
  const s = Math.max(0, Math.round((Date.now() - at) / 1000));
  if (s < 60) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h}h ago`;
  return `${Math.round(h / 24)}d ago`;
}

export function HistoryList({
  entries,
  loaded,
  disabled,
  onPick,
  onClear,
}: {
  entries: HistoryEntry[];
  loaded: boolean;
  disabled: boolean;
  onPick: (q: string) => void;
  onClear: () => void;
}) {
  return (
    <details className="group rounded-xl border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-2.5 text-sm font-medium text-zinc-700 select-none dark:text-zinc-200 [&::-webkit-details-marker]:hidden">
        <ChevronRight aria-hidden className="size-4 transition-transform group-open:rotate-90" />
        <History aria-hidden className="size-4 text-zinc-400" />
        Recent questions
        <span className="text-xs font-normal text-zinc-400">{loaded ? entries.length : "…"}</span>
      </summary>
      <div className="border-t border-zinc-200 px-2 py-2 dark:border-zinc-800">
        {!loaded ? (
          <p className="px-2 py-1 text-sm text-zinc-500">Loading…</p>
        ) : entries.length === 0 ? (
          <p className="px-2 py-1 text-sm text-zinc-500 dark:text-zinc-400">
            Nothing yet. Questions you ask are kept here (in this browser only).
          </p>
        ) : (
          <>
            <ul className="max-h-64 overflow-y-auto">
              {entries.map((e) => (
                <li key={e.question}>
                  <button
                    type="button"
                    disabled={disabled}
                    onClick={() => onPick(e.question)}
                    className="flex w-full items-baseline gap-3 rounded-md px-2 py-1.5 text-left text-sm hover:bg-zinc-100 disabled:cursor-not-allowed disabled:opacity-50 dark:hover:bg-zinc-800"
                  >
                    <span className="min-w-0 flex-1 break-words">{e.question}</span>
                    <span className="shrink-0 text-xs text-zinc-400">{ago(e.at)}</span>
                  </button>
                </li>
              ))}
            </ul>
            <div className="flex justify-end px-2 pt-1">
              <button
                type="button"
                onClick={onClear}
                className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-zinc-500 hover:bg-zinc-100 hover:text-zinc-700 dark:hover:bg-zinc-800 dark:hover:text-zinc-200"
              >
                <Trash2 aria-hidden className="size-3.5" />
                Clear history
              </button>
            </div>
          </>
        )}
      </div>
    </details>
  );
}
