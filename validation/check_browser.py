"""Optional Playwright smoke test of the included offline release explorer."""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

HTML = Path(__file__).resolve().parents[1] / "docs/explorer.html"


def verify(value):
    if not value:
        raise SystemExit("Explorer check failed.")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.environ.get("BATCHRIFT_CHROMIUM"), args=["--disable-gpu"]
        )
        for width in (1360, 390):
            page = browser.new_page(viewport={"width": width, "height": 920}, offline=True)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(HTML.as_uri())
            verify(page.locator("#count").inner_text() == "16 / 16")
            verify(page.locator(".node").count() == 4)
            page.locator(".node").first.click()
            verify(page.locator(".chosen").count() == 1)
            page.select_option("#event", index=0)
            verify(page.locator(".changed").count() == 0)
            page.locator(".tabs button").nth(1).click()
            verify("Schedule" in page.locator("#table").inner_text())
            page.locator(".tabs button").nth(2).click()
            verify("Compiled SQL" in page.locator("#table").inner_text())
            page.select_option("#filter", "stable")
            verify(page.locator("#list button").count() == 6)
            page.select_option("#filter", "")
            page.fill("#search", "nonexistent")
            verify(page.locator("#view").is_hidden())
            page.fill("#search", "")
            for i in range(16):
                page.locator("#list button").nth(i).click()
                verify(page.locator(".node").count() >= 2)
                verify(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
                verify(page.locator("#map svg path").count() > 0)
            verify(not errors)
            page.close()
            print(
                "PASS",
                width,
                "pixels | 16 cases, nodes, comparison picker, tabs, filters and overflow",
            )
        browser.close()


if __name__ == "__main__":
    main()
