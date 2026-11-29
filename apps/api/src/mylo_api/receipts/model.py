"""Reading garments off a receipt or order confirmation with a vision model.

The photo is used for this one call and never stored (here or, with
store=False, at OpenAI). The schema has no field for names, addresses,
card or order numbers, so those cannot come back even if the model sees them.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from mylo_api.intelligence.schemas import LeafCategory

RECEIPT_SCHEMA_VERSION = "receipt-lines-v1"

INSTRUCTIONS = """You read shopping receipts and online order confirmations for a wardrobe app.

Return only the wearable items: clothes, shoes, bags and accessories. Skip
delivery, bags-for-life, discounts, vouchers, gift cards, returns and anything
that is not something to wear.

For each item:
- name: a clean product name a shopper would use, from the receipt text
  ("Slim fit stretch jeans", "Ribbed tank top"). Expand obvious abbreviations;
  never include SKU or barcode numbers.
- category: the closest category from the list.
- colour_name / colour_hex: only if the receipt states the colour or the item
  name contains it. Otherwise null. Never guess a colour.
- size: as printed ("M", "32/32", "UK 8"), else null.
- quantity and price (per line, as printed) with an ISO currency code, else null.

Set is_receipt to false if the image is not a receipt or order confirmation.
store is the shop's name; purchase_date is YYYY-MM-DD if printed.
Never output people's names, addresses, card, account or order numbers."""


class ReceiptLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    category: LeafCategory
    colour_name: str | None
    colour_hex: str | None = Field(description="#rrggbb, only if the colour is stated")
    size: str | None
    quantity: int
    price: float | None
    currency: str | None


class ReceiptReading(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_receipt: bool
    store: str | None
    purchase_date: str | None
    lines: list[ReceiptLine]


@dataclass
class ReceiptOutcome:
    reading: ReceiptReading
    model: str
    usage: dict[str, Any] = field(default_factory=dict)


class ReceiptError(Exception):
    """The provider call failed. Message is safe to log, not shown to users."""


class ReceiptReader(Protocol):
    def read(self, jpeg: bytes) -> ReceiptOutcome: ...


class OpenAIReceiptReader:
    def __init__(self, api_key: str, model: str, timeout: float = 90.0) -> None:
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key, timeout=timeout, max_retries=1)
        self.model = model

    def read(self, jpeg: bytes) -> ReceiptOutcome:
        data_url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
        try:
            response = self._client.responses.parse(
                model=self.model,
                instructions=INSTRUCTIONS,
                input=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "input_text", "text": "List the wearable items bought."},
                            {"type": "input_image", "image_url": data_url},
                        ],
                    }
                ],
                text_format=ReceiptReading,
                store=False,
            )
        except Exception as exc:  # noqa: BLE001
            raise ReceiptError(f"OpenAI request failed: {type(exc).__name__}") from exc
        parsed = response.output_parsed
        if parsed is None:
            raise ReceiptError("OpenAI returned no parsable reading.")
        usage = {}
        if response.usage is not None:
            usage = {
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
            }
        return ReceiptOutcome(reading=parsed, model=response.model or self.model, usage=usage)
