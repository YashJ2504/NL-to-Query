"use client";

import { Fragment, useMemo, type ReactNode } from "react";
import { parseMarkdown, type Block, type Inline } from "@/lib/markdown";

function renderInline(nodes: Inline[], keyPrefix = ""): ReactNode[] {
  return nodes.map((n, i) => {
    const key = `${keyPrefix}${i}`;
    switch (n.t) {
      case "text":
        return <Fragment key={key}>{n.v}</Fragment>;
      case "bold":
        return <strong key={key} className="font-semibold">{renderInline(n.c, `${key}.`)}</strong>;
      case "italic":
        return <em key={key}>{renderInline(n.c, `${key}.`)}</em>;
      case "code":
        return (
          <code key={key} className="rounded bg-zinc-100 px-1 py-0.5 font-mono text-[0.9em] dark:bg-zinc-800">
            {n.v}
          </code>
        );
      case "br":
        return <br key={key} />;
    }
  });
}

/** Renders the markdown subset; `tail` (e.g. a caret) is appended inline to the last block. */
export function Markdown({ text, tail }: { text: string; tail?: ReactNode }) {
  const blocks = useMemo(() => parseMarkdown(text), [text]);
  if (blocks.length === 0) return tail ? <p>{tail}</p> : null;

  const last = blocks.length - 1;
  const render = (b: Block, i: number) => {
    const t = i === last ? tail : null;
    switch (b.t) {
      case "p":
        return (
          <p key={i}>
            {renderInline(b.c)}
            {t}
          </p>
        );
      case "h":
        return (
          <p key={i} className="font-semibold text-zinc-900 dark:text-zinc-50">
            {renderInline(b.c)}
            {t}
          </p>
        );
      case "ul":
        return (
          <ul key={i} className="list-disc space-y-1 pl-5">
            {b.items.map((it, j) => (
              <li key={j}>
                {renderInline(it)}
                {j === b.items.length - 1 ? t : null}
              </li>
            ))}
          </ul>
        );
      case "ol":
        return (
          <ol key={i} start={b.start} className="list-decimal space-y-1 pl-5">
            {b.items.map((it, j) => (
              <li key={j}>
                {renderInline(it)}
                {j === b.items.length - 1 ? t : null}
              </li>
            ))}
          </ol>
        );
    }
  };
  return <div className="space-y-3">{blocks.map(render)}</div>;
}
