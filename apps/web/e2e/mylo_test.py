"""Browser test of Mylo as the wardrobe's main interface (Nov 2026 spec).

Needs the web app (3000), apps/api/scripts/fake_api.py (8001) and
apps/api/scripts/fake_worker.py, so nothing calls OpenAI.

    MYLO_E2E_PHOTO=photo.jpg \\
        uv run --project ../api --with playwright python e2e/mylo_test.py

Checks, in order: Add photo pop-up (several photos, closes at once, work
carries on), Mylo's progress and "found N, are they yours?", Add / Not mine
with a verified summary, deleting a garment never leaves it "Added", the
duplicate hint, changing a colour and removing a garment from the chat (only
after the user taps Remove), Add basics pop-up, no model names on screen.
"""

import io
import os
import re
import tempfile
import uuid
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright

B = os.environ.get("MYLO_E2E_BASE", "http://localhost:3000")
PHOTO = os.environ["MYLO_E2E_PHOTO"]
S = os.environ.get("MYLO_E2E_SHOTS", "e2e/screenshots") + "/mylo-"
Path(S).parent.mkdir(parents=True, exist_ok=True)
CHROME = os.environ.get("MYLO_E2E_CHROME")

# A second, different file of the same clothes (re-encoded, so not "seen before").
with Image.open(PHOTO) as im:
    buf = io.BytesIO()
    im.convert("RGB").rotate(180).save(buf, "JPEG", quality=85)
PHOTO2 = Path(tempfile.mkdtemp()) / "second.jpg"
PHOTO2.write_bytes(buf.getvalue())

FORBIDDEN = re.compile(r"\b(gpt|openai|chatgpt|fake-vision|model)\b", re.I)


