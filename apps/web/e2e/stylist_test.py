"""Browser test: the Personal Stylist as an agent: looks first (up to three,
flipped with tabs), the question after, swaps, saves, follow-ups.

Needs the web app (3000), apps/api/scripts/fake_api.py (8001) and
apps/api/scripts/fake_worker.py (its stylist is the rule-based stand-in with
a fake map and a cold, wet forecast).

    uv run --project ../api --with playwright python e2e/stylist_test.py
"""

import os
import re
import uuid
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

B = os.environ.get("MYLO_E2E_BASE", "http://localhost:3000")
S = os.environ.get("MYLO_E2E_SHOTS", "e2e/screenshots") + "/stylist-"
Path(S).parent.mkdir(parents=True, exist_ok=True)
CHROME = os.environ.get("MYLO_E2E_CHROME")
CSRF = "decodeURIComponent(document.cookie.match(/mylo_csrf=([^;]+)/)[1])"
EMOJI = re.compile("[\U0001f300-\U0001faff✨]")

KIND = {"Knitwear": "jumper", "Polo shirts": "polo", "Shirts": "shirt", "Trousers": "trousers", "Jeans": "jeans",
        "Coats": "coat", "Boots": "boots", "Trainers": "trainers", "Belts": "belt", "Tops and blouses": "shirt",
        "Skirts": "skirt", "Suit jackets and blazers": "coat", "Heels": "shoes", "Bags": "tote", "T-shirts": "tshirt"}  # fmt: skip
DATE = [
    ("Cream cashmere jumper", "Knitwear", "cream", "#efe6d6", {"formality": 3, "sleeve_length": "long"}),
    ("Camel knit polo", "Polo shirts", "camel", "#b98a5a", {"formality": 3, "sleeve_length": "long"}),
    ("White oxford shirt", "Shirts", "white", "#f6f6f2", {"formality": 3, "sleeve_length": "long"}),
    ("Chocolate wool trousers", "Trousers", "chocolate", "#4a3326", {"formality": 4}),
    ("Dark indigo jeans", "Jeans", "indigo", "#1f2a44", {"formality": 2}),
    ("Navy wool overcoat", "Coats", "navy", "#1d2536", {"formality": 4}),
    ("Tan suede chelsea boots", "Boots", "tan", "#a77a52", {"formality": 3, "heel_height": "low"}),
    ("White leather trainers", "Trainers", "white", "#f2f2f0", {"formality": 1}),
    ("Brown leather belt", "Belts", "brown", "#5a3b26", {"formality": 3}),
]
GIRLS = [
    ("Black long-sleeve bodysuit", "Tops and blouses", "black", "#151515", {"sleeve_length": "long"}),
    ("Plum satin camisole", "Tops and blouses", "plum", "#5b2a4a", {"sleeve_length": "sleeveless"}),
    ("Black leather-look trousers", "Trousers", "black", "#121212", {}),
    ("Black cropped blazer", "Suit jackets and blazers", "black", "#161616", {}),
    ("Black block-heel ankle boots", "Boots", "black", "#111111", {"heel_height_cm": 4}),
    ("Black stiletto heels", "Heels", "black", "#101010", {"heel_height": "high"}),
    ("Silver crossbody bag", "Bags", "silver", "#c0c0c4", {}),
]


def sign_up(browser, viewport=(1440, 900)):
    pg = browser.new_page(viewport={"width": viewport[0], "height": viewport[1]})
    pg.goto(B + "/login")
    pg.get_by_role("button", name="Create an account").click()
    pg.get_by_label("Email").fill(f"sty-{uuid.uuid4().hex[:6]}@example.com")
    pg.get_by_label("Password").fill("a long ui test password")
    pg.get_by_role("button", name="Create account").click()
    pg.wait_for_url(B + "/")
    return pg


