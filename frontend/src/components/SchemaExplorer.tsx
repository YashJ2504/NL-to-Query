"use client";

import { ArrowLeftRight, ChevronRight, Link as LinkIcon, Search, X } from "lucide-react";
import { useMemo, useState } from "react";
import type { Db, SchemaColumn, SchemaResponse } from "@/lib/types";
import { formatCount } from "@/lib/format";
import { cx, DbBadge, DbIcon, EmptyNote, ErrorNote, Skeleton } from "./ui";

interface Entity {
  db: Db;
  name: string;
  description: string;
  count: number;
  countLabel: string;
  fields: SchemaColumn[];
}

function matches(e: Entity, q: string) {
  if (!q) return true;
  const s = q.toLowerCase();
  return (
    e.name.toLowerCase().includes(s) ||
    e.description?.toLowerCase().includes(s) ||
    e.fields.some((f) => f.name.toLowerCase().includes(s) || f.description?.toLowerCase().includes(s))
  );
}

function EntityItem({ e, query }: { e: Entity; query: string }) {
  return (
    <details className="group rounded-lg border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900" open={!!query || undefined}>
      <summary className="flex cursor-pointer list-none items-start gap-2 px-3 py-2 select-none [&::-webkit-details-marker]:hidden">
        <ChevronRight aria-hidden className="mt-0.5 size-4 shrink-0 text-zinc-400 transition-transform group-open:rotate-90" />
        <div className="min-w-0 flex-1">
          <div className="flex items-baseline justify-between gap-2">
            <span className="truncate font-mono text-sm font-medium">{e.name}</span>
            <span className="shrink-0 text-xs text-zinc-500 tabular-nums">
              {formatCount(e.count)} {e.countLabel}
            </span>
          </div>
          {e.description && (
            <p className="mt-0.5 line-clamp-2 text-xs text-zinc-500 group-open:line-clamp-none dark:text-zinc-400">
              {e.description}
            </p>
          )}
        </div>
      </summary>
      <ul className="divide-y divide-zinc-100 border-t border-zinc-200 dark:divide-zinc-800 dark:border-zinc-800">
        {e.fields.map((f) => (
          <li key={f.name} className="px-3 py-1.5 text-xs">
            <div className="flex items-baseline justify-between gap-2">
              <span className="min-w-0 font-mono break-all text-zinc-800 dark:text-zinc-200">{f.name}</span>
              <span className="shrink-0 font-mono text-zinc-500">{f.type}</span>
            </div>
            {f.description && <p className="mt-0.5 text-zinc-500 dark:text-zinc-400">{f.description}</p>}
          </li>
        ))}
        {e.fields.length === 0 && <li className="px-3 py-1.5 text-xs text-zinc-400">No fields listed.</li>}
      </ul>
    </details>
  );
}

/** "mongo.transactions.order_id" -> db + rest */
function Endpoint({ path }: { path: string }) {
  const [db, ...rest] = path.split(".");
  const known = db === "postgres" || db === "mongo";
  return (
    <span className="inline-flex min-w-0 items-center gap-1">
      {known && <DbIcon db={db as Db} />}
      <code className="min-w-0 font-mono break-all">{known ? rest.join(".") : path}</code>
    </span>
  );
}

function Group({ title, db, items, query }: { title: string; db: Db; items: Entity[]; query: string }) {
  return (
    <section>
      <h3 className="mb-2 flex items-center justify-between gap-2 text-xs font-semibold tracking-wide text-zinc-500 uppercase dark:text-zinc-400">
        <span>{title}</span>
        <DbBadge db={db} short />
      </h3>
      {items.length === 0 ? (
        <EmptyNote>{query ? "No matches." : "None."}</EmptyNote>
      ) : (
        <div className="space-y-2">
          {items.map((e) => (
            <EntityItem key={e.name} e={e} query={query} />
          ))}
        </div>
      )}
    </section>
  );
}

export function SchemaExplorer({
  schema,
  loading,
  error,
  onRetry,
  onClose,
}: {
  schema: SchemaResponse | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  onClose: () => void;
}) {
  const [query, setQuery] = useState("");

  const { tables, collections } = useMemo(() => {
    const tables: Entity[] = (schema?.postgres?.tables ?? []).map((t) => ({
      db: "postgres",
      name: t.name,
      description: t.description,
      count: t.row_count,
      countLabel: "rows",
      fields: t.columns ?? [],
    }));
    const collections: Entity[] = (schema?.mongo?.collections ?? []).map((c) => ({
      db: "mongo",
      name: c.name,
      description: c.description,
      count: c.doc_count,
      countLabel: "docs",
      fields: c.fields ?? [],
    }));
    return { tables, collections };
  }, [schema]);

  const q = query.trim();
  const rels = (schema?.relationships ?? []).filter(
    (r) => !q || r.from.toLowerCase().includes(q.toLowerCase()) || r.to.toLowerCase().includes(q.toLowerCase()),
  );

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between gap-2 border-b border-zinc-200 px-4 py-3 dark:border-zinc-800">
        <h2 className="text-sm font-semibold">Schema</h2>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close schema panel"
          className="inline-flex size-8 items-center justify-center rounded-md text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
        >
          <X aria-hidden className="size-4" />
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-3">
        {loading ? (
          <div className="space-y-2" aria-label="Loading schema">
            {Array.from({ length: 6 }, (_, i) => (
              <Skeleton key={i} className="h-12 w-full rounded-lg" />
            ))}
          </div>
        ) : error ? (
          <ErrorNote onRetry={onRetry}>Couldn&apos;t load the schema. {error}</ErrorNote>
        ) : !schema ? (
          <EmptyNote>No schema available.</EmptyNote>
        ) : (
          <div className="space-y-5">
            <label className="relative block">
              <span className="sr-only">Filter schema</span>
              <Search aria-hidden className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-zinc-400" />
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Filter tables, fields…"
                className="w-full rounded-lg border border-zinc-200 bg-white py-1.5 pr-2 pl-8 text-sm focus:border-violet-500 focus:ring-2 focus:ring-violet-500/20 focus:outline-none dark:border-zinc-700 dark:bg-zinc-900"
              />
            </label>

            <Group title="Postgres tables" db="postgres" items={tables.filter((e) => matches(e, q))} query={q} />
            <Group title="Mongo collections" db="mongo" items={collections.filter((e) => matches(e, q))} query={q} />

            <section>
              <h3 className="mb-2 flex items-center gap-1.5 text-xs font-semibold tracking-wide text-zinc-500 uppercase dark:text-zinc-400">
                <LinkIcon aria-hidden className="size-3.5" />
                Links between databases
              </h3>
              {rels.length === 0 ? (
                <EmptyNote>{q ? "No matches." : "No cross-database links listed."}</EmptyNote>
              ) : (
                <ul className="space-y-1.5">
                  {rels.map((r) => (
                    <li
                      key={`${r.from}->${r.to}`}
                      className={cx(
                        "flex flex-wrap items-center gap-x-1.5 gap-y-0.5 rounded-md bg-zinc-100 px-2 py-1.5 text-xs dark:bg-zinc-800/70",
                      )}
                    >
                      <Endpoint path={r.from} />
                      <ArrowLeftRight aria-hidden className="size-3 shrink-0 text-zinc-400" />
                      <Endpoint path={r.to} />
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        )}
      </div>
    </div>
  );
}
