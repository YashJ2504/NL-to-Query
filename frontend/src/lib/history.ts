// Question history persisted in localStorage. Every access is wrapped in
// try/catch: storage can be disabled, full, or hold garbage.

export interface HistoryEntry {
  question: string;
  at: number; // epoch ms
}

const KEY = "nlq.history.v1";
export const HISTORY_LIMIT = 20;

export function loadHistory(): HistoryEntry[] {
  try {
    const raw = window.localStorage.getItem(KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(
        (e): e is HistoryEntry =>
          !!e && typeof e === "object" && typeof (e as HistoryEntry).question === "string",
      )
      .map((e) => ({ question: e.question, at: typeof e.at === "number" ? e.at : 0 }))
      .slice(0, HISTORY_LIMIT);
  } catch {
    return [];
  }
}

function save(entries: HistoryEntry[]) {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(entries));
  } catch {
    /* storage unavailable: keep in memory only */
  }
}

/** Pure: move/add `question` to the top, de-duplicated, capped at HISTORY_LIMIT. */
export function addToHistory(
  entries: HistoryEntry[],
  question: string,
  now = Date.now(),
): HistoryEntry[] {
  const q = question.trim();
  const rest = entries.filter((e) => e.question.trim() !== q);
  return [{ question: q, at: now }, ...rest].slice(0, HISTORY_LIMIT);
}

export function pushHistory(entries: HistoryEntry[], question: string): HistoryEntry[] {
  const next = addToHistory(entries, question);
  save(next);
  return next;
}

export function clearHistory(): HistoryEntry[] {
  save([]);
  return [];
}
