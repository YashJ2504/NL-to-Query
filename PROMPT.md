# Build: NL-to-Query across PostgreSQL + MongoDB

Build a full-stack app that answers plain-English questions about one business whose data is **split across PostgreSQL and MongoDB**. An OpenAI model decides which database (or both) to query, writes the queries, runs them safely, fixes its own failed queries, and explains the result in plain language. The UI shows every step: the routing decision, the generated SQL or Mongo pipeline, retries, raw rows, and the final answer.

This is a take-home assignment that is judged on **how I work with AI**, not only on the code.

---

## 1. Stack and how it runs

- **Database:** PostgreSQL 16 and MongoDB 7
- **Backend:** Python 3.12, FastAPI, `asyncpg` or SQLAlchemy 2 async, `motor`, `pydantic` v2, official `openai` SDK
- **Frontend:** Next.js (App Router) with TypeScript and Tailwind CSS
- **Orchestration:** one `docker-compose.yml` that starts the whole stack with `docker compose up --build`:
  - `postgres` and `mongo` services with healthchecks and named volumes
  - a one-shot `seed` service that runs migrations and seeding, starts after both databases are healthy, and exits
  - `backend` (port 8000), which starts after `seed` completes successfully
  - `frontend` (port 3000), which talks to the backend
- `.env.example` with `OPENAI_API_KEY`, `OPENAI_MODEL` (configurable, not hard-coded), and database credentials. Never commit `.env`.
- Each database's init script creates a **read-only user**. The backend's query path connects only with those users. Seeding uses the admin users.

## 2. Data model (split across the two databases, linked by shared IDs)

Domain: an online store. *(This is a placeholder. If I pick a themed domain, keep the same structure and rename the entities.)*

**PostgreSQL (relational core), at least 2,000 rows per table:**
- `customers`: id, name, email (unique), city, country, signup_date, segment (regular/vip/wholesale)
- `products`: id, name, category, price, stock, launched_at
- `orders`: id, customer_id → customers, order_date, status (pending/shipped/delivered/cancelled/returned), total_amount
- `order_items`: id, order_id → orders, product_id → products, quantity, unit_price

**MongoDB (event and document data), at least 2,000 documents per collection:**
- `transactions`: `_id`, `order_id`, `customer_id`, amount, currency, method (card/upi/wallet/cod), status (success/failed/refunded/pending), gateway_response (nested object), attempts (array of `{ts, status, error_code}`), created_at
- `reviews`: `_id`, `product_id`, `customer_id`, `order_id`, rating (1–5), title, body, tags (array), helpful_votes, created_at
- `support_tickets`: `_id`, `customer_id`, `order_id` (optional), channel, priority, status, messages (array of `{from, text, ts}`), opened_at, resolved_at

**Integrity rules:**
- Every Mongo `customer_id`, `order_id`, and `product_id` must exist in Postgres.
- `order.total_amount` must equal the sum of its `order_items`.
- A successful transaction's amount must match its order total.
- Review and ticket dates must come after the related order date.

**Planted patterns** (so the data is worth exploring and the demo has interesting answers):
- a seasonal spike in Nov–Dec
- a small group of customers with repeated failed payments
- one product category with clearly worse ratings
- VIP customers who churned (no orders in the last 6 months)
- a few high-value orders that were refunded

**Migrations and seeding:**
- Postgres schema through Alembic migrations (tables, foreign keys, indexes, check constraints).
- Mongo collections created with `$jsonSchema` validators and indexes on `customer_id`, `order_id`, `product_id`, and `created_at`.
- The seed uses Faker with a **fixed random seed**, so the data is the same on every run. Running it twice is safe: it skips or truncates and reseeds.
- After seeding, print a summary of counts and integrity checks. Exit with a non-zero code if any check fails.

## 3. Query pipeline (backend)

