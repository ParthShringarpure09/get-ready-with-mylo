"""Evaluation harness: scoring logic and an end-to-end run with a fake analyzer."""

from __future__ import annotations

import json

from capture_helpers import FORMALWEAR, FakeAnalyzer, make_photo
from mylo_api.evaluation.harness import (
    LabelFile,
    LabelGarment,
    LabelPhoto,
    render_markdown,
    run_evaluation,
    save,
    score_run,
    summarise,
)

LABELS = LabelPhoto(
    file="look.jpg",
    garments=[
        LabelGarment(
            name="jacket",
            category="Suit jackets and blazers",
            visibility="full",
            colour_hex="#1e2433",
            details={"buttons": "not_visible"},
        ),
        LabelGarment(
            name="waistcoat", category="Waistcoats", visibility="minimal", colour_hex="#1e2433"
        ),
        LabelGarment(name="tie", category="Ties", visibility="full", colour_hex="#e8d9c4"),
        LabelGarment(name="belt", category="Belts", visibility="partial"),
    ],
)


def test_scores_recall_category_colour_and_visibility() -> None:
    run = score_run(LABELS, FORMALWEAR.model_copy(deep=True).garments, run=1)
    by = {g.label: g for g in run.garments}
    assert by["jacket"].found and by["jacket"].category_correct
    assert by["tie"].colour_delta_e == 0.0
    assert by["waistcoat"].visibility_correct  # fake says minimal, label says minimal
    assert not by["belt"].found  # nothing predicted for it
    assert run.false_positives == []
    s = summarise([run])
    assert s["recall_pct"] == 75.0 and s["precision_pct"] == 100.0


def test_hidden_detail_reported_as_observed_is_a_hallucination() -> None:
    garments = FORMALWEAR.model_copy(deep=True).garments
    garments[0].buttons.value, garments[0].buttons.basis = "one button", "observed"
    run = score_run(LABELS, garments, run=1)
    jacket = next(g for g in run.garments if g.label == "jacket")
    assert jacket.hallucinated_fields == ["buttons"]
    assert summarise([run])["hallucinated_details"] == 1


def test_extra_predictions_lower_precision() -> None:
    only_tie = LabelPhoto(file="x.jpg", garments=[LABELS.garments[2]])
    run = score_run(only_tie, FORMALWEAR.model_copy(deep=True).garments, run=1)
    assert len(run.false_positives) == 2
    assert summarise([run])["precision_pct"] == 33.3


def test_stability_across_repeats() -> None:
    full = FORMALWEAR.model_copy(deep=True).garments
    missing_waistcoat = [g for g in full if g.category != "Waistcoats"]
    runs = [score_run(LABELS, full, 1), score_run(LABELS, missing_waistcoat, 2)]
    s = summarise(runs)
    # jacket + tie stable (found twice), belt stable (missed twice), waistcoat flips.
    assert s["stable_detection_pct"] == 75.0


def test_end_to_end_run_writes_reports(tmp_path) -> None:
    (tmp_path / "look.jpg").write_bytes(make_photo())
    (tmp_path / "labels.json").write_text(LabelFile(photos=[LABELS]).model_dump_json(indent=2))
    analyzer = FakeAnalyzer()
    report = run_evaluation(tmp_path, analyzer, repeats=2)
    assert analyzer.calls == 2
    assert report["summary"]["runs"] == 2 and report["model"] == "fake-vision-model"
    assert report["summary"]["tokens"] == {"input": 2000, "output": 1000}
    jpath, mpath = save(report, tmp_path / "reports")
    assert json.loads(jpath.read_text())["summary"]["recall_pct"] == 75.0
    md = mpath.read_text()
    assert "missed **belt**" in md and "| Garments found (recall, %) | 75.0 |" in md
    assert render_markdown(report) == md


def test_repo_golden_labels_are_valid() -> None:
    from pathlib import Path

    path = Path(__file__).resolve().parents[3] / "eval" / "golden" / "labels.json"
    labels = LabelFile.model_validate_json(path.read_text())
    assert labels.photos and all(p.garments for p in labels.photos)
