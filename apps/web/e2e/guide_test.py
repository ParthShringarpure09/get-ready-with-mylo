"""Browser test: the homepage guide, employer mode, and adding back garments
that were deleted (Nov 30 2026 spec).

Needs the web app (3000), apps/api/scripts/fake_api.py (8001, its stand-in
guide answers from the knowledge files) and apps/api/scripts/fake_worker.py.

    MYLO_E2E_PHOTO=photo.jpg \\
        uv run --project ../api --with playwright python e2e/guide_test.py
"""

import os
import re
import uuid
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

B = os.environ.get("MYLO_E2E_BASE", "http://localhost:3000")
PHOTO = os.environ["MYLO_E2E_PHOTO"]
S = os.environ.get("MYLO_E2E_SHOTS", "e2e/screenshots") + "/guide-"
Path(S).parent.mkdir(parents=True, exist_ok=True)
CHROME = os.environ.get("MYLO_E2E_CHROME")

CSRF = "decodeURIComponent(document.cookie.match(/mylo_csrf=([^;]+)/)[1])"


def api_delete(pg, item_id):
    status = pg.evaluate(
        f"id => fetch('/api/v1/wardrobe/items/' + id, {{method: 'DELETE', headers: {{'X-CSRF-Token': {CSRF}}}}}).then(r => r.status)",
        item_id,
    )
    assert status == 204, status


def add_photo(pg):
    pg.get_by_role("button", name="Add photo", exact=True).click()
    dialog = pg.get_by_role("dialog", name="Add photos")
    dialog.locator("input[type=file]").set_input_files([PHOTO])
    expect(dialog.locator(".dialog-thumb")).to_have_count(1)
    if dialog.get_by_role("checkbox").count():  # consent, asked the first time only
        dialog.get_by_role("checkbox").check()
    dialog.get_by_role("button", name="Add photo").click()
    expect(dialog).to_have_count(0)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))

    pg.goto(B + "/login")
    pg.get_by_role("button", name="Create an account").click()
    pg.get_by_label("Email").fill(f"g-{uuid.uuid4().hex[:6]}@example.com")
    pg.get_by_label("Password").fill("a long ui test password")
    pg.get_by_role("button", name="Create account").click()
    pg.wait_for_url(B + "/")

    # 1. The homepage guide opens by itself with its welcome; no wardrobe controls.
    guide = pg.get_by_role("dialog", name="Mylo, your guide to Mylo")
    expect(guide).to_be_visible(timeout=5000)
    expect(guide.get_by_text("Welcome to MYLO! I'm your personal fashion companion.")).to_be_visible()
    for label in ("Add photos", "Add receipt", "Review", "Add photos of your clothes"):
        expect(guide.get_by_role("button", name=label, exact=True)).to_have_count(0)
    expect(guide.locator(".my-row")).to_have_count(0)
    pg.wait_for_timeout(600)
    pg.screenshot(path=S + "1-welcome.png")

    # 2. It answers questions about the platform.
    guide.get_by_role("button", name="What's coming soon?").click()
    expect(guide.locator(".my-reply")).to_have_count(2, timeout=15000)
    expect(guide.locator(".my-reply").last).to_contain_text("Stylist")
    pg.screenshot(path=S + "2-answer.png")

    # 3. Employer mode: its own welcome and conversation, then back.
    guide.get_by_role("button", name=re.compile("For employers")).click()
    project = pg.get_by_role("dialog", name="Mylo: how Mylo was built")
    expect(project.get_by_text("Interested in what's happening behind the scenes?")).to_be_visible()
    expect(project.locator(".my-user")).to_have_count(0)  # the welcome chat isn't mixed in
    project.get_by_label("Question about how Mylo was built").fill("How are duplicates detected?")
    project.get_by_label("Question about how Mylo was built").press("Enter")
    expect(project.locator(".my-reply")).to_have_count(2, timeout=15000)
    expect(project.locator(".my-reply").last).to_contain_text("SHA-256")
    pg.wait_for_timeout(400)
    pg.screenshot(path=S + "3-employer.png")
    project.get_by_role("button", name="Back to welcome").click()
    expect(guide.locator(".my-user")).to_have_text(["What's coming soon?"])  # welcome chat kept
    guide.get_by_role("button", name="New chat").click()
    expect(guide.locator(".my-user")).to_have_count(0)
    guide.get_by_role("button", name="Close Mylo").click()

    # 4. Wardrobe: add a photo's garments, delete two, send the same photo again.
    pg.get_by_role("navigation", name="Main").get_by_role("link", name="Wardrobe").click()
    pg.wait_for_url("**/wardrobe")
    if pg.locator(".my-greet-x").count():
        pg.locator(".my-greet-x").click()
    add_photo(pg)
    chat = pg.get_by_role("dialog", name="Mylo, your wardrobe assistant")
    expect(chat.get_by_role("button", name="Add all 3")).to_be_visible(timeout=30000)
    chat.get_by_role("button", name="Add all 3").click()
    expect(chat.get_by_text("All three garments have been added to your wardrobe!")).to_be_visible()
    expect(pg.locator(".tile:not(.add)")).to_have_count(3)

    items = pg.evaluate("fetch('/api/v1/wardrobe/items').then(r => r.json())")["items"]
    by_title = {i["title"]: i["id"] for i in items}
    for title in ("Champagne silk tie", "Navy pinstripe suit jacket"):
        api_delete(pg, by_title[title])
    pg.reload()
    expect(pg.locator(".tile:not(.add)")).to_have_count(1)

    if pg.locator(".my-greet-x").count():
        pg.locator(".my-greet-x").click()
    add_photo(pg)
    card = chat.locator(".my-reply.card").last
    expect(card.get_by_text("You've sent this photo before.")).to_be_visible(timeout=30000)
    expect(card.get_by_text(
        "Two garments you removed earlier are here. Want them back in your wardrobe? One is still in your wardrobe."
    )).to_be_visible()
    expect(card.get_by_role("button", name=re.compile("^Add back"))).to_have_count(2)
    expect(card.get_by_text("You removed this earlier")).to_have_count(2)
    pg.wait_for_timeout(500)
    pg.screenshot(path=S + "4-add-back.png")
    card.get_by_role("button", name="Add all 2").click()
    expect(card.get_by_text("I added 2 garments to your wardrobe. One was already there.")).to_be_visible()
    expect(pg.locator(".tile:not(.add)")).to_have_count(3)  # back, and nothing doubled
    pg.screenshot(path=S + "5-back.png")

    # 5. Back on the homepage: the guide, not the wardrobe conversation.
    pg.get_by_role("navigation", name="Main").get_by_role("link", name="Home").click()
    pg.wait_for_url(B + "/")
    expect(chat).to_have_count(0)
    pg.get_by_role("button", name="Ask Mylo").click()
    expect(guide).to_be_visible()
    expect(guide.locator(".my-row")).to_have_count(0)
    expect(guide.get_by_text("You've sent this photo before.")).to_have_count(0)

    # 6. Phone: a hello card instead of opening over the page.
    m = b.new_page(viewport={"width": 390, "height": 844})
    m.context.add_cookies(pg.context.cookies())
    m.goto(B + "/")
    expect(m.get_by_text("Ask me anything about Mylo.")).to_be_visible(timeout=5000)
    m.get_by_role("button", name="Chat", exact=True).click()
    expect(m.get_by_role("dialog", name="Mylo, your guide to Mylo")).to_be_visible()
    m.wait_for_timeout(400)
    m.screenshot(path=S + "6-phone.png")

    assert not errors, errors
    print("GUIDE TEST OK")
    b.close()
