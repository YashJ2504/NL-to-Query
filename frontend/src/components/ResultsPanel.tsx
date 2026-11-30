"use client";

import { Table } from "lucide-react";
import { useState } from "react";
import type { Phase, StepState } from "@/lib/queryReducer";
import type { ResultData } from "@/lib/types";
import { DataTable } from "./DataTable";
import { Card, cx, DbIcon, EmptyNote, SectionTitle, Skeleton } from "./ui";

const FINAL = "__final__";

export function ResultsPanel({
  steps,
  result,
  phase,
}: {
  steps: StepState[];
  result: ResultData | null;
  phase: Phase;
}) {
  // Parent remounts this per run (key=runId), so the default resets to "final".
  const [tab, setTab] = useState<string>(FINAL);
  const withResults = steps.filter((s) => s.result);
  const live = phase === "connecting" || phase === "streaming";

  if (!result && withResults.length === 0 && !live) return null;

  const active = tab === FINAL ? null : withResults.find((s) => s.id === tab) ?? null;
  const tabs: { id: string; label: React.ReactNode }[] = [
    {
      id: FINAL,
      label: (
        <>
          Final result
          {result && (
            <span className="ml-1 text-zinc-400">
              ({result.source === "merged" ? "merged" : `from ${result.source}`})
            </span>
          )}
        </>
      ),
    },
    ...withResults.map((s) => ({
      id: s.id,
      label: (
        <span className="inline-flex items-center gap-1">
          <DbIcon db={s.db} />
          {s.id}
          <span className="text-zinc-400">({s.result?.row_count ?? 0})</span>
        </span>
      ),
    })),
  ];

  return (
    <Card className="min-w-0 overflow-hidden">
      <SectionTitle icon={<Table aria-hidden className="size-4 text-zinc-400" />}>Results</SectionTitle>
      <div
        role="tablist"
        aria-label="Result sets"
        className="flex gap-1 overflow-x-auto overflow-y-hidden border-b border-zinc-200 px-2 dark:border-zinc-800"
      >
        {tabs.map((t) => {
          const selected = (active ? active.id : FINAL) === t.id;
          return (
            <button
              key={t.id}
              role="tab"
              type="button"
              aria-selected={selected}
              onClick={() => setTab(t.id)}
              className={cx(
                "shrink-0 border-b-2 px-3 py-2 text-xs font-medium whitespace-nowrap",
                selected
                  ? "border-violet-500 text-zinc-900 dark:text-zinc-100"
                  : "border-transparent text-zinc-500 hover:text-zinc-800 dark:text-zinc-400 dark:hover:text-zinc-200",
              )}
            >
              {t.label}
            </button>
          );
        })}
      </div>
      <div role="tabpanel">
        {active?.result ? (
          <DataTable
            key={active.id}
            columns={active.result.columns}
            rows={active.result.rows}
            rowCount={active.result.row_count}
            truncated={active.result.truncated}
            filename={`step-${active.id}.csv`}
          />
        ) : result ? (
          <DataTable
            key="final"
            columns={result.columns}
            rows={result.rows}
            rowCount={result.row_count}
            truncated={result.truncated}
            filename="result.csv"
          />
        ) : live ? (
          <div className="space-y-2 p-3" aria-label="Waiting for results">
            <Skeleton className="h-6 w-full" />
            <Skeleton className="h-6 w-11/12" />
            <Skeleton className="h-6 w-4/5" />
          </div>
        ) : (
          <div className="p-3">
            <EmptyNote>No final result was produced. Check the step tabs above for partial results.</EmptyNote>
          </div>
        )}
      </div>
    </Card>
  );
}
