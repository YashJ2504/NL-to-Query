"""Migrate, seed and verify both databases. Exits non-zero if any integrity check fails.

    python -m seed.run            # migrate + seed if empty + verify
    SEED_FORCE=1 python -m seed.run   # wipe and reseed
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from pymongo import ASCENDING, MongoClient

from app.config import get_settings
from seed.generate import ANCHOR, generate
from seed.mongo_schema import INDEXES, VALIDATORS

MIN_ROWS = 2000
PG_TABLES = ["customers", "products", "orders", "order_items"]
MONGO_COLLECTIONS = ["transactions", "reviews", "support_tickets"]
PG_COLUMNS = {
    "customers": ["id", "name", "email", "city", "country", "signup_date", "segment"],
    "products": ["id", "name", "category", "price", "stock", "launched_at"],
    "orders": ["id", "customer_id", "order_date", "status", "total_amount"],
    "order_items": ["id", "order_id", "product_id", "quantity", "unit_price"],
}


def log(msg: str) -> None:
    print(f"[seed] {msg}", flush=True)


def migrate() -> None:
    cfg = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parent.parent / "migrations"))
    command.upgrade(cfg, "head")


def grant_reader(pg: psycopg.Connection, reader: str) -> None:
    exists = pg.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (reader,)).fetchone()
    if not exists:
        log(f"WARNING: role {reader!r} not found; read-only query path will not work")
        return
    pg.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO "{reader}"')
    pg.execute(f'REVOKE SELECT ON alembic_version FROM "{reader}"')


def setup_mongo(db) -> None:
    existing = set(db.list_collection_names())
    for name, schema in VALIDATORS.items():
        opts = {"validator": {"$jsonSchema": schema}, "validationLevel": "strict"}
        if name in existing:
            db.command("collMod", name, **opts)
        else:
            db.create_collection(name, **opts)
        for keys in INDEXES[name]:
            db[name].create_index([(k, ASCENDING) for k in keys])


def already_seeded(pg, db) -> bool:
    n_customers = pg.execute("SELECT count(*) FROM customers").fetchone()[0]
    n_txn = db.transactions.estimated_document_count()
    return n_customers >= MIN_ROWS and n_txn >= MIN_ROWS


def load(pg: psycopg.Connection, db) -> None:
    t = time.perf_counter()
    ds = generate()
    log(f"generated dataset in {time.perf_counter() - t:.1f}s")

    pg.execute("TRUNCATE order_items, orders, products, customers RESTART IDENTITY CASCADE")
    for table in PG_TABLES:
        cols = PG_COLUMNS[table]
        rows = getattr(ds, table)
        with pg.cursor().copy(f"COPY {table} ({', '.join(cols)}) FROM STDIN") as cp:
            for r in rows:
                cp.write_row([r[c] for c in cols])
        pg.execute(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), (SELECT max(id) FROM {table}))")
        log(f"postgres.{table:<12} {len(rows):>6} rows")

    for name in MONGO_COLLECTIONS:
        docs = getattr(ds, name)
        db[name].delete_many({})
        db[name].insert_many(docs, ordered=False)
        log(f"mongo.{name:<15} {len(docs):>6} docs")


def verify(pg: psycopg.Connection, db) -> list[str]:
    """Return a list of failures (empty = all good)."""
    failures: list[str] = []

    def check(ok: bool, label: str) -> None:
        log(f"  {'PASS' if ok else 'FAIL'}  {label}")
        if not ok:
            failures.append(label)

    log("integrity checks:")
    for table in PG_TABLES:
        n = pg.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        check(n >= MIN_ROWS, f"postgres.{table} has >= {MIN_ROWS} rows ({n})")
    for name in MONGO_COLLECTIONS:
        n = db[name].count_documents({})
        check(n >= MIN_ROWS, f"mongo.{name} has >= {MIN_ROWS} docs ({n})")

    bad_totals = pg.execute(
        """
        SELECT count(*) FROM orders o
        LEFT JOIN (SELECT order_id, sum(quantity * unit_price) AS s FROM order_items GROUP BY order_id) i
          ON i.order_id = o.id
        WHERE abs(o.total_amount - coalesce(i.s, 0)) > 0.01
        """
    ).fetchone()[0]
    check(bad_totals == 0, f"orders.total_amount = sum(order_items) ({bad_totals} mismatches)")

    customer_ids = {r[0] for r in pg.execute("SELECT id FROM customers")}
    product_ids = {r[0] for r in pg.execute("SELECT id FROM products")}
    order_info = {r[0]: (r[1], r[2], float(r[3]))
                  for r in pg.execute("SELECT id, customer_id, order_date, total_amount FROM orders")}

    for name in MONGO_COLLECTIONS:
        cids = set(db[name].distinct("customer_id"))
        check(cids <= customer_ids, f"mongo.{name}.customer_id all exist in postgres.customers "
                                    f"({len(cids - customer_ids)} orphans)")
        oids = {o for o in db[name].distinct("order_id") if o is not None}
        check(oids <= order_info.keys(), f"mongo.{name}.order_id all exist in postgres.orders "
                                         f"({len(oids - order_info.keys())} orphans)")
    pids = set(db.reviews.distinct("product_id"))
    check(pids <= product_ids, f"mongo.reviews.product_id all exist in postgres.products "
                               f"({len(pids - product_ids)} orphans)")

    mismatched_owner = amount_mismatch = 0
    for t in db.transactions.find({}, {"order_id": 1, "customer_id": 1, "amount": 1, "status": 1}):
        cust, _, total = order_info.get(t["order_id"], (None, None, None))
        if cust != t["customer_id"]:
            mismatched_owner += 1
        if t["status"] in ("success", "refunded") and total is not None and abs(t["amount"] - total) > 0.01:
            amount_mismatch += 1
    check(mismatched_owner == 0, f"transaction.customer_id matches its order's customer ({mismatched_owner} bad)")
    check(amount_mismatch == 0, f"successful/refunded transaction amount = order total ({amount_mismatch} bad)")

    early_reviews = sum(
        1 for r in db.reviews.find({}, {"order_id": 1, "created_at": 1})
        if r["created_at"] <= order_info[r["order_id"]][1]
    )
    check(early_reviews == 0, f"every review is written after its order ({early_reviews} bad)")
    early_tickets = sum(
        1 for t in db.support_tickets.find({"order_id": {"$ne": None}}, {"order_id": 1, "opened_at": 1})
        if t["opened_at"] < order_info[t["order_id"]][1]
    )
    check(early_tickets == 0, f"every ticket is opened after its order ({early_tickets} bad)")

    future = pg.execute("SELECT count(*) FROM orders WHERE order_date > %s", (ANCHOR,)).fetchone()[0]
    for name, fields in (("transactions", ["created_at", "refunded_at"]),
                         ("reviews", ["created_at"]),
                         ("support_tickets", ["opened_at", "resolved_at", "messages.ts"])):
        future += db[name].count_documents({"$or": [{f: {"$gt": ANCHOR}} for f in fields]})
    check(future == 0, f"nothing is dated after the dataset's today, {ANCHOR:%Y-%m-%d} ({future} bad)")
    return failures


def main() -> int:
    s = get_settings()
    log("running alembic migrations")
    migrate()
    with psycopg.connect(s.pg_dsn(readonly=False), autocommit=True) as pg, \
            MongoClient(s.mongo_uri(readonly=False), tz_aware=True) as mc:
        db = mc[s.mongo_db]
        grant_reader(pg, s.postgres_ro_user)
        setup_mongo(db)
        if already_seeded(pg, db) and not s.seed_force:
            log("data already present, skipping generation (set SEED_FORCE=1 to reseed)")
        else:
            load(pg, db)
        failures = verify(pg, db)
    if failures:
        log(f"{len(failures)} integrity check(s) FAILED")
        return 1
    log("all integrity checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
