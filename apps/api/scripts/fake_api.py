"""Development only: run the API with stand-in AI for Mylo chat and receipts.

    uv run python scripts/fake_api.py      # instead of uvicorn, on port 8001

Use with scripts/fake_worker.py to click through the whole app (photos,
receipts, basics, review, chat) without an OpenAI key or any spending.
Mylo's chat answers by simple word rules; every receipt "contains" the same
four Uniqlo items. Refuses to run with MYLO_ENVIRONMENT=production.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

import uvicorn  # noqa: E402

from capture_helpers import FakeTextEmbedder  # noqa: E402
from mylo_api.assistant.model import AssistantOutcome  # noqa: E402
from mylo_api.assistant.routes import assistant_model_dep  # noqa: E402
from mylo_api.config import get_settings  # noqa: E402
from mylo_api.main import app  # noqa: E402
from mylo_api.receipts.model import ReceiptLine, ReceiptOutcome, ReceiptReading  # noqa: E402
from mylo_api.receipts.routes import receipt_reader_dep  # noqa: E402
from mylo_api.search.routes import text_embedder_dep  # noqa: E402

COLOURS = ("black", "white", "grey", "navy", "blue", "beige", "brown", "olive", "cream")
CATEGORIES = {"t-shirt": "T-shirts", "tee": "T-shirts", "jeans": "Jeans", "jumper": "Knitwear"}


class RuleModel:
    """Finds garments by colour and category words in the last question."""

    def respond(self, *, history, tools, run_tool):
        last = history[-1]
        q = last.get("content", "").lower() if isinstance(last, dict) else ""
        args = {"category": None, "colour": None, "text": None, "availability": None}
        args["colour"] = next((c for c in COLOURS if c in q), None)
        args["category"] = next((v for k, v in CATEGORIES.items() if k in q), None)
        out = json.loads(run_tool("find_garments", json.dumps(args)))
        ids = [g["id"] for g in out.get("garments", [])]
        reply = f"Yes, you have {len(ids)}." if ids else "I couldn't find that in your wardrobe."
        return AssistantOutcome(reply=reply, garment_ids=ids, model="dev-rules")


def _line(name, category, colour, hex_, size, price):
    return ReceiptLine(
        name=name, category=category, colour_name=colour, colour_hex=hex_, size=size,
        quantity=1, price=price, currency="GBP",
    )  # fmt: skip


class FakeReader:
    def read(self, jpeg):
        lines = [
            _line("Supima cotton crew neck T-shirt", "T-shirts", "off white", "#f1ede4", "M", 14.9),
            _line("Selvedge straight jeans", "Jeans", "dark blue", "#26334f", "32", 49.9),
            _line("Merino crew neck jumper", "Knitwear", "brown", "#6b4428", "M", 39.9),
            _line("Heattech socks", "Belts", None, None, None, 5.9),
        ]
        reading = ReceiptReading(
            is_receipt=True, store="Uniqlo", purchase_date="2026-11-21", lines=lines
        )
        return ReceiptOutcome(reading=reading, model="dev-receipts")


if __name__ == "__main__":
    if get_settings().environment == "production":
        sys.exit("fake_api.py is for development only.")
    app.dependency_overrides[assistant_model_dep] = lambda: RuleModel()
    app.dependency_overrides[text_embedder_dep] = lambda: FakeTextEmbedder()
    app.dependency_overrides[receipt_reader_dep] = lambda: FakeReader()
    uvicorn.run(app, host="127.0.0.1", port=8001)
