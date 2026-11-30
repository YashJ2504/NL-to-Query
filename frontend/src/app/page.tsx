"use client";

import { MessageSquareText, RefreshCw, WifiOff } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { AnswerPanel } from "@/components/AnswerPanel";
import { AskBar } from "@/components/AskBar";
import { ExampleChips } from "@/components/ExampleChips";
import { Header, type HealthState } from "@/components/Header";
import { HistoryList } from "@/components/HistoryList";
import { QueryTimeline } from "@/components/QueryTimeline";
import { ResultsPanel } from "@/components/ResultsPanel";
import { RoutePanel } from "@/components/RoutePanel";
import { SchemaExplorer } from "@/components/SchemaExplorer";
import { Card, cx } from "@/components/ui";
import { API_URL, ApiError, getExamples, getHealth, getSchema, unreachableMessage } from "@/lib/api";
import { clearHistory, loadHistory, pushHistory, type HistoryEntry } from "@/lib/history";
import { useFetch } from "@/lib/useFetch";
import { useQueryStream } from "@/lib/useQueryStream";

const HEALTH_POLL_OK_MS = 30_000;
const HEALTH_POLL_DOWN_MS = 8_000;
const LG_QUERY = "(min-width: 1024px)";

function useHealth(): { health: HealthState; recheck: () => void } {
  const [health, setHealth] = useState<HealthState>({ status: "loading" });
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;

    async function check() {
      let ok = false;
      try {
        const h = await getHealth(controller.signal);
        if (stopped) return;
        ok = true;
        setHealth({ status: "ok", health: h });
      } catch (err) {
        if (stopped) return;
        const message =
          err instanceof ApiError && err.kind !== "unreachable"
            ? err.message
            : unreachableMessage();
        setHealth({ status: "down", message });
      }
      timer = setTimeout(check, ok ? HEALTH_POLL_OK_MS : HEALTH_POLL_DOWN_MS);
    }
    void check();
    return () => {
      stopped = true;
      controller.abort();
      if (timer) clearTimeout(timer);
    };
  }, [nonce]);

  const recheck = useCallback(() => setNonce((n) => n + 1), []);
  return { health, recheck };
}

