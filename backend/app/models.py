"""The plan the LLM returns, validated with pydantic before anything touches a database."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

MONGO_COLLECTIONS = ("transactions", "reviews", "support_tickets")


class ParamRef(BaseModel):
    from_step: str
    field: str
    # True: distinct non-null values (for `id = ANY(:ids)` / `$in`).
    # False: one value per row, in row order (for zipping columns with unnest()).
    distinct: bool = True


class Step(BaseModel):
    id: str
    db: Literal["postgres", "mongo"]
    purpose: str = ""
    sql: str | None = None
    collection: str | None = None
    pipeline: list[dict[str, Any]] | None = None
    params: dict[str, ParamRef] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _shape(self) -> "Step":
        if self.db == "postgres":
            if not self.sql or not self.sql.strip():
                raise ValueError(f"step {self.id}: postgres step needs 'sql'")
            self.collection, self.pipeline = None, None
        else:
            if self.collection not in MONGO_COLLECTIONS:
                raise ValueError(f"step {self.id}: unknown collection {self.collection!r}; "
                                 f"use one of {', '.join(MONGO_COLLECTIONS)}")
            if self.pipeline is None:
                raise ValueError(f"step {self.id}: mongo step needs 'pipeline' (a list of stages)")
            self.sql = None
        for ref in self.params.values():
            if ref.from_step not in self.depends_on:
                self.depends_on.append(ref.from_step)
        return self


class Merge(BaseModel):
    strategy: Literal["none", "chain", "join_on_key"] = "none"
    key: str | None = None
    # left: keep every row of the first step. inner: keep only rows matched by every later step.
    join: Literal["left", "inner"] = "left"

    @model_validator(mode="before")
    @classmethod
    def _tolerate_junk(cls, raw: Any) -> Any:
        # These knobs are optional. A null or unknown value from the model (seen in evals, e.g. on
        # refusals) should fall back to the default, not throw away an otherwise valid plan.
        if not isinstance(raw, dict):
            return {}
        raw = dict(raw)
        if raw.get("strategy") not in ("none", "chain", "join_on_key"):
            raw.pop("strategy", None)
        if raw.get("join") not in ("left", "inner"):
            raw.pop("join", None)
        return raw


class Plan(BaseModel):
    route: Literal["postgres", "mongo", "both", "none"]
    reasoning: str = ""
    steps: list[Step] = Field(default_factory=list)
    merge: Merge = Field(default_factory=Merge)
    refusal: str | None = None

    @model_validator(mode="after")
    def _consistent(self) -> "Plan":
        if self.route == "none":
            self.steps = []
            self.refusal = self.refusal or self.reasoning or "I can't answer that from this data."
            return self
        if not self.steps:
            raise ValueError("plan has no steps; use route 'none' with a refusal instead")
        seen: set[str] = set()
        for s in self.steps:
            if s.id in seen:
                raise ValueError(f"duplicate step id {s.id!r}")
            for dep in s.depends_on:
                if dep not in seen:
                    raise ValueError(f"step {s.id} depends on {dep!r}, which must be an earlier step")
            seen.add(s.id)
        dbs = {s.db for s in self.steps}
        self.route = "both" if len(dbs) == 2 else dbs.pop()  # trust the steps, not the label
        if self.merge.strategy == "join_on_key" and not self.merge.key:
            raise ValueError("merge strategy 'join_on_key' needs a 'key'")
        if len(self.steps) == 1:
            self.merge = Merge()
        return self
