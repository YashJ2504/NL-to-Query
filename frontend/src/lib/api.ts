// Typed fetchers for the backend plus the POST /api/query SSE stream reader.
// The browser talks to the backend directly (no Next.js proxy, which can buffer SSE).

import { createSSEParser, type RawSSEEvent } from "./sse";
import {
  STREAM_EVENT_NAMES,
  type ExamplesResponse,
  type Health,
  type SchemaResponse,
  type StreamEvent,
  type StreamEventName,
} from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(
  /\/+$/,
  "",
);

export type ApiErrorKind = "unreachable" | "http" | "protocol";

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status?: number;

  constructor(kind: ApiErrorKind, message: string, status?: number) {
    super(message);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
  }
}

export function unreachableMessage(): string {
  return `Can't reach the backend at ${API_URL}. Is it running? Try docker compose up from the repo root.`;
}

export function isAbortError(err: unknown): boolean {
  return (
    (err instanceof DOMException && err.name === "AbortError") ||
    (err instanceof Error && err.name === "AbortError")
  );
}

/** Pull a readable message out of a FastAPI-style error body. */
async function readErrorBody(res: Response): Promise<string> {
  let text = "";
  try {
    text = await res.text();
  } catch {
    /* ignore */
  }
  if (text) {
    try {
      const body: unknown = JSON.parse(text);
      if (body && typeof body === "object") {
        const b = body as Record<string, unknown>;
        if (typeof b.message === "string") return b.message;
        if (typeof b.detail === "string") return b.detail;
        if (Array.isArray(b.detail)) {
          // Pydantic validation errors: [{loc, msg, type}, ...]
          const msgs = b.detail
            .map((d) => (d && typeof d === "object" && "msg" in d ? String(d.msg) : null))
            .filter((m): m is string => !!m);
          if (msgs.length) return msgs.join("; ");
        }
      }
    } catch {
      /* not JSON */
    }
    if (text.length < 300) return text;
  }
  return `${res.status} ${res.statusText || "error"}`.trim();
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, init);
  } catch (err) {
    if (isAbortError(err)) throw err;
    // fetch rejects with TypeError on DNS / connection refused / CORS failures.
    throw new ApiError("unreachable", unreachableMessage());
  }
  if (!res.ok) {
    const detail = await readErrorBody(res);
    throw new ApiError("http", `Backend returned ${res.status}: ${detail}`, res.status);
  }
  return res;
}

async function getJSON<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await request(path, { signal, headers: { Accept: "application/json" } });
  try {
    return (await res.json()) as T;
  } catch {
    throw new ApiError("protocol", `Backend sent invalid JSON for ${path}.`);
  }
}

export const getHealth = (signal?: AbortSignal) => getJSON<Health>("/health", signal);
export const getExamples = (signal?: AbortSignal) =>
  getJSON<ExamplesResponse>("/api/examples", signal);
export const getSchema = (signal?: AbortSignal) => getJSON<SchemaResponse>("/api/schema", signal);

const KNOWN_EVENTS = new Set<string>(STREAM_EVENT_NAMES);

/** Convert a raw SSE event into a typed StreamEvent. Unknown event names return null. */
export function toStreamEvent(raw: RawSSEEvent): StreamEvent | null {
  if (!KNOWN_EVENTS.has(raw.event)) return null;
  let data: unknown;
  try {
    data = JSON.parse(raw.data);
  } catch {
    throw new ApiError("protocol", `Backend sent a malformed "${raw.event}" event.`);
  }
  if (data === null || typeof data !== "object") {
    throw new ApiError("protocol", `Backend sent an empty "${raw.event}" event.`);
  }
  return { event: raw.event as StreamEventName, data } as StreamEvent;
}

/**
 * Parse a text/event-stream body into typed events. Exported separately from
 * streamQuery so it can be driven by any ReadableStream (tests, mocks).
 */
export async function* parseEventStream(
  body: ReadableStream<Uint8Array>,
): AsyncGenerator<StreamEvent, void, undefined> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const parser = createSSEParser();
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      for (const raw of parser.feed(decoder.decode(value, { stream: true }))) {
        const ev = toStreamEvent(raw);
        if (ev) yield ev;
      }
    }
    for (const raw of parser.feed(decoder.decode())) {
      const ev = toStreamEvent(raw);
      if (ev) yield ev;
    }
    for (const raw of parser.flush()) {
      const ev = toStreamEvent(raw);
      if (ev) yield ev;
    }
  } finally {
    // Runs on normal completion, on error, and when the consumer stops early.
    reader.cancel().catch(() => {});
  }
}

/** POST /api/query and yield its SSE events as they arrive. Abort via `signal`. */
export async function* streamQuery(
  question: string,
  signal?: AbortSignal,
): AsyncGenerator<StreamEvent, void, undefined> {
  const res = await request("/api/query", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ question }),
    signal,
    cache: "no-store",
  });
  if (!res.body) throw new ApiError("protocol", "Backend response had no body to stream.");
  try {
    yield* parseEventStream(res.body);
  } catch (err) {
    if (isAbortError(err) || err instanceof ApiError) throw err;
    // Connection dropped mid-stream.
    throw new ApiError("unreachable", "Lost the connection to the backend while streaming.");
  }
}