export default function Home() {
  const { health, recheck } = useHealth();

  // When the backend comes back up, refetch examples and schema.
  const [reloadKey, setReloadKey] = useState(0);
  const wasDown = useRef(false);
  useEffect(() => {
    if (health.status === "down") wasDown.current = true;
    if (health.status === "ok" && wasDown.current) {
      wasDown.current = false;
      setReloadKey((k) => k + 1);
    }
  }, [health.status]);

  const examples = useFetch(getExamples, reloadKey);
  const schema = useFetch(getSchema, reloadKey);
  const { state, isStreaming, ask, stop } = useQueryStream();

  const [input, setInput] = useState("");
  const [history, setHistory] = useState<HistoryEntry[]>([]);
  const [historyLoaded, setHistoryLoaded] = useState(false);
  useEffect(() => {
    setHistory(loadHistory());
    setHistoryLoaded(true);
  }, []);

  // Schema panel: open by default on desktop, closed (drawer) on mobile.
  const [schemaOpen, setSchemaOpen] = useState(false);
  const [isDesktop, setIsDesktop] = useState(false);
  useEffect(() => {
    let mq: MediaQueryList;
    try {
      mq = window.matchMedia(LG_QUERY);
    } catch {
      return;
    }
    setIsDesktop(mq.matches);
    setSchemaOpen(mq.matches);
    const onChange = (e: MediaQueryListEvent) => {
      setIsDesktop(e.matches);
      setSchemaOpen(e.matches);
    };
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  // Escape closes the mobile drawer.
  useEffect(() => {
    if (!schemaOpen || isDesktop) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSchemaOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [schemaOpen, isDesktop]);

  const run = useCallback(
    (question: string) => {
      const q = question.trim();
      if (q.length < 3) return;
      setInput(q);
      setHistory((h) => pushHistory(h, q));
      ask(q);
      if (!isDesktop) setSchemaOpen(false);
    },
    [ask, isDesktop],
  );

  const retryAll = () => {
    recheck();
    examples.reload();
    schema.reload();
  };

  const backendDown = health.status === "down";
  const refused = state.plan?.route === "none";
  const hasRun = state.phase !== "idle" && state.question !== null;

  return (
    <div className="flex min-h-dvh flex-col">
      <Header health={health} schemaOpen={schemaOpen} onToggleSchema={() => setSchemaOpen((o) => !o)} />

      <div className="mx-auto flex w-full max-w-[90rem] flex-1 gap-6 px-4 py-5">
        <main className="min-w-0 flex-1 space-y-4">
          {backendDown && (
            <div
              role="alert"
              className="flex flex-wrap items-start gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-900 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-100"
            >
              <WifiOff aria-hidden className="mt-0.5 size-5 shrink-0" />
              <div className="min-w-0 flex-1">
                <p className="font-semibold">Backend unreachable</p>
                <p className="mt-0.5 break-words">
                  {health.message}
                </p>
                <p className="mt-1 text-red-800/80 dark:text-red-200/80">
                  Start everything with{" "}
                  <code className="rounded bg-red-100 px-1 font-mono dark:bg-red-900/50">docker compose up</code>{" "}
                  and this page will reconnect automatically. (API URL:{" "}
                  <code className="font-mono break-all">{API_URL}</code>)
                </p>
              </div>
              <button
                type="button"
                onClick={retryAll}
                className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-red-300 px-2.5 py-1 text-xs font-medium hover:bg-red-100 dark:border-red-800 dark:hover:bg-red-900/40"
              >
                <RefreshCw aria-hidden className="size-3.5" />
                Retry now
              </button>
            </div>
          )}

          <AskBar value={input} onChange={setInput} onSubmit={run} onStop={stop} streaming={isStreaming} />

          <ExampleChips
            examples={examples.data?.examples ?? null}
            loading={examples.loading}
            error={examples.error}
            disabled={isStreaming}
            onPick={run}
            onRetry={examples.reload}
          />

          <HistoryList
            entries={history}
            loaded={historyLoaded}
            disabled={isStreaming}
            onPick={run}
            onClear={() => setHistory(clearHistory())}
          />

          {!hasRun ? (
            <Card className="px-6 py-10 text-center">
              <MessageSquareText aria-hidden className="mx-auto size-8 text-zinc-300 dark:text-zinc-600" />
              <p className="mt-3 font-medium">Ask anything about the store</p>
              <p className="mx-auto mt-1 max-w-md text-sm text-zinc-500 dark:text-zinc-400">
                Customers, orders and products live in PostgreSQL; reviews, payment transactions and
                events live in MongoDB. You&apos;ll see which database gets picked, the exact queries,
                any failed attempts and their fixes, the raw rows, and the final answer.
              </p>
            </Card>
          ) : (
            <div key={state.runId} className="space-y-4">
              <RoutePanel
                question={state.question ?? ""}
                plan={state.plan}
                connecting={isStreaming}
              />
              {!refused && <QueryTimeline steps={state.steps} />}
              {!refused && <ResultsPanel steps={state.steps} result={state.result} phase={state.phase} />}
              {(!refused || state.answer || state.done || state.error) && (
                <AnswerPanel
                  answer={state.answer}
                  phase={state.phase}
                  done={state.done}
                  error={state.error}
                  refused={refused}
                />
              )}
            </div>
          )}
        </main>

        {/* Mobile drawer backdrop */}
        {schemaOpen && !isDesktop && (
          <div
            aria-hidden
            onClick={() => setSchemaOpen(false)}
            className="fixed inset-0 z-40 bg-zinc-950/40 lg:hidden"
          />
        )}
        <aside
          id="schema-panel"
          aria-label="Database schema"
          className={cx(
            "fixed inset-y-0 right-0 z-50 w-[min(22rem,88vw)] border-l border-zinc-200 bg-zinc-50 shadow-xl transition-transform dark:border-zinc-800 dark:bg-zinc-950",
            "lg:sticky lg:top-[4.75rem] lg:z-auto lg:h-[calc(100dvh-6rem)] lg:w-80 lg:shrink-0 lg:rounded-xl lg:border lg:bg-white lg:shadow-sm lg:transition-none xl:w-96 lg:dark:bg-zinc-900",
            schemaOpen ? "translate-x-0" : "invisible translate-x-full lg:hidden",
          )}
        >
          <SchemaExplorer
            schema={schema.data}
            loading={schema.loading}
            error={schema.error}
            onRetry={schema.reload}
            onClose={() => setSchemaOpen(false)}
          />
        </aside>
      </div>
    </div>
  );
}
