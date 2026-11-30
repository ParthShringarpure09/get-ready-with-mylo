"""Browser smoke test of the whole garment flow.

Needs: the API (port 8001), the web app (port 3000) and
apps/api/scripts/fake_worker.py running. See apps/web/README.md.

    MYLO_E2E_PHOTO=path/to/photo.jpg uv run --with playwright python e2e/smoke_test.py
"""

import os
import time
import uuid
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MYLO_E2E_BASE", "http://localhost:3000")
PHOTO = os.environ["MYLO_E2E_PHOTO"]
SHOTS = Path(os.environ.get("MYLO_E2E_SHOTS", "e2e/screenshots"))
SHOTS.mkdir(parents=True, exist_ok=True)
CHROME = os.environ.get("MYLO_E2E_CHROME")  # optional: path to a Chrome binary
email = f"ui-{uuid.uuid4().hex[:6]}@example.com"

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))

    page.goto(f"{BASE}/wardrobe")
    page.wait_for_url("**/login")
    page.screenshot(path=str(SHOTS / "1-login.png"))
    page.get_by_role("button", name="Create an account").click()
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password").fill("a long ui test password")
    page.get_by_role("button", name="Create account").click()
    page.wait_for_url(f"{BASE}/")  # signing in lands on the homepage
    expect(page.get_by_role("heading", name="Hi! I’m Mylo")).to_be_visible()
    expect(page.get_by_text("0 items")).to_be_visible()
    page.screenshot(path=str(SHOTS / "2-home.png"))
    page.get_by_role("navigation", name="Main").get_by_role("link", name="Wardrobe").click()
    page.wait_for_url("**/wardrobe")
    expect(page.get_by_text("Your wardrobe is empty")).to_be_visible()
    page.screenshot(path=str(SHOTS / "2-empty-wardrobe.png"))

    # Add photo pop-up (e2e/mylo_test.py covers Mylo's side in detail)
    page.get_by_role("button", name="Add photo", exact=True).click()
    dialog = page.get_by_role("dialog", name="Add photos")
    dialog.locator("input[type=file]").set_input_files(PHOTO)
    dialog.get_by_role("checkbox").check()
    dialog.get_by_role("button", name="Add photo").click()
    expect(page.get_by_text("Are they yours?")).to_be_visible(timeout=30000)
    page.screenshot(path=str(SHOTS / "3-upload-done.png"))
    page.keyboard.press("Escape")

    page.goto(f"{BASE}/review")  # the full-page review, for editing details
    expect(page.get_by_role("article")).to_have_count(3)
    page.screenshot(path=str(SHOTS / "4-review.png"), full_page=True)
    tie = page.get_by_role("article", name="Champagne silk tie")
    tie.get_by_role("button", name="Add to wardrobe").click()
    expect(page.get_by_text("Added “Champagne silk tie” to your wardrobe.")).to_be_visible()
    waist = page.get_by_role("article", name="Navy pinstripe waistcoat")
    waist.get_by_role("button", name="Discard").click()
    expect(page.get_by_role("article")).to_have_count(1)
    page.get_by_role("article").get_by_role("button", name="Add to wardrobe").click()
    expect(page.get_by_text("Nothing waiting for review")).to_be_visible()

    time.sleep(4)  # let the worker generate images + embeddings
    page.get_by_role("link", name="Wardrobe", exact=True).click()
    expect(page.locator(".tile:not(.add)")).to_have_count(2)
    page.wait_for_timeout(800)
    page.screenshot(path=str(SHOTS / "5-wardrobe.png"), full_page=True)

    page.locator(".tile", has_text="Champagne silk tie").click()
    expect(page.get_by_role("button", name="Your photo")).to_be_visible()
    page.wait_for_timeout(1000)
    page.screenshot(path=str(SHOTS / "6-item-generated.png"), full_page=True)
    page.get_by_role("button", name="Your photo").click()
    page.wait_for_timeout(500)
    page.screenshot(path=str(SHOTS / "7-item-photo.png"))
    page.get_by_label("Availability").select_option("IN_LAUNDRY")
    expect(page.get_by_text("Availability updated.")).to_be_visible()

    # Search has its own page no more: it lives in Mylo.
    expect(page.get_by_role("link", name="Search")).to_have_count(0)

    # mobile
    m = browser.new_page(viewport={"width": 390, "height": 844})
    m.context.add_cookies(page.context.cookies())
    m.goto(f"{BASE}/wardrobe")
    m.wait_for_timeout(1000)
    m.screenshot(path=str(SHOTS / "9-mobile.png"), full_page=True)

    # basic wardrobe: tick a few everyday pieces, no photos (Wardrobe page pop-up)
    page.goto(f"{BASE}/wardrobe")
    page.get_by_role("button", name="Add basics").first.click()
    basics = page.get_by_role("dialog", name="Add basics")
    basics.get_by_role("radio", name="Mix").click()
    basics.get_by_role("group", name="Crew-neck T-shirt colours").get_by_role(
        "button", name="white", exact=True
    ).click()
    basics.get_by_role("group", name="Jeans colours", exact=True).get_by_role(
        "button", name="blue", exact=True
    ).click()
    basics.get_by_role("button", name="Add 2").click()
    expect(page.get_by_text("Added 2 basics to your wardrobe.")).to_be_visible()
    expect(page.locator(".tile:not(.add)")).to_have_count(4)
    page.screenshot(path=str(SHOTS / "12-basics-added.png"))

    # account: export, then delete (also cleans up the test user)
    page.get_by_role("button", name="Your account").click()
    page.get_by_role("menuitem", name="Account and data").click()
    page.wait_for_url("**/account")
    page.get_by_label("Name").fill("Pa")
    page.get_by_role("button", name="Save name").click()
    expect(page.get_by_text("Name saved.")).to_be_visible()

    # Mylo panel opens with the saved name (⌘K / Ctrl+K)
    page.keyboard.press("Control+k")
    expect(page.locator(".my-panel")).to_be_visible()
    expect(page.locator(".my-hello")).to_contain_text("Hi Pa")
    page.wait_for_timeout(400)
    page.screenshot(path=str(SHOTS / "11-mylo.png"))
    page.keyboard.press("Escape")
    expect(page.locator(".my-panel")).to_have_count(0)
    # Mylo stays in the corner after the hello is closed
    if page.locator(".my-greet-x").count():
        page.locator(".my-greet-x").click()
    expect(page.get_by_role("button", name="Ask Mylo").last).to_be_visible()
    # The chat lasts for the session: ask something, reload, it's still there.
    page.keyboard.press("Control+k")
    page.get_by_role("button", name="New chat").click()
    page.get_by_label("Message to Mylo").fill("do I have a navy jacket?")
    page.get_by_label("Message to Mylo").press("Enter")
    expect(page.locator(".my-reply")).to_have_count(1, timeout=30000)
    page.reload()
    # Click rather than ⌘K: right after a reload the shortcut may not be listening yet.
    page.get_by_role("button", name="Ask Mylo").last.click()
    expect(page.locator(".my-user")).to_have_text("do I have a navy jacket?")
    page.keyboard.press("Escape")
    page.screenshot(path=str(SHOTS / "10-account.png"), full_page=True)
    with page.expect_download() as download:
        page.get_by_role("link", name="Download my data").click()
    assert download.value.suggested_filename.endswith(".zip")
    page.get_by_label("Password").fill("a long ui test password")
    page.get_by_role("checkbox").check()
    page.get_by_role("button", name="Delete my account").click()
    page.wait_for_url("**/login?deleted=1")
    expect(page.get_by_text("Your account and all its data have been deleted.")).to_be_visible()
    print("console errors:", errors)
    print("UI SMOKE OK", email)
    browser.close()
