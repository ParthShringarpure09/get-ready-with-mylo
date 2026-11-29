"""Golden-set evaluation of garment analysis.

Measures what the first live runs showed by eye, across many photos:
- did it find each real garment (recall) and only real ones (precision)?
- right category? right visibility?
- colour: ΔE00 between the predicted hex and the labelled hex
- hallucination: a detail the label says is NOT visible, reported as observed
- stability: is the same garment found in every repeat run? (On 29 Nov a
  waistcoat found in one run was missing from the next.)

Labels live next to the photos in `labels.json` (format: `LabelFile`).
Matching is by category first, then nearest colour, so no bounding boxes
need labelling.
"""

from __future__ import annotations

import json
import statistics
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from mylo_api.intelligence.analyzer import AnalysisOutcome, GarmentAnalyzer
from mylo_api.intelligence.fidelity import delta_e_2000, hex_to_lab
from mylo_api.intelligence.schemas import ANALYSIS_SCHEMA_VERSION, Garment, LeafCategory
from mylo_api.media import images

NOT_VISIBLE = "not_visible"


# --- label format --------------------------------------------------------------


class LabelGarment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    category: LeafCategory
    visibility: Literal["full", "mostly", "partial", "minimal"]
    colour_hex: str | None = None  # as a person would describe it, not raw pixels
    # field -> expected value, or "not_visible" where it can't be seen.
    # Values are free text (checked by a person in the report); "not_visible"
    # is checked automatically for hallucinations.
    details: dict[str, str] = Field(default_factory=dict)


