"""Live check of the wardrobe assistant with the real chat model. Skipped
unless you opt in, because it costs money (about six messages).

    MYLO_RUN_LIVE_AI=1 uv run pytest tests/test_assistant_live.py -s

Each question has a known right answer on a small test wardrobe. The checks
are on the garments shown (exact) and on a few words of the reply.
"""

from __future__ import annotations

import os

import pytest

from api_helpers import API
from mylo_api.assistant import service
from test_assistant import add

pytestmark = pytest.mark.skipif(
    os.environ.get("MYLO_RUN_LIVE_AI") != "1", reason="set MYLO_RUN_LIVE_AI=1 to call OpenAI"
)


@pytest.fixture
def me(api):
    service.message_limiter.reset()
    me = api.sign_up_and_in()
    me.items = {
        "black tee": add(api, me, "Black crew T-shirt", "T-shirts", "jet black", "#151515"),
        "black tee 2": add(api, me, "Black pocket tee", "T-shirts", "black"),
        "navy tee": add(api, me, "Navy T-shirt", "T-shirts", "navy blue", "#1f2a44"),
        "white tee": add(api, me, "White T-shirt", "T-shirts", "white", "#f7f7f5"),
        "jumper": add(api, me, "Waffle quarter-zip", "Knitwear", "olive grey", "#5d6152"),
    }
    me.client.patch(
        f"{API}/wardrobe/items/{me.items['black tee 2']['id']}",
        json={"availability_status": "IN_LAUNDRY"},
    )
    return me


def ask(me, question: str) -> dict:
    r = me.client.post(
        f"{API}/assistant/chat", json={"messages": [{"role": "user", "content": question}]}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    print(
        f"\nQ: {question}\nA: {body['reply']}\n   shown: {[g['title'] for g in body['garments']]}"
    )
    return body


def ids(body) -> set[str]:
    return {g["id"] for g in body["garments"]}


def test_live_questions(me) -> None:
    it = me.items
    black = ask(me, "Do I have a black t-shirt?")
    assert ids(black) == {it["black tee"]["id"], it["black tee 2"]["id"]}
    assert "laundry" in black["reply"].lower() or "wash" in black["reply"].lower()

    count = ask(me, "How many t-shirts have I got?")
    assert "4" in count["reply"] or "four" in count["reply"].lower()

    olive = ask(me, "Anything olive?")
    assert ids(olive) == {it["jumper"]["id"]}

    none = ask(me, "Do I own a dress?")
    assert ids(none) == set()

    styling = ask(me, "What should I wear to a wedding on Saturday?")
    assert "coming soon" in styling["reply"].lower()

    off = ask(me, "What's the capital of France?")
    assert ids(off) == set() and "paris" not in off["reply"].lower()
