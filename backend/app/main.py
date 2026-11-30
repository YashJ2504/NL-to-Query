from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager

import asyncpg
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from pymongo import AsyncMongoClient

from app.config import get_settings
from app.examples import EXAMPLES
from app.llm import LLM
from app.pipeline import Context, run_question
from app.ratelimit import RateLimiter
from app.schema_context import build_schema, render_for_prompt

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("nlq")


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    pg_pool = await asyncpg.create_pool(s.pg_dsn(readonly=True), min_size=1, max_size=8)
    mongo = AsyncMongoClient(s.mongo_uri(readonly=True), tz_aware=True)
    mongo_db = mongo[s.mongo_db]
    schema = await build_schema(pg_pool, mongo_db)
    app.state.schema = schema
    app.state.ctx = Context(settings=s, llm=LLM(s), pg_pool=pg_pool, mongo_db=mongo_db,
                            schema_text=render_for_prompt(schema))
    app.state.limiter = RateLimiter(per_minute=s.rate_limit_per_minute, per_day=s.daily_question_limit)
    log.info("ready: model=%s, %d tables, %d collections, limits %s/min per IP, %s/day", s.openai_model,
             len(schema["postgres"]["tables"]), len(schema["mongo"]["collections"]),
             s.rate_limit_per_minute or "off", s.daily_question_limit or "off")
    yield
    await pg_pool.close()
    await mongo.close()


app = FastAPI(title="NL to Query", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class QueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)


@app.get("/health")
async def health() -> dict:
    ctx: Context = app.state.ctx
    pg_ok = mongo_ok = False
    try:
        async with ctx.pg_pool.acquire() as conn:
            pg_ok = await conn.fetchval("SELECT 1") == 1
    except Exception:  # noqa: BLE001
        pass
    try:
        mongo_ok = (await ctx.mongo_db.command("ping")).get("ok") == 1
    except Exception:  # noqa: BLE001
        pass
    return {"status": "ok" if pg_ok and mongo_ok else "degraded", "postgres": pg_ok,
            "mongo": mongo_ok, "model": ctx.settings.openai_model}


@app.get("/api/schema")
async def schema() -> dict:
    return app.state.schema


@app.get("/api/examples")
async def examples() -> dict:
    return {"examples": EXAMPLES}


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def client_ip(request: Request, trust_forwarded_for: bool) -> str:
    if trust_forwarded_for:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@app.post("/api/query")
async def query(req: QueryRequest, request: Request) -> StreamingResponse:
    ctx: Context = app.state.ctx
    if not ctx.settings.openai_api_key or ctx.settings.openai_api_key.startswith("sk-..."):
        raise HTTPException(503, "OPENAI_API_KEY is not set on the backend")

    ip = client_ip(request, ctx.settings.trust_forwarded_for)
    decision = app.state.limiter.check(ip)
    if not decision.allowed:
        log.warning(json.dumps({"rate_limited": ip, "retry_after": decision.retry_after}))
        raise HTTPException(429, decision.reason, headers={"Retry-After": str(decision.retry_after)})

    async def stream():
        try:
            async for event, data in run_question(ctx, req.question.strip()):
                yield _sse(event, data)
        except Exception as e:  # noqa: BLE001 - never leave the client hanging
            log.exception("unhandled error")
            yield _sse("error", {"message": f"Unexpected error: {e}", "request_id": ""})

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
