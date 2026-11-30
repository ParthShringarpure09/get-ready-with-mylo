# Homepage guide chat ("Mylo explains Mylo")

**Status:** Implemented and tested with a stand-in model (30 Nov 2026). The real call (`OpenAIGuideModel`) follows the same pattern as the wardrobe assistant but hasn't been run live yet.
**Code:** `apps/api/src/mylo_api/guide/`, `apps/web/src/components/guide/`
**Migration:** `apps/api/alembic/versions/a3c5e7f9b1d6_guide_chat_operation.py`

On the homepage, Mylo is a guide to the platform, not the wardrobe chat. It
welcomes visitors, explains what Mylo does and what's coming, and has a
**For employers** mode that explains how Mylo was designed and built.

## Kept apart from the wardrobe chat

| | Homepage guide | Wardrobe chat |
| --- | --- | --- |
| Where | `/` only | every other page |
| Endpoint | `POST /api/v1/guide/chat` | `POST /api/v1/assistant/chat` |
| Instructions | `guide/model.py`, per mode | `assistant/model.py` |
| Tools / data | none; it can't read any wardrobe | five wardrobe tools, owner-scoped |
| Knowledge | `guide/knowledge/product.md` (welcome) or `project.md` (for employers) | tool results |
| History | browser session, per mode (`mylo-guide:<user>`) | browser session (`mylo-chat:<user>`) |
| Controls | text only, "For employers", New chat | photos, receipts, review, garment cards |
| Daily limit / ledger | 40 per user / `GUIDE_CHAT` ($0.005 estimate) | 50 per user / `ASSISTANT_CHAT` |

Wardrobe actions started on the homepage (adding photos from the wardrobe
preview, the search button) continue in the wardrobe chat on `/wardrobe`.
Moving between the homepage and other pages closes whichever chat was open.

## Grounding

Each question is sent with the mode's knowledge file inside the
instructions (about 1k tokens for welcome, 5k for employers). The model must
answer only from it, say plainly when something isn't covered, never call a
planned feature available, and (in employer mode) mark status as built,
partly built or planned. Structured output: `{reply, suggestions}`. `store=False`.

`project.md` is written from the repository. **Keep it current:**
`tests/test_guide.py::test_project_dossier_matches_the_code` fails when the
default models, prompt or schema version, category count, daily limits,
monthly cap or number of migrations in the code stop matching the dossier,
and checks that the feature table uses only Built / Partly built / Planned
and lists Stylist, Travel and News as planned.

## Behaviour in the app

- First homepage visit in a session, on screens 1024 px and wider: the
  guide opens by itself after about 1.5 s with its welcome. Phones get a small
  hello card in the corner instead ("Ask me anything about Mylo.", Chat).
- Starter questions under each welcome; later, up to three follow-ups the
  model suggests.
- "For employers" switches mode (own welcome, own conversation); the back
  arrow or "Back to welcome" returns. "New chat" clears the current mode.
- Replies support paragraphs, lists, bold and code, rendered as React
  elements (never as HTML).

## Configuration

| Setting | Default | Meaning |
| --- | --- | --- |
| `MYLO_OPENAI_GUIDE_MODEL` | empty (the chat model) | Model for the guide |
| `MYLO_GUIDE_MESSAGES_PER_USER_PER_DAY` | `40` | Daily question limit |
| `MYLO_AI_COST_GUIDE_MESSAGE_USD` | `0.005` | Per-question estimate for the spending cap |

## Testing

- `tests/test_guide.py`: both modes, ledger rows, limits, cap and provider
  errors, input validation, sign-in and key, the OpenAI call (grounded, no
  tools, `store=False`), separate knowledge per mode, and the dossier check.
- `apps/web/e2e/guide_test.py`: auto-open and welcome, no wardrobe controls,
  a question, employer mode and back, New chat, the phone hello card.
- `apps/api/scripts/fake_api.py` answers guide questions from the knowledge
  files (best-matching section), for clicking through without a key.

## Limits

- Signed-in only, like the rest of the app. A public landing page (so
  employers can try it without an account) would need its own abuse limits
  (per IP) and is not built.
- Answers are as good as the knowledge files; they are not checked against
  the code beyond the dossier test.
