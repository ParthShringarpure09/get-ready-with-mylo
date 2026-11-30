"""Garment analysis provider boundary.

`GarmentAnalyzer` is the interface; `OpenAIGarmentAnalyzer` is the only
runtime implementation (approved provider). Tests use a fake. Replacing the
provider means writing one class that returns `AnalysisOutcome`.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from typing import Protocol

from mylo_api.intelligence.schemas import GarmentAnalysis

PROMPT_VERSION = "garment-analysis-prompt-v6"  # v5: short_name; v6: heel_height

ANALYSIS_INSTRUCTIONS = """\
You are the garment-analysis stage of a digital-wardrobe app. You describe
clothing in a user's own photo so it can be catalogued.

List every distinct wearable item (clothing, footwear, accessories). Ignore
hangers, furniture, bedding, duvets, towels, cushions, curtains and packaging.
Include items that are only partly visible or cut off by the frame, and say so
via `visibility` and `cut_off_by_frame`. Do not merge layered items: a jacket,
the waistcoat under it and a tie on top are three garments.

The user photographs the clothes they want to catalogue. Set
`is_main_subject: true` for those: items laid out, hung or held up, and
everything worn by a person who is the focus of the photo (a selfie, a mirror
shot, a fashion or holiday photo). Who the person is does not matter. Set it to
`false` only for incidental items: what the photographer or a bystander is
wearing at the edge of the frame (feet in sandals, a trouser leg, a sleeve)
while other clothes are the focus, and items far in the background. When in
doubt, use `true`.

Honesty rules (most important):
- `basis: "observed"` only for things clearly visible in this photo.
- `basis: "inferred"` for reasoning beyond the pixels (formality, fit, season,
  likely fabric). Never present an inference as observed.
- `basis: "unknown"` with `value: null` when you cannot tell. Hidden parts are
  unknown: if buttons are covered, buttons are unknown, never a guess.
- Never state exact fabric composition; describe what the fabric looks like.
- Colour names should be specific (e.g. "navy", not "dark"); give a hex
  approximation of the dominant colour as seen. For greys and other muted
  colours, say which way they lean (e.g. "olive grey", "blue-grey",
  "taupe"); call something plain grey or charcoal only if it is neutral.
- Each visible detail belongs to exactly one garment. Where garments overlap
  (e.g. a button where a jacket opens over a waistcoat), decide which garment
  it is on; if you cannot tell, mark it `unknown` on both. Never count the
  same button, pocket or pattern area for two garments.
- `bbox`: tight box around the garment, normalised 0-1, origin top-left.
- `category`: the closest category from the allowed list. Blouses, camis,
  bodysuits and other dressy tops are "Tops and blouses"; shoes with a raised
  heel (court shoes, sandals or boots with a heel of 5 cm or more) are
  "Heels" unless they are clearly boots.
- `heel_height` (shoes only; otherwise unknown): "flat" (under 1.5 cm), "low"
  (up to about 4.5 cm), "mid" (about 4.5-8 cm) or "high" (over 8 cm),
  usually `inferred`. Unknown if the heel can't be seen.
- `name`: a full descriptive name ("Navy pinstripe single-breasted suit jacket").
  `short_name`: what a person would call it, 2-4 words, colour first
  ("Navy pinstripe blazer", "Champagne silk tie", "Olive quarter-zip jumper").

Descriptions: `visual` and `construction` use observed facts only, and say
"not visible" for hidden parts. `styling` may use inferred information.
Write plain British English.
"""


@dataclass
class AnalysisOutcome:
    analysis: GarmentAnalysis
    model: str
    prompt_version: str = PROMPT_VERSION
    usage: dict[str, int] = field(default_factory=dict)


class AnalysisError(RuntimeError):
    """Provider call failed or returned unusable output. Message is log-safe."""


class GarmentAnalyzer(Protocol):
    def analyse(self, jpeg: bytes) -> AnalysisOutcome: ...


class OpenAIGarmentAnalyzer:
    def __init__(self, api_key: str, model: str, timeout: float = 120.0) -> None:
        from openai import OpenAI  # imported lazily so tests never need the SDK configured

        self._client = OpenAI(api_key=api_key, timeout=timeout, max_retries=2)
        self.model = model

    def analyse(self, jpeg: bytes) -> AnalysisOutcome:
        data_url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
        try:
            response = self._client.responses.parse(
                model=self.model,
                instructions=ANALYSIS_INSTRUCTIONS,
                input=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "input_text", "text": "Analyse the garments in this photo."},
                            {"type": "input_image", "image_url": data_url},
                        ],
                    }
                ],
                text_format=GarmentAnalysis,
                # Don't keep user photos on the provider side beyond the call.
                store=False,
            )
        except Exception as exc:  # noqa: BLE001 - surface as one safe error type
            raise AnalysisError(f"OpenAI request failed: {type(exc).__name__}") from exc

        parsed = response.output_parsed
        if parsed is None:
            raise AnalysisError("OpenAI returned no parsable analysis (refusal or empty).")
        usage = {}
        if response.usage is not None:
            usage = {
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
            }
        return AnalysisOutcome(analysis=parsed, model=response.model or self.model, usage=usage)


def get_analyzer() -> GarmentAnalyzer:
    from mylo_api.config import get_settings

    settings = get_settings()
    if not settings.openai_api_key:
        raise AnalysisError("MYLO_OPENAI_API_KEY is not set.")
    return OpenAIGarmentAnalyzer(settings.openai_api_key, settings.openai_vision_model)
