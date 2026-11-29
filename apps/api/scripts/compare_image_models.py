"""Compare product-image models side by side on your own garments.

    uv run python scripts/compare_image_models.py --email you@example.com --count 5 \
        --models gpt-image-2:high gpt-image-2.5-sunburst:high

For the newest garments you added from photos, it makes one product image per
model (same photo, crop and prompt as the app uses), scores each with the
app's colour check (ΔE00: lower is closer to your photo; ≤ the pass mark
counts as a match) and writes an HTML page to compare them:

    apps/api/var/compare/<time>/index.html

Read-only for the app: nothing is stored on your garments and nothing shows
in Mylo. It calls OpenAI directly, outside the app's spending cap, so it
prints the estimated cost and asks before spending.
"""

from __future__ import annotations

import argparse
import html
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from mylo_api.config import get_settings
from mylo_api.db.session import SessionLocal
from mylo_api.intelligence import fidelity, reconstruction
from mylo_api.intelligence.reconstruction import OpenAIImageGenerator, ReconstructionError
from mylo_api.media.storage import get_storage
from mylo_api.models.asset import GarmentAsset
from mylo_api.models.category import Category
from mylo_api.models.job import ProcessingJob
from mylo_api.models.media import MediaUpload
from mylo_api.models.user import User
from mylo_api.models.wardrobe import WardrobeItem

# Rough cost per 1024x1536 image (output tokens, Nov 2026), for the warning only.
EST = {
    ("gpt-image-2", "low"): 0.005, ("gpt-image-2", "medium"): 0.041, ("gpt-image-2", "high"): 0.165,
    ("gpt-image-2.5", "low"): 0.005, ("gpt-image-2.5", "medium"): 0.010,
    ("gpt-image-2.5", "high"): 0.041, ("gpt-image-2.5", "xhigh"): 0.074,
    ("gpt-image-2.5", "max"): 0.165,
}  # fmt: skip


def estimate(model: str, quality: str) -> float:
    family = "gpt-image-2.5" if model.startswith("gpt-image-2.5") else model
    return EST.get((family, quality), 0.2) + 0.01  # + the two reference images