def stock(pg, rows):
    cats = {c["name"]: c["id"] for c in pg.evaluate("fetch('/api/v1/categories').then(r=>r.json())") if c["is_leaf"]}
    for title, cat, colour, hex_, facts in rows:
        body = {"title": title, "category_id": cats[cat],
                "attributes": {"art_kind": KIND.get(cat, "tshirt"), "user": {"primary_colour": {"name": colour, "hex": hex_}, **facts}}}  # fmt: skip
        status = pg.evaluate(
            f"b => fetch('/api/v1/wardrobe/items', {{method: 'POST', headers: {{'content-type': 'application/json', 'X-CSRF-Token': {CSRF}}}, body: JSON.stringify(b)}}).then(r => r.status)",
            body,
        )
        assert status == 201, status


def say(pg, text):
    box = pg.get_by_label("Message to Mylo, your stylist")
    expect(box).to_be_enabled(timeout=20000)
    box.fill(text)
    box.press("Enter")


def last_mylo(pg):
    return pg.locator(".sty-msg.mylo").last


def wait_idle(pg):
    expect(pg.get_by_label("Message to Mylo, your stylist")).to_be_enabled(timeout=25000)


def shown_card(pg):
    """The look currently on screen in the latest reply with looks."""
    return pg.locator(".sty-looks").last.locator(".oc")


