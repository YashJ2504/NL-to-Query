# Backend API contract

Base URL: `http://localhost:8000` (browser calls it directly; CORS allows `http://localhost:3000`).

## `GET /health`
`{"status": "ok", "postgres": true, "mongo": true, "model": "gpt-5-mini"}`

## `GET /api/examples`
```json
{ "examples": [ { "question": "Which product category has the worst average rating?", "kind": "mongo" } ] }
```
`kind` is one of `postgres | mongo | both | trick`.

## `GET /api/schema`
```json
{
  "postgres": {
    "tables": [
      { "name": "customers", "description": "...", "row_count": 2000,
        "columns": [ { "name": "id", "type": "integer", "description": "..." } ] }
    ]
  },
  "mongo": {
    "collections": [
      { "name": "transactions", "description": "...", "doc_count": 4512,
        "fields": [ { "name": "gateway_response.code", "type": "string", "description": "..." } ] }
    ]
  },
  "relationships": [
    { "from": "mongo.transactions.order_id", "to": "postgres.orders.id" }
  ]
}
```

## `POST /api/query`
Request: `{"question": "string (3-500 chars)"}`

Errors before streaming starts (JSON `{"detail": str}`):
- `422`: invalid body (question too short or long). Does not use rate-limit quota.
- `429`: rate limited (per client IP per minute, or the global daily cap). Includes a `Retry-After`
  header in seconds, and `detail` says which limit was hit.
- `503`: the backend has no OpenAI key.

Response: `text/event-stream`. Each event is
```
event: <name>
data: <json>

```
Events, in the order they normally arrive:

| event | data | notes |
|---|---|---|
| `plan` | `{ "route": "postgres"\|"mongo"\|"both"\|"none", "reasoning": str, "steps": Step[], "merge": {"strategy": "none"\|"chain"\|"join_on_key", "key": str\|null, "join": "left"\|"inner"}, "refusal": str\|null }` | `route: "none"` means the question can't or shouldn't be answered; `refusal` explains why and no steps follow. |
| `step_started` | `{ "step_id": "s1" }` | |
| `query` | `{ "step_id": "s1", "attempt": 1, "db": "postgres"\|"mongo", "sql": str\|null, "collection": str\|null, "pipeline": list\|null, "params": {name: value-preview} }` | The query about to run (after validation). `attempt` starts at 1. |
| `attempt_failed` | `{ "step_id": "s1", "attempt": 1, "error": str, "stage": "validation"\|"execution" }` | Followed by a new `query` event with `attempt + 1` if a retry happens (max 3 attempts total). |
| `step_result` | `{ "step_id": "s1", "columns": [str], "rows": [object], "row_count": int, "truncated": bool, "ms": int }` | `rows` is capped at 500. |
| `result` | `{ "columns": [str], "rows": [object], "row_count": int, "truncated": bool, "source": "s2"\|"merged" }` | The final result the answer is based on. |
| `answer_token` | `{ "text": str }` | Streamed explanation; concatenate. |
| `done` | `{ "request_id": str, "latency_ms": int, "usage": {"prompt_tokens": int, "completion_tokens": int, "total_tokens": int}, "llm_calls": int }` | Always the last event on success. |
| `error` | `{ "message": str, "request_id": str }` | Terminal. |

`Step`:
```json
{
  "id": "s1",
  "db": "postgres",
  "purpose": "Find customers with 3+ failed payments",
  "sql": "SELECT ... WHERE c.id = ANY(:failed_ids)",
  "collection": null,
  "pipeline": null,
  "params": { "failed_ids": { "from_step": "s0", "field": "customer_id", "distinct": true } },
  "depends_on": ["s0"]
}
```
`distinct: true` (default) passes the distinct values of `field` (for `= ANY(:x)` / `$in`);
`distinct: false` passes one value per row in row order, so several params can be zipped back
together with `unnest(:a::int[], :b::float8[])`. This is how Mongo aggregates get grouped by a
Postgres-only attribute.

For mongo steps `sql` is null and `collection` + `pipeline` (array of stage objects, Extended JSON dates like `{"$date": "2026-01-01T00:00:00Z"}`) are set.
