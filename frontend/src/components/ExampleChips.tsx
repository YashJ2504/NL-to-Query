"use client";

import type { Example, ExampleKind } from "@/lib/types";
import { cx, EmptyNote, ErrorNote, Skeleton } from "./ui";

const KIND: Record<ExampleKind, { label: string; cls: string; dot: string }> = {
  postgres: {
    label: "Postgres",
    cls: "border-sky-200 bg-sky-50 text-sky-900 hover:bg-sky-100 dark:border-sky-900 dark:bg-sky-950/40 dark:text-sky-100 dark:hover:bg-sky-900/50",
    dot: "bg-sky-500",
  },
  mongo: {
    label: "Mongo",
    cls: "border-emerald-200 bg-emerald-50 text-emerald-900 hover:bg-emerald-100 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-100 dark:hover:bg-emerald-900/50",
    dot: "bg-emerald-500",
  },
  both: {
    label: "Both",
    cls: "border-violet-200 bg-violet-50 text-violet-900 hover:bg-violet-100 dark:border-violet-900 dark:bg-violet-950/40 dark:text-violet-100 dark:hover:bg-violet-900/50",
    dot: "bg-violet-500",
  },
  trick: {
    label: "Trick",
    cls: "border-amber-200 bg-amber-50 text-amber-900 hover:bg-amber-100 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-100 dark:hover:bg-amber-900/50",
    dot: "bg-amber-500",
  },
};

const FALLBACK = KIND.both;

export function ExampleChips({
  examples,
  loading,
  error,
  disabled,
  onPick,
  onRetry,
}: {
  examples: Example[] | null;
  loading: boolean;
  error: string | null;
  disabled: boolean;
  onPick: (q: string) => void;
  onRetry: () => void;
}) {
  if (loading) {
    return (
      <div className="flex flex-wrap gap-2" aria-label="Loading examples">
        {["w-48", "w-64", "w-40", "w-56"].map((w) => (
          <Skeleton key={w} className={cx("h-7 max-w-full rounded-full", w)} />
        ))}
      </div>
    );
  }
  if (error) {
    return (
      <ErrorNote onRetry={onRetry}>
        Couldn&apos;t load example questions. {error}
      </ErrorNote>
    );
  }
  if (!examples || examples.length === 0) {
    return <EmptyNote>No example questions available.</EmptyNote>;
  }

  return (
    <div>
      <div className="mb-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-zinc-500 dark:text-zinc-400">
        <span className="font-medium uppercase tracking-wide">Try</span>
        {(Object.keys(KIND) as ExampleKind[]).map((k) => (
          <span key={k} className="inline-flex items-center gap-1">
            <span className={cx("size-1.5 rounded-full", KIND[k].dot)} />
            {KIND[k].label}
          </span>
        ))}
      </div>
      <ul className="flex flex-wrap gap-2">
        {examples.map((ex) => {
          const meta = KIND[ex.kind] ?? FALLBACK;
          return (
            <li key={ex.question} className="max-w-full">
              <button
                type="button"
                disabled={disabled}
                onClick={() => onPick(ex.question)}
                title={`${meta.label} example`}
                className={cx(
                  "max-w-full rounded-full border px-3 py-1 text-left text-xs leading-snug transition-colors disabled:cursor-not-allowed disabled:opacity-50",
                  meta.cls,
                )}
              >
                <span className={cx("mr-1.5 inline-block size-1.5 rounded-full align-middle", meta.dot)} />
                {ex.question}
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
