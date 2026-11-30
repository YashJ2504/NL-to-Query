# Ask the Store: natural-language questions across PostgreSQL and MongoDB

Type a question in plain English. An LLM decides whether the answer lives in **PostgreSQL**, **MongoDB**,
or **both**, writes the SQL and/or aggregation pipeline, runs it through safety checks against read-only
connections, fixes its own failed queries, and explains the result. The UI shows every step.

The data is **split** across the two databases and linked by shared ids, so questions like *"who are the
5 customers with the most failed payments?"* need payment attempts from Mongo **and** names from Postgres.

> Original spec: [PROMPT.md](PROMPT.md). API contract: [docs/API.md](docs/API.md).

## Quick start

Requirements: Docker Desktop and an OpenAI API key.

```powershell
copy .env.example .env      # then put your key in OPENAI_API_KEY
docker compose up --build
```

Open **http://localhost:3000**. On the first start Docker:
1. starts Postgres 16 and Mongo 7 and creates a **read-only user** in each,
2. runs the one-shot `seed` service: Alembic migration → Mongo `$jsonSchema` validators and indexes →
   deterministic data → **20 cross-database integrity checks** (it fails the stack if any check fails),
3. starts FastAPI on :8000 (only after the seed succeeds), then Next.js on :3000.

Reseed from scratch: `docker compose down -v` then `docker compose up --build`. Or set `SEED_FORCE=1`.

## Architecture

```mermaid
flowchart LR
  UI[Next.js UI] -- POST /api/query --> API[FastAPI]
  API -- SSE events --> UI
  API --> P[Planner LLM<br/>route + steps as JSON]
  P --> V{Static checks<br/>sqlglot / stage allow-list}
  V -- rejected --> F[Fixer LLM<br/>gets the error]
  F --> V
  V -- ok --> X[Executor]
  X -- read-only user<br/>5s timeout --> PG[(PostgreSQL<br/>customers, products,<br/>orders, order_items)]
  X -- read-only user<br/>maxTimeMS 5000 --> MG[(MongoDB<br/>transactions, reviews,<br/>support_tickets)]
  X -- DB error --> F
  X --> M[Chain / join_on_key merge]
  M --> A[Answer LLM<br/>streamed]
  A --> API
```

**How a cross-database question runs** (*"top 5 customers by failed payments, with names"*):

| step | db | what | passes on |
|---|---|---|---|
| s1 | Mongo | `transactions`: match `status: failed`, group by `customer_id`, top 5 | `customer_id` list |
| s2 | Postgres | `SELECT id AS customer_id, name, country FROM customers WHERE id = ANY(:ids)` | |
| merge | Python | left-join s1 ⋈ s2 on `customer_id` | rows → answer LLM |

**Grouping Mongo facts by a Postgres-only attribute** (*"which country leaves the lowest ratings?"*):
Mongo returns per-customer `rating_sum` and `n`. These are passed **row-aligned** (`"distinct": false`)
into Postgres, which zips them back with `unnest(:cid::int[], :rsum::float8[], :cnt::int[])`, joins
`customers` and does the `GROUP BY country`. Postgres acts as the cross-database aggregation engine, and
summing sums and counts avoids averaging averages. Filter-style questions use an `inner` join.

### Safety: four layers
1. **Plan validation** (pydantic): known collections, steps only depend on earlier steps, and the route is
   derived from the steps rather than taken from the model's label.
2. **Static query checks**: SQL must parse (sqlglot) as a single SELECT over the 4 public tables, with no
   `INTO`, locks, `pg_sleep`, catalogs or undeclared params. Mongo may use only allow-listed stages, with no
   `$out/$merge/$where/$function/$accumulator`, and `$lookup` only between Mongo collections.
3. **Execution wrapper**: every SQL query runs as `SELECT * FROM (<sql>) _q LIMIT n` inside a
   `READ ONLY` transaction, so a non-SELECT becomes a syntax error even if (2) were bypassed.
4. **Database roles**: the query path only knows read-only users (`default_transaction_read_only`,
   `statement_timeout`; Mongo `read` role). Tests prove each layer holds without the ones before it.