1. **Schema context:** at startup, read the schema from both databases (tables and columns with types, collections with field shapes) and add short descriptions of each field, the cross-database relationships, and a few sample values per categorical field. Cache the result. Serve it at `GET /api/schema`.
2. **Plan (LLM call 1, structured output with a pydantic schema):**
   ```
   {
     "route": "postgres" | "mongo" | "both",
     "reasoning": "<why this database or both>",
     "steps": [
       { "id": "s1", "db": "mongo", "collection": "transactions", "pipeline": [...] },
       { "id": "s2", "db": "postgres", "sql": "SELECT ... WHERE c.id = ANY(:s1_customer_ids)", "depends_on": ["s1"] }
     ],
     "merge": { "strategy": "none" | "join_on_key" | "chain", "key": "customer_id" }
   }
   ```
   - Questions that need both databases run as a **chain** (one step's output IDs become parameters for the next step) or as a **join_on_key** (run both steps, then join the results in Python).
   - Steps pass values through bound parameters only. Never use string interpolation.
3. **Safety checks before anything runs:**
   - SQL: parse with `sqlglot`. Allow only a single `SELECT` or `WITH … SELECT`. Reject DDL, DML, and multiple statements. Add `LIMIT 500` if the query has no limit. Set `statement_timeout` to 5s.
   - Mongo: allow only `aggregate` or `find` on known collections. Reject `$out`, `$merge`, `$where`, `$function`, and `$accumulator`. Set `maxTimeMS` to 5000. Add a final `$limit` if the pipeline has none.
   - Read-only database users act as a second layer of protection.
4. **Run with self-correction:** if a step fails validation or raises a database error, send the error and the failed query back to the LLM to get a fix. Allow at most 2 retries per step. Record every attempt.
5. **Answer (LLM call 2, streamed):** summarize the results for a non-technical reader. Cite concrete numbers. Mention when results were truncated or empty. Never make up values that are not in the rows.
6. **API:**
   - `POST /api/query` with `{question}` returns a **Server-Sent Events** stream with events `plan`, `step_started`, `query`, `attempt_failed`, `step_result`, `answer_token`, `done`, and `error`.
   - `GET /api/schema`, `GET /api/examples` (8–12 curated questions covering single-database, cross-database, and trick questions), `GET /health`.
   - Structured logging with a request ID, plus per-request token usage and latency in the `done` event.

## 4. Frontend (Next.js)

- **Ask bar** with clickable example-question chips from `/api/examples`.
- **Route badge** showing Postgres, Mongo, or Both, with the LLM's reasoning available on expand.
- **Generated queries panel:** each step shows its SQL or pipeline JSON with syntax highlighting, a copy button, its dependency on earlier steps, and each failed attempt with its error and the corrected version (the self-correction should be visible, not hidden).
- **Results:** a sortable table of raw rows for each step and for the merged result, with row count and truncation notice.
- **Answer:** the LLM's streamed explanation, with tokens used and latency shown.
- **Schema explorer** side panel showing both databases and the links between them.
- **History** of past questions in `localStorage`. Clicking one re-runs it.
- Loading, empty, and error states for every panel. Responsive layout and dark mode.

## 5. Tests and evaluation

- `pytest`: SQL validator, Mongo pipeline sanitizer, plan parsing, and chain/merge logic, with OpenAI mocked.
- **Golden-question eval:** `evals/questions.yaml` holds about 15 questions with expected answers computed directly from the seeded data. Include the planted patterns. `make eval` runs them through the live pipeline and reports route accuracy and answer correctness.

## 6. Deliverables

- `README.md`: what the app is, an architecture diagram (Mermaid), one-command setup, example questions, and known limitations.

## 7. Done when

- [ ] `docker compose up --build` on a clean machine brings up all services, seeds the data, and serves the UI at `localhost:3000` with no manual steps besides `.env`.
- [ ] Every table and collection has at least 2,000 records, and all integrity checks pass.
- [ ] Single-database and cross-database questions both return correct answers, and the UI shows the route, queries, retries, rows, and explanation.
- [ ] Write or destructive queries are rejected by the validator and by the read-only users.
- [ ] Tests pass and the golden-question eval runs, with results recorded.
