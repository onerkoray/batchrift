"""Exercise offline history at desktop and phone widths using optional Playwright."""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

HTML = Path(__file__).resolve().parents[1] / "docs/history.html"


def verify(value):
    if not value:
        raise SystemExit("History browser check failed.")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.environ.get("BATCHRIFT_CHROMIUM"), args=["--disable-gpu"]
        )
        for width in (1360, 390):
            page = browser.new_page(viewport={"width": width, "height": 1000}, offline=True)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(HTML.as_uri())
            verify(page.locator("#runs button").count() == 24)
            verify("sensitive → stable" in page.locator("#note").inner_text())
            verify(page.locator("#detail table").count() == 2)
            page.select_option("#baseline", index=0)
            verify(
                page.locator("#baseline").input_value()
                == page.locator("#baseline option").first.get_attribute("value")
            )
            page.select_option("#filter", "different")
            verify(page.locator("#runs button").count() == 2)
            page.fill("#find", "efficiency")
            verify(page.locator("#runs button").count() == 1)
            verify("mismatch" in page.locator("#detail").inner_text().lower())
            verify(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.fill("#find", "none_found")
            verify("No matching runs" in page.locator("#detail").inner_text())
            page.fill("#find", "")
            page.select_option("#filter", "")
            page.locator("#runs button").last.click()
            verify(page.locator("button[aria-pressed=true]").count() == 1)
            verify(not errors)
            page.close()
            print(
                f"PASS {width}px offline history, baseline, verdict filter, model search, empty state, selection and layout"
            )
        browser.close()


if __name__ == "__main__":
    main()
