"""Exercise the release viewer offline at desktop and phone widths."""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

PAGE = Path(__file__).resolve().parents[1] / "docs/release.html"


def check(ok):
    if not ok:
        raise ValueError("Unexpected dashboard state.")


with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.environ.get("BATCHRIFT_CHROMIUM"), args=["--disable-gpu"]
    )
    for width in (1360, 390, 320):
        errors = []
        page = browser.new_page(viewport={"width": width, "height": 950}, offline=True)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(PAGE.as_uri())
        for major, version in [(16, "16.16"), (17, "17.12"), (18, "18.7")]:
            page.get_by_role("button", name=str(major)).click()
            check(page.locator("#build").inner_text() == version)
            check(version in page.locator("#volume").inner_text())
            check(page.locator(".record").count() == 4 and page.locator(".sensitive").count() == 2)
            check(page.locator("#graph .fill").count() == 6)
            check("176.400 s" in page.locator("#trend").inner_text())
            check("MiB" in page.locator("#rss").inner_text())
            check(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            check(not errors)
        page.close()
        print(
            f"PASS {width} pixels | three majors, verdicts, timing, impact, width and offline scripts"
        )
    browser.close()
