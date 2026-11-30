"use client";

import { ArrowUp, SquareStop } from "lucide-react";
import { useEffect, useRef } from "react";
import { cx } from "./ui";

export const MIN_LEN = 3;
export const MAX_LEN = 500;

export function AskBar({
  value,
  onChange,
  onSubmit,
  onStop,
  streaming,
}: {
  value: string;
  onChange: (v: string) => void;
  onSubmit: (question: string) => void;
  onStop: () => void;
  streaming: boolean;
}) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const trimmed = value.trim();
  const tooShort = trimmed.length > 0 && trimmed.length < MIN_LEN;
  const canSubmit = !streaming && trimmed.length >= MIN_LEN && trimmed.length <= MAX_LEN;

  // Auto-grow up to ~6 lines.
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [value]);

  function submit() {
    if (canSubmit) onSubmit(trimmed);
  }

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
      className="rounded-xl border border-zinc-300 bg-white shadow-sm focus-within:border-violet-500 focus-within:ring-2 focus-within:ring-violet-500/20 dark:border-zinc-700 dark:bg-zinc-900"
    >
      <label htmlFor="question" className="sr-only">
        Your question
      </label>
      <textarea
        id="question"
        ref={ref}
        rows={2}
        value={value}
        maxLength={MAX_LEN}
        disabled={streaming}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            submit();
          }
        }}
        placeholder="e.g. Which customers had 3+ failed payments last month, and what did they buy?"
        className="block w-full resize-none bg-transparent px-4 pt-3 pb-1 text-[15px] placeholder:text-zinc-400 focus:outline-none disabled:cursor-not-allowed disabled:opacity-60 dark:placeholder:text-zinc-500"
      />
      <div className="flex items-center justify-between gap-2 px-3 pb-2">
        <p
          className={cx(
            "text-xs",
            tooShort ? "text-amber-700 dark:text-amber-400" : "text-zinc-400 dark:text-zinc-500",
          )}
          aria-live="polite"
        >
          {tooShort ? (
            `At least ${MIN_LEN} characters`
          ) : (
            <>
              <span className="hidden sm:inline">Enter to ask · Shift+Enter for a new line · </span>
              {value.length}/{MAX_LEN}
            </>
          )}
        </p>
        {/* Distinct keys matter: without them React reuses the same <button> node, so the click
            on Stop finishes on what has just become the submit button and re-asks the question
            (found while recording the demo: Stop fired a new /api/query 95 ms later). */}
        {streaming ? (
          <button
            key="stop"
            type="button"
            onClick={(e) => {
              e.preventDefault();
              onStop();
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-300 px-3 py-1.5 text-sm font-medium text-zinc-700 hover:bg-zinc-100 dark:border-zinc-600 dark:text-zinc-200 dark:hover:bg-zinc-800"
          >
            <SquareStop aria-hidden className="size-4" />
            Stop
          </button>
        ) : (
          <button
            key="ask"
            type="submit"
            disabled={!canSubmit}
            className="inline-flex items-center gap-1.5 rounded-lg bg-violet-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-violet-700 disabled:cursor-not-allowed disabled:bg-zinc-300 disabled:text-zinc-500 dark:disabled:bg-zinc-700 dark:disabled:text-zinc-400"
          >
            <ArrowUp aria-hidden className="size-4" />
            Ask
          </button>
        )}
      </div>
    </form>
  );
}
