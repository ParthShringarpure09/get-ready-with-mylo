# Personal Stylist

**Status:** Implemented 30 Nov 2026. Tested end to end with a rule-based
stand-in model, a fake map and fake weather (API tests and a browser test).
The OpenAI model path, OpenStreetMap and Open-Meteo calls follow the same
interfaces but haven't been run live yet.

**Code:** `apps/api/src/mylo_api/stylist/`, `apps/web/src/components/stylist/`,
`apps/web/src/lib/stylist.ts`, `apps/web/src/lib/mascot.ts`
**Migration:** `b8d0f2a4c6e8_personal_stylist`

The Stylist page is a full-page chat. The user names an occasion; Mylo asks
at most one question, pitches a direction in words, and on "yes" builds the
outfit from the user's own wardrobe. The look appears as a card (flat-lay of
the user's garment pictures, slot rows, why it works, tips) with Save, Swap
and Another look. Saved outfits live on the same page (linked from
Wardrobe).

## The hard rule

Every outfit uses only garments saved in this user's wardrobe, by id:

- retrieval only looks at the user's garments;
- the style step's output schema is built per request with an enum of the
  retrieved ids (the model can't name anything else);
- the deterministic validator rejects any id that isn't this user's
  (another user's, deleted, or made up all look the same: `not_owned`).

Missing pieces appear only as `gaps` (shown as notes, never in the card's
slots or the flat-lay) and an optional "Worth adding to your wardrobe" line.
A wardrobe too small for a full outfit gets a friendly message and a link
to the Wardrobe page, never padding.

## Pipeline (one STYLING_TURN job per message)

| Step | Model? | What | Mascot state, status line |
| --- | --- | --- | --- |
| Understand | yes (structured) | intent, occasion, venue, area, city, time, vibe, tone, one question at most | `researching` |
| Look up | no | venue via OpenStreetMap Nominatim; forecast via Open-Meteo for that place and hour; source and fetch time stored; `contexts` row | `researching`, "Checking the Glasgow weather…" |
| Plan | yes (structured) | the styling brief, before seeing the wardrobe; stored in `styling_briefs` (versioned) | `crafting`, "Sketching your look…" |
| Retrieve | no | per slot: exact, adjacent garment, adjacent colour, rebalanced, gap; blocked reasons kept apart | `searching`, "Raiding your wardrobe…"; `hmm` on a gap |
| Style + validate | yes (structured), then code | model picks from candidates; validator checks ownership, structure, weather, hard rules; one retry with problems; deterministic repair | `tailoring`, "Adding the finishing touches…" |
| Show | yes (streamed text) | persona writes the message from validated facts; outfit saved as GENERATED | `reveal`, "Here's your look ✨" |

Intents: `new_request`, `answer` (to the question), `accept` (build),
`reject` / `another_look` (a different outfit, avoiding the last look's
garments; DISLIKED recorded on reject), `change` (revise the brief; rebuild
if an outfit was shown), `rule` (applies in this chat, offered for saving).
Buttons ("Yes, build it", "Something different", "Another look") skip the
understand step.

**Never guessed:** no place, no weather; a date without a time is forecast
for midday and labelled so; beyond 16 days, "no forecast yet".

**Persona** (`persona.py`) is separate from the styling prompts
(`prompts.py`): playful only when the tone is playful (serious occasions get
none), one opener at most, never about anyone else's looks, no stereotypes,
proportion only in positive terms, stand-ins named honestly.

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
| GET | `/stylist/sessions/{id}` | messages (outfit cards live-checked) and the running turn, if any |
| POST | `/stylist/sessions/{id}/messages` | `{text}` -> 202 `{message, turn_id}`; 409 if a turn is running |
| POST | `/stylist/sessions/{id}/actions` | `{type: accept \| another_look \| reject}` |
| GET | `/stylist/turns/{id}/events` | Server-Sent Events (`status`, `delta`, `message`, `done`); resumable with `Last-Event-ID` or `?after=`; `?stream=false` returns JSON (polling fallback) |
| GET | `/stylist/outfits/{id}/swap-options?slot=` | garments that keep the outfit valid |
| POST | `/stylist/outfits/{id}/swap` | `{slot, item_id}`; deterministic, no model |
| GET | `/outfits` | saved outfits (deleted garments flagged `missing`) |
| GET / PATCH / DELETE | `/outfits/{id}` | view / rename / delete |
| POST | `/outfits/{id}/save`, `/unsave`, `/worn` | save (optional name), remove from saved, wore it again |

## Mascot

`lib/mascot.ts` maps states (`idle`, `listening`, `researching`,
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
| `MYLO_OPENAI_STYLIST_MODEL` | chat model | understand / plan / style |
| `MYLO_OPENAI_STYLIST_REPLY_MODEL` | stylist model | Mylo's messages |
| `MYLO_STYLIST_TURNS_PER_USER_PER_DAY` | 60 | |
| `MYLO_AI_COST_STYLING_TURN_USD` | 0.015 | reserved when the message is accepted |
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
- `tests/test_stylist_chat.py`: both acceptance scenarios, tiny and empty
  wardrobes, serious occasion, rejection, refresh mid-turn (resume, SSE),
  swaps and learning, saved-outfit suggestion, rules stated in chat, model
  misbehaviour (schema + repair), a failed turn, privacy.
- `apps/web/e2e/stylist_test.py`: the same journeys in the browser.
- `tests/stylist_fakes.py`: the stand-in model, map and weather (also used
  by `scripts/fake_worker.py`).

## Not done yet

- Live run with the real models, map and weather; prompt tuning on real
  wardrobes; a golden set for outfit quality.
- Final pose artwork (script ready, needs a run and your approval).
- A generated whole-look image (optional, later).
- Heel height for existing garments is unknown until re-analysed or set by
  hand; under a heel limit, "Heels" without a height are not used.
