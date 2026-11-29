# Golden evaluation set

Photos of real garments with hand-written labels, used to measure the garment
analysis instead of judging it by eye. Re-run whenever the model or prompt changes.

## Add a photo

1. Copy the photo into this folder. Photos are gitignored: they're personal.
2. Add an entry to `labels.json`: every garment a person can identify, its
   category (one of the 28 v1 leaf categories), visibility
   (`full`/`mostly`/`partial`/`minimal`), the colour **as a person sees it**,
   and any details. Mark details that cannot be seen as `"not_visible"`; the
   evaluation counts it as a hallucination if the model reports them as observed.

Aim for about 30 varied photos: single items, layered outfits, flat lays,
hangers, poor light, patterns, accessories.

## Run

```bash
cd apps/api
cp ../../openai-garment-intelligence/data/input/formalwear_test.jpeg ../../eval/golden/
uv run python -m mylo_api.evaluation --dataset ../../eval/golden --repeats 3
```

Reports are written to `eval/golden/reports/` (gitignored). Each analysis costs
about 5k tokens.
