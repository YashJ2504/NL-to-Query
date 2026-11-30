"""Builds the schema description the LLM plans against (and /api/schema serves).

Live introspection gives names, types, counts and real sample values; a hand-written
layer adds meaning the database can't express (units, enums, cross-database links).
"""
from __future__ import annotations

from collections import OrderedDict
from datetime import datetime
from typing import Any

TABLE_DOCS = {
    "customers": "People with an account. One row per customer.",
    "products": "Product catalogue.",
    "orders": "One row per checkout. total_amount (USD) equals the sum of its order_items.",
    "order_items": "Line items of each order.",
}
COLLECTION_DOCS = {
    "transactions": "One document per payment ATTEMPT. An order can have several failed attempts "
                    "before one succeeds; amount is in USD and equals the order total.",
    "reviews": "Product reviews written after delivery.",
    "support_tickets": "Customer support conversations.",
}
FIELD_DOCS = {
    "customers.segment": "regular | vip | wholesale",
    "customers.signup_date": "date the account was created",
    "products.price": "current list price, USD",
    "products.stock": "units currently in stock",
    "products.launched_at": "date the product went on sale",
    "orders.status": "pending | shipped | delivered | cancelled | returned",
    "orders.order_date": "timestamp with time zone (UTC)",
    "orders.total_amount": "USD, = sum(order_items.quantity * unit_price)",
    "order_items.unit_price": "USD price actually paid per unit (may include a discount)",
    "transactions._id": "string id like TXN-000123",
    "transactions.order_id": "-> postgres orders.id",
    "transactions.customer_id": "-> postgres customers.id",
    "transactions.status": "success | failed | refunded | pending (final state of THIS attempt)",
    "transactions.method": "card | upi | wallet | cod",
    "transactions.attempt_no": "1 for the first attempt on an order, 2 for the retry, ...",
    "transactions.gateway_response.code": "'approved' or a decline code such as insufficient_funds",
    "transactions.risk.score": "fraud risk 0-100, higher is riskier",
    "transactions.risk.flags": "array of strings, e.g. velocity, vpn",
    "transactions.refunded_at": "only present when status = refunded",
    "reviews._id": "string id like REV-000123",
    "reviews.product_id": "-> postgres products.id",
    "reviews.customer_id": "-> postgres customers.id",
    "reviews.order_id": "-> postgres orders.id",
    "reviews.rating": "integer 1-5",
    "reviews.tags": "array of short strings",
    "support_tickets._id": "string id like TKT-000123",
    "support_tickets.customer_id": "-> postgres customers.id",
    "support_tickets.order_id": "-> postgres orders.id, null for account issues",
    "support_tickets.category": "delivery | refund | payment | product | account",
    "support_tickets.messages": "array of {from: customer|agent, text, ts}",
    "support_tickets.resolved_at": "null until resolved/closed",
    "support_tickets.csat": "satisfaction 1-5, only on resolved/closed tickets, else null",
}
RELATIONSHIPS = [
    {"from": "postgres.orders.customer_id", "to": "postgres.customers.id"},
    {"from": "postgres.order_items.order_id", "to": "postgres.orders.id"},
    {"from": "postgres.order_items.product_id", "to": "postgres.products.id"},
    {"from": "mongo.transactions.order_id", "to": "postgres.orders.id"},
    {"from": "mongo.transactions.customer_id", "to": "postgres.customers.id"},
    {"from": "mongo.reviews.product_id", "to": "postgres.products.id"},
    {"from": "mongo.reviews.customer_id", "to": "postgres.customers.id"},
    {"from": "mongo.reviews.order_id", "to": "postgres.orders.id"},
    {"from": "mongo.support_tickets.customer_id", "to": "postgres.customers.id"},
    {"from": "mongo.support_tickets.order_id", "to": "postgres.orders.id"},
]
PG_SAMPLE_COLUMNS = {"customers": ["country", "segment"], "products": ["category"],
                     "orders": ["status"]}
MONGO_SAMPLE_FIELDS = {
    "transactions": ["status", "method", "gateway_response.code", "gateway_response.gateway"],
    "reviews": ["tags"],
    "support_tickets": ["category", "channel", "priority", "status"],
}


