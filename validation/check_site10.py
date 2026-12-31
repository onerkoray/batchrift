"""Exercise the release site offline against archived ledger measurements."""

import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PAGE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "site/index.html"


def check(ok):
    if not ok:
        raise ValueError("Unexpected site state.")


with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.environ.get("BATCHRIFT_CHROMIUM"), args=["--disable-gpu"]
    )
    for width in (1440, 970, 390, 320):
        page = browser.new_page(viewport={"width": width, "height": 930}, offline=True)
        page.set_default_timeout(3500)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(PAGE.as_uri())
        check(page.inner_text("#values") == "A 80 · B 120")
        if os.environ.get("PREVIEW") and width in (1440, 390):
            page.screenshot(path=f"{os.environ['PREVIEW']}-{width}.png", full_page=True)
        for fixed in (False, True):
            page.locator("#fix").set_checked(fixed)
            name = "fixed" if fixed else "broken"
            trials = json.loads((ROOT / f"evidence/ledger-{name}.json").read_text())["trials"]
            check(len(trials) == 8)
            for trial in trials:
                for i, b in enumerate(page.locator(".cut").all(), 1):
                    if (b.get_attribute("aria-pressed") == "true") != (i in trial["cuts"]):
                        b.click()
                check(
                    (page.locator("#result.ok").count() == 1)
                    == trial["checkpoints"][-1]["vs_refresh"]["equal"]
                )
                check(page.inner_text("#count").startswith(str(1 + len(trial["cuts"]))))
        page.click("#reset")
        check(page.inner_text("#values") == "A 80 · B 120" and not page.is_checked("#fix"))
        for b in page.locator("#major button").all():
            b.click()
            check(b.inner_text() in page.inner_text("#build"))
            check(
                page.locator("#projects .row").count() == 4
                and page.locator("#projects .fail").count() == 2
            )
            check(page.locator("#stages div").count() == 3)
        check(
            page.locator("#checks .row").count() == 2 and page.locator("#checks .fail").count() == 1
        )
        check(page.locator(".experiment .fail").count() == 2)
        check(page.locator("#topics button").count() == 8)
        for order, failures in (("Late", 5), ("Ordered", 0), ("Late", 5)):
            page.locator("#arrivals").get_by_text(order, exact=True).click()
            check(page.locator("#outcomes .case").count() == 6)
            check(page.locator("#outcomes .fail").count() == failures)
            check(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
        for button in page.locator("#topics button").all():
            button.click()
            check(button.get_attribute("aria-pressed") == "true" and page.inner_text("pre code"))
            check(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
        check(not errors)
        print(
            f"PASS {width}px | 16 ledger states, reset, 3 majors, 8 topics and arrival order, no overflow or script errors"
        )
        page.close()
    browser.close()
