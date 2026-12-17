# ruff: noqa: E501 - long scenario assertions read better unwrapped
"""The stylist agent's tools, called directly: they only ever see the
signed-in user's garments, keep the user's rules, and never raise on a bad
call from the model."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from mylo_api.stylist import garments, rules
from mylo_api.stylist.tools import TOOLS, ToolBox, definitions
from stylist_fakes import FakePlaces, FakeWeather
from stylist_helpers import DATE_WARDROBE, GIRLS_WARDROBE, fill


def box(db: Session, user_id, **kw) -> tuple[ToolBox, list[tuple[str, str | None]]]:
    seen: list[tuple[str, str | None]] = []
    uid = uuid.UUID(str(user_id))
    tb = ToolBox(
        db=db,
        user_id=uid,
        owned=garments.wardrobe(db, uid),
        style_rules=kw.pop("style_rules", None) or rules.load(db, uid),
        state=kw.pop("state", None) or {},
        now=datetime(2026, 12, 17, 14, 0, tzinfo=ZoneInfo("Europe/London")),
        status=lambda state, line: seen.append((state, line)),
        **kw,
    )
    return tb, seen


def call(tb: ToolBox, name: str, **args) -> dict:
    return json.loads(tb.run(name, json.dumps(args)))


def test_definitions_are_strict_and_match_the_tools() -> None:
    defs = definitions()
    assert {d["name"] for d in defs} == set(TOOLS)
    for d in defs:
        p = d["parameters"]
        assert d["strict"] is True and p["additionalProperties"] is False
        assert set(p["required"]) == set(p["properties"])  # strict: all present, null = any


def test_search_filters_and_ranks(api, test_db_engine) -> None:
    me = api.sign_up_and_in()
    ids = fill(me, DATE_WARDROBE)
    with Session(test_db_engine) as db:
        tb, seen = box(db, me.user_id)
        r = call(tb, "search_wardrobe", slot="bottom")
        assert {g["title"] for g in r["garments"]} == {
            "Chocolate wool trousers",
            "Dark indigo jeans",
        }
        assert all(g["slot"] == "bottom" for g in r["garments"])
        assert seen[-1] == ("searching", "Looking through your trousers and skirts…")

        r = call(tb, "search_wardrobe", slot="bottom", min_formality=3)
        assert [g["title"] for g in r["garments"]] == ["Chocolate wool trousers"]

        r = call(tb, "search_wardrobe", query="white", slot="top")
        assert r["garments"][0]["title"] == "White oxford shirt"  # ranked by meaning/words

        r = call(tb, "search_wardrobe", slot="shoes", exclude_ids=[ids["Tan suede chelsea boots"]])
        assert [g["title"] for g in r["garments"]] == ["White leather trainers"]

        r = call(tb, "search_wardrobe", slot="one_piece")
        assert r["total"] == 0 and r["hint"]


def test_search_leaves_out_what_cant_be_worn_and_says_why(api, test_db_engine) -> None:
    me = api.sign_up_and_in()
    ids = fill(me, GIRLS_WARDROBE)
    with Session(test_db_engine) as db:
        style = rules.StyleRules(max_heel_cm=5, cover_arms=True)
        tb, _ = box(db, me.user_id, style_rules=style)
        for g in tb.owned:
            if g.title == "Black midi skirt":
                g.availability = "IN_LAUNDRY"
        tops = call(tb, "search_wardrobe", slot="top")
        assert "Plum satin camisole" not in {g["title"] for g in tops["garments"]}
        assert {
            "title": "Plum satin camisole",
            "is": "bare-armed, and you like your arms covered",
        } in tops["matching_but_not_usable"]
        shoes = call(tb, "search_wardrobe", slot="shoes")
        assert [g["title"] for g in shoes["garments"]] == ["Black block-heel ankle boots"]
        assert shoes["matching_but_not_usable"][0]["is"] == "over your 5 cm heel limit"
        bottoms = call(tb, "search_wardrobe", slot="bottom")
        assert {"title": "Black midi skirt", "is": "in the laundry"} in bottoms[
            "matching_but_not_usable"
        ]
        details = call(tb, "get_garments", ids=[ids["Plum satin camisole"], "nope"])
        assert (
            details["garments"][0]["usable"] is False and details["garments"][0]["arms"] == "bare"
        )
        assert details["not_in_wardrobe"] == ["nope"]


def test_other_peoples_garments_are_invisible(api, test_db_engine) -> None:
    me = api.sign_up_and_in()
    mine = fill(me, DATE_WARDROBE)
    other = api.sign_up_and_in()
    theirs = fill(other, GIRLS_WARDROBE)
    with Session(test_db_engine) as db:
        tb, _ = box(db, me.user_id)
        everything = call(tb, "search_wardrobe", limit=15)
        assert {g["id"] for g in everything["garments"]} <= set(mine.values())
        assert call(tb, "get_garments", ids=[theirs["Black midi skirt"]])["garments"] == []
        r = call(
            tb,
            "check_outfit",
            item_ids=[
                mine["White oxford shirt"],
                theirs["Black midi skirt"],
                mine["White leather trainers"],
            ],
        )
        assert not r["ok"] and "That garment isn't in this wardrobe." in r["problems"]


def test_check_outfit_uses_the_weather_it_found(api, test_db_engine) -> None:
    me = api.sign_up_and_in()
    ids = fill(me, DATE_WARDROBE)
    look = [
        ids["Cream cashmere jumper"],
        ids["Chocolate wool trousers"],
        ids["Tan suede chelsea boots"],
    ]
    with Session(test_db_engine) as db:
        tb, seen = box(db, me.user_id, places=FakePlaces(), weather_service=FakeWeather())
        assert call(tb, "check_outfit", item_ids=look)["ok"]  # no forecast yet
        w = call(tb, "get_weather", place="Wonderbar", when="2026-12-18T21:00", city="Glasgow")
        assert w["found"] and w["feels_like_c"] == 4.0 and w["for"].endswith("21:00")
        assert tb.state["facts"]["forecast_line"].startswith("7°C") and tb.state["context_id"]
        r = call(tb, "check_outfit", item_ids=look)
        assert not r["ok"] and "it needs a coat or jacket" in r["problems"][0]
        assert call(tb, "check_outfit", item_ids=[*look, ids["Navy wool overcoat"]])["ok"]
        assert ("researching", "Checking the Glasgow weather…") in seen
        # A date only: the midday forecast, and it says so.
        w = call(tb, "get_weather", place="Wonderbar", when="2026-12-18", city=None)
        assert w["for"].endswith("12:00") and "midday" in w["note"]
        assert call(tb, "get_weather", place="Atlantis")["found"] is False


def test_remember_for_this_chat(api, test_db_engine) -> None:
    me = api.sign_up_and_in()
    ids = fill(me, GIRLS_WARDROBE)
    with Session(test_db_engine) as db:
        tb, _ = box(db, me.user_id)
        r = call(
            tb,
            "remember_for_this_chat",
            exclude_item_ids=[ids["Black midi skirt"], "not-mine"],
            max_heel_cm=5,
            cover_arms=None,
            avoid_colours=["purple", "not-a-colour"],
        )
        assert r["ruled_out_in_this_chat"] == ["Black midi skirt"]
        assert tb.state["excluded"] == [ids["Black midi skirt"]]
        assert tb.state["session_rules"] == {"max_heel_cm": 5.0, "avoid_colours": ["purple"]}
        assert tb.rule_offer == {"max_heel_cm": 5.0, "avoid_colours": ["purple"]}
        shoes = call(tb, "search_wardrobe", slot="shoes")
        assert "Black stiletto heels" not in {g["title"] for g in shoes["garments"]}
        assert "Black midi skirt" not in {
            g["title"] for g in call(tb, "search_wardrobe", slot="bottom")["garments"]
        }


def test_bad_calls_return_errors_not_exceptions(api, test_db_engine) -> None:
    me = api.sign_up_and_in()
    with Session(test_db_engine) as db:
        tb, _ = box(db, me.user_id)
        assert "error" in json.loads(tb.run("search_wardrobe", "not json"))
        assert "error" in json.loads(tb.run("delete_everything", "{}"))
        assert "error" in json.loads(tb.run("check_outfit", '{"nonsense": 1}'))
        assert "error" in call(tb, "search_wardrobe", slot="hat")
        # Nulls mean "any": they are dropped before the call.
        assert call(tb, "search_wardrobe", query=None, slot=None, limit=None)["total"] == 0
        assert tb.calls[:2] == ["search_wardrobe", "delete_everything"]


# --- the OpenAI agent loop, against a mock client -------------------------------------


def _answer(message: str, looks: int = 0):
    from mylo_api.stylist.schemas import AgentAnswer, Look, Visualisation

    vis = Visualisation(tuck="none", sleeves="as_is", layers_open=False, notes=[])
    return AgentAnswer(
        message=message,
        looks=[Look(name=f"L{i}", item_ids=["a", "b"], why="", tips=[], how_to_wear=vis, stand_ins=[]) for i in range(looks)],
        worth_adding=[], question=None, occasion=None, tone="playful", saved_outfit_id=None,
    )  # fmt: skip


def test_openai_agent_loop() -> None:
    from types import SimpleNamespace as NS

    from mylo_api.stylist import prompts
    from mylo_api.stylist.model import MAX_TOOL_ROUNDS, OpenAIStylistAgent, StylistModelError

    usage = NS(input_tokens=10, output_tokens=5)
    reasoning = NS(type="reasoning", model_dump=lambda **_: {"type": "reasoning", "id": "rs_1"})
    fc = NS(type="function_call", call_id="c1", name="search_wardrobe", arguments='{"slot":"top"}')
    tool_round = NS(output=[reasoning, fc], usage=usage, model="m", output_parsed=None)
    first = _answer("Here you go", looks=1)
    fixed = _answer("Fixed it", looks=1)
    sent: list[dict] = []
    replies = iter([tool_round, NS(output=[], usage=usage, model="m", output_parsed=first),
                    NS(output=[], usage=usage, model="m", output_parsed=fixed)])  # fmt: skip

    def parse(**kwargs):
        sent.append({**kwargs, "input": list(kwargs["input"])})
        return next(replies)

    agent = OpenAIStylistAgent.__new__(OpenAIStylistAgent)
    agent.name, agent._client = "gpt-test", NS(responses=NS(parse=parse))
    from mylo_api.stylist.model import Usage

    agent.usage = Usage()
    reviewed = []

    def review(a):
        reviewed.append(a.message)
        return "Look 1 is missing shoes." if a.message == "Here you go" else None

    out = agent.run(
        context={"now": "Thursday"},
        history=[{"role": "user", "content": "date tonight"}, {"role": "mylo", "content": "ok"}],
        tools=[{"name": "search_wardrobe"}],
        run_tool=lambda n, a: '{"total": 0}',
        review=review,
    )
    assert out.message == "Fixed it"
    assert reviewed == ["Here you go"]  # one review round; show() has the last word
    assert all(s["store"] is False and s["instructions"] == prompts.AGENT for s in sent)
    opening = sent[0]["input"]
    assert opening[0]["role"] == "developer" and '"now": "Thursday"' in opening[0]["content"]
    assert opening[1:] == [
        {"role": "user", "content": "date tonight"},
        {"role": "assistant", "content": "ok"},
    ]
    assert sent[1]["input"][-1] == {
        "type": "function_call_output",
        "call_id": "c1",
        "output": '{"total": 0}',
    }
    # The review went back as a developer note after its own answer.
    assert sent[2]["input"][-1] == {"role": "developer", "content": "Look 1 is missing shoes."}
    assert len(agent.usage.calls) == 3

    # Endless tool calls are cut off: the last round forbids tools.
    sent.clear()

    def stubborn(**kwargs):
        sent.append(kwargs)
        if kwargs.get("tool_choice") == "none":
            return NS(output=[], usage=usage, model="m", output_parsed=fixed)
        return NS(output=[fc], usage=usage, model="m", output_parsed=None)

    agent._client = NS(responses=NS(parse=stubborn))
    out = agent.run(
        context={}, history=[], tools=[], run_tool=lambda n, a: "{}", review=lambda a: None
    )
    assert out.message == "Fixed it" and len(sent) == MAX_TOOL_ROUNDS + 1

    # A failed request is one safe error type.
    def broken(**kwargs):
        raise TimeoutError("network")

    agent._client = NS(responses=NS(parse=broken))
    import pytest

    with pytest.raises(StylistModelError, match="agent: request failed"):
        agent.run(
            context={}, history=[], tools=[], run_tool=lambda n, a: "{}", review=lambda a: None
        )