def _bson_type(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "double"
    if isinstance(v, datetime):
        return "date"
    if isinstance(v, list):
        return "array"
    if isinstance(v, dict):
        return "object"
    return "string"


def _flatten(doc: dict, prefix: str, out: "OrderedDict[str, set[str]]") -> None:
    for k, v in doc.items():
        path = f"{prefix}{k}"
        out.setdefault(path, set()).add(_bson_type(v))
        if isinstance(v, dict):
            _flatten(v, f"{path}.", out)
        elif isinstance(v, list) and v and isinstance(v[0], dict):
            _flatten(v[0], f"{path}.", out)  # Mongo dot paths reach into arrays


async def build_schema(pg_pool, mongo_db) -> dict:
    tables = []
    async with pg_pool.acquire() as conn:
        cols = await conn.fetch(
            """
            SELECT table_name, column_name, data_type
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = ANY($1::text[])
            ORDER BY table_name, ordinal_position
            """,
            list(TABLE_DOCS),
        )
        for t in TABLE_DOCS:
            row_count = await conn.fetchval(f"SELECT count(*) FROM {t}")
            samples = {}
            for c in PG_SAMPLE_COLUMNS.get(t, []):
                vals = await conn.fetch(f"SELECT DISTINCT {c} FROM {t} ORDER BY 1 LIMIT 12")
                samples[c] = [v[0] for v in vals]
            tables.append({
                "name": t,
                "description": TABLE_DOCS[t],
                "row_count": row_count,
                "columns": [
                    {"name": r["column_name"], "type": r["data_type"],
                     "description": FIELD_DOCS.get(f"{t}.{r['column_name']}", ""),
                     **({"sample_values": samples[r["column_name"]]} if r["column_name"] in samples else {})}
                    for r in cols if r["table_name"] == t
                ],
            })

    collections = []
    for name in COLLECTION_DOCS:
        coll = mongo_db[name]
        fields: OrderedDict[str, set[str]] = OrderedDict()
        async for doc in coll.find({}, limit=50):
            _flatten(doc, "", fields)
        samples = {}
        for f in MONGO_SAMPLE_FIELDS.get(name, []):
            samples[f] = sorted(str(v) for v in await coll.distinct(f))[:15]
        collections.append({
            "name": name,
            "description": COLLECTION_DOCS[name],
            "doc_count": await coll.estimated_document_count(),
            "fields": [
                {"name": path, "type": " | ".join(sorted(types)),
                 "description": FIELD_DOCS.get(f"{name}.{path}", ""),
                 **({"sample_values": samples[path]} if path in samples else {})}
                for path, types in fields.items()
            ],
        })

    return {"postgres": {"tables": tables}, "mongo": {"collections": collections},
            "relationships": RELATIONSHIPS}


def render_for_prompt(schema: dict) -> str:
    """Compact text version of the schema for the LLM."""
    lines = ["## PostgreSQL (database: store, schema: public)"]
    for t in schema["postgres"]["tables"]:
        lines.append(f"\nTABLE {t['name']} ({t['row_count']} rows) - {t['description']}")
        for c in t["columns"]:
            extra = f" -- {c['description']}" if c["description"] else ""
            if c.get("sample_values"):
                extra += f" [values: {', '.join(map(str, c['sample_values']))}]"
            lines.append(f"  {c['name']} {c['type']}{extra}")
    lines.append("\n## MongoDB (database: store)")
    for col in schema["mongo"]["collections"]:
        lines.append(f"\nCOLLECTION {col['name']} (~{col['doc_count']} docs) - {col['description']}")
        for f in col["fields"]:
            extra = f" -- {f['description']}" if f["description"] else ""
            if f.get("sample_values"):
                extra += f" [values: {', '.join(f['sample_values'])}]"
            lines.append(f"  {f['name']}: {f['type']}{extra}")
    lines.append("\n## Links between the databases (same integer ids on both sides)")
    for r in schema["relationships"]:
        if r["from"].startswith("mongo"):
            lines.append(f"  {r['from']} -> {r['to']}")
    return "\n".join(lines)
