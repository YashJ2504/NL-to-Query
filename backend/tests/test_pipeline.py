"""End-to-end pipeline behaviour with a scripted fake LLM and fake databases."""
import pytest

from app import pipeline as pl
from app.config import Settings
from app.models import Plan, Step

pytestmark = pytest.mark.asyncio


class FakeLLM:
    def __init__(self, plan: dict, fixes: list[dict] | None = None):
        self._plan, self._fixes, self.fix_calls = plan, list(fixes or []), []

    async def plan(self, question, schema_text, usage):
        usage.calls += 1
        return Plan.model_validate(self._plan)

    async def fix_step(self, question, schema_text, plan, step, error, usage):
        usage.calls += 1
        self.fix_calls.append(error)
        return Step.model_validate(self._fixes.pop(0))

    async def stream_answer(self, question, plan, result, usage):
        usage.calls += 1
        for tok in ["Found ", str(result["row_count"]), " rows."]:
            yield tok


def make_ctx(llm, monkeypatch, db_results: dict):
    calls = []

    async def fake_execute(ctx, step, params, limit):
        calls.append((step.id, step.sql or step.pipeline, params))
        outcome = db_results[step.id]
        if callable(outcome):
            return outcome(step, params)
        return outcome

    monkeypatch.setattr(pl, "_execute", fake_execute)
    return pl.Context(settings=Settings(openai_api_key="test"), llm=llm, pg_pool=None,
                      mongo_db=None, schema_text="schema"), calls


async def collect(ctx, q="q"):
    return [e async for e in pl.run_question(ctx, q)]


def rows(cols, data):
    return {"columns": cols, "rows": [dict(zip(cols, d)) for d in data], "row_count": len(data),
            "truncated": False, "ms": 1}


async def test_cross_db_chain_and_join(monkeypatch):
    plan = {
        "route": "both", "reasoning": "payments in mongo, names in postgres",
        "steps": [
            {"id": "s1", "db": "mongo", "collection": "transactions",
             "pipeline": [{"$match": {"status": "failed"}},
                          {"$group": {"_id": "$customer_id", "failed": {"$sum": 1}}},
                          {"$project": {"customer_id": "$_id", "failed": 1, "_id": 0}}]},
            {"id": "s2", "db": "postgres",
             "sql": "SELECT id AS customer_id, name FROM customers WHERE id = ANY(:ids)",
             "params": {"ids": {"from_step": "s1", "field": "customer_id"}}},
        ],
        "merge": {"strategy": "join_on_key", "key": "customer_id"},
    }
    ctx, calls = make_ctx(FakeLLM(plan), monkeypatch, {
        "s1": rows(["customer_id", "failed"], [[1, 7], [2, 3]]),
        "s2": lambda step, params: rows(["customer_id", "name"], [[i, f"C{i}"] for i in params["ids"]]),
    })
    events = await collect(ctx)
    names = [e for e, _ in events]
    assert names[0] == "plan" and names[-1] == "done"
    assert calls[1][2] == {"ids": [1, 2]}  # s1's ids were passed into s2
    result = next(d for e, d in events if e == "result")
    assert result["source"] == "merged"
    assert result["rows"][0] == {"customer_id": 1, "failed": 7, "name": "C1"}
    answer = "".join(d["text"] for e, d in events if e == "answer_token")
    assert answer == "Found 2 rows."


async def test_self_correction_after_validation_failure(monkeypatch):
    plan = {"route": "postgres", "steps": [{"id": "s1", "db": "postgres", "sql": "DELETE FROM orders"}]}
    fix = {"id": "s1", "db": "postgres", "sql": "SELECT count(*) AS n FROM orders"}
    llm = FakeLLM(plan, fixes=[fix])
    ctx, _ = make_ctx(llm, monkeypatch, {"s1": rows(["n"], [[42]])})
    events = await collect(ctx)
    failed = [d for e, d in events if e == "attempt_failed"]
    queries = [d for e, d in events if e == "query"]
    assert failed[0]["stage"] == "validation" and "SELECT" in failed[0]["error"]
    assert [q["attempt"] for q in queries] == [2] and queries[0]["sql"].startswith("SELECT count")
    assert events[-1][0] == "done" and events[-1][1]["llm_calls"] == 3


async def test_execution_error_retries_then_gives_up(monkeypatch):
    plan = {"route": "postgres", "steps": [{"id": "s1", "db": "postgres", "sql": "SELECT nope FROM orders"}]}
    same = {"id": "s1", "db": "postgres", "sql": "SELECT nope FROM orders"}

    def boom(step, params):
        raise RuntimeError('column "nope" does not exist')

    ctx, _ = make_ctx(FakeLLM(plan, fixes=[same, same]), monkeypatch, {"s1": boom})
    events = await collect(ctx)
    failed = [d for e, d in events if e == "attempt_failed"]
    assert [f["attempt"] for f in failed] == [1, 2, 3]
    assert all(f["stage"] == "execution" for f in failed)
    assert events[-1][0] == "error"


async def test_refusal_short_circuits(monkeypatch):
    plan = {"route": "none", "refusal": "I can only read data, not delete it."}
    ctx, calls = make_ctx(FakeLLM(plan), monkeypatch, {})
    events = await collect(ctx)
    assert [e for e, _ in events] == ["plan", "done"]
    assert events[0][1]["refusal"].startswith("I can only read")
    assert calls == []


async def test_feeding_step_display_cap_is_not_reported_as_truncation(monkeypatch):
    plan = {"route": "both", "steps": [
        {"id": "s1", "db": "mongo", "collection": "reviews", "pipeline": []},
        {"id": "s2", "db": "postgres", "sql": "SELECT 1 AS n WHERE 1 = ANY(:ids)",
         "params": {"ids": {"from_step": "s1", "field": "customer_id", "distinct": False}}}],
        "merge": {"strategy": "chain"}}
    big = rows(["customer_id"], [[i] for i in range(1074)])
    ctx, calls = make_ctx(FakeLLM(plan), monkeypatch, {"s1": big, "s2": rows(["n"], [[1]])})
    events = await collect(ctx)
    s1 = next(d for e, d in events if e == "step_result" and d["step_id"] == "s1")
    assert len(s1["rows"]) == 500 and s1["row_count"] == 1074 and s1["truncated"] is False
    assert len(calls[1][2]["ids"]) == 1074  # the next step still got every row
