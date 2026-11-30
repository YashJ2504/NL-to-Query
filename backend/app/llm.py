"""Thin wrapper around the OpenAI Chat Completions API with token accounting."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

from openai import AsyncOpenAI
from pydantic import ValidationError

from app.config import Settings
from app.models import Plan, Step
from app.prompts import ANSWER_SYSTEM, DATASET_TODAY, FIX_SYSTEM, PLANNER_SYSTEM


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    calls: int = 0

    def add(self, u: Any) -> None:
        self.calls += 1
        if u is not None:
            self.prompt_tokens += u.prompt_tokens or 0
            self.completion_tokens += u.completion_tokens or 0

    def as_dict(self) -> dict:
        return {"prompt_tokens": self.prompt_tokens, "completion_tokens": self.completion_tokens,
                "total_tokens": self.prompt_tokens + self.completion_tokens}


class PlanError(Exception):
    pass


@dataclass
class LLM:
    settings: Settings
    client: AsyncOpenAI = field(init=False)

    def __post_init__(self) -> None:
        self.client = AsyncOpenAI(api_key=self.settings.openai_api_key or "missing")

    def _extra(self) -> dict:
        effort = self.settings.openai_reasoning_effort
        return {"reasoning_effort": effort} if effort else {}

    async def _json(self, messages: list[dict], usage: Usage) -> dict:
        resp = await self.client.chat.completions.create(
            model=self.settings.openai_model,
            messages=messages,
            response_format={"type": "json_object"},
            **self._extra(),
        )
        usage.add(resp.usage)
        content = resp.choices[0].message.content or "{}"
        try:
            return json.loads(content)
        except json.JSONDecodeError as e:
            raise PlanError(f"model returned invalid JSON: {e}") from e

    async def plan(self, question: str, schema_text: str, usage: Usage) -> Plan:
        messages = [
            {"role": "system", "content": PLANNER_SYSTEM.format(schema=schema_text, today=DATASET_TODAY)},
            {"role": "user", "content": question},
        ]
        last_error = ""
        for _ in range(2):  # one re-ask if the plan doesn't validate
            raw = await self._json(messages, usage)
            try:
                return Plan.model_validate(raw)
            except ValidationError as e:
                last_error = "; ".join(err["msg"] for err in e.errors())
                messages += [
                    {"role": "assistant", "content": json.dumps(raw)},
                    {"role": "user", "content": f"That plan is invalid: {last_error}. "
                                                "Return a corrected JSON plan."},
                ]
        raise PlanError(f"could not produce a valid plan: {last_error}")

    async def fix_step(self, question: str, schema_text: str, plan: Plan, step: Step,
                       error: str, usage: Usage) -> Step:
        context = {
            "question": question,
            "plan_reasoning": plan.reasoning,
            "all_steps": [s.model_dump(exclude_none=True) for s in plan.steps],
            "failing_step": step.model_dump(exclude_none=True),
            "error": error,
        }
        raw = await self._json([
            {"role": "system", "content": FIX_SYSTEM.format(schema=schema_text, today=DATASET_TODAY)},
            {"role": "user", "content": json.dumps(context, default=str)},
        ], usage)
        raw.setdefault("id", step.id)
        raw.setdefault("db", step.db)
        raw.setdefault("purpose", step.purpose)
        raw.setdefault("params", {k: v.model_dump() for k, v in step.params.items()})
        try:
            return Step.model_validate(raw)
        except ValidationError as e:
            raise PlanError(f"fix was not a valid step: {e.errors()[0]['msg']}") from e

    async def stream_answer(self, question: str, plan: Plan, result: dict,
                            usage: Usage) -> AsyncIterator[str]:
        payload = {
            "question": question,
            "route": plan.route,
            "steps": [f"{s.id} ({s.db}): {s.purpose}" for s in plan.steps],
            "merge": plan.merge.model_dump(),
            "row_count": result["row_count"],
            "columns": result["columns"],
            "rows": result["sample"],
        }
        # Only mention partial data when it is actually partial (otherwise the model hedges anyway).
        if result["truncated"] or len(result["sample"]) < result["row_count"]:
            payload["partial"] = (f"You see {len(result['sample'])} of {result['row_count']} rows"
                                  + (" and the query hit its row limit" if result["truncated"] else ""))
        stream = await self.client.chat.completions.create(
            model=self.settings.openai_model,
            messages=[
                {"role": "system", "content": ANSWER_SYSTEM.format(today=DATASET_TODAY)},
                {"role": "user", "content": json.dumps(payload, default=str)},
            ],
            stream=True,
            stream_options={"include_usage": True},
            **self._extra(),
        )
        got_usage = False
        async for chunk in stream:
            if chunk.usage is not None:
                usage.add(chunk.usage)
                got_usage = True
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content
        if not got_usage:
            usage.add(None)
