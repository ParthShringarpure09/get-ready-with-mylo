# Add garments from a receipt

Approved 29 Nov 2026. People photograph or screenshot a receipt or an online
order confirmation; Mylo lists the clothes on it; they tick what to keep.

## Flow

1. `POST /receipts/read` with the image. Checks, in order: AI consent on the
   profile (`ai_processing_consent`), a real image (re-encoded, metadata
   stripped, same limits as photo uploads), the daily limit (20), the monthly
   AI budget (`RECEIPT_READING`, $0.02 estimate).
2. One Structured Outputs call (`OPENAI_RECEIPT_MODEL`, default the vision
   model) with `store=False`. Instructions: wearable items only; colour only
   when the receipt states it; no SKU numbers.
3. The answer goes back to the browser. **Nothing is stored**: not the image,
   not the reading. Lines with an unknown category are dropped; colour hexes
   that aren't `#rrggbb` are dropped.
4. `POST /receipts/add` with the ticked lines creates ordinary manual items:
   colour as the owner's data (`attributes.user.primary_colour`), purchase
   details in `attributes.purchase` (store, date, size, price, currency),
   `attributes.art_kind` for the drawing, `provenance.source = "receipt"`.
   Embeddings are queued as for any new item, so Mylo and search find them.

## Privacy by schema

The model's output schema (`ReceiptReading`, `ReceiptLine`) has no field for
names, addresses, card, account or order numbers, so they cannot come back
even when they are printed on the receipt. A test keeps it that way.

## Not yet

- PDFs and email forwarding (images and screenshots only for now).
- Product images for receipt items: they get a drawing in their colour.
  Matching the shop's product photo is a possible later step.
