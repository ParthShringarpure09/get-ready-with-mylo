"""The language model behind the stylist, behind one interface.

Four calls per look at most: understand, plan, style (structured outputs)
and the reply (streamed text). Tests and local development use a rule-based
stand-in (`tests/stylist_fakes.py`); production uses OpenAI on the cheaper
models. Nothing is stored on the provider side (`store=False`).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel

from mylo_api.stylist import persona, prompts
from mylo_api.stylist.schemas import Brief, Understanding

log = logging.getLogger(__name__)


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


class StylistModel(Protocol):
    name: str

    def understand(self, payload: dict[str, Any]) -> Understanding: ...

    def plan(self, payload: dict[str, Any]) -> Brief: ...

    def style(self, payload: dict[str, Any], schema: type[BaseModel]) -> BaseModel: ...

    def reply(self, facts: dict[str, Any]) -> Iterator[str]: ...


def as_input(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str)


class OpenAIStylistModel:
    """`model` for the structured steps; `reply_model` for Mylo's messages."""

    def __init__(self, api_key: str, model: str, reply_model: str | None = None) -> None:
        from openai import OpenAI  # lazy

        self._client = OpenAI(api_key=api_key, timeout=60.0, max_retries=2)
        self.name = model
        self.reply_model = reply_model or model
        self.usage = Usage()

    def _parse(self, step: str, instructions: str, payload: dict[str, Any], fmt: type[BaseModel]):
        try:
            r = self._client.responses.parse(
                model=self.name,
                instructions=instructions,
                input=[{"role": "user", "content": as_input(payload)}],
                text_format=fmt,
                store=False,
            )
        except Exception as exc:  # noqa: BLE001 - one safe error type
            raise StylistModelError(f"{step}: request failed ({type(exc).__name__})") from exc
        self.usage.add(step, r.model or self.name, r.usage)
        if r.output_parsed is None:
            raise StylistModelError(f"{step}: no usable output")
        return r.output_parsed

    def understand(self, payload: dict[str, Any]) -> Understanding:
        return self._parse("understand", prompts.UNDERSTAND, payload, Understanding)

    def plan(self, payload: dict[str, Any]) -> Brief:
        return self._parse("plan", prompts.PLAN, payload, Brief)

    def style(self, payload: dict[str, Any], schema: type[BaseModel]) -> BaseModel:
        return self._parse("style", prompts.STYLE, payload, schema)

    def reply(self, facts: dict[str, Any]) -> Iterator[str]:
        try:
            stream = self._client.responses.create(
                model=self.reply_model,
                instructions=persona.VOICE,
                input=[{"role": "user", "content": as_input(facts)}],
                stream=True,
                store=False,
            )
            for event in stream:
                kind = getattr(event, "type", "")
                if kind == "response.output_text.delta":
                    yield event.delta
                elif kind == "response.completed":
                    resp = getattr(event, "response", None)
                    self.usage.add(
                        "reply",
                        getattr(resp, "model", self.reply_model),
                        getattr(resp, "usage", None),
                    )
        except Exception as exc:  # noqa: BLE001
            raise StylistModelError(f"reply: request failed ({type(exc).__name__})") from exc
