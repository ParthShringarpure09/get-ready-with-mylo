"""Garment image reconstruction provider boundary.

`GarmentImageGenerator` is the interface; `OpenAIImageGenerator` is the
runtime implementation (OpenAI Image API, edit endpoint). Tests use a fake.

The prompt is built only from facts: user corrections first, then attributes
the analysis marked `observed`. Inferred and unknown details are not fed in
as facts; the model is told to keep unseen areas plain rather than invent.
The output is a generated derivative, never presented as a photograph.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Any, Protocol

PROMPT_VERSION = "garment-reconstruction-prompt-v1"

_DETAIL_FIELDS = (
    "pattern",
    "fabric_appearance",
    "lapel",
    "collar",
    "neckline",
    "sleeve_length",
    "heel_height",
    "closure",
    "buttons",
    "pockets",
)
_DRAPED = {
    "T-shirts",
    "Shirts",
    "Polo shirts",
    "Knitwear",
    "Sweatshirts and hoodies",
    "Suit jackets and blazers",
    "Waistcoats",
    "Coats",
    "Jackets",
    "Dresses",
    "Jumpsuits",
}


class ReconstructionError(RuntimeError):
    """Provider call failed or returned unusable output. Message is log-safe."""


@dataclass
class GenerationOutcome:
    image: bytes  # PNG
    model: str
    prompt_version: str = PROMPT_VERSION
    prompt: str = ""


class GarmentImageGenerator(Protocol):
    def generate(self, photo: bytes, crop: bytes, prompt: str) -> GenerationOutcome: ...


def effective_value(field: str, ai: dict[str, Any], user: dict[str, Any]) -> Any:
    """User correction wins; otherwise only an *observed* AI value counts."""
    if field in user:
        u = user[field]
        return u.get("value", u.get("name")) if isinstance(u, dict) else u
    a = ai.get(field)
    if isinstance(a, dict) and a.get("basis") == "observed":
        return a.get("value", a.get("name"))
    return None


def user_hex(user: dict[str, Any]) -> str | None:
    u = user.get("primary_colour")
    return u.get("hex") if isinstance(u, dict) and u.get("hex") else None


def observed_hex(ai: dict[str, Any]) -> str | None:
    a = ai.get("primary_colour") or {}
    return a.get("hex") if a.get("basis") == "observed" else None


def reference_hex(ai: dict[str, Any], user: dict[str, Any]) -> str | None:
    u = user.get("primary_colour")
    if isinstance(u, dict) and u.get("hex"):
        return u["hex"]
    a = ai.get("primary_colour") or {}
    return a.get("hex") if a.get("basis") == "observed" else None


def build_prompt(title: str, category: str, ai: dict[str, Any], user: dict[str, Any]) -> str:
    colour = effective_value("primary_colour", ai, user) or "as in the photo"
    hex_ = reference_hex(ai, user)
    facts = [f"- colour: {colour}" + (f" (approximately {hex_})" if hex_ else "")]
    for field in _DETAIL_FIELDS:
        value = effective_value(field, ai, user)
        if value:
            facts.append(f"- {field.replace('_', ' ')}: {value}")
    others = ", ".join(ai.get("occluded_by") or []) or "any other items"
    presentation = (
        "invisible ghost mannequin, front view"
        if category in _DRAPED
        else "laid flat and neatly straightened, front view"
    )
    return f"""Create a clean e-commerce product photo of ONLY the {category.lower()} \
from the reference photo: "{title}". It is the same physical garment, not a redesign.

Known facts (from the photo and the owner):
{chr(10).join(facts)}

Rules:
- Match the exact colour and brightness of the garment in the photo; do not lighten,
  darken or desaturate it.
- Keep pattern spacing, direction and colour exactly as seen.
- Remove completely: {others}, hangers, people and the background.
- Where other items covered this garment, continue the visible fabric and pattern
  naturally. Do not invent details that are not listed above or visible in the photo
  (no extra buttons, pockets, logos or embellishments); keep unseen areas plain.
- Presentation: freshly pressed, no wrinkles, symmetric, centred, {presentation},
  on a pure white seamless background, soft even studio lighting, no text, no props.
"""


class OpenAIImageGenerator:
    def __init__(self, api_key: str, model: str, size: str, quality: str, timeout: float = 240.0):
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key, timeout=timeout, max_retries=1)
        self.model, self.size, self.quality = model, size, quality

    def generate(self, photo: bytes, crop: bytes, prompt: str) -> GenerationOutcome:
        import base64

        from openai import BadRequestError

        images = [
            ("photo.jpg", io.BytesIO(photo), "image/jpeg"),
            ("garment.jpg", io.BytesIO(crop), "image/jpeg"),
        ]
        kwargs: dict[str, Any] = dict(
            model=self.model,
            image=images,
            prompt=prompt,
            size=self.size,
            quality=self.quality,
            output_format="png",
            input_fidelity="high",
        )
        try:
            try:
                result = self._client.images.edit(**kwargs)
            except BadRequestError as exc:
                if "input_fidelity" not in str(exc):
                    raise
                kwargs.pop("input_fidelity")  # not every image model accepts it
                for _, buf, _ in images:
                    buf.seek(0)
                result = self._client.images.edit(**kwargs)
        except Exception as exc:  # noqa: BLE001
            raise ReconstructionError(f"OpenAI image request failed: {type(exc).__name__}") from exc

        if not result.data or not result.data[0].b64_json:
            raise ReconstructionError("OpenAI returned no image.")
        return GenerationOutcome(
            image=base64.b64decode(result.data[0].b64_json), model=self.model, prompt=prompt
        )


def get_generator() -> GarmentImageGenerator:
    from mylo_api.config import get_settings

    s = get_settings()
    if not s.openai_api_key:
        raise ReconstructionError("MYLO_OPENAI_API_KEY is not set.")
    return OpenAIImageGenerator(
        s.openai_api_key, s.openai_image_model, s.reconstruction_size, s.reconstruction_quality
    )
