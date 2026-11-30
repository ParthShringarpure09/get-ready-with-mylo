"""Development only: run the API with stand-in AI for Mylo chat and receipts.

    uv run python scripts/fake_api.py      # instead of uvicorn, on port 8001

Use with scripts/fake_worker.py to click through the whole app (photos,
receipts, basics, review, chat) without an OpenAI key or any spending.
Mylo's chat answers by simple word rules; every receipt "contains" the same
four Uniqlo items. Refuses to run with MYLO_ENVIRONMENT=production.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

import uvicorn  # noqa: E402

from capture_helpers import FakeTextEmbedder  # noqa: E402
from mylo_api.assistant.model import AssistantOutcome  # noqa: E402
from mylo_api.assistant.routes import assistant_model_dep  # noqa: E402
from mylo_api.config import get_settings  # noqa: E402
from mylo_api.guide.model import GuideOutcome, knowledge  # noqa: E402
from mylo_api.guide.routes import guide_model_dep  # noqa: E402
from mylo_api.main import app  # noqa: E402
from mylo_api.receipts.model import ReceiptLine, ReceiptOutcome, ReceiptReading  # noqa: E402
from mylo_api.receipts.routes import receipt_reader_dep  # noqa: E402
from mylo_api.search.routes import text_embedder_dep  # noqa: E402

COLOURS = ("black", "white", "grey", "navy", "blue", "beige", "brown", "olive", "cream")
CATEGORIES = {
    "t-shirt": "T-shirts", "tee": "T-shirts", "jeans": "Jeans", "jumper": "Knitwear",
    "jacket": "Jackets", "trousers": "Trousers", "tie": "Ties",
}  # fmt: skip


class RuleModel:
    """Understands a few phrasings with word rules, and uses the real tools."""

    def respond(self, *, history, tools, run_tool):
        last = history[-1]
        q = last.get("content", "").lower() if isinstance(last, dict) else ""
        args = {
            "category": None,
            "colour": None,
            "text": None,
            "availability": None,
            "season": None,
        }

        def find(**kw):
            out = json.loads(run_tool("find_garments", json.dumps({**args, **kw})))
            return out.get("garments", [])

        if m := re.match(r"(?:please )?(?:remove|delete) (?:the |my )?(.+?)[.!?]*$", q):
            found = find(text=m.group(1))
            if not found:
                return AssistantOutcome(reply="I couldn't find that in your wardrobe.",
                                        garment_ids=[], model="dev-rules")  # fmt: skip
            run_tool("request_removal", json.dumps({"garment_ids": [found[0]["id"]]}))
            return AssistantOutcome(reply="Tap Remove to take it out of your wardrobe.",
                                    garment_ids=[found[0]["id"]], model="dev-rules")  # fmt: skip
        if m := re.match(r"change the colou?r of (?:the |my )?(.+?) to (.+?)[.!?]*$", q):
            found = find(text=m.group(1))
            if not found:
                return AssistantOutcome(reply="I couldn't find that garment.", garment_ids=[],
                                        model="dev-rules")  # fmt: skip
            out = json.loads(run_tool("update_garment", json.dumps({
                "garment_id": found[0]["id"], "title": None, "colour": m.group(2),
                "category": None, "availability": None})))  # fmt: skip
            if "error" in out:
                return AssistantOutcome(reply=f"I couldn't change it: {out['error']}",
                                        garment_ids=[], model="dev-rules")  # fmt: skip
            g = out["garment"]
            return AssistantOutcome(reply=f"Done. Your {g['title']} is now {g['colour']}.",
                                    garment_ids=[g["id"]], model="dev-rules")  # fmt: skip
        season = next((s for s in ("spring", "summer", "autumn", "winter") if s in q), None)
        colour = next((c for c in COLOURS if c in q), None)
        category = next((v for k, v in CATEGORIES.items() if k in q), None)
        ids = [g["id"] for g in find(colour=colour, category=category, season=season)]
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


class RuleGuide:
    """Answers from the guide's own knowledge file: the section whose words
    best match the question, trimmed. Real answers come from the model."""

    def respond(self, *, mode, history):
        sections = re.split(r"\n(?=#{2,3} )", knowledge(mode))[1:]
        stems = {w[:6] for w in re.findall(r"[a-z]{4,}", history[-1]["content"].lower())}
        stems -= {"what", "does", "work", "mylo", "how", "about"}

        def score(sec: str) -> int:
            head = sec.splitlines()[0].lower()
            return sum(5 * (st in head) + sec.lower().count(st) for st in stems)

        best = max(sections, key=score)
        body = [ln for ln in best.splitlines()[1:] if not ln.startswith(("|", "```"))]
        # Unwrap the file's hard line breaks so bullets read as one line each.
        text = re.sub(r"\n(?![-\d]|\n)\s*", " ", "\n".join(body).strip())
        reply = text[:700].rsplit("\n", 1)[0] if len(text) > 700 else text
        nxt = (
            ["What's coming soon?", "How do I add my clothes?"]
            if mode == "home"
            else ["How does garment analysis work?", "What was Parth's role?"]
        )
        return GuideOutcome(
            reply=reply or "I don't have notes on that.", suggestions=nxt, model="stand-in"
        )


if __name__ == "__main__":
    if get_settings().environment == "production":
        sys.exit("fake_api.py is for development only.")
    app.dependency_overrides[assistant_model_dep] = lambda: RuleModel()
    app.dependency_overrides[text_embedder_dep] = lambda: FakeTextEmbedder()
    app.dependency_overrides[receipt_reader_dep] = lambda: FakeReader()
    app.dependency_overrides[guide_model_dep] = lambda: RuleGuide()
    uvicorn.run(app, host="127.0.0.1", port=8001)
