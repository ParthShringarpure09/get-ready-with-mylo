# ruff: noqa: E501 - pose descriptions read better unwrapped
"""Make Mylo's Stylist poses from the homepage render, as one consistent set.

    uv run python scripts/make_mylo_poses.py            # generate for review
    uv run python scripts/make_mylo_poses.py --install  # use the approved ones

1. Builds one reference image from the homepage layers (body, head, hand),
   the same render as the homepage, so every pose starts from it.
2. Asks the image model (the configured `MYLO_OPENAI_IMAGE_MODEL`) for each
   pose with the same character sheet text and transparent background, and
   saves them to apps/web/public/stylist/poses/review/ for you to look at.
   Nine images: roughly $1-3 at current prices. Re-run with `--only reveal`
   to redo one pose.
3. `--install` converts the approved PNGs to small WebPs (max 640 px) and
   writes apps/web/src/lib/mascot-poses.json; the Stylist then crossfades
   between them. Delete a pose's PNG from review/ to keep the interim pose.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
from pathlib import Path

from PIL import Image

from mylo_api.config import get_settings

WEB = Path(__file__).resolve().parents[2] / "web"
LAYERS = [WEB / "public/home" / n for n in ("mylo-body.webp", "mylo-head.webp", "mylo-hand.webp")]
REVIEW = WEB / "public/stylist/poses/review"
OUT = WEB / "public/stylist/poses"
MANIFEST = WEB / "src/lib/mascot-poses.json"

CHARACTER = (
    "The exact same 3D character as the reference image: a friendly young stylist called Mylo with "
    "curly brown hair, round black glasses, a cream shirt with rolled sleeves, a brown apron with a "
    "white M monogram, a yellow measuring tape around his neck and a dark watch. Same proportions, "
    "same face, same soft studio lighting and the same Pixar-like 3D render style. Waist-up, "
    "centred, plain transparent background, no text, no extra characters."
)
POSES = {
    "listening": "Leaning in slightly with a hand on his chin, attentive and warm.",
    "researching": "Looking at a smartphone in one hand, the other hand shading his eyes as if glancing at the sky.",
    "crafting": "Sketching on a small notepad with a pencil, the measuring tape draped over one shoulder.",
    "searching": "Reaching to one side and rummaging through a few clothes on hangers, a hanger in his hand.",
    "hmm": "Scratching his head with one hand, a small glowing lightbulb above his head, a half smile.",
    "tailoring": "Pinning the shoulder of a jacket on a small dressmaker's mannequin beside him, a pin in his mouth.",
    "reveal": "Arms open in a cheerful ta-da gesture, beaming, a few small golden sparkles around him.",
    "celebrate": "A happy little jump with a thumbs up, big smile.",
    "oops": "A sheepish shrug with both palms up and an embarrassed smile.",
}


def reference() -> bytes:
    base = Image.open(LAYERS[0]).convert("RGBA")
    for p in LAYERS[1:]:
        base.alpha_composite(Image.open(p).convert("RGBA"))
    canvas = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    base.thumbnail((1024, 1024))
    canvas.alpha_composite(base, ((1024 - base.width) // 2, (1024 - base.height) // 2))
    buf = io.BytesIO()
    canvas.save(buf, "PNG")
    return buf.getvalue()


def generate(only: list[str] | None) -> None:
    from openai import OpenAI

    s = get_settings()
    if not s.openai_api_key:
        raise SystemExit("Set MYLO_OPENAI_API_KEY in apps/api/.env first.")
    client = OpenAI(api_key=s.openai_api_key, timeout=180)
    REVIEW.mkdir(parents=True, exist_ok=True)
    ref = reference()
    (REVIEW / "_reference.png").write_bytes(ref)
    for state, pose in POSES.items():
        if only and state not in only:
            continue
        print(f"{state}: generating…", flush=True)
        r = client.images.edit(
            model=s.openai_image_model,
            image=[("mylo.png", ref, "image/png")],
            prompt=f"{CHARACTER} Pose: {pose}",
            size="1024x1024",
            background="transparent",
        )
        (REVIEW / f"{state}.png").write_bytes(base64.b64decode(r.data[0].b64_json))
    print(f"Done. Review them in {REVIEW}, delete any you don't like, then run with --install.")


def install() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for png in sorted(REVIEW.glob("*.png")):
        state = png.stem
        if state not in POSES:
            continue
        img = Image.open(png).convert("RGBA")
        img = img.crop(img.getbbox() or (0, 0, img.width, img.height))
        img.thumbnail((640, 640))
        img.save(OUT / f"{state}.webp", "WEBP", quality=86, method=6)
        manifest[state] = f"/stylist/poses/{state}.webp"
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Installed {len(manifest)} poses: {', '.join(manifest) or 'none'}.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--install", action="store_true")
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    install() if a.install else generate(a.only)
