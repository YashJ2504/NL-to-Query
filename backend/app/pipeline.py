"""Question -> plan -> validated, self-correcting execution -> streamed answer.

`run_question` is an async generator of (event_name, payload) pairs. The HTTP layer turns them
into Server-Sent Events; the eval harness consumes them directly.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any, AsyncIterator

from app.config import Settings
from app.executor import join_on_key, prepare, resolve_params, run_mongo, run_postgres
from app.llm import LLM, Usage
from app.models import Plan, Step
from app.validators import QueryRejected

log = logging.getLogger("nlq")

Event = tuple[str, dict]


@dataclass
class Context:
    settings: Settings
    llm: LLM
    pg_pool: Any
    mongo_db: Any
    schema_text: str


def _step_payload(step: Step) -> dict:
    return step.model_dump(mode="json")


def _preview(values: dict[str, list]) -> dict:
    return {k: (v[:20] + [f"... {len(v) - 20} more"] if len(v) > 20 else v) for k, v in values.items()}


async def _execute(ctx: Context, step: Step, params: dict, limit: int) -> dict:
    s = ctx.settings
    prepared = prepare(step)
    if step.db == "postgres":
        return await run_postgres(ctx.pg_pool, prepared["sql"], params, limit, s.statement_timeout_ms)
    return await run_mongo(ctx.mongo_db, prepared["collection"], prepared["pipeline"], params,
                           limit, s.statement_timeout_ms)


async def run_question(ctx: Context, question: str) -> AsyncIterator[Event]:
    s = ctx.settings
    request_id = uuid.uuid4().hex[:12]
    started = time.perf_counter()
    usage = Usage()

    def finish_log(outcome: str, **extra) -> None:
        log.info(json.dumps({"request_id": request_id, "outcome": outcome, "question": question,
                             "latency_ms": int((time.perf_counter() - started) * 1000),
                             "llm_calls": usage.calls, **usage.as_dict(), **extra}))

    try:
        plan = await ctx.llm.plan(question, ctx.schema_text, usage)
    except Exception as e:  # noqa: BLE001 - surface any planning failure (PlanError, API errors)
        finish_log("plan_error", error=str(e))
        yield "error", {"message": f"Couldn't plan a query: {e}", "request_id": request_id}
        return

    yield "plan", {"route": plan.route, "reasoning": plan.reasoning,
                   "steps": [_step_payload(st) for st in plan.steps],
                   "merge": plan.merge.model_dump(), "refusal": plan.refusal}

    if plan.route == "none":
        yield "done", {"request_id": request_id, "usage": usage.as_dict(), "llm_calls": usage.calls,
                       "latency_ms": int((time.perf_counter() - started) * 1000)}
        finish_log("refused")
        return

    feeds_later = {ref.from_step for st in plan.steps for ref in st.params.values()}
    results: dict[str, dict] = {}
    for idx, step in enumerate(plan.steps):
        yield "step_started", {"step_id": step.id}
        limit = s.max_chain_values if step.id in feeds_later else s.row_limit
        result = None
        for attempt in range(1, s.max_attempts + 1):
            stage = "validation"
            try:
                params = resolve_params(step, results, s.max_chain_values)
                prepare(step)  # validate before announcing the query
                yield "query", {"step_id": step.id, "attempt": attempt, "db": step.db,
                                "sql": step.sql, "collection": step.collection,
                                "pipeline": step.pipeline, "params": _preview(params)}
                stage = "execution"
                result = await _execute(ctx, step, params, limit)
                break
            except Exception as e:  # noqa: BLE001 - every failure is fed back to the model
                err = str(e).strip().splitlines()[0][:500] if str(e).strip() else type(e).__name__
                if not isinstance(e, QueryRejected) and stage == "validation":
                    stage = "execution"
                yield "attempt_failed", {"step_id": step.id, "attempt": attempt,
                                         "error": err, "stage": stage}
                if attempt == s.max_attempts:
                    break
                try:
                    step = await ctx.llm.fix_step(question, ctx.schema_text, plan, step, err, usage)
                    plan.steps[idx] = step
                except Exception as fix_err:  # noqa: BLE001
                    yield "attempt_failed", {"step_id": step.id, "attempt": attempt,
                                             "error": f"could not get a fix: {fix_err}",
                                             "stage": "validation"}
                    break
        if result is None:
            finish_log("step_failed", step=step.id)
            yield "error", {"message": f"Step {step.id} failed after {s.max_attempts} attempts.",
                            "request_id": request_id}
            return
        results[step.id] = result
        # Steps that feed later steps can return up to 5,000 rows. Only the first 500 are sent to the
        # browser, but row_count stays the real total and `truncated` only means the QUERY hit its
        # limit. (Bug found in the UI: a complete 1,074-row step was labelled "truncated".)
        yield "step_result", {"step_id": step.id, **result, "rows": result["rows"][: s.row_limit]}

    if plan.merge.strategy == "join_on_key" and len(plan.steps) > 1:
        try:
            final = join_on_key([(st.id, results[st.id]) for st in plan.steps], plan.merge.key or "",
                                plan.merge.join)
            source = "merged"
        except QueryRejected as e:
            # Fall back to the last step rather than failing the whole request.
            log.warning("join failed for %s: %s", request_id, e)
            final, source = results[plan.steps[-1].id], plan.steps[-1].id
    else:
        final, source = results[plan.steps[-1].id], plan.steps[-1].id

    rows = final["rows"][: s.row_limit]
    yield "result", {"columns": final["columns"], "rows": rows, "row_count": len(final["rows"]),
                     "truncated": final["truncated"] or len(final["rows"]) > s.row_limit,
                     "source": source}

    answer_input = {"columns": final["columns"], "sample": rows[: s.answer_row_sample],
                    "row_count": len(final["rows"]), "truncated": final["truncated"]}
    try:
        async for token in ctx.llm.stream_answer(question, plan, answer_input, usage):
            yield "answer_token", {"text": token}
    except Exception as e:  # noqa: BLE001
        finish_log("answer_error", error=str(e))
        yield "error", {"message": f"Got the data but couldn't write the answer: {e}",
                        "request_id": request_id}
        return

    latency = int((time.perf_counter() - started) * 1000)
    finish_log("ok", route=plan.route, steps=len(plan.steps))
    yield "done", {"request_id": request_id, "latency_ms": latency, "usage": usage.as_dict(),
                   "llm_calls": usage.calls}
