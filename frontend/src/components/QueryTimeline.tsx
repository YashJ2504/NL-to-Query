"use client";

import {
  ArrowRight,
  CircleAlert,
  CircleCheck,
  CircleDashed,
  CircleX,
  Layers,
  RotateCcw,
  SquareStop,
} from "lucide-react";
import type { Attempt, StepState, StepStatus } from "@/lib/queryReducer";
import { MAX_ATTEMPTS } from "@/lib/queryReducer";
import { compactJson, formatMongo, formatMs } from "@/lib/format";
import type { Db, MongoStage } from "@/lib/types";
import { CodeBlock } from "./CodeBlock";
import { Card, cx, DB_META, DbBadge, SectionTitle, Spinner } from "./ui";

const STATUS: Record<StepStatus, { label: string; cls: string; icon: React.ReactNode }> = {
  waiting: {
    label: "Waiting",
    cls: "bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300",
    icon: <CircleDashed aria-hidden className="size-3.5" />,
  },
  running: {
    label: "Running",
    cls: "bg-violet-50 text-violet-700 dark:bg-violet-950/60 dark:text-violet-200",
    icon: <Spinner className="size-3.5" />,
  },
  retrying: {
    label: "Failed · retrying",
    cls: "bg-amber-50 text-amber-800 dark:bg-amber-950/60 dark:text-amber-200",
    icon: <RotateCcw aria-hidden className="size-3.5 animate-spin [animation-direction:reverse]" />,
  },
  done: {
    label: "Done",
    cls: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-200",
    icon: <CircleCheck aria-hidden className="size-3.5" />,
  },
  error: {
    label: "Error",
    cls: "bg-red-50 text-red-700 dark:bg-red-950/60 dark:text-red-200",
    icon: <CircleX aria-hidden className="size-3.5" />,
  },
  skipped: {
    label: "Not run",
    cls: "bg-zinc-100 text-zinc-500 dark:bg-zinc-800 dark:text-zinc-400",
    icon: <CircleDashed aria-hidden className="size-3.5" />,
  },
  stopped: {
    label: "Stopped",
    cls: "bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300",
    icon: <SquareStop aria-hidden className="size-3.5" />,
  },
};

function queryText(
  db: Db,
  q: { sql: string | null; collection: string | null; pipeline: MongoStage[] | null },
) {
  if (db === "mongo" || (!q.sql && q.pipeline)) {
    return { code: formatMongo(q.collection, q.pipeline), language: "javascript" as const };
  }
  return { code: q.sql ?? "-- (no query text)", language: "sql" as const };
}

