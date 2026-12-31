"""Exercise the local dashboard with network access disabled."""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

HTML = Path(__file__).resolve().parents[1] / "docs/portfolio.html"


def check(condition):
    if not condition:
        raise SystemExit("Unexpected dashboard state.")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.environ.get("BATCHRIFT_CHROMIUM"), args=["--disable-gpu"]
        )
        for width in (1360, 390):
            page = browser.new_page(viewport={"width": width, "height": 940}, offline=True)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(HTML.as_uri())
            check(page.locator("#rows tr").count() == 12 and page.locator(".group").count() == 5)
            check(page.locator("#timeline button").count() == 2)
            check("Twelve-day window" in page.inner_text("#detail"))
            page.locator("#timeline button").last.click()
            check("Eight-day probe" in page.inner_text("#detail"))
            page.select_option("#verdict", "different")
            check(page.locator("#rows tr").count() == 2)
            page.select_option("#project", "Industrial operations")
            check(page.locator("#rows tr").count() == 1)
            page.fill("#query", "no-such-model")
            check("No matching reports" in page.inner_text("#detail"))
            page.click("#reset")
            page.locator("#groups button").filter(has_text="Energy platform").click()
            check(page.locator("#rows tr").count() == 1)
            page.click("#reset")
            page.locator("#rows button").last.click()
            check("Exact quotient" in page.inner_text("#detail"))
            check(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            check(not errors)
            page.close()
            print(
                f"PASS {width}px offline | projects, timeline, results, search, reset, table and page width"
            )
        browser.close()


if __name__ == "__main__":
    main()
