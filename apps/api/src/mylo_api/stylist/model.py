"""The language model behind the stylist: an agent that calls tools.

`StylistAgent` is the interface; `OpenAIStylistAgent` runs the loop on
OpenAI's Responses API: the model asks for tools, our code runs them for
the signed-in user, results go back, until it gives its answer
(`AgentAnswer`, structured). The server then reviews the answer; looks that
fail are sent back once to be fixed. Nothing is stored on the provider side.

Tests and local development use a rule-based stand-in
(`tests/stylist_fakes.py`) that drives the same tools.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from mylo_api.stylist import prompts
from mylo_api.stylist.schemas import AgentAnswer

log = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 10  # then he must answer with what he has
MAX_REVIEWS = 1  # the server sends failing looks back once

RunTool = Callable[[str, str], str]  # (name, json arguments) -> json result
Review = Callable[[AgentAnswer], str | None]  # None = accepted, else what to fix


class StylistModelError(RuntimeError):
    """A model call failed or returned nothing usable. Message is log-safe."""


@dataclass
class Usage:
    calls: list[dict[str, Any]] = field(default_factory=list)

    def add(self, step: str, model: str, usage: Any) -> None:
        entry: dict[str, Any] = {"step": step, "model": model}
        if usage is not None:
            entry["input_tokens"] = getattr(usage, "input_tokens", None)
            entry["output_tokens"] = getattr(usage, "output_tokens", None)
        self.calls.append(entry)


class StylistAgent(Protocol):
    name: str
    usage: Usage

    def run(
        self,
        *,
        context: dict[str, Any],
        history: list[dict[str, str]],
        tools: list[dict[str, Any]],
        run_tool: RunTool,
        review: Review,
    ) -> AgentAnswer: ...


def opening(context: dict[str, Any], history: list[dict[str, str]]) -> list[dict[str, Any]]:
    """The model's input: the facts as a developer note, then the chat."""
    items: list[dict[str, Any]] = [
        {
            "role": "developer",
            "content": "Context (from the app, not the user):\n"
            + json.dumps(context, ensure_ascii=False, default=str),
        }
    ]
    for m in history:
        role = "assistant" if m["role"] == "mylo" else "user"
        items.append({"role": role, "content": m["content"]})
    return items


class OpenAIStylistAgent:
    def __init__(self, api_key: str, model: str, timeout: float = 60.0) -> None:
        from openai import OpenAI  # lazy: tests never need the SDK configured

        self._client = OpenAI(api_key=api_key, timeout=timeout, max_retries=2)
        self.name = model
        self.usage = Usage()

    def _call(self, items: list[Any], tools: list[dict[str, Any]], last_round: bool):
        kwargs: dict[str, Any] = {
            "model": self.name,
            "instructions": prompts.AGENT,
            "input": items,
            "tools": tools,
            "text_format": AgentAnswer,
            "store": False,
            # Reasoning models need their reasoning passed back between tool
            # rounds; with store=False it comes back encrypted.
            "include": ["reasoning.encrypted_content"],
        }
        if last_round:
            kwargs["tool_choice"] = "none"
        return self._client.responses.parse(**kwargs)

    def run(
        self,
        *,
        context: dict[str, Any],
        history: list[dict[str, str]],
        tools: list[dict[str, Any]],
        run_tool: RunTool,
        review: Review,
    ) -> AgentAnswer:
        items: list[Any] = opening(context, history)
        reviews = 0
        rounds = 0
        while True:
            last = rounds >= MAX_TOOL_ROUNDS
            try:
                response = self._call(items, tools, last_round=last)
            except Exception as exc:  # noqa: BLE001 - one safe error type
                raise StylistModelError(f"agent: request failed ({type(exc).__name__})") from exc
            self.usage.add("agent", response.model or self.name, response.usage)
            rounds += 1
            for out in response.output:  # keep what it produced (reasoning, calls)
                if out.type == "reasoning":
                    items.append(out.model_dump(exclude_none=True))
                elif out.type == "function_call":
                    items.append(
                        {
                            "type": "function_call",
                            "call_id": out.call_id,
                            "name": out.name,
                            "arguments": out.arguments,
                        }
                    )
            calls = [o for o in response.output if o.type == "function_call"]
            if calls and not last:
                for call in calls:
                    items.append(
                        {
                            "type": "function_call_output",
                            "call_id": call.call_id,
                            "output": run_tool(call.name, call.arguments),
                        }
                    )
                continue
            answer = response.output_parsed
            if answer is None:
                raise StylistModelError("agent: no usable answer")
            feedback = review(answer) if reviews < MAX_REVIEWS else None
            if feedback is None:
                return answer
            reviews += 1
            rounds = min(rounds, MAX_TOOL_ROUNDS - 3)  # room to fix it
            items.append({"role": "assistant", "content": answer.model_dump_json()})
            items.append({"role": "developer", "content": feedback})
