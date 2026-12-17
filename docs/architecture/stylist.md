# Personal Stylist

**Status:** Implemented 30 Nov 2026; rebuilt as a tool-using agent on
17 Dec 2026. Tested end to end with a rule-based stand-in agent that drives
the real tools, a fake map and fake weather (API tests and a browser test);
the OpenAI loop is tested against a scripted client. Not yet tuned on live
runs with real wardrobes.

**Code:** `apps/api/src/mylo_api/stylist/`, `apps/web/src/components/stylist/`,
`apps/web/src/lib/stylist.ts`, `apps/web/src/lib/mascot.ts`
**Migration:** `b8d0f2a4c6e8_personal_stylist`

The Stylist page is a chat. The user names an occasion and Mylo goes to
work with his tools: style rules, the wardrobe (searched from several
angles), the venue and forecast, saved looks, and the outfit checker. He
answers with up to three genuinely different looks, flipped with tabs, each
a card of the user's own garment pictures with why it works and tips, plus
Save and Swap. Dress first, ask after: a missing detail becomes one question
at the end of the reply, never a gate before it. "Another look", "More
casual" and "Dressier" follow each reply. Saved outfits live on the same
page (linked from Wardrobe).

## The hard rule

Every outfit uses only garments saved in this user's wardrobe, by id:

- every tool only sees the user's garments;
- the server reviews the agent's answer: each look must pass the
  deterministic validator (which rejects any id that isn't this user's:
  another user's, deleted, or made up all look the same, `not_owned`).
  Failing looks go back to the agent once with the problems; whatever still
  fails is dropped, and if every look fails the user gets an honest message
  instead.

Missing pieces appear only as `gaps` (shown as notes, never in the card's
slots or the flat-lay) and an optional "Worth adding to your wardrobe" line.
A wardrobe too small for a full outfit gets a friendly message and a link
to the Wardrobe page, never padding.

## The agent (one STYLING_TURN job per message)

`pipeline.Turn` gives the agent the chat (last 14 messages, with the looks
each reply showed) and a context note (now, time zone, wearable garment
count, occasion/place/forecast so far, the looks on screen, questions
already asked, the button pressed). The agent (`model.OpenAIStylistAgent`,
OpenAI Responses API, `store=False`, encrypted reasoning passed between
rounds) calls tools until it answers with `AgentAnswer` (`schemas.py`):
`message`, up to three `looks` (name, item ids, why, tips, how to wear,
stand-ins), `worth_adding`, an optional `question`, `occasion`, `tone`,
`saved_outfit_id`. At most 10 tool rounds; the last round forbids tools.

| Tool (`tools.py`) | What | Status line |
| --- | --- | --- |
| `get_style_profile` | hard rules, notes, learned colour preferences, what's ruled out in this chat | "Reading your style rules…" |
| `wardrobe_overview` | wearable counts per slot by category and colour | "Taking stock of your wardrobe…" |
| `search_wardrobe` | filters (slot, categories, colours, formality, season, exclude) + ranking by meaning (pgvector text embeddings) and words; items that break a rule or are unavailable are listed apart with the reason in words | "Looking through your coats and jackets…" |
| `get_garments` | full facts for ids: sleeves/arms, seasons, heel, usable or why not | "Taking a closer look…" |
| `find_place` | OpenStreetMap Nominatim | "Looking up Wonderbar…" |
| `get_weather` | Open-Meteo for that place and hour (a date alone: midday, labelled); stored with source in `contexts`; used by `check_outfit` | "Checking the Glasgow weather…" |
| `get_saved_outfits` | saved looks with their garments | "Checking your saved looks…" |
| `check_outfit` | the validator on a set of ids (slots from categories) | "Checking look 1 against your rules…" |
| `remember_for_this_chat` | garments ruled out, a stated rule (heel, arms, colours): applies now, offered for saving | "Noted…" |

The instructions (`prompts.py`, `stylist-agent-v1`) carry both the method
(rules first, look things up, search from two angles, three different
looks, check every look) and Mylo's voice (two to four sentences, British
English, playful only for playful occasions, calm with no emoji for serious
ones, stand-ins named honestly, no stereotypes, proportion only in positive
terms, never mentions AI). The server also strips emoji from serious-tone
replies.

