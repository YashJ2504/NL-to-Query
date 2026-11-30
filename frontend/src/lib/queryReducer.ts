// Pure reducer that folds the /api/query SSE events into UI state.
// No React imports so it can be unit-tested with node:test.

import type {
  AttemptFailedData,
  Db,
  DoneData,
  FailureStage,
  MongoStage,
  ParamRef,
  PlanData,
  QueryData,
  ResultData,
  StepResultData,
  StreamEvent,
} from "./types";

export const MAX_ATTEMPTS = 3;

export type Phase =
  | "idle" // nothing asked yet
  | "connecting" // request sent, no plan yet
  | "streaming" // receiving events
  | "done" // `done` received
  | "error" // `error` event, HTTP error, network failure or protocol problem
  | "cancelled"; // user pressed Stop or asked something else

export type StepStatus =
  | "waiting" // in the plan, not started
  | "running" // step_started / query received
  | "retrying" // an attempt failed and another one is expected
  | "done" // step_result received
  | "error" // final attempt failed, or the run errored while this step was in flight
  | "skipped" // the run ended before this step started
  | "stopped"; // the user cancelled while this step was in flight

export interface Attempt {
  attempt: number;
  db: Db;
  sql: string | null;
  collection: string | null;
  pipeline: MongoStage[] | null;
  /** Value previews from the `query` event. */
  params: Record<string, unknown>;
  failure: { error: string; stage: FailureStage } | null;
}

export interface StepState {
  id: string;
  db: Db;
  purpose: string;
  dependsOn: string[];
  /** Parameter bindings from the plan: name -> {from_step, field}. */
  paramRefs: Record<string, ParamRef>;
  /** The query as planned (before validation / retries). */
  planned: { sql: string | null; collection: string | null; pipeline: MongoStage[] | null };
  status: StepStatus;
  attempts: Attempt[];
  result: StepResultData | null;
  /** Present when the step appeared in events but not in the plan. */
  unplanned?: boolean;
}

export type ErrorKind = "unreachable" | "http" | "protocol" | "server";

export interface QueryError {
  kind: ErrorKind;
  message: string;
  requestId?: string;
}

export interface QueryState {
  runId: number;
  question: string | null;
  phase: Phase;
  plan: PlanData | null;
  steps: StepState[];
  result: ResultData | null;
  answer: string;
  done: DoneData | null;
  error: QueryError | null;
}

export type QueryAction =
  | { type: "start"; question: string }
  | { type: "event"; event: StreamEvent }
  | { type: "fail"; error: QueryError }
  | { type: "cancel" }
  | { type: "reset" };

export const initialQueryState: QueryState = {
  runId: 0,
  question: null,
  phase: "idle",
  plan: null,
  steps: [],
  result: null,
  answer: "",
  done: null,
  error: null,
};

const isLive = (p: Phase) => p === "connecting" || p === "streaming";

function updateStep(
  steps: StepState[],
  id: string,
  db: Db | undefined,
  fn: (s: StepState) => StepState,
): StepState[] {
  const idx = steps.findIndex((s) => s.id === id);
  if (idx === -1) {
    // Event for a step the plan didn't list: be tolerant and create it.
    const fresh: StepState = {
      id,
      db: db ?? "postgres",
      purpose: "",
      dependsOn: [],
      paramRefs: {},
      planned: { sql: null, collection: null, pipeline: null },
      status: "waiting",
      attempts: [],
      result: null,
      unplanned: true,
    };
    return [...steps, fn(fresh)];
  }
  const next = steps.slice();
  next[idx] = fn(steps[idx]);
  return next;
}

/** Untouched steps become skipped; in-flight ones become `inFlight` (or stay as-is if null). */
function settleSteps(steps: StepState[], inFlight: StepStatus | null): StepState[] {
  return steps.map((s) => {
    if (s.status === "running" || s.status === "retrying") {
      return inFlight ? { ...s, status: inFlight } : s;
    }
    if (s.status === "waiting") return { ...s, status: "skipped" };
    return s;
  });
}

