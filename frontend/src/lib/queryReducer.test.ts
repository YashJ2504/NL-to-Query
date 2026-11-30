import { test } from "node:test";
import assert from "node:assert/strict";
import { initialQueryState, queryReducer, type QueryAction, type QueryState } from "./queryReducer";
import type { StreamEvent } from "./types";

const run = (actions: QueryAction[], from: QueryState = initialQueryState) =>
  actions.reduce(queryReducer, from);
const ev = (event: StreamEvent): QueryAction => ({ type: "event", event });

const plan: StreamEvent = {
  event: "plan",
  data: {
    route: "both",
    reasoning: "needs both",
    merge: { strategy: "chain", key: null },
    refusal: null,
    steps: [
      {
        id: "s1",
        db: "mongo",
        purpose: "failed payments",
        sql: null,
        collection: "transactions",
        pipeline: [{ $match: { status: "failed" } }],
        params: {},
        depends_on: [],
      },
      {
        id: "s2",
        db: "postgres",
        purpose: "customers",
        sql: "SELECT 1",
        collection: null,
        pipeline: null,
        params: { ids: { from_step: "s1", field: "customer_id" } },
        depends_on: ["s1"],
      },
    ],
  },
};

test("full happy path with a retried attempt", () => {
  const s = run([
    { type: "start", question: "q" },
    ev(plan),
    ev({ event: "step_started", data: { step_id: "s1" } }),
    ev({
      event: "query",
      data: { step_id: "s1", attempt: 1, db: "mongo", sql: null, collection: "transactions", pipeline: [], params: {} },
    }),
    ev({ event: "attempt_failed", data: { step_id: "s1", attempt: 1, error: "bad", stage: "execution" } }),
  ]);
  assert.equal(s.phase, "streaming");
  assert.equal(s.steps[0].status, "retrying");
  assert.equal(s.steps[1].status, "waiting");
  assert.deepEqual(s.steps[0].attempts[0].failure, { error: "bad", stage: "execution" });

  const s2 = run(
    [
      ev({
        event: "query",
        data: { step_id: "s1", attempt: 2, db: "mongo", sql: null, collection: "transactions", pipeline: [], params: {} },
      }),
      ev({
        event: "step_result",
        data: { step_id: "s1", columns: ["a"], rows: [{ a: 1 }], row_count: 1, truncated: false, ms: 12 },
      }),
      ev({ event: "answer_token", data: { text: "Hel" } }),
      ev({ event: "answer_token", data: { text: "lo" } }),
      ev({
        event: "done",
        data: { request_id: "r", latency_ms: 10, usage: { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2 }, llm_calls: 3 },
      }),
    ],
    s,
  );
  assert.equal(s2.steps[0].status, "done");
  assert.equal(s2.steps[0].attempts.length, 2);
  assert.equal(s2.steps[0].attempts[1].failure, null);
  assert.equal(s2.steps[1].status, "skipped");
  assert.equal(s2.answer, "Hello");
  assert.equal(s2.phase, "done");
});

test("third failed attempt marks the step as error", () => {
  const s = run([
    { type: "start", question: "q" },
    ev(plan),
    ev({ event: "attempt_failed", data: { step_id: "s2", attempt: 3, error: "x", stage: "validation" } }),
  ]);
  assert.equal(s.steps[1].status, "error");
  // Failure for an attempt with no query event is recorded against the planned query.
  assert.equal(s.steps[1].attempts[0].sql, "SELECT 1");
});

test("error event is terminal and later events are ignored", () => {
  const s = run([
    { type: "start", question: "q" },
    ev(plan),
    ev({ event: "step_started", data: { step_id: "s1" } }),
    ev({ event: "error", data: { message: "boom", request_id: "r9" } }),
    ev({ event: "answer_token", data: { text: "late" } }),
  ]);
  assert.equal(s.phase, "error");
  assert.deepEqual(s.error, { kind: "server", message: "boom", requestId: "r9" });
  assert.equal(s.steps[0].status, "error");
  assert.equal(s.steps[1].status, "skipped");
  assert.equal(s.answer, "");
});

test("cancel keeps partial state; start resets it", () => {
  const s = run([
    { type: "start", question: "q" },
    ev(plan),
    ev({ event: "step_started", data: { step_id: "s1" } }),
    { type: "cancel" },
  ]);
  assert.equal(s.phase, "cancelled");
  assert.equal(s.steps[0].status, "stopped");
  const s2 = queryReducer(s, { type: "start", question: "next" });
  assert.equal(s2.phase, "connecting");
  assert.equal(s2.steps.length, 0);
  assert.equal(s2.runId, s.runId + 1);
});

test("refusal plan with no steps", () => {
  const s = run([
    { type: "start", question: "drop tables" },
    ev({
      event: "plan",
      data: { route: "none", reasoning: "", steps: [], merge: { strategy: "none", key: null }, refusal: "Read-only." },
    }),
  ]);
  assert.equal(s.plan?.refusal, "Read-only.");
  assert.equal(s.steps.length, 0);
});
