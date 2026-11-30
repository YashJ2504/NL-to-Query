"use client";

import { Clock, Coins, Cpu, Hash, Sparkles } from "lucide-react";
import type { Phase, QueryError } from "@/lib/queryReducer";
import { formatMs } from "@/lib/format";
import type { DoneData } from "@/lib/types";
import { Markdown } from "./Markdown";
import { Card, CopyButton, ErrorNote, SectionTitle, Skeleton } from "./ui";

export function AnswerPanel({
  answer,
  phase,
  done,
  error,
  refused = false,
}: {
  refused?: boolean;
  answer: string;
  phase: Phase;
  done: DoneData | null;
  error: QueryError | null;
}) {
  const live = phase === "connecting" || phase === "streaming";
  const caret = live ? (
    <span
      aria-hidden
      className="caret ml-0.5 inline-block h-[1.1em] w-[0.5ch] translate-y-[0.15em] bg-violet-500"
    />
  ) : null;

  return (
    <Card className="min-w-0">
      <SectionTitle
        icon={<Sparkles aria-hidden className="size-4 text-violet-500" />}
        right={answer && !live ? <CopyButton text={answer} label="Copy answer" /> : undefined}
      >
        Answer
      </SectionTitle>
      <div className="px-4 py-3 text-[15px] leading-relaxed" aria-live="polite" aria-busy={live}>
        {answer ? (
          <Markdown text={answer} tail={caret} />
        ) : live ? (
          <div className="space-y-2">
            <p className="text-sm text-zinc-500 dark:text-zinc-400">
              The answer will stream here once the queries finish…
            </p>
            <Skeleton className="h-4 w-11/12" />
            <Skeleton className="h-4 w-3/4" />
          </div>
        ) : phase === "cancelled" ? (
          <p className="text-sm text-zinc-500">Stopped before an answer was written.</p>
        ) : !error ? (
          <p className="text-sm text-zinc-500">
            {refused ? "No queries were run, so there is no answer." : "No answer text was returned."}
          </p>
        ) : null}

        {phase === "cancelled" && answer && (
          <p className="mt-3 text-xs text-zinc-500">Stopped — the answer above may be incomplete.</p>
        )}

        {error && (
          <ErrorNote className="mt-3">
            <p className="font-medium">
              {error.kind === "server" ? "The backend reported an error" : "Request failed"}
            </p>
            <p className="mt-0.5">{error.message}</p>
            {error.requestId && (
              <p className="mt-1 font-mono text-xs opacity-80">request id: {error.requestId}</p>
            )}
          </ErrorNote>
        )}
      </div>

      {done && (
        <footer className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-zinc-200 px-4 py-2 text-xs text-zinc-500 dark:border-zinc-800 dark:text-zinc-400">
          <span className="inline-flex items-center gap-1" title="End-to-end latency">
            <Clock aria-hidden className="size-3.5" />
            {formatMs(done.latency_ms)}
          </span>
          <span
            className="inline-flex items-center gap-1"
            title={`Prompt ${done.usage?.prompt_tokens ?? 0} · completion ${done.usage?.completion_tokens ?? 0}`}
          >
            <Coins aria-hidden className="size-3.5" />
            {(done.usage?.total_tokens ?? 0).toLocaleString("en-US")} tokens
          </span>
          <span className="inline-flex items-center gap-1" title="LLM calls made for this question">
            <Cpu aria-hidden className="size-3.5" />
            {done.llm_calls} LLM call{done.llm_calls === 1 ? "" : "s"}
          </span>
          <span className="inline-flex min-w-0 items-center gap-1" title="Request id">
            <Hash aria-hidden className="size-3.5 shrink-0" />
            <code className="truncate font-mono">{done.request_id}</code>
          </span>
        </footer>
      )}
    </Card>
  );
}
