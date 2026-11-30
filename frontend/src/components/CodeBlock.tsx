"use client";

import { Highlight, type PrismTheme } from "prism-react-renderer";
import { cx, CopyButton } from "./ui";

// Empty theme: colours come from `.code-block .token.*` rules in globals.css,
// so light/dark mode works without re-rendering.
const classOnlyTheme: PrismTheme = { plain: {}, styles: [] };

const LANG_LABEL = { sql: "SQL", javascript: "Mongo aggregation", json: "JSON" } as const;

export function CodeBlock({
  code,
  language,
  struck,
  className,
}: {
  code: string;
  language: "sql" | "javascript" | "json";
  /** Render as a superseded (failed) attempt. */
  struck?: boolean;
  className?: string;
}) {
  return (
    <div
      className={cx(
        "code-block overflow-hidden rounded-lg border",
        struck
          ? "border-red-200 bg-red-50/60 dark:border-red-900/60 dark:bg-red-950/20"
          : "border-zinc-200 bg-zinc-50 dark:border-zinc-800 dark:bg-zinc-950",
        className,
      )}
    >
      <div
        className={cx(
          "flex items-center justify-between gap-2 border-b px-3 py-1 text-[11px] font-medium tracking-wide uppercase",
          struck
            ? "border-red-200 text-red-700/80 dark:border-red-900/60 dark:text-red-300/80"
            : "border-zinc-200 text-zinc-400 dark:border-zinc-800 dark:text-zinc-500",
        )}
      >
        <span>{LANG_LABEL[language]}</span>
        <CopyButton text={code} />
      </div>
      <Highlight code={code} language={language} theme={classOnlyTheme}>
        {({ className: cls, tokens, getLineProps, getTokenProps }) => (
          <pre
            className={cx(
              cls,
              "max-h-80 overflow-auto px-3 py-2.5 font-mono text-[12.5px] leading-relaxed",
              struck && "line-through decoration-red-500/70 opacity-75",
            )}
          >
            {tokens.map((line, i) => (
              <div key={i} {...getLineProps({ line })}>
                {line.map((token, j) => (
                  <span key={j} {...getTokenProps({ token })} />
                ))}
              </div>
            ))}
          </pre>
        )}
      </Highlight>
    </div>
  );
}
