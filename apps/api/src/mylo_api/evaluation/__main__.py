"""Run the golden-set evaluation against the real OpenAI analyzer.

    uv run python -m mylo_api.evaluation --dataset ../../eval/golden --repeats 3

Costs one analysis per photo per repeat (about 5k tokens each, as of the
first live run). Reports are written to <dataset>/reports/ (gitignored).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from mylo_api.config import get_settings
from mylo_api.evaluation.harness import render_markdown, run_evaluation, save
from mylo_api.intelligence.analyzer import AnalysisError, get_analyzer


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", type=Path, required=True, help="folder with labels.json")
    parser.add_argument("--repeats", type=int, default=1, help="runs per photo (stability)")
    args = parser.parse_args()
    if not (args.dataset / "labels.json").is_file():
        sys.exit(f"No labels.json in {args.dataset}")
    try:
        analyzer = get_analyzer()
    except AnalysisError as exc:
        sys.exit(str(exc))

    report = run_evaluation(
        args.dataset,
        analyzer,
        repeats=args.repeats,
        max_side=get_settings().analysis_max_side,
        progress=lambda msg: print(f"  analysing {msg}", file=sys.stderr),
    )
    jpath, mpath = save(report, args.dataset / "reports")
    print(render_markdown(report))
    print(f"Saved {jpath} and {mpath}")


if __name__ == "__main__":
    main()