Each passing look is saved as a GENERATED outfit (`details.look_name`,
explanation, tips, gaps from stand-ins, worth adding, warnings as notes,
how to wear, weather line, prompt and model). Buttons: "Another look"
(neutral ANOTHER_LOOK feedback) and "Something different" (DISLIKED, updates
learning) are actions; other chips are sent as messages.

**Never guessed:** no place, no weather; a date without a time is forecast
for midday and labelled so; beyond 16 days, "no forecast yet".

## Validation (`validate.py`)

Errors (invalid): `not_owned`, `duplicate`, `wrong_slot`, `retired`,
`excluded`, `unavailable`, `too_many`, `structure` (top + bottom, or a
dress/jumpsuit; a second top only as a layer), `rule_heel`,
`rule_heel_unknown` (a "Heels" shoe with no known height), `rule_arms`
(strict: a bare-armed top isn't used even under a jacket), `rule_colour`,
`weather_cold` (at or below 10°C an outer layer if one is owned; at or
below 5°C no shorts or sandals), `weather_hot` (24°C+: no coats),
`weather_wet` (rain 50%+: no sandals).

Warnings (shown as notes): unknown heel height on other shoes, unknown
sleeves when arms must be covered, cold with no coat owned.

## Style rules and learning

- `GET/PUT /stylist/profile`: `max_heel_cm`, `cover_arms`,
  `avoid_colours`, `excluded_items`, `style_notes`. Stored in
  `preference_profiles` as USER_STATED with history. Hard limits.
- Learning (`learn.py`): SAVED +1, WORN +2, SELECTED +1, SWAPPED -0.5,
  DISLIKED -1 per colour family; at |score| >= 2 an INFERRED preference
  `inferred:colour:<family>` with confidence |s|/(|s|+4). Soft only.
  ANOTHER_LOOK and SKIPPED are neutral.

## Endpoints

| Method | Path | |
| --- | --- | --- |
| GET / POST | `/stylist/sessions` | list / start a chat |
| GET | `/stylist/sessions/{id}` | messages (each with its `outfits`, live-checked) and the running turn, if any |
| POST | `/stylist/sessions/{id}/messages` | `{text}` -> 202 `{message, turn_id}`; 409 if a turn is running |
| POST | `/stylist/sessions/{id}/actions` | `{type: another_look \| reject}`; 409 before any looks |
| GET | `/stylist/turns/{id}/events` | Server-Sent Events (`status`, `delta`, `message`, `done`); resumable with `Last-Event-ID` or `?after=`; `?stream=false` returns JSON (polling fallback) |
| GET | `/stylist/outfits/{id}/swap-options?slot=` | garments that keep the outfit valid |
| POST | `/stylist/outfits/{id}/swap` | `{slot, item_id}`; deterministic, no model |
| GET | `/outfits` | saved outfits (deleted garments flagged `missing`) |
| GET / PATCH / DELETE | `/outfits/{id}` | view / rename / delete |
| POST | `/outfits/{id}/save`, `/unsave`, `/worn` | save (optional name), remove from saved, wore it again |

## Mascot

Status events still carry a state (`researching`, `searching`,
`tailoring`, `reveal`, `oops`); the chat shows the line next to the typing
dots. `lib/mascot.ts` maps states (`idle`, `listening`, `researching`,
`crafting`, `searching`, `hmm`, `tailoring`, `reveal`, `celebrate`, `oops`)
to poses. States come from server status events (and the user's own
actions: typing is `listening`, saving is `celebrate`), never timers. Each
is held for at least 600 ms, then the stage jumps to the latest (overtaken
states are dropped, so "searching" never shows after the result). Reduced
motion is respected; layers are preloaded.

**Poses today** are the homepage's layered render with CSS poses and a small
prop. `apps/api/scripts/make_mylo_poses.py` generates the final set from
that render with the image model (one character sheet, nine poses, about
$1-3), for review; `--install` converts the approved ones to WebP and
writes `src/lib/mascot-poses.json`. Rive or Lottie could replace
`MascotStage` the same way without touching the pipeline.

## Running it

The default worker runs styling turns along with everything else. To keep a
long photo analysis from holding up a chat, run a second worker for styling
only:

```bash
uv run python -m mylo_api.worker --kinds STYLING_TURN --poll 0.3
```

| Setting | Default | |
| --- | --- | --- |
| `MYLO_OPENAI_STYLIST_MODEL` | chat model | the agent (about 5-12 calls a reply) |
| `MYLO_STYLIST_TURNS_PER_USER_PER_DAY` | 60 | |
| `MYLO_AI_COST_STYLING_TURN_USD` | 0.015 | reserved when the message is accepted; re-measure after live runs (the agent makes more calls than the old pipeline) |
| `MYLO_STYLIST_TIMEZONE` | Europe/London | reading "tonight at 9" |
| `MYLO_OSM_USER_AGENT` | app name + repo URL | required by OpenStreetMap's usage policy |
| `MYLO_STYLIST_LOOKUPS_ENABLED` | true | off = no venue or weather calls |

## Change control (30 Nov 2026)

Approved with the feature: new tables `styling_sessions` (with `state`),
`styling_messages`, `styling_briefs`, `styling_events`; `outfits.name`,
`details`, `saved_at`, `last_worn_at`; finalised values for outfit status
(GENERATED, SAVED, DISMISSED, ARCHIVED), outfit item role (top, bottom,
one_piece, outer, shoes, bag, accessory), feedback event (LIKED, DISLIKED,
SAVED, UNSAVED, WORN, SKIPPED, SELECTED, SWAPPED, ANOTHER_LOOK), preference
provenance (USER_STATED, INFERRED; confidence 0-1); taxonomy v1 gains
"Tops and blouses" and "Heels"; analysis schema v4 / prompt v6 add
`heel_height`; job kind and ledger operation STYLING_TURN.

## Testing

- `tests/test_stylist_core.py`: validator, style rules with history, saved
  outfits (missing garments flagged), privacy.
- `tests/test_stylist_tools.py`: every tool (filters, rules and
  availability with reasons, other users' garments invisible, weather feeds
  the checker, chat rules), strict tool schemas, bad calls, and the OpenAI
  loop against a scripted client (tool rounds, review round, cap, errors).
- `tests/test_stylist_chat.py`: looks first with the question after, rules
  holding, tiny/empty wardrobes, no occasion, serious tone, another look and
  "something different", "no jeans", refresh mid-turn (resume, SSE), swaps
  and learning, saved-outfit suggestion, rules stated in chat, a misbehaving
  model (reviewed, then dropped), every look failing, search with
  embeddings, a failed turn, privacy.
- `apps/web/e2e/stylist_test.py`: the same journeys in the browser, with
  tabs between looks, on desktop and phone.
- `tests/stylist_fakes.py`: the stand-in agent, map and weather (also used
  by `scripts/fake_worker.py`).

## Not done yet

- Prompt tuning on live runs with real wardrobes; a golden set for outfit
  quality; measured cost per reply.
- `styling_briefs` is no longer written (the agent keeps no separate
  brief); the table stays for older chats.
- Final pose artwork (script ready, needs a run and your approval).
- A generated whole-look image (optional, later). Today each look is shown
  on a fixed mannequin (`Mannequin.tsx`): Mylo product images are cut out
  of their white background in the browser (flood fill from the edges, so
  white garments keep their white) and layered in slot order; garments
  without one are drawn as their illustration in their colour. Jewellery
  and other small accessories aren't drawn; the coat can be taken off.
- Heel height for existing garments is unknown until re-analysed or set by
  hand; under a heel limit, "Heels" without a height are not used.
