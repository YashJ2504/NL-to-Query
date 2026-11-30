"""Runs validated steps against the read-only connections and shapes the results."""
from __future__ import annotations

import json
import time
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from bson import ObjectId, json_util

from app.models import Step
from app.validators import (QueryRejected, bind_sql_params, substitute_mongo_params,
                            validate_pipeline, validate_sql)


def to_jsonable(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, ObjectId):
        return str(v)
    if isinstance(v, dict):
        return {k: to_jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [to_jsonable(x) for x in v]
    if isinstance(v, bytes):
        return v.hex()
    return v


def _dig(row: dict, path: str) -> Any:
    cur: Any = row
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def resolve_params(step: Step, results: dict[str, dict], cap: int) -> dict[str, list]:
    """Collect distinct values of `field` from earlier steps' rows."""
    values: dict[str, list] = {}
    for name, ref in step.params.items():
        if ref.from_step not in results:
            raise QueryRejected(f"param {name!r} reads from step {ref.from_step!r}, which has no result")
        rows = results[ref.from_step]["rows"]
        if rows and all(_dig(r, ref.field) is None for r in rows):
            cols = results[ref.from_step]["columns"]
            raise QueryRejected(f"param {name!r} reads field {ref.field!r}, but step "
                                f"{ref.from_step} returned columns {cols}")
        if not ref.distinct:  # row-aligned column, Nones kept so parallel arrays stay aligned
            values[name] = [_dig(r, ref.field) for r in rows][:cap]
            continue
        seen, out = set(), []
        for r in rows:
            v = _dig(r, ref.field)
            if v is None:
                continue
            key = json.dumps(v, default=str, sort_keys=True)
            if key not in seen:
                seen.add(key)
                out.append(v)
        values[name] = out[:cap]
    return values


def _dedupe_columns(names: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for n in names:
        if n in seen:
            seen[n] += 1
            out.append(f"{n}_{seen[n]}")
        else:
            seen[n] = 1
            out.append(n)
    return out


def prepare(step: Step) -> dict:
    """Validate a step statically. Returns the executable form; raises QueryRejected."""
    if step.db == "postgres":
        return {"sql": validate_sql(step.sql or "", set(step.params))}
    pipeline = validate_pipeline(step.collection or "", step.pipeline)
    # Parse Extended JSON ({"$date": ...}) into real BSON types.
    return {"collection": step.collection, "pipeline": json_util.loads(json.dumps(pipeline))}


async def run_postgres(pool, sql: str, params: dict[str, list], limit: int,
                       timeout_ms: int) -> dict:
    bound_sql, args = bind_sql_params(sql, params)
    wrapped = f"SELECT * FROM (\n{bound_sql}\n) AS _q LIMIT {limit + 1}"
    t = time.perf_counter()
    async with pool.acquire() as conn:
        async with conn.transaction(readonly=True):
            await conn.execute(f"SET LOCAL statement_timeout = {int(timeout_ms)}")
            records = await conn.fetch(wrapped, *args)
    ms = int((time.perf_counter() - t) * 1000)
    columns = _dedupe_columns(list(records[0].keys())) if records else []
    rows = [dict(zip(columns, (to_jsonable(v) for v in r.values()))) for r in records[:limit]]
    return {"columns": columns, "rows": rows, "row_count": len(rows),
            "truncated": len(records) > limit, "ms": ms}


async def run_mongo(db, collection: str, pipeline: list[dict], params: dict[str, list],
                    limit: int, timeout_ms: int) -> dict:
    final = substitute_mongo_params(pipeline, params) + [{"$limit": limit + 1}]
    t = time.perf_counter()
    cursor = await db[collection].aggregate(final, maxTimeMS=timeout_ms)
    docs = await cursor.to_list(length=limit + 1)
    ms = int((time.perf_counter() - t) * 1000)
    columns: list[str] = []
    for d in docs[:limit]:
        for k in d:
            if k not in columns:
                columns.append(k)
    rows = [to_jsonable(d) for d in docs[:limit]]
    return {"columns": columns, "rows": rows, "row_count": len(rows),
            "truncated": len(docs) > limit, "ms": ms}


def join_on_key(step_results: list[tuple[str, dict]], key: str, how: str = "left") -> dict:
    """Join every step's rows onto the first step's rows by `key` (left or inner)."""
    def norm(v: Any) -> str:
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        return str(v)

    (first_id, first), *rest = step_results
    if first["rows"] and key not in first["columns"]:
        raise QueryRejected(f"join key {key!r} missing from step {first_id} columns {first['columns']}")
    rows = [dict(r) for r in first["rows"]]
    columns = list(first["columns"])
    for sid, res in rest:
        if res["rows"] and key not in res["columns"]:
            raise QueryRejected(f"join key {key!r} missing from step {sid} columns {res['columns']}")
        index: dict[str, list[dict]] = {}
        for r in res["rows"]:
            index.setdefault(norm(r.get(key)), []).append(r)
        rename = {c: (f"{sid}_{c}" if c in columns and c != key else c) for c in res["columns"]}
        for c in res["columns"]:
            if c != key and rename[c] not in columns:
                columns.append(rename[c])
        joined = []
        for r in rows:
            matches = index.get(norm(r.get(key)))
            if not matches:
                if how == "inner":
                    continue
                joined.append({**r, **{rename[c]: None for c in res["columns"] if c != key}})
                continue
            for m in matches:
                joined.append({**r, **{rename[c]: m.get(c) for c in res["columns"] if c != key}})
        rows = joined
    return {"columns": columns, "rows": rows, "row_count": len(rows),
            "truncated": any(res["truncated"] for _, res in step_results)}
