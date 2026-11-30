"use client";

import { Ban, ChevronRight, Database, GitMerge, Leaf, Route as RouteIcon } from "lucide-react";
import type { PlanData, Route } from "@/lib/types";
import { Card, cx, Skeleton, Spinner } from "./ui";

const ROUTE: Record<Route, { label: string; cls: string; icon: React.ReactNode }> = {
  postgres: {
    label: "PostgreSQL",
    cls: "bg-sky-50 text-sky-800 ring-sky-200 dark:bg-sky-950/50 dark:text-sky-200 dark:ring-sky-800/70",
    icon: <Database aria-hidden className="size-4" />,
  },
  mongo: {
    label: "MongoDB",
    cls: "bg-emerald-50 text-emerald-800 ring-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-200 dark:ring-emerald-800/70",
    icon: <Leaf aria-hidden className="size-4" />,
  },
  both: {
    label: "Both databases",
    cls: "bg-violet-50 text-violet-800 ring-violet-200 dark:bg-violet-950/50 dark:text-violet-200 dark:ring-violet-800/70",
    icon: (
      <span className="inline-flex -space-x-1">
        <Database aria-hidden className="size-4" />
        <Leaf aria-hidden className="size-4" />
      </span>
    ),
  },
  none: {
    label: "Refused",
    cls: "bg-amber-50 text-amber-900 ring-amber-200 dark:bg-amber-950/50 dark:text-amber-200 dark:ring-amber-800/70",
    icon: <Ban aria-hidden className="size-4" />,
  },
};

const MERGE_LABEL: Record<string, string> = {
  none: "single result",
  chain: "chained (later steps use earlier results)",
  join_on_key: "joined on key",
};

export function RoutePanel({
  question,
  plan,
  connecting,
}: {
  question: string;
  plan: PlanData | null;
  connecting: boolean;
}) {
  return (
    <Card className="p-4">
      <p className="text-xs font-medium uppercase tracking-wide text-zinc-500 dark:text-zinc-400">
        Question
      </p>
      <p className="mt-0.5 break-words text-[15px] font-medium">{question}</p>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs text-zinc-500 dark:text-zinc-400">
          <RouteIcon aria-hidden className="size-3.5" />
          Route
        </span>
        {plan ? (
          <span
            className={cx(
              "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-sm font-medium ring-1 ring-inset",
              (ROUTE[plan.route] ?? ROUTE.both).cls,
            )}
          >
            {(ROUTE[plan.route] ?? ROUTE.both).icon}
            {(ROUTE[plan.route] ?? ROUTE.both).label}
          </span>
        ) : connecting ? (
          <span className="inline-flex items-center gap-2 text-sm text-zinc-500">
            <Spinner /> Planning…
          </span>
        ) : (
          <span className="text-sm text-zinc-400">No plan received</span>
        )}
        {plan && plan.route !== "none" && plan.steps.length > 1 && plan.merge && (
          <span className="inline-flex items-center gap-1 text-xs text-zinc-500 dark:text-zinc-400">
            <GitMerge aria-hidden className="size-3.5" />
            {MERGE_LABEL[plan.merge.strategy] ?? plan.merge.strategy}
            {plan.merge.strategy === "join_on_key" && plan.merge.join === "inner" && " (inner)"}
            {plan.merge.key && (
              <code className="rounded bg-zinc-100 px-1 font-mono dark:bg-zinc-800">
                {plan.merge.key}
              </code>
            )}
          </span>
        )}
      </div>

      {!plan && connecting && <Skeleton className="mt-3 h-4 w-3/4" />}

      {plan?.route === "none" && (
        <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-amber-950 dark:border-amber-900/70 dark:bg-amber-950/30 dark:text-amber-100">
          <p className="text-sm font-semibold">This question won&apos;t be run</p>
          <p className="mt-1 text-[15px] leading-relaxed break-words">
            {plan.refusal || "The planner declined to answer this question."}
          </p>
        </div>
      )}

      {plan?.reasoning && (
        <details className="group mt-3">
          <summary className="inline-flex cursor-pointer list-none items-center gap-1 text-sm text-zinc-600 select-none hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-100 [&::-webkit-details-marker]:hidden">
            <ChevronRight aria-hidden className="size-4 transition-transform group-open:rotate-90" />
            Why this route?
          </summary>
          <p className="mt-2 border-l-2 border-zinc-200 pl-3 text-sm leading-relaxed whitespace-pre-wrap text-zinc-700 dark:border-zinc-700 dark:text-zinc-300">
            {plan.reasoning}
          </p>
        </details>
      )}
    </Card>
  );
}