def garments(db, email: str, count: int):
    user = db.scalar(select(User).where(User.email == email.lower()))
    if user is None:
        sys.exit(f"No user {email}")
    items = db.scalars(
        select(WardrobeItem)
        .where(WardrobeItem.user_id == user.id, WardrobeItem.source == "PHOTO_CAPTURE")
        .order_by(WardrobeItem.created_at.desc())
        .limit(count)
    ).all()
    out = []
    for item in items:
        crop = db.scalar(
            select(GarmentAsset.object_key)
            .where(GarmentAsset.wardrobe_item_id == item.id, GarmentAsset.asset_type == "ORIGINAL")
            .order_by(GarmentAsset.created_at)
            .limit(1)
        )
        # The source photo is the one the app's own product-image job used.
        upload_id = db.scalar(
            select(ProcessingJob.upload_id)
            .where(
                ProcessingJob.user_id == user.id,
                ProcessingJob.kind == "GARMENT_RECONSTRUCTION",
                ProcessingJob.payload["wardrobe_item_id"].astext == str(item.id),
                ProcessingJob.upload_id.is_not(None),
            )
            .order_by(ProcessingJob.created_at.desc())
            .limit(1)
        )
        upload = db.get(MediaUpload, upload_id) if upload_id else None
        if crop and upload:
            category = db.scalar(select(Category.name).where(Category.id == item.category_id))
            out.append((item, category or "garment", upload.object_key, crop))
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--email", required=True)
    p.add_argument("--count", type=int, default=5)
    p.add_argument(
        "--models",
        nargs="+",
        default=["gpt-image-2:high", "gpt-image-2.5-sunburst:high"],
        help="model:quality pairs",
    )
    p.add_argument("--size", default=get_settings().reconstruction_size)
    p.add_argument("--yes", action="store_true", help="don't ask before spending")
    args = p.parse_args()

    s = get_settings()
    if not s.openai_api_key:
        sys.exit("MYLO_OPENAI_API_KEY is not set.")
    pairs = [m.split(":", 1) if ":" in m else (m, "high") for m in args.models]
    storage = get_storage()

    with SessionLocal() as db:
        rows = garments(db, args.email, args.count)
    if not rows:
        sys.exit("No garments added from photos for that account.")

    cost = sum(estimate(m, q) for m, q in pairs) * len(rows)
    print(f"{len(rows)} garments x {len(pairs)} models = {len(rows) * len(pairs)} images, "
          f"about ${cost:.2f}.")  # fmt: skip
    if not args.yes and input("Go ahead? [y/N] ").strip().lower() != "y":
        sys.exit("Cancelled.")

    out_dir = Path("var/compare") / datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    gens = {(m, q): OpenAIImageGenerator(s.openai_api_key, m, args.size, q) for m, q in pairs}
    table = []
    for item, category, photo_key, crop_key in rows:
        attrs = item.attributes or {}
        ai, user = attrs.get("ai") or {}, attrs.get("user") or {}
        prompt = reconstruction.build_prompt(item.title, category, ai, user)
        photo, crop = storage.get(photo_key), storage.get(crop_key)
        (out_dir / f"{item.id}-crop.jpg").write_bytes(crop)
        cells = []
        for (m, q), gen in gens.items():
            print(f"  {item.title}: {m} {q}…", flush=True)
            started = time.monotonic()
            try:
                result = gen.generate(photo, crop, prompt)
            except ReconstructionError as exc:
                cells.append({"model": f"{m} {q}", "error": str(exc)})
                continue
            secs = time.monotonic() - started
            name = f"{item.id}-{m}-{q}.png"
            (out_dir / name).write_bytes(result.image)
            report = fidelity.colour_fidelity(
                result.image, crop, user_hex=reconstruction.user_hex(user),
                observed_hex=reconstruction.observed_hex(ai), photo=photo,
            )  # fmt: skip
            cells.append({"model": f"{m} {q}", "file": name, "de": report.delta_e,
                          "ok": report.status == "pass", "secs": secs})  # fmt: skip
        table.append((item.title, f"{item.id}-crop.jpg", cells))

    head = "".join(f"<th>{html.escape(f'{m} {q}')}</th>" for m, q in pairs)
    body = ""
    for title, crop_file, cells in table:
        tds = ""
        for c in cells:
            if "error" in c:
                tds += f"<td class=err>{html.escape(c['error'])}</td>"
            else:
                verdict = "colour matches" if c["ok"] else "colour differs"
                tds += (f"<td><img src='{c['file']}'><p class={'ok' if c['ok'] else 'bad'}>"
                        f"ΔE {c['de']} · {verdict} · {c['secs']:.0f}s</p></td>")  # fmt: skip
        body += f"<tr><th>{html.escape(title)}<img src='{crop_file}'></th>{tds}</tr>"
    page = f"""<!doctype html><meta charset=utf-8><title>Image model comparison</title>
<style>body{{font:14px system-ui;margin:24px;color:#17171c}}table{{border-collapse:collapse}}
td,th{{border:1px solid #e8e8ec;padding:10px;vertical-align:top;text-align:left;width:300px}}
img{{width:100%;display:block;background:#f4f4f6;margin-top:6px}}th img{{width:140px}}
.ok{{color:#167a3c}}.bad{{color:#b3261e}}.err{{color:#b3261e}}</style>
<h1>Product image comparison</h1><p>Left: the crop from your photo. ΔE00 is the colour
difference to it (lower is closer).</p>
<table><tr><th>Garment</th>{head}</tr>{body}</table>"""
    (out_dir / "index.html").write_text(page)
    print(f"Open {out_dir.resolve() / 'index.html'}")


if __name__ == "__main__":
    main()