function stepsFromPlan(plan: PlanData): StepState[] {
  return (plan.steps ?? []).map((st) => ({
    id: st.id,
    db: st.db,
    purpose: st.purpose,
    dependsOn: st.depends_on ?? [],
    paramRefs: st.params ?? {},
    planned: { sql: st.sql, collection: st.collection, pipeline: st.pipeline },
    status: "waiting" as const,
    attempts: [],
    result: null,
  }));
}

function applyQuery(s: StepState, q: QueryData): StepState {
  const attempt: Attempt = {
    attempt: q.attempt,
    db: q.db,
    sql: q.sql,
    collection: q.collection,
    pipeline: q.pipeline,
    params: q.params ?? {},
    failure: null,
  };
  // Replace a duplicate attempt number rather than appending twice.
  const attempts = s.attempts.filter((a) => a.attempt !== q.attempt);
  attempts.push(attempt);
  attempts.sort((a, b) => a.attempt - b.attempt);
  return { ...s, db: q.db, status: "running", attempts };
}

function applyAttemptFailed(s: StepState, f: AttemptFailedData): StepState {
  let found = false;
  const attempts = s.attempts.map((a) => {
    if (a.attempt !== f.attempt) return a;
    found = true;
    return { ...a, failure: { error: f.error, stage: f.stage } };
  });
  if (!found) {
    // Failure for an attempt whose query we never saw (e.g. failed validation
    // before the `query` event). Record it against the planned query.
    attempts.push({
      attempt: f.attempt,
      db: s.db,
      sql: s.planned.sql,
      collection: s.planned.collection,
      pipeline: s.planned.pipeline,
      params: {},
      failure: { error: f.error, stage: f.stage },
    });
    attempts.sort((a, b) => a.attempt - b.attempt);
  }
  return { ...s, attempts, status: f.attempt >= MAX_ATTEMPTS ? "error" : "retrying" };
}

export function reduceEvent(state: QueryState, ev: StreamEvent): QueryState {
  // Ignore stragglers after the run has finished (e.g. after Stop).
  if (!isLive(state.phase)) return state;
  const phase: Phase = "streaming";

  switch (ev.event) {
    case "plan":
      return { ...state, phase, plan: ev.data, steps: stepsFromPlan(ev.data) };

    case "step_started":
      return {
        ...state,
        phase,
        steps: updateStep(state.steps, ev.data.step_id, undefined, (s) => ({
          ...s,
          status: "running",
        })),
      };

    case "query":
      return {
        ...state,
        phase,
        steps: updateStep(state.steps, ev.data.step_id, ev.data.db, (s) => applyQuery(s, ev.data)),
      };

    case "attempt_failed":
      return {
        ...state,
        phase,
        steps: updateStep(state.steps, ev.data.step_id, undefined, (s) =>
          applyAttemptFailed(s, ev.data),
        ),
      };

    case "step_result":
      return {
        ...state,
        phase,
        steps: updateStep(state.steps, ev.data.step_id, undefined, (s) => ({
          ...s,
          status: "done",
          result: ev.data,
        })),
      };

    case "result":
      return { ...state, phase, result: ev.data };

    case "answer_token":
      return { ...state, phase, answer: state.answer + (ev.data.text ?? "") };

    case "done":
      return { ...state, phase: "done", done: ev.data, steps: settleSteps(state.steps, null) };

    case "error":
      return {
        ...state,
        phase: "error",
        error: { kind: "server", message: ev.data.message, requestId: ev.data.request_id },
        steps: settleSteps(state.steps, "error"),
      };

    default:
      return state;
  }
}

export function queryReducer(state: QueryState, action: QueryAction): QueryState {
  switch (action.type) {
    case "start":
      return {
        ...initialQueryState,
        runId: state.runId + 1,
        question: action.question,
        phase: "connecting",
      };
    case "event":
      return reduceEvent(state, action.event);
    case "fail":
      if (!isLive(state.phase)) return state;
      return {
        ...state,
        phase: "error",
        error: action.error,
        steps: settleSteps(state.steps, "error"),
      };
    case "cancel":
      if (!isLive(state.phase)) return state;
      return { ...state, phase: "cancelled", steps: settleSteps(state.steps, "stopped") };
    case "reset":
      return { ...initialQueryState, runId: state.runId + 1 };
    default:
      return state;
  }
}