Failed validation or execution sends the error back to the LLM for a fix (up to 3 attempts per step).
The UI shows each failed attempt next to its correction.

## The data

| database | collection/table | rows | notes |
|---|---|---|---|
| Postgres | customers | 2,000 | segment regular / vip / wholesale, 6 countries |
| Postgres | products | 2,000 | 8 categories, unique names |
| Postgres | orders | 4,044 | Dec 2024 → Nov 2026, `total_amount` = sum of items |
| Postgres | order_items | 7,759 | |
| Mongo | transactions | 4,446 | one doc per payment **attempt**, nested `gateway_response` and `risk` |
| Mongo | reviews | 2,500 | rating, tags[], only for delivered/returned orders |
| Mongo | support_tickets | 2,000 | messages[] thread, CSAT on resolved tickets |

The data is generated from one fixed seed, so it is identical on every machine. "Today" for the dataset
is fixed at **2026-11-30**. Planted patterns worth asking about:
- **Nov–Dec order spike**, ~2.2–2.6× other months.
- **25 payment troublemakers**: of the 28 customers with 3 or more failed payments, 25 are planted.
- **Home & Kitchen** reviews average **2.57★** vs ~3.9★ for everything else.
- **30 churned VIPs** with real history and no orders in the last 6 months.
- **15 refunded electronics orders over $1,500.**

## Tests and evals

```powershell
cd backend
python -m venv .venv; .venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q             # 59 tests; integration tests auto-skip if the DBs are down
```

Golden-question eval: 17 questions covering single-database, cross-database and trick questions.
Expected answers are **computed from the database at eval time**, not hard-coded:

```powershell
docker compose exec backend python -m evals.run_eval            # all
docker compose exec backend python -m evals.run_eval churned_vips failed_payers
```

It reports route accuracy, answer accuracy, self-corrections, latency and tokens, and saves a JSON report
to `backend/evals/results/`.

Latest results with `gpt-5-mini` (effort `low`): **17/17 routes, 17/17 answers** on two consecutive runs,
~11s average latency, ~66k tokens per full run. Earlier runs are kept in `backend/evals/results/`.

## Configuration

| variable | default | |
|---|---|---|
| `OPENAI_API_KEY` | | required |
| `OPENAI_MODEL` | `gpt-5-mini` | any Chat Completions model with JSON mode and streaming |
| `OPENAI_REASONING_EFFORT` | `low` | for reasoning models; leave empty for e.g. `gpt-4.1` |
| `SEED_FORCE` | `0` | `1` wipes and reseeds |
| `RATE_LIMIT_PER_MINUTE` | `10` | questions per client IP per rolling minute (`0` = off) |
| `DAILY_QUESTION_LIMIT` | `500` | questions per UTC day across all clients: a hard ceiling on OpenAI spend (`0` = off) |
| `TRUST_FORWARDED_FOR` | `false` | read the client IP from `X-Forwarded-For`; only behind your own reverse proxy |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | baked into the frontend build |

## Project layout

```
docker-compose.yml        all five services
db/postgres|mongo/init    read-only users (first boot only)
backend/
  app/                    FastAPI: pipeline.py (orchestration), llm.py, prompts.py,
                          validators.py, executor.py, schema_context.py, models.py
  migrations/             Alembic
  seed/                   generate.py (deterministic data), run.py (migrate + seed + verify)
  evals/                  questions.yaml + run_eval.py
  tests/
frontend/                 Next.js App Router UI
```

## Known limitations
- Cross-database joins happen in Python on at most 5,000 values per step. That's fine at this size, but a
  real system would need a warehouse or federated query engine.
- The LLM sees the schema and sample enum values, but never real rows until the answer step (≤60 rows).
  Questions about free text, such as review bodies, are answered with regex/keyword matching at best.
- No authentication. `POST /api/query` is rate-limited instead (per IP per minute, plus a global daily
  cap) and returns `429` with `Retry-After` when a limit is hit. Limits are kept in memory, which is right
  for the single backend process; several workers or servers would need a shared store such as Redis.
