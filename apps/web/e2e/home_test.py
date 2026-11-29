"""Browser test of Home: Mylo's conversation runs basics, photos, receipts,
review and questions in one place.

Needs the web app (3000), scripts/fake_api.py (8001) and scripts/fake_worker.py
from apps/api, so nothing calls OpenAI. Any photo works as the "receipt".

    MYLO_E2E_PHOTO=photo.jpg \
        uv run --project ../api --with playwright python e2e/home_test.py
"""

import os
import uuid
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

B = os.environ.get("MYLO_E2E_BASE", "http://localhost:3000")
PHOTO = os.environ["MYLO_E2E_PHOTO"]
S = os.environ.get("MYLO_E2E_SHOTS", "e2e/screenshots") + "/home-"
Path(S).parent.mkdir(parents=True, exist_ok=True)
CHROME = os.environ.get("MYLO_E2E_CHROME")
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    pg.on("pageerror", lambda e: errors.append(f"PAGEERROR {e}"))
    pg.goto(B + "/login")
    pg.get_by_role("button", name="Create an account").click()
    pg.get_by_label("Email").fill(f"h-{uuid.uuid4().hex[:6]}@example.com")
    pg.get_by_label("Password").fill("a long ui test password")
    pg.get_by_role("button", name="Create account").click()
    pg.wait_for_url("**/home")
    expect(pg.get_by_text("What shall we do with your wardrobe today?")).to_be_visible()
    pg.wait_for_timeout(1500)
    pg.screenshot(path=S + "1-home.png")
    # basics
    pg.get_by_role("button", name="Basic wardrobe").click()
    expect(pg.get_by_text("Here's a starter set")).to_be_visible()
    pg.get_by_role("radio", name="Women").click()
    expect(pg.get_by_role("button", name="Add 9 to wardrobe")).to_be_visible()
    pg.wait_for_timeout(600)
    pg.screenshot(path=S + "2-basics.png")
    pg.get_by_role("button", name="Add 9 to wardrobe").click()
    expect(pg.get_by_text("Added 9 basics to your wardrobe.")).to_be_visible()
    # photo with consent
    pg.locator(".home-dock").get_by_role("button", name="Add photo").click()
    with pg.expect_file_chooser() as fc:
        pg.get_by_role("button", name="Agree and choose a photo").click()
    fc.value.set_files(PHOTO)
    expect(pg.get_by_text("I found 3 garments")).to_be_visible(timeout=30000)
    pg.wait_for_timeout(500)
    pg.screenshot(path=S + "3-photo.png")
    pg.get_by_role("button", name="Discard Navy pinstripe waistcoat").click()
    pg.get_by_role("button", name="Add all 2").click()
    expect(pg.locator(".pill.ok", has_text="Added")).to_have_count(2)
    # receipt (consent already given)
    with pg.expect_file_chooser() as fc:
        pg.locator(".home-dock").get_by_role("button", name="Add receipt").click()
    fc.value.set_files(PHOTO)
    expect(pg.get_by_text("I found 4 items")).to_be_visible(timeout=15000)
    pg.get_by_role("button", name="Heattech socks").click()  # untick
    pg.wait_for_timeout(400)
    pg.screenshot(path=S + "4-receipt.png")
    pg.get_by_role("button", name="Add 3 to wardrobe").click()
    expect(pg.get_by_text("Added 3 garments from your receipt.")).to_be_visible()
    # ask a question
    pg.get_by_label("Message to Mylo").fill("do I have a black t-shirt?")
    pg.get_by_label("Message to Mylo").press("Enter")
    expect(pg.get_by_text("Yes, you have 1.")).to_be_visible(timeout=15000)
    pg.wait_for_timeout(800)
    pg.screenshot(path=S + "5-chat.png")
    pg.screenshot(path=S + "5-chat-full.png", full_page=True)
    # typed command runs an action
    pg.get_by_label("Message to Mylo").fill("review")
    pg.get_by_label("Message to Mylo").press("Enter")
    expect(pg.get_by_text("Nothing is waiting for review.")).to_be_visible()
    # reload keeps the chat
    pg.reload()
    expect(pg.get_by_text("Yes, you have 1.")).to_be_visible()
    # wardrobe
    pg.get_by_role("link", name="Wardrobe", exact=True).first.click()
    expect(pg.locator(".tile:not(.add)")).to_have_count(14)
    pg.wait_for_timeout(1500)
    pg.screenshot(path=S + "6-wardrobe.png")
    # upload page spacing and basics page
    pg.goto(B + "/upload")
    pg.wait_for_timeout(800)
    pg.screenshot(path=S + "7-upload.png")
    pg.goto(B + "/basics")
    pg.wait_for_timeout(1200)
    pg.screenshot(path=S + "8-basics-page.png")
    # phone
    m = b.new_page(viewport={"width": 390, "height": 844})
    m.context.add_cookies(pg.context.cookies())
    m.goto(B + "/home")
    m.wait_for_timeout(1500)
    m.screenshot(path=S + "9-m-home.png")
    m.evaluate("sessionStorage.clear()")
    m.reload()
    m.wait_for_timeout(1500)
    m.screenshot(path=S + "9-m-home-empty.png")
    print("errors:", errors)
    print("HOME FLOW OK")
    b.close()
