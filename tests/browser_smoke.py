"""Optional end-to-end check against a running schanuel --web with Playwright."""

import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def check(url: str, screenshots: Path | None):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        errors = []
        for width, height in [(1280, 840), (820, 768), (390, 844), (320, 720)]:
            mobile = width < 600
            page = browser.new_page(
                viewport={"width": width, "height": height},
                has_touch=mobile,
                is_mobile=mobile,
                permissions=["clipboard-read", "clipboard-write"],
            )
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(url)
            page.set_default_timeout(6000)
            text = page.locator("#formula")
            result, note = page.locator("#answer"), page.locator("#detail")
            submit = page.get_by_role("button", name="Calculate", exact=True)
            expect(result).to_have_text("0.3")
            expect(note).to_have_text("Exact")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            assert page.locator(".machine").bounding_box()["height"] < height
            if screenshots:
                page.screenshot(path=screenshots / f"calculator-{width}.png")
            page.get_by_text("A repeating decimal").click()
            expect(note).to_contain_text("Exact value 1/3")
            page.locator('[data-places="2"]').click()
            expect(result).to_have_text("0.33")
            page.get_by_role("button", name="Multiply").click()
            page.locator('[data-key="3"]').click()
            submit.click()
            expect(text).to_have_value("(1 ÷ 3) × 3")
            expect(result).to_have_text("1.00")
            expect(note).to_have_text("Exact")
            page.get_by_role("button", name="Copy answer").click()
            expect(note).to_have_text("Copied")
            assert page.evaluate("navigator.clipboard.readText()") == "1.00"
            page.get_by_text("Are these equal?").click()
            expect(result).to_have_text("Yes")
            expect(note).to_have_text("The left side is equal to the right side.")
            page.locator('[data-action="reuse"]').click()
            expect(text).to_have_value("((1 ÷ 3) × 3)")
            text.fill("1/0")
            text.press("Enter")
            expect(result).to_contain_text("divide by zero")
            expect(note).to_have_text("No answer returned")
            expect(page.locator("#copy")).to_be_hidden()
            text.fill("π")
            text.press("Enter")
            expect(result).to_have_text("3.14")
            page.locator("#places").fill("100")
            page.locator("#places").press("Enter")
            expect(note).to_contain_text("100 decimal places")
            assert len(result.inner_text()) == 102
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.locator('[data-places=""]').click()
            expect(result).to_have_text("3.1415926535897932385")
            page.locator("#history button").last.click()
            expect(note).to_contain_text("Exact value 1/3")
            page.locator("#clearHistory").click()
            expect(page.locator("#empty")).to_be_visible()
            page.locator("#help").click()
            expect(page.get_by_role("dialog")).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.get_by_role("dialog")).to_be_hidden()
            page.get_by_role("button", name="Clear calculation").click()
            for key in ["√", "(", "3", "²", "+", "4", "²", ")"]:
                button = page.locator(f'[data-key="{key}"]')
                button.tap() if mobile else button.click()
            submit.click()
            expect(result).to_have_text("5")
            if not mobile:
                text.fill("2+3")
                text.press("Enter")
                expect(result).to_have_text("5")
                page.keyboard.type("*4")
                page.keyboard.press("Enter")
                expect(result).to_have_text("20")
            page.close()
            print(f"{width} × {height} passed")
        browser.close()
        assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    check(args.url, args.screenshots)
