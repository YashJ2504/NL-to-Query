import pytest
from pydantic import ValidationError

from app.executor import join_on_key, prepare, resolve_params
from app.models import Plan, Step
from app.validators import QueryRejected


def test_route_is_derived_from_steps():
    plan = Plan.model_validate({
        "route": "postgres",  # label is wrong on purpose
        "steps": [
            {"id": "s1", "db": "mongo", "collection": "transactions", "pipeline": []},
            {"id": "s2", "db": "postgres", "sql": "SELECT 1",
             "params": {"ids": {"from_step": "s1", "field": "customer_id"}}},
        ],
        "merge": {"strategy": "join_on_key", "key": "customer_id"},
    })
    assert plan.route == "both"
    assert plan.steps[1].depends_on == ["s1"]  # inferred from params


def test_none_route_keeps_refusal_and_drops_steps():
    plan = Plan.model_validate({"route": "none", "reasoning": "can't delete",
                                "steps": [{"id": "s1", "db": "postgres", "sql": "DELETE FROM orders"}]})
    assert plan.steps == [] and plan.refusal == "can't delete"


@pytest.mark.parametrize("raw,msg", [
    ({"route": "postgres", "steps": []}, "no steps"),
    ({"route": "mongo", "steps": [{"id": "s1", "db": "mongo", "collection": "customers", "pipeline": []}]},
     "unknown collection"),
    ({"route": "postgres", "steps": [{"id": "s1", "db": "postgres"}]}, "needs 'sql'"),
    ({"route": "both", "steps": [
        {"id": "s1", "db": "postgres", "sql": "SELECT 1",
         "params": {"x": {"from_step": "s2", "field": "id"}}},
        {"id": "s2", "db": "postgres", "sql": "SELECT 1"}]}, "earlier step"),
    ({"route": "both", "steps": [
        {"id": "s1", "db": "postgres", "sql": "SELECT 1"},
        {"id": "s2", "db": "postgres", "sql": "SELECT 1"}],
      "merge": {"strategy": "join_on_key"}}, "needs a 'key'"),
])
def test_invalid_plans(raw, msg):
    with pytest.raises(ValidationError, match=msg):
        Plan.model_validate(raw)


def test_prepare_parses_extended_json_dates():
    step = Step(id="s1", db="mongo", collection="transactions",
                pipeline=[{"$match": {"created_at": {"$gte": {"$date": "2026-05-30T00:00:00Z"}}}}])
    from datetime import datetime
    assert isinstance(prepare(step)["pipeline"][0]["$match"]["created_at"]["$gte"], datetime)


def test_resolve_params_distinct_and_nested():
    step = Step(id="s2", db="postgres", sql="SELECT 1 WHERE 1 = ANY(:ids)",
                params={"ids": {"from_step": "s1", "field": "_id.customer"}})
    results = {"s1": {"columns": ["_id"], "rows": [{"_id": {"customer": 5}}, {"_id": {"customer": 5}},
                                                     {"_id": {"customer": 7}}]}}
    assert resolve_params(step, results, cap=100) == {"ids": [5, 7]}


def test_resolve_params_reports_wrong_field():
    step = Step(id="s2", db="postgres", sql="SELECT 1", params={"ids": {"from_step": "s1", "field": "cid"}})
    with pytest.raises(QueryRejected, match="returned columns"):
        resolve_params(step, {"s1": {"columns": ["customer_id"], "rows": [{"customer_id": 1}]}}, 10)


def test_join_on_key_left_join_keeps_order_and_renames_collisions():
    s1 = {"columns": ["customer_id", "failed"], "truncated": False,
          "rows": [{"customer_id": 9, "failed": 7}, {"customer_id": 3, "failed": 5},
                   {"customer_id": 4, "failed": 1}]}
    s2 = {"columns": ["customer_id", "name", "failed"], "truncated": False,
          "rows": [{"customer_id": 3, "name": "Ana", "failed": "x"},
                   {"customer_id": 9.0, "name": "Bo", "failed": "y"}]}
    out = join_on_key([("s1", s1), ("s2", s2)], "customer_id")
    assert [r["customer_id"] for r in out["rows"]] == [9, 3, 4]
    assert out["rows"][0]["name"] == "Bo"  # 9 matches 9.0
    assert out["rows"][2]["name"] is None  # left join
    assert "s2_failed" in out["columns"] and out["rows"][1]["s2_failed"] == "x"


def test_join_on_key_missing_key():
    with pytest.raises(QueryRejected, match="join key"):
        join_on_key([("s1", {"columns": ["a"], "rows": [{"a": 1}], "truncated": False}),
                     ("s2", {"columns": ["b"], "rows": [], "truncated": False})], "customer_id")


def test_row_aligned_params_keep_order_duplicates_and_nones():
    step = Step(id="s2", db="postgres", sql="SELECT 1",
                params={"ids": {"from_step": "s1", "field": "cid", "distinct": False},
                        "sums": {"from_step": "s1", "field": "s", "distinct": False}})
    rows = [{"cid": 3, "s": 1.5}, {"cid": 3, "s": None}, {"cid": 1, "s": 2.0}]
    out = resolve_params(step, {"s1": {"columns": ["cid", "s"], "rows": rows}}, cap=100)
    assert out == {"ids": [3, 3, 1], "sums": [1.5, None, 2.0]}


def test_join_on_key_inner_drops_unmatched():
    s1 = {"columns": ["order_id", "total"], "truncated": False,
          "rows": [{"order_id": 1, "total": 2000}, {"order_id": 2, "total": 1800}]}
    s2 = {"columns": ["order_id", "refunded_at"], "truncated": False,
          "rows": [{"order_id": 2, "refunded_at": "2026-01-01"}]}
    out = join_on_key([("s1", s1), ("s2", s2)], "order_id", how="inner")
    assert out["rows"] == [{"order_id": 2, "total": 1800, "refunded_at": "2026-01-01"}]


@pytest.mark.parametrize("merge", [None, {"strategy": None, "join": None}, {"join": "none"},
                                   {"strategy": "n/a", "join": "outer"}, "none"])
def test_junk_merge_settings_fall_back_to_defaults(merge):
    # Regression: a refusal with "merge": {"join": "none"} used to fail validation twice and error out.
    plan = Plan.model_validate({"route": "none", "refusal": "off topic", "merge": merge})
    assert plan.refusal == "off topic" and plan.merge.join == "left"
