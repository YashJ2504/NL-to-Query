"""Runs real queries against the seeded databases (read-only users). Skips if they aren't up.

    docker compose up -d postgres mongo seed && pytest tests/test_integration.py
"""
import asyncpg
import pytest
import pytest_asyncio
from pymongo import AsyncMongoClient

from app import pipeline as pl
from app.config import get_settings
from tests.test_pipeline import FakeLLM

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def ctx_factory():
    s = get_settings()
    try:
        pg = await asyncpg.create_pool(s.pg_dsn(readonly=True), min_size=1, max_size=2, timeout=3)
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"postgres not reachable: {e}")
    mongo = AsyncMongoClient(s.mongo_uri(readonly=True), tz_aware=True, serverSelectionTimeoutMS=3000)
    try:
        await mongo.admin.command("ping")
    except Exception as e:  # noqa: BLE001
        await pg.close()
        pytest.skip(f"mongo not reachable: {e}")

    def make(plan: dict, fixes=None):
        return pl.Context(settings=s, llm=FakeLLM(plan, fixes), pg_pool=pg,
                          mongo_db=mongo[s.mongo_db], schema_text="")
    yield make
    await pg.close()
    await mongo.close()


async def run(ctx):
    return [e async for e in pl.run_question(ctx, "q")]


async def test_cross_db_failed_payers_real(ctx_factory):
    plan = {
        "route": "both",
        "steps": [
            {"id": "s1", "db": "mongo", "collection": "transactions", "purpose": "failed attempts per customer",
             "pipeline": [
                 {"$match": {"status": "failed", "created_at": {"$gte": {"$date": "2024-12-01T00:00:00Z"}}}},
                 {"$group": {"_id": "$customer_id", "failed": {"$sum": 1}}},
                 {"$sort": {"failed": -1, "_id": 1}}, {"$limit": 5},
                 {"$project": {"_id": 0, "customer_id": "$_id", "failed": 1}}]},
            {"id": "s2", "db": "postgres", "purpose": "names",
             "sql": "SELECT id AS customer_id, name, country FROM customers WHERE id = ANY(:ids)",
             "params": {"ids": {"from_step": "s1", "field": "customer_id"}}},
        ],
        "merge": {"strategy": "join_on_key", "key": "customer_id"},
    }
    events = await run(ctx_factory(plan))
    assert events[-1][0] == "done", events[-1]
    result = next(d for e, d in events if e == "result")
    assert result["row_count"] == 5 and result["source"] == "merged"
    assert all(r["name"] and r["failed"] >= 3 for r in result["rows"])


async def test_execution_error_is_fed_back_and_fixed(ctx_factory):
    plan = {"route": "postgres",
            "steps": [{"id": "s1", "db": "postgres", "sql": "SELECT segmnt, count(*) FROM customers GROUP BY 1"}]}
    fix = {"id": "s1", "db": "postgres", "sql": "SELECT segment, count(*) AS n FROM customers GROUP BY 1"}
    ctx = ctx_factory(plan, [fix])
    events = await run(ctx)
    failed = [d for e, d in events if e == "attempt_failed"]
    assert failed and failed[0]["stage"] == "execution" and "segmnt" in failed[0]["error"]
    result = next(d for e, d in events if e == "result")
    assert sum(r["n"] for r in result["rows"]) == 2000


async def test_subquery_wrapper_blocks_writes_even_if_validator_is_bypassed(ctx_factory, monkeypatch):
    # Simulate a validator bug. Every query runs as SELECT * FROM (<sql>) _q, so a DELETE
    # becomes a syntax error before the database role is even consulted.
    from app import executor
    monkeypatch.setattr(executor, "validate_sql", lambda sql, params=None: sql)
    step = {"id": "s1", "db": "postgres", "sql": "DELETE FROM orders WHERE id = 1 RETURNING id"}
    events = await run(ctx_factory({"route": "postgres", "steps": [step]}, fixes=[step, step]))
    errors = [d["error"] for e, d in events if e == "attempt_failed"]
    assert len(errors) == 3 and all("syntax error" in e for e in errors)
    assert events[-1][0] == "error"


async def test_reader_role_is_read_only(ctx_factory):
    # Last line of defence: the role itself refuses writes, even outside our wrapper.
    ctx = ctx_factory({"route": "none", "refusal": "x"})
    async with ctx.pg_pool.acquire() as conn:
        with pytest.raises(asyncpg.exceptions.ReadOnlySQLTransactionError):
            await conn.execute("DELETE FROM orders WHERE id = 1")
    with pytest.raises(Exception, match="(?i)unauthorized|not authorized"):
        await ctx.mongo_db.reviews.delete_one({})


async def test_group_mongo_facts_by_postgres_attribute_via_unnest(ctx_factory):
    """Pattern C: per-product sums/counts from Mongo, regrouped by category in Postgres."""
    plan = {
        "route": "both",
        "steps": [
            {"id": "s1", "db": "mongo", "collection": "reviews", "pipeline": [
                {"$group": {"_id": "$product_id", "rating_sum": {"$sum": "$rating"}, "n": {"$sum": 1}}},
                {"$project": {"_id": 0, "product_id": "$_id", "rating_sum": 1, "n": 1}}]},
            {"id": "s2", "db": "postgres",
             "sql": "SELECT p.category, ROUND((SUM(m.rating_sum) / SUM(m.n))::numeric, 2) AS avg_rating, "
                    "SUM(m.n) AS reviews "
                    "FROM unnest(:pid::int[], :rsum::float8[], :cnt::int[]) AS m(product_id, rating_sum, n) "
                    "JOIN products p ON p.id = m.product_id GROUP BY 1 ORDER BY avg_rating",
             "params": {"pid": {"from_step": "s1", "field": "product_id", "distinct": False},
                        "rsum": {"from_step": "s1", "field": "rating_sum", "distinct": False},
                        "cnt": {"from_step": "s1", "field": "n", "distinct": False}}},
        ],
        "merge": {"strategy": "chain"},
    }
    events = await run(ctx_factory(plan))
    assert events[-1][0] == "done", events[-1]
    rows = next(d for e, d in events if e == "result")["rows"]
    assert rows[0]["category"] == "Home & Kitchen" and rows[0]["avg_rating"] < 3
    assert sum(r["reviews"] for r in rows) == 2500  # every review counted exactly once
