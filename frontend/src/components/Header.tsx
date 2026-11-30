"use client";

import { PanelRightClose, PanelRightOpen } from "lucide-react";
import type { Health } from "@/lib/types";
import { ThemeToggle } from "./ThemeToggle";
import { cx } from "./ui";

export type HealthState =
  | { status: "loading" }
  | { status: "ok"; health: Health }
  | { status: "down"; message: string };

function healthInfo(h: HealthState): { dot: string; label: string; title: string } {
  if (h.status === "loading")
    return { dot: "bg-zinc-400 animate-pulse", label: "Checking…", title: "Checking backend health…" };
  if (h.status === "down") return { dot: "bg-red-500", label: "Offline", title: h.message };
  const { health } = h;
  const yes = (b: boolean) => (b ? "up" : "DOWN");
  const allUp = health.status === "ok" && health.postgres && health.mongo;
  return {
    dot: allUp ? "bg-emerald-500" : "bg-amber-500",
    label: health.model || (allUp ? "Online" : "Degraded"),
    title: `Backend ${health.status} · model ${health.model} · Postgres ${yes(health.postgres)} · Mongo ${yes(health.mongo)}`,
  };
}

export function Header({
  health,
  schemaOpen,
  onToggleSchema,
}: {
  health: HealthState;
  schemaOpen: boolean;
  onToggleSchema: () => void;
}) {
  const info = healthInfo(health);
  const PanelIcon = schemaOpen ? PanelRightClose : PanelRightOpen;
  return (
    <header className="sticky top-0 z-30 border-b border-zinc-200 bg-zinc-50/85 backdrop-blur dark:border-zinc-800 dark:bg-zinc-950/85">
      <div className="mx-auto flex h-14 max-w-[90rem] items-center gap-3 px-4">
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-base font-semibold tracking-tight">Ask the Store</h1>
          <p className="truncate text-xs text-zinc-500 dark:text-zinc-400">
            Plain-English questions → SQL &amp; MongoDB, step by step
          </p>
        </div>

        <div
          className="flex items-center gap-2 rounded-full border border-zinc-200 px-2.5 py-1 text-xs text-zinc-600 dark:border-zinc-800 dark:text-zinc-300"
          title={info.title}
          aria-label={info.title}
          role="status"
        >
          <span className={cx("size-2 rounded-full", info.dot)} />
          <span className="hidden max-w-32 truncate sm:inline">{info.label}</span>
        </div>

        <ThemeToggle />
        <button
          type="button"
          onClick={onToggleSchema}
          aria-expanded={schemaOpen}
          aria-controls="schema-panel"
          title={schemaOpen ? "Hide schema" : "Show schema"}
          className="inline-flex h-9 items-center gap-1.5 rounded-lg px-2 text-sm text-zinc-600 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800"
        >
          <PanelIcon aria-hidden className="size-4.5" />
          <span className="hidden sm:inline">Schema</span>
        </button>
      </div>
    </header>
  );
}
