// Types mirroring docs/API.md exactly. Keep in sync with the backend contract.

export type Db = "postgres" | "mongo";
export type Route = Db | "both" | "none";
export type ExampleKind = "postgres" | "mongo" | "both" | "trick";

// ---- GET /health ----
export interface Health {
  status: string; // "ok" when healthy
  postgres: boolean;
  mongo: boolean;
  model: string;
}

// ---- GET /api/examples ----
export interface Example {
  question: string;
  kind: ExampleKind;
}
export interface ExamplesResponse {
  examples: Example[];
}

// ---- GET /api/schema ----
export interface SchemaColumn {
  name: string;
  type: string;
  description: string;
}
export interface PostgresTable {
  name: string;
  description: string;
  row_count: number;
  columns: SchemaColumn[];
}
export interface MongoCollection {
  name: string;
  description: string;
  doc_count: number;
  fields: SchemaColumn[];
}
export interface Relationship {
  from: string; // e.g. "mongo.transactions.order_id"
  to: string; // e.g. "postgres.orders.id"
}
export interface SchemaResponse {
  postgres: { tables: PostgresTable[] };
  mongo: { collections: MongoCollection[] };
  relationships: Relationship[];
}

// ---- POST /api/query ----
export interface QueryRequest {
  question: string; // 3-500 chars
}

/** A Mongo aggregation stage, e.g. {"$match": {...}}. Extended JSON dates allowed. */
export type MongoStage = Record<string, unknown>;

export interface ParamRef {
  from_step: string;
  field: string;
  /** false = one value per row (zipped with unnest); true/undefined = distinct values */
  distinct?: boolean;
}

export interface Step {
  id: string;
  db: Db;
  purpose: string;
  sql: string | null;
  collection: string | null;
  pipeline: MongoStage[] | null;
  params: Record<string, ParamRef>;
  depends_on: string[];
}

export type MergeStrategy = "none" | "chain" | "join_on_key";

export interface PlanData {
  route: Route;
  reasoning: string;
  steps: Step[];
  merge: { strategy: MergeStrategy; key: string | null; join?: "left" | "inner" };
  refusal: string | null;
}

export interface StepStartedData {
  step_id: string;
}

export interface QueryData {
  step_id: string;
  attempt: number; // starts at 1
  db: Db;
  sql: string | null;
  collection: string | null;
  pipeline: MongoStage[] | null;
  /** name -> value preview (shape decided by the backend; rendered as JSON). */
  params: Record<string, unknown>;
}

export type FailureStage = "validation" | "execution";

export interface AttemptFailedData {
  step_id: string;
  attempt: number;
  error: string;
  stage: FailureStage;
}

export type Row = Record<string, unknown>;

export interface StepResultData {
  step_id: string;
  columns: string[];
  rows: Row[]; // capped at 500
  row_count: number;
  truncated: boolean;
  ms: number;
}

export interface ResultData {
  columns: string[];
  rows: Row[];
  row_count: number;
  truncated: boolean;
  source: string; // a step id like "s2", or "merged"
}

export interface AnswerTokenData {
  text: string;
}

export interface Usage {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
}

export interface DoneData {
  request_id: string;
  latency_ms: number;
  usage: Usage;
  llm_calls: number;
}

export interface ErrorData {
  message: string;
  request_id: string;
}

/** Discriminated union of every SSE event the backend sends. */
export type StreamEvent =
  | { event: "plan"; data: PlanData }
  | { event: "step_started"; data: StepStartedData }
  | { event: "query"; data: QueryData }
  | { event: "attempt_failed"; data: AttemptFailedData }
  | { event: "step_result"; data: StepResultData }
  | { event: "result"; data: ResultData }
  | { event: "answer_token"; data: AnswerTokenData }
  | { event: "done"; data: DoneData }
  | { event: "error"; data: ErrorData };

export type StreamEventName = StreamEvent["event"];

export const STREAM_EVENT_NAMES: readonly StreamEventName[] = [
  "plan",
  "step_started",
  "query",
  "attempt_failed",
  "step_result",
  "result",
  "answer_token",
  "done",
  "error",
];