class LabelPhoto(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file: str
    garments: list[LabelGarment]
    notes: str = ""


class LabelFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str = "golden-v1"
    photos: list[LabelPhoto]


# --- scoring -------------------------------------------------------------------


@dataclass
class GarmentScore:
    label: str
    found: bool
    category_correct: bool = False
    visibility_correct: bool = False
    colour_delta_e: float | None = None
    hallucinated_fields: list[str] = field(default_factory=list)
    predicted_name: str | None = None


@dataclass
class RunScore:
    photo: str
    run: int
    garments: list[GarmentScore]
    false_positives: list[str]
    input_tokens: int = 0
    output_tokens: int = 0


def _colour_distance(pred: Garment, label: LabelGarment) -> float | None:
    if not (label.colour_hex and pred.primary_colour.hex):
        return None
    try:
        return delta_e_2000(hex_to_lab(pred.primary_colour.hex), hex_to_lab(label.colour_hex))
    except ValueError:
        return None


def score_run(photo: LabelPhoto, predicted: list[Garment], run: int) -> RunScore:
    unmatched = list(predicted)
    scores: list[GarmentScore] = []
    # Labels with a unique category are matched first, so ambiguous pairs
    # (two jackets) are resolved by colour among what's left.
    for label in sorted(
        photo.garments, key=lambda g: sum(x.category == g.category for x in photo.garments)
    ):
        same = [p for p in unmatched if p.category == label.category]
        pool = same or unmatched  # fall back: found, but under another category
        if not pool:
            scores.append(GarmentScore(label=label.name, found=False))
            continue
        best = min(pool, key=lambda p: _colour_distance(p, label) or 0.0)
        unmatched.remove(best)
        hallucinated = [
            f
            for f, expected in label.details.items()
            if expected == NOT_VISIBLE
            and getattr(getattr(best, f, None), "basis", None) == "observed"
        ]
        scores.append(
            GarmentScore(
                label=label.name,
                found=True,
                category_correct=best.category == label.category,
                visibility_correct=best.visibility == label.visibility,
                colour_delta_e=(
                    round(d, 2) if (d := _colour_distance(best, label)) is not None else None
                ),
                hallucinated_fields=hallucinated,
                predicted_name=best.name,
            )
        )
    return RunScore(
        photo=photo.file, run=run, garments=scores, false_positives=[p.name for p in unmatched]
    )


def summarise(runs: list[RunScore]) -> dict:
    garments = [g for r in runs for g in r.garments]
    found = [g for g in garments if g.found]
    n_pred = sum(len([g for g in r.garments if g.found]) + len(r.false_positives) for r in runs)
    des = [g.colour_delta_e for g in found if g.colour_delta_e is not None]
    halluc = sum(len(g.hallucinated_fields) for g in found)

    # Stability: per (photo, label), was it found in every repeat?
    by_key: dict[tuple[str, str], list[bool]] = {}
    for r in runs:
        for g in r.garments:
            by_key.setdefault((r.photo, g.label), []).append(g.found)
    multi = {k: v for k, v in by_key.items() if len(v) > 1}

    def pct(n: int, d: int) -> float | None:
        return round(100 * n / d, 1) if d else None

    return {
        "photos": len({r.photo for r in runs}),
        "runs": len(runs),
        "labelled_garments": len({(r.photo, g.label) for r in runs for g in r.garments}),
        "recall_pct": pct(len(found), len(garments)),
        "precision_pct": pct(len(found), n_pred),
        "category_accuracy_pct": pct(sum(g.category_correct for g in found), len(found)),
        "visibility_accuracy_pct": pct(sum(g.visibility_correct for g in found), len(found)),
        "colour_delta_e_median": round(statistics.median(des), 2) if des else None,
        "colour_within_10_pct": pct(sum(d <= 10 for d in des), len(des)),
        "hallucinated_details": halluc,
        "stable_detection_pct": (
            pct(sum(all(v) or not any(v) for v in multi.values()), len(multi)) if multi else None
        ),
        "tokens": {
            "input": sum(r.input_tokens for r in runs),
            "output": sum(r.output_tokens for r in runs),
        },
    }


# --- running -------------------------------------------------------------------


def run_evaluation(
    dataset: Path,
    analyzer: GarmentAnalyzer,
    *,
    repeats: int = 1,
    max_side: int = 2048,
    progress: Callable[[str], None] = lambda _: None,
) -> dict:
    labels = LabelFile.model_validate_json((dataset / "labels.json").read_text())
    runs: list[RunScore] = []
    model = prompt = None
    for photo in labels.photos:
        raw = (dataset / photo.file).read_bytes()
        jpeg = images.normalise_upload(raw, max_bytes=10**9, max_pixels=10**9).data
        small = images.downscale_jpeg(jpeg, max_side)
        for i in range(repeats):
            progress(f"{photo.file} run {i + 1}/{repeats}")
            outcome: AnalysisOutcome = analyzer.analyse(small)
            model, prompt = outcome.model, outcome.prompt_version
            kept = [g for g in outcome.analysis.garments if g.is_main_subject]
            score = score_run(photo, kept, i + 1)  # what the app catalogues
            score.input_tokens = outcome.usage.get("input_tokens", 0)
            score.output_tokens = outcome.usage.get("output_tokens", 0)
            runs.append(score)
    return {
        "dataset": labels.version,
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "model": model,
        "prompt_version": prompt,
        "schema_version": ANALYSIS_SCHEMA_VERSION,
        "repeats": repeats,
        "summary": summarise(runs),
        "runs": [asdict(r) for r in runs],
    }


def render_markdown(report: dict) -> str:
    s = report["summary"]
    lines = [
        f"# Garment analysis evaluation ({report['date']})",
        "",
        f"Model `{report['model']}`, prompt `{report['prompt_version']}`, "
        f"dataset `{report['dataset']}`: {s['photos']} photos, "
        f"{s['labelled_garments']} labelled garments, {report['repeats']} run(s) each.",
        "",
        "| Metric | Value |",
        "| --- | --- |",
    ]
    for key, label in [
        ("recall_pct", "Garments found (recall, %)"),
        ("precision_pct", "Found garments that are real (precision, %)"),
        ("category_accuracy_pct", "Correct category (%)"),
        ("visibility_accuracy_pct", "Correct visibility (%)"),
        ("colour_delta_e_median", "Colour ΔE00 vs label (median)"),
        ("colour_within_10_pct", "Colour within ΔE 10 (%)"),
        ("hallucinated_details", "Hidden details reported as observed (count)"),
        ("stable_detection_pct", "Detected consistently across repeats (%)"),
    ]:
        value = s[key]
        lines.append(f"| {label} | {'n/a' if value is None else value} |")
    lines += ["", "## Misses and hallucinations", ""]
    for r in report["runs"]:
        for g in r["garments"]:
            if not g["found"]:
                lines.append(f"- {r['photo']} run {r['run']}: missed **{g['label']}**")
            elif g["hallucinated_fields"]:
                lines.append(
                    f"- {r['photo']} run {r['run']}: {g['label']} reported hidden "
                    f"{', '.join(g['hallucinated_fields'])} as observed"
                )
        for fp in r["false_positives"]:
            lines.append(f"- {r['photo']} run {r['run']}: extra garment **{fp}**")
    return "\n".join(lines) + "\n"


def save(report: dict, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"eval-{report['date'].replace(':', '')}"
    jpath, mpath = out_dir / f"{stem}.json", out_dir / f"{stem}.md"
    jpath.write_text(json.dumps(report, indent=2))
    mpath.write_text(render_markdown(report))
    return jpath, mpath
