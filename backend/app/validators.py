"""Static safety checks for LLM-generated queries.

These run *before* execution. They are the first line of defence; the second is that the
query path only ever connects as a read-only database user with a statement timeout.
"""
from __future__ import annotations

import re
from typing import Any

import sqlglot
from sqlglot import exp

from app.models import MONGO_COLLECTIONS

PG_TABLES = {"customers", "products", "orders", "order_items"}

FORBIDDEN_SQL_NODES = (
    exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command,
    exp.Merge, exp.TruncateTable, exp.Grant, exp.Into, exp.Copy, exp.Set, exp.Transaction,
    exp.Commit, exp.Rollback, exp.Lock,
)
FORBIDDEN_FUNCTIONS = {
    "pg_sleep", "pg_read_file", "pg_read_binary_file", "pg_ls_dir", "pg_stat_file",
    "lo_import", "lo_export", "dblink", "dblink_exec", "set_config", "pg_terminate_backend",
    "pg_cancel_backend", "pg_reload_conf", "query_to_xml", "current_setting",
}

# Matches :name placeholders but not ::casts or times like '10:30'.
PARAM_RE = re.compile(r"(?<![:\w]):([A-Za-z_]\w*)")


class QueryRejected(ValueError):
    """Raised when a generated query fails a safety check."""


def validate_sql(sql: str, allowed_params: set[str] | None = None) -> str:
    """Return the cleaned SQL or raise QueryRejected."""
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        raise QueryRejected("empty SQL")
    try:
        statements = [s for s in sqlglot.parse(cleaned, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise QueryRejected(f"SQL does not parse: {str(e).splitlines()[0]}") from e
    if len(statements) != 1:
        raise QueryRejected("exactly one statement is allowed")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise QueryRejected(f"only SELECT queries are allowed (got {type(tree).__name__.upper()})")

    for node in tree.walk():
        if isinstance(node, FORBIDDEN_SQL_NODES):
            raise QueryRejected(f"{type(node).__name__.upper()} is not allowed in a read-only query")
        if isinstance(node, (exp.Anonymous, exp.Func)):
            name = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
            if name in FORBIDDEN_FUNCTIONS:
                raise QueryRejected(f"function {name}() is not allowed")
        if isinstance(node, exp.Select) and node.args.get("locks"):
            raise QueryRejected("SELECT ... FOR UPDATE/SHARE is not allowed")

    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        name = table.name.lower()
        if not name:
            continue  # e.g. table-valued function such as generate_series
        if table.db and table.db.lower() != "public":
            raise QueryRejected(f"schema {table.db!r} is not allowed; use the public tables only")
        if name not in PG_TABLES and name not in cte_names:
            raise QueryRejected(f"unknown table {name!r}; allowed: {', '.join(sorted(PG_TABLES))}")

    used = set(PARAM_RE.findall(cleaned))
    unknown = used - (allowed_params or set())
    if unknown:
        raise QueryRejected(f"SQL uses parameter(s) {sorted(unknown)} that the step does not define")
    return cleaned


def bind_sql_params(sql: str, values: dict[str, Any]) -> tuple[str, list[Any]]:
    """Turn :name placeholders into asyncpg's $1, $2 ... and return ordered arguments."""
    order: list[str] = []

    def repl(m: re.Match) -> str:
        name = m.group(1)
        if name not in order:
            order.append(name)
        return f"${order.index(name) + 1}"

    return PARAM_RE.sub(repl, sql), [values[n] for n in order]


ALLOWED_STAGES = {
    "$match", "$group", "$project", "$sort", "$limit", "$skip", "$unwind", "$lookup",
    "$addFields", "$set", "$unset", "$count", "$facet", "$bucket", "$bucketAuto",
    "$sortByCount", "$replaceRoot", "$replaceWith", "$sample", "$unionWith", "$graphLookup",
    "$densify", "$fill", "$setWindowFields",
}
FORBIDDEN_OPERATORS = {"$out", "$merge", "$where", "$function", "$accumulator"}


def _scan(value: Any, path: str) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            if k in FORBIDDEN_OPERATORS:
                raise QueryRejected(f"operator {k} is not allowed (at {path})")
            _scan(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _scan(v, f"{path}[{i}]")


def _check_stages(pipeline: Any, where: str) -> None:
    if not isinstance(pipeline, list):
        raise QueryRejected(f"{where}: pipeline must be a list of stages")
    for i, stage in enumerate(pipeline):
        if not isinstance(stage, dict) or len(stage) != 1:
            raise QueryRejected(f"{where}[{i}]: each stage must be an object with exactly one operator")
        (op, body), = stage.items()
        if op not in ALLOWED_STAGES:
            raise QueryRejected(f"{where}[{i}]: stage {op} is not allowed")
        if op in ("$lookup", "$graphLookup", "$unionWith"):
            target = body if isinstance(body, str) else (body or {}).get("from") or (body or {}).get("coll")
            if target not in MONGO_COLLECTIONS:
                raise QueryRejected(
                    f"{where}[{i}]: {op} can only use Mongo collections "
                    f"({', '.join(MONGO_COLLECTIONS)}); Postgres tables need a separate step")
            if isinstance(body, dict) and "pipeline" in body:
                _check_stages(body["pipeline"], f"{where}[{i}].{op}.pipeline")
        if op == "$facet":
            for name, sub in (body or {}).items():
                _check_stages(sub, f"{where}[{i}].$facet.{name}")


def validate_pipeline(collection: str, pipeline: Any) -> list[dict]:
    if collection not in MONGO_COLLECTIONS:
        raise QueryRejected(f"unknown collection {collection!r}")
    _scan(pipeline, "pipeline")
    _check_stages(pipeline, "pipeline")
    return pipeline


def substitute_mongo_params(value: Any, values: dict[str, list]) -> Any:
    """Replace "{{name}}" string values with the list produced by an earlier step."""
    if isinstance(value, str):
        m = re.fullmatch(r"\{\{\s*(\w+)\s*\}\}", value)
        if m:
            if m.group(1) not in values:
                raise QueryRejected(f"pipeline uses parameter {{{{{m.group(1)}}}}} the step does not define")
            return values[m.group(1)]
        return value
    if isinstance(value, dict):
        return {k: substitute_mongo_params(v, values) for k, v in value.items()}
    if isinstance(value, list):
        return [substitute_mongo_params(v, values) for v in value]
    return value
