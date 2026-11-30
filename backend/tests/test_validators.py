import pytest

from app.validators import (QueryRejected, bind_sql_params, substitute_mongo_params,
                            validate_pipeline, validate_sql)


@pytest.mark.parametrize("sql", [
    "SELECT id, name FROM customers WHERE segment = 'vip'",
    "WITH t AS (SELECT customer_id, count(*) n FROM orders GROUP BY 1) SELECT * FROM t ORDER BY n DESC",
    "SELECT p.category, ROUND(SUM(oi.quantity * oi.unit_price)::numeric, 2) FROM order_items oi "
    "JOIN products p ON p.id = oi.product_id GROUP BY 1;",
    "SELECT id FROM customers UNION SELECT customer_id FROM orders",
    "SELECT date_trunc('month', order_date) m, count(*) FROM orders GROUP BY 1",
    "SELECT * FROM generate_series(1, 3)",
])
def test_accepts_read_only_selects(sql):
    assert validate_sql(sql)


@pytest.mark.parametrize("sql,reason", [
    ("DELETE FROM orders WHERE status = 'cancelled'", "only SELECT"),
    ("UPDATE customers SET segment = 'vip'", "only SELECT"),
    ("DROP TABLE customers", "only SELECT"),
    ("SELECT 1; DROP TABLE customers", "exactly one statement"),
    ("SELECT * INTO backup FROM customers", "INTO"),
    ("SELECT pg_sleep(10)", "pg_sleep"),
    ("SELECT * FROM pg_catalog.pg_user", "schema"),
    ("SELECT * FROM information_schema.tables", "schema"),
    ("SELECT * FROM secrets", "unknown table"),
    ("SELECT * FROM customers FOR UPDATE", "not allowed"),
    ("SELECT * FROM customers WHERE id = ANY(:ids)", "parameter"),
    ("WITH d AS (DELETE FROM orders RETURNING *) SELECT * FROM d", "DELETE"),
])
def test_rejects_unsafe_sql(sql, reason):
    with pytest.raises(QueryRejected, match=reason):
        validate_sql(sql)


def test_declared_params_are_allowed_and_bound_positionally():
    sql = validate_sql("SELECT * FROM customers WHERE id = ANY(:ids) AND id <> ALL(:skip) "
                       "AND signup_date::date > '2025-01-01' AND id = ANY(:ids)", {"ids", "skip"})
    bound, args = bind_sql_params(sql, {"ids": [1, 2], "skip": [3]})
    assert "$1" in bound and "$2" in bound and ":ids" not in bound
    assert "::date" in bound  # casts survive
    assert args == [[1, 2], [3]]


def test_mongo_allows_normal_aggregations():
    p = [{"$match": {"status": "failed"}},
         {"$group": {"_id": "$customer_id", "n": {"$sum": 1}}},
         {"$lookup": {"from": "support_tickets", "localField": "_id", "foreignField": "customer_id",
                      "as": "tickets"}},
         {"$facet": {"top": [{"$sort": {"n": -1}}, {"$limit": 5}]}}]
    assert validate_pipeline("transactions", p) == p


@pytest.mark.parametrize("pipeline,reason", [
    ([{"$out": "x"}], r"\$out"),
    ([{"$match": {"$where": "sleep(100)"}}], r"\$where"),
    ([{"$group": {"_id": None, "x": {"$accumulator": {}}}}], r"\$accumulator"),
    ([{"$lookup": {"from": "customers", "localField": "a", "foreignField": "b", "as": "c"}}],
     "Postgres tables need a separate step"),
    ([{"$facet": {"a": [{"$merge": "x"}]}}], r"\$merge"),
    ([{"$match": {}, "$limit": 3}], "exactly one operator"),
    ({"$match": {}}, "list of stages"),
    ([{"$collStats": {}}], "not allowed"),
])
def test_mongo_rejects_unsafe_pipelines(pipeline, reason):
    with pytest.raises(QueryRejected, match=reason):
        validate_pipeline("transactions", pipeline)


def test_mongo_rejects_unknown_collection():
    with pytest.raises(QueryRejected, match="unknown collection"):
        validate_pipeline("customers", [])


def test_mongo_param_substitution():
    p = [{"$match": {"customer_id": {"$in": "{{ids}}"}, "note": "{{ not a param"}}]
    out = substitute_mongo_params(p, {"ids": [1, 2]})
    assert out[0]["$match"]["customer_id"]["$in"] == [1, 2]
    assert out[0]["$match"]["note"] == "{{ not a param"
    with pytest.raises(QueryRejected):
        substitute_mongo_params([{"$match": {"a": "{{missing}}"}}], {})