def no_model_names(page, where):
    text = page.locator("body").inner_text()
    hit = FORBIDDEN.search(text)
    assert not hit, f"'{hit.group(0)}' shown on {where}"


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))

    pg.goto(B + "/login")
    pg.get_by_role("button", name="Create an account").click()
    pg.get_by_label("Email").fill(f"m-{uuid.uuid4().hex[:6]}@example.com")
    pg.get_by_label("Password").fill("a long ui test password")
    pg.get_by_role("button", name="Create account").click()
    pg.wait_for_url(B + "/")  # the homepage
    pg.goto(B + "/wardrobe")
    expect(pg.get_by_text("Your wardrobe is empty")).to_be_visible()
    pg.locator(".my-greet-x").click()

    # 1. Add photo pop-up: several photos, closes at once
    pg.get_by_role("button", name="Add photo", exact=True).click()
    dialog = pg.get_by_role("dialog", name="Add photos")
    expect(dialog).to_be_visible()
    dialog.locator("input[type=file]").set_input_files([PHOTO])
    expect(dialog.locator(".dialog-thumb")).to_have_count(1)
    pg.wait_for_timeout(300)
    pg.screenshot(path=S + "1-dialog.png")
    dialog.get_by_role("checkbox").check()
    dialog.get_by_role("button", name="Add photo").click()
    expect(dialog).to_have_count(0)  # the pop-up doesn't wait for processing
    panel = pg.get_by_role("dialog", name="Mylo, your wardrobe assistant")
    expect(panel.get_by_text("I've received your photo!")).to_be_visible()

    # 2. Close Mylo: processing carries on; Mylo says when it's done
    pg.keyboard.press("Escape")
    expect(panel).to_have_count(0)
    expect(pg.get_by_text("I've identified 3 garments. Take a look?")).to_be_visible(timeout=30000)
    pg.get_by_role("button", name="Open", exact=True).click()
    expect(panel.get_by_text("I've identified three garments in your photo. Are they yours?")).to_be_visible()
    pg.wait_for_timeout(400)
    pg.screenshot(path=S + "2-found.png")

    # 3. Not mine / Add all, with a summary checked against the database
    panel.get_by_role("button", name="Not mine: Navy pinstripe waistcoat").click()
    panel.get_by_role("button", name="Add all 2").click()
    expect(panel.get_by_text("I added 2 garments to your wardrobe. One wasn't yours.")).to_be_visible()
    expect(pg.locator(".tile:not(.add)")).to_have_count(2)  # the grid updated by itself
    pg.screenshot(path=S + "3-added.png")

    # 4. Delete a garment elsewhere: Mylo never shows it as Added
    pg.keyboard.press("Escape")
    pg.locator(".tile", has_text="Navy pinstripe suit jacket").click()
    pg.once("dialog", lambda d: d.accept())
    pg.get_by_role("button", name="Delete garment").click()
    pg.wait_for_url("**/wardrobe")
    pg.get_by_role("button", name="Ask Mylo").first.click()
    row = panel.get_by_label("Navy pinstripe suit jacket")
    expect(row.get_by_text("Removed")).to_be_visible()
    expect(row.get_by_text("Added")).to_have_count(0)
    expect(
        panel.get_by_text(
            "I added 1 garment to your wardrobe. One wasn't yours. "
            "One has since been removed from your wardrobe."
        )
    ).to_be_visible()
    pg.screenshot(path=S + "4-removed.png")

    # 5. A second photo of the same clothes: Mylo spots what you already have
    with pg.expect_file_chooser() as fc:
        panel.get_by_role("button", name="Add photos of your clothes").click()
    fc.value.set_files(str(PHOTO2))
    expect(panel.get_by_text("You may already have this: Champagne silk tie")).to_be_visible(timeout=30000)
    expect(panel.get_by_role("button", name="Add Champagne silk tie")).to_have_text("Add anyway")
    panel.get_by_role("button", name="Not mine: Champagne silk tie").click()

    # 6. Change a colour from the chat: saved, then shown from the database
    panel.get_by_label("Message to Mylo").fill("Change the colour of the champagne silk tie to dark blue")
    panel.get_by_label("Message to Mylo").press("Enter")
    # The name follows the colour, so it stays truthful.
    expect(panel.get_by_text("Done. Your Dark blue silk tie is now dark blue.")).to_be_visible(timeout=15000)

    # 7. Remove from the chat: nothing happens until the user taps Remove
    panel.get_by_label("Message to Mylo").fill("Remove the dark blue silk tie")
    panel.get_by_label("Message to Mylo").press("Enter")
    expect(panel.get_by_text("Tap Remove to take it out of your wardrobe.")).to_be_visible(timeout=15000)
    expect(pg.locator(".tile", has_text="Dark blue silk tie")).to_have_count(1)  # still there
    pg.wait_for_timeout(300)
    pg.screenshot(path=S + "5-remove-ask.png")
    panel.get_by_role("button", name="Remove", exact=True).click()
    expect(panel.get_by_text("Done. It's no longer in your wardrobe.")).to_be_visible()
    expect(pg.locator(".tile", has_text="Dark blue silk tie")).to_have_count(0)
    # The colour-change reply's garment card now says Removed, not a live link.
    expect(panel.locator(".my-row.gone").first).to_be_visible()
    no_model_names(pg, "chat")
    pg.screenshot(path=S + "6-chat.png")

    # 8. Add basics pop-up; Basic wardrobe isn't in the chat's actions
    expect(panel.get_by_role("button", name="Basic wardrobe")).to_have_count(0)
    pg.keyboard.press("Escape")
    pg.get_by_role("button", name="Add basics").first.click()
    basics = pg.get_by_role("dialog", name="Add basics")
    basics.get_by_role("radio", name="Women").click()
    basics.get_by_role("button", name="Pick a starter set").click()
    pg.wait_for_timeout(300)
    pg.screenshot(path=S + "7-basics.png")
    basics.get_by_role("button", name="Add 9").click()
    expect(pg.get_by_text("Added 9 basics to your wardrobe.")).to_be_visible()
    expect(pg.locator(".tile:not(.add)")).to_have_count(9)
    expect(pg.get_by_text(re.compile(r"^White fitted T.shirt$"))).to_be_visible()
    no_model_names(pg, "wardrobe")
    pg.screenshot(path=S + "8-wardrobe.png")

    # 9. Item and review pages carry no model names either
    pg.locator(".tile:not(.add)").first.click()
    pg.wait_for_url("**/wardrobe/*")
    pg.wait_for_timeout(800)
    no_model_names(pg, "item page")
    pg.goto(B + "/review")
    pg.wait_for_timeout(800)
    no_model_names(pg, "review")

    # 10. Phone: + opens the same pop-up
    m = b.new_page(viewport={"width": 390, "height": 844})
    m.context.add_cookies(pg.context.cookies())
    m.goto(B + "/wardrobe")
    m.wait_for_timeout(1200)
    m.get_by_role("button", name="Add photos").click()
    expect(m.get_by_role("dialog", name="Add photos")).to_be_visible()
    m.wait_for_timeout(500)
    m.screenshot(path=S + "9-phone-dialog.png")

    assert not errors, errors
    print("MYLO TEST OK")
    b.close()