function AttemptView({ step, attempt, isLast }: { step: StepState; attempt: Attempt; isLast: boolean }) {
  const { code, language } = queryText(attempt.db, attempt);
  const failed = !!attempt.failure;
  const paramEntries = Object.entries(attempt.params ?? {});
  return (
    <div>
      <div className="mb-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs">
        <span
          className={cx(
            "font-medium",
            failed ? "text-red-700 dark:text-red-300" : "text-zinc-600 dark:text-zinc-300",
          )}
        >
          Attempt {attempt.attempt}
          {attempt.attempt > 1 && !failed && " · corrected by the LLM"}
          {failed && " · failed"}
        </span>
        {isLast && !failed && step.status === "running" && (
          <span className="inline-flex items-center gap-1 text-zinc-500">
            <Spinner className="size-3" /> executing
          </span>
        )}
      </div>
      <CodeBlock code={code} language={language} struck={failed} />
      {paramEntries.length > 0 && (
        <dl className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs">
          {paramEntries.map(([name, val]) => (
            <div key={name} className="flex min-w-0 max-w-full gap-1">
              <dt className="font-mono text-zinc-500">:{name} =</dt>
              <dd
                className="min-w-0 truncate font-mono text-zinc-700 dark:text-zinc-300"
                title={typeof val === "string" ? val : compactJson(val)}
              >
                {typeof val === "string" ? val : compactJson(val)}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {attempt.failure && (
        <div className="mt-1.5 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800 dark:border-red-900/60 dark:bg-red-950/30 dark:text-red-200">
          <span className="mr-1.5 inline-block rounded bg-red-100 px-1.5 py-0.5 font-semibold uppercase tracking-wide dark:bg-red-900/50">
            {attempt.failure.stage} error
          </span>
          <span className="font-mono break-words whitespace-pre-wrap">{attempt.failure.error}</span>
          {attempt.attempt < MAX_ATTEMPTS && (
            <p className="mt-1 text-red-700/80 dark:text-red-300/80">
              {isLast && step.status === "retrying"
                ? "Asking the LLM for a fix…"
                : isLast
                  ? "No retry followed."
                  : "Sent back to the LLM with this error; corrected version below."}
            </p>
          )}
          {attempt.attempt >= MAX_ATTEMPTS && (
            <p className="mt-1 text-red-700/80 dark:text-red-300/80">
              Giving up after {MAX_ATTEMPTS} attempts.
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function StepCard({ step, index }: { step: StepState; index: number }) {
  const status = STATUS[step.status];
  const refs = Object.entries(step.paramRefs ?? {});
  const failures = step.attempts.filter((a) => a.failure).length;
  const planned = queryText(step.db, step.planned);
  const hasPlannedQuery = !!(step.planned.sql || step.planned.pipeline);

  return (
    <li className={cx("rounded-lg border border-l-4 border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900", DB_META[step.db].border)}>
      <div className="flex flex-wrap items-start gap-2 px-3 pt-3">
        <span className="mt-0.5 inline-flex size-6 shrink-0 items-center justify-center rounded-full bg-zinc-100 font-mono text-xs font-semibold text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300">
          {index + 1}
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium break-words">
            {step.purpose || <span className="text-zinc-400 italic">No purpose given</span>}
          </p>
          <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-zinc-500 dark:text-zinc-400">
            <code className="font-mono">{step.id}</code>
            <DbBadge db={step.db} short />
            {step.dependsOn.length > 0 && (
              <span className="inline-flex items-center gap-1">
                depends on
                {step.dependsOn.map((d) => (
                  <code key={d} className="rounded bg-zinc-100 px-1 font-mono dark:bg-zinc-800">
                    {d}
                  </code>
                ))}
              </span>
            )}
            {failures > 0 && (
              <span className="inline-flex items-center gap-1 text-amber-700 dark:text-amber-400">
                <CircleAlert aria-hidden className="size-3.5" />
                {failures} failed attempt{failures > 1 ? "s" : ""}
              </span>
            )}
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {step.result && (
            <span className="text-xs text-zinc-500 tabular-nums" title="Execution time">
              {formatMs(step.result.ms)}
            </span>
          )}
          <span
            className={cx(
              "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium",
              status.cls,
            )}
          >
            {status.icon}
            {status.label}
          </span>
        </div>
      </div>

      {refs.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5 px-3 text-xs">
          <span className="text-zinc-500">params</span>
          {refs.map(([name, ref]) => (
            <span
              key={name}
              className="inline-flex max-w-full items-center gap-1 rounded bg-zinc-100 px-1.5 py-0.5 font-mono dark:bg-zinc-800"
            >
              <span className="truncate">:{name}</span>
              <ArrowRight aria-hidden className="size-3 shrink-0 rotate-180 text-zinc-400" />
              <span className="truncate">
                {ref?.from_step}.{ref?.field}
                {ref?.distinct === false && " (per row)"}
              </span>
            </span>
          ))}
        </div>
      )}

      <div className="space-y-3 px-3 pt-3 pb-3">
        {step.attempts.length === 0 ? (
          hasPlannedQuery ? (
            <div>
              <p className="mb-1 text-xs font-medium text-zinc-500">Planned query</p>
              <CodeBlock code={planned.code} language={planned.language} />
            </div>
          ) : (
            <p className="text-xs text-zinc-400">Query not generated yet.</p>
          )
        ) : (
          step.attempts.map((a, i) => (
            <AttemptView key={a.attempt} step={step} attempt={a} isLast={i === step.attempts.length - 1} />
          ))
        )}
        {step.result && (
          <p className="text-xs text-zinc-500">
            Returned {step.result.row_count.toLocaleString("en-US")} row
            {step.result.row_count === 1 ? "" : "s"}
            {step.result.truncated && " (truncated)"}
          </p>
        )}
      </div>
    </li>
  );
}

export function QueryTimeline({ steps }: { steps: StepState[] }) {
  if (steps.length === 0) return null;
  const retried = steps.some((s) => s.attempts.some((a) => a.failure));
  return (
    <Card className="min-w-0">
      <SectionTitle
        icon={<Layers aria-hidden className="size-4 text-zinc-400" />}
        right={
          retried ? (
            <span className="text-xs text-amber-700 dark:text-amber-400">
              Self-correction happened: failed attempts are shown struck through
            </span>
          ) : undefined
        }
      >
        Query plan · {steps.length} step{steps.length > 1 ? "s" : ""}
      </SectionTitle>
      <ol className="space-y-3 p-3">
        {steps.map((s, i) => (
          <StepCard key={s.id} step={s} index={i} />
        ))}
      </ol>
    </Card>
  );
}