def outfit_titles(card):
    return [t.strip() for t in card.locator(".oc-row a.oc-name-text").all_inner_texts()]


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()
    errors: list[str] = []

    # 1. Date at Wonderbar: looks straight away (no "build it" step), the
    #    one question after them, the camel-coat stand-in, tabs between looks.
    pg = sign_up(b)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    stock(pg, DATE)
    pg.goto(B + "/stylist")
    expect(pg.get_by_role("heading", name="Where are we going?")).to_be_visible()
    expect(pg.get_by_text("I'll style you from the 9 pieces you own.")).to_be_visible()
    expect(pg.locator(".sty-hero")).to_be_visible()
    pg.screenshot(path=S + "0-welcome.png")
    expect(pg.get_by_role("dialog", name="Mylo, your wardrobe assistant")).to_have_count(0)
    say(pg, "I've got a date at Wonderbar in Glasgow on Friday!")
    expect(pg.locator(".sty-hero")).to_have_count(0)  # Mylo is now the avatar beside replies
    card = shown_card(pg)
    expect(card).to_be_visible(timeout=25000)
    expect(last_mylo(pg)).to_contain_text("What time's the date?")
    expect(last_mylo(pg)).to_contain_text("You don't have a camel overcoat, so I used your navy wool overcoat.")
    tabs = pg.get_by_role("tab")
    expect(tabs).to_have_count(3)
    expect(tabs.first).to_have_attribute("aria-selected", "true")
    titles = outfit_titles(card)
    assert titles == ["Navy wool overcoat", "Cream cashmere jumper", "Chocolate wool trousers", "Tan suede chelsea boots", "Brown leather belt"], titles
    expect(card.get_by_text("Offer your coat", exact=False)).to_be_visible()
    expect(card.get_by_text("umbrella", exact=False)).to_be_visible()
    expect(card.locator(".oc-row .oc-pic")).to_have_count(5)
    expect(pg.locator(".sty-typing")).to_have_count(0)  # never stuck "thinking" after the reply
    # The look on the mannequin: coat, top, trousers, both boots, belt; the coat comes off.
    mq = card.locator(".mq")
    expect(mq).to_be_visible()
    expect(mq.locator(".mq-layer")).to_have_count(6)
    mq.get_by_role("button", name="Take the coat off").click()
    expect(mq.locator(".mq-layer")).to_have_count(5)
    mq.get_by_role("button", name="Put the coat on").click()
    expect(mq.locator(".mq-outer")).to_have_count(1)
    # The larger view: opens from the mannequin or a garment picture, shows each
    # garment at full size, fades the rest back, looks closer, and shares the coat.
    card.get_by_role("button", name="View the outfit larger").click()
    zoom = pg.locator(".oz")
    expect(zoom).to_be_visible()
    expect(zoom.locator(".oz-meta b")).to_have_text("Navy wool overcoat")
    expect(zoom.get_by_role("button", name="Close the larger view")).to_be_focused()
    pg.keyboard.press("ArrowRight")
    expect(zoom.locator(".oz-meta b")).to_have_text("Cream cashmere jumper")
    zoom.locator(".oz-thumb").nth(2).hover()
    expect(zoom.locator(".mq-piece.lit")).to_have_count(1)
    expect(zoom.locator(".mq-piece.dim")).to_have_count(4)
    zoom.locator(".oz-thumb").nth(2).click()
    expect(zoom.locator(".oz-meta b")).to_have_text("Chocolate wool trousers")
    zoom.get_by_role("button", name="Take a closer look").click()
    expect(zoom.locator(".oz-lens.closer")).to_have_count(1)
    pg.keyboard.press("Escape")
    expect(zoom.locator(".oz-lens.closer")).to_have_count(0)
    zoom.get_by_role("button", name="Take the coat off").click()
    pg.keyboard.press("Escape")
    expect(zoom).to_have_count(0)
    expect(mq.locator(".mq-layer")).to_have_count(5)  # the card took the coat off too
    mq.get_by_role("button", name="Put the coat on").click()
    card.get_by_role("button", name="View Tan suede chelsea boots larger").click()
    expect(zoom.locator(".oz-meta b")).to_have_text("Tan suede chelsea boots")
    zoom.get_by_role("button", name="Close the larger view").click()
    expect(zoom).to_have_count(0)
    for chip in ("Another look", "More casual", "Dressier"):
        expect(last_mylo(pg).get_by_role("button", name=chip)).to_be_visible()
    expect(pg.get_by_role("button", name="Yes, build it")).to_have_count(0)
    pg.wait_for_timeout(400)
    pg.screenshot(path=S + "1-date.png")

    tabs.nth(1).click()
    expect(tabs.nth(1)).to_have_attribute("aria-selected", "true")
    second = outfit_titles(shown_card(pg))
    assert second != titles and "Navy wool overcoat" in second, second
    pg.screenshot(path=S + "1b-second-look.png")
    tabs.first.click()

    card = shown_card(pg)
    card.get_by_role("button", name="Save").click()
    expect(card.get_by_role("button", name="Saved")).to_be_visible()
    expect(pg.locator(".so-tile")).to_have_count(1)

    card.get_by_role("button", name="Swap Cream cashmere jumper").click()
    pg.get_by_role("dialog", name="Swap the top").get_by_role("button", name="Camel knit polo").click()
    expect(last_mylo(pg)).to_contain_text("Swapped in your camel knit polo", timeout=10000)
    expect(shown_card(pg).get_by_role("link", name="Camel knit polo")).to_be_visible()

    # The answer: the 9pm forecast, fresh looks, no second question.
    wait_idle(pg)
    say(pg, "9pm")
    expect(pg.locator(".sty-looks")).to_have_count(3, timeout=25000)
    assert "What time" not in last_mylo(pg).inner_text()

    # A follow-up in words.
    wait_idle(pg)
    last_mylo(pg).get_by_role("button", name="More casual").click()
    expect(pg.locator(".sty-msg.user").last).to_have_text("More casual")
    expect(pg.locator(".sty-looks")).to_have_count(4, timeout=25000)

    # Refresh mid-conversation: the chat and the running turn come back.
    wait_idle(pg)
    last_mylo(pg).get_by_role("button", name="Another look").click()
    pg.reload()
    expect(pg.locator(".sty-msg.user").last).to_have_text("Another look")
    expect(pg.locator(".sty-looks")).to_have_count(5, timeout=25000)

    # Saved outfits: rename, wear again, and a deleted garment is flagged.
    tile = pg.locator(".so-tile").first
    tile.click()
    dlg = pg.get_by_role("dialog").filter(has=pg.get_by_label("Outfit name"))
    dlg.get_by_label("Outfit name").fill("Friday drinks")
    dlg.get_by_role("button", name="Rename").click()
    dlg.get_by_role("button", name="Wear it again").click()
    expect(dlg.get_by_text("Last worn")).to_be_visible()
    pg.keyboard.press("Escape")
    pg.goto(B + "/wardrobe")
    pg.get_by_text("Navy wool overcoat").first.click()
    pg.wait_for_url("**/wardrobe/*")
    pg.once("dialog", lambda d: d.accept())
    pg.get_by_role("button", name=re.compile("^Delete")).click()
    if pg.get_by_role("dialog").get_by_role("button", name=re.compile("Delete")).count():
        pg.get_by_role("dialog").get_by_role("button", name=re.compile("Delete")).click()
    pg.wait_for_url("**/wardrobe")
    pg.goto(B + "/stylist")
    expect(pg.locator(".so-tile").first).to_contain_text("no longer in your wardrobe")
    pg.screenshot(path=S + "2-saved.png", full_page=True)

    # 2. Girls' night: heel and arms rules hold, and Mylo says why.
    pg2 = sign_up(b)
    pg2.on("pageerror", lambda e: errors.append(str(e)))
    stock(pg2, GIRLS)
    pg2.goto(B + "/stylist")
    pg2.get_by_role("button", name="Style rules").click()
    rules = pg2.get_by_role("dialog", name="Your style rules")
    rules.get_by_label("Highest heel in centimetres").fill("5")
    rules.get_by_label("Keep my arms covered").check()
    rules.get_by_role("button", name="Save rules").click()
    expect(rules).to_have_count(0, timeout=5000)
    say(pg2, "Girls' night in Merchant City on Saturday at 8pm")
    card = shown_card(pg2)
    expect(card).to_be_visible(timeout=25000)
    titles = outfit_titles(card)
    assert "Black long-sleeve bodysuit" in titles and "Silver crossbody bag" in titles, titles
    assert "Black stiletto heels" not in titles and "Plum satin camisole" not in titles, titles
    assert "Black block-heel ankle boots" in titles, titles
    expect(last_mylo(pg2)).to_contain_text("Plum satin camisole is bare-armed, and you like your arms covered")
    expect(card.get_by_text("umbrella", exact=False)).to_be_visible()
    pg2.screenshot(path=S + "3-girls-night.png")

    # 3. A serious occasion: no jokes, no emoji.
    wait_idle(pg2)
    pg2.get_by_role("button", name="New chat").click()
    say(pg2, "I have a funeral on Thursday at 11am in Glasgow")
    expect(shown_card(pg2)).to_be_visible(timeout=25000)
    text = last_mylo(pg2).locator(".sty-bubble").first.inner_text()
    assert not EMOJI.search(text) and "Ooh" not in text, text

    # 4. A tiny wardrobe on a phone: friendly gaps, a way to add clothes, no outfit.
    pg3 = sign_up(b, (390, 844))
    pg3.on("pageerror", lambda e: errors.append(str(e)))
    stock(pg3, [("White tee", "T-shirts", "white", "#ffffff", {})])
    pg3.goto(B + "/stylist")
    say(pg3, "Uni tomorrow at 10am in Glasgow")
    expect(pg3.get_by_role("link", name="Add clothes to your wardrobe")).to_be_visible(timeout=20000)
    expect(pg3.locator(".oc")).to_have_count(0)
    pg3.screenshot(path=S + "4-tiny-phone.png")

    # 5. Several looks on a phone.
    stock(pg3, DATE)
    wait_idle(pg3)
    say(pg3, "Date at Wonderbar in Glasgow tonight at 9pm")
    expect(shown_card(pg3)).to_be_visible(timeout=25000)
    expect(pg3.get_by_role("tab")).to_have_count(3)
    expect(shown_card(pg3).locator(".mq-stage")).to_be_visible()
    pg3.wait_for_timeout(400)
    pg3.screenshot(path=S + "5-phone-looks.png")

    assert not errors, errors
    print("STYLIST TEST OK")
    b.close()
