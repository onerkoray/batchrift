"""Check the offline regression report on desktop and phone screens."""

import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PAGE = (
    Path(sys.argv[1]).resolve()
    if len(sys.argv) > 1
    else Path(__file__).resolve().parents[1] / "docs/regressions.html"
)


def check(value):
    if not value:
        raise ValueError("Unexpected regression viewer state.")


with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.environ.get("BATCHRIFT_CHROMIUM"), args=["--disable-gpu"]
    )
    for width in (1360, 390, 320):
        page = browser.new_page(viewport={"width": width, "height": 950}, offline=True)
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(PAGE.as_uri())
        check(page.locator(".record").count() == 18)
        check(page.locator("#plot button").count() == 18)
        if len(sys.argv) == 1:
            check(page.locator("#scale article").count() == 3)
        page.locator("#plot button").nth(1).click()
        check("bounded lookback" in page.locator("#detail").inner_text())
        page.select_option("#project", label="Territories")
        check(page.locator(".record").count() == 6)
        page.select_option("#status", value="timed")
        check("77.543 s" in page.locator("#detail").inner_text())
        page.locator("#reset").click()
        for value, num in [("regression", 1), ("recovered", 1), ("fail", 7), ("stable", 11)]:
            page.select_option("#status", value=value)
            check(page.locator(".record").count() == num)
            check(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
        page.click("#reset")
        page.fill("#query", "no-results")
        check("No matching" in page.locator("#detail").inner_text())
        page.fill("#query", "ledger")
        page.locator(".record").nth(1).click()
        check("qualify row number" in page.locator("#detail").inner_text())
        page.click("#reset")
        check(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
        check(not errors)
        page.close()
        print(
            f"PASS {width} pixels | 18 records, chart, filters, diagnosis, timing, reset and overflow"
        )
    browser.close()
