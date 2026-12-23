"""Browser smoke test for an isolated Compose project (requires Playwright + Chrome)."""
import os
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright


def exercise():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        # Exercise the coordinate fallback without fetching external tiles.
        page.route("https://**/*", lambda route: route.abort())
        page.goto(os.environ["QC_TEST_URL"])
        page.fill("#username", "ui-" + uuid4().hex[:12])
        page.fill("#password", uuid4().hex)
        page.fill("#display-name", "Prueba UI")
        page.click('button[value="register"]')
        expect(page.locator("#planner")).to_be_visible()
        for name, lon in [("Casa", "-78.48"), ("Campus", "-78.46")]:
            page.fill("#place-name", name)
            page.fill("#place-lat", "-0.18")
            page.fill("#place-lon", lon)
            page.click("#place-form button:first-child")
            expect(page.locator("#places-list")).to_contain_text(name)
        page.fill("#trip-name", "Clases")
        page.select_option("#trip-from", label="Casa")
        page.select_option("#trip-to", label="Campus")
        page.uncheck("#trip-active")
        page.click("#trip-form button:first-child")
        expect(page.locator("#trip-list")).to_contain_text("Pausado")
        page.get_by_role("button", name="Activar", exact=True).click()
        expect(page.locator("#trip-list")).to_contain_text("30 min antes")
        page.click("#logout")
        expect(page.locator("#planner")).to_be_hidden()
        expect(page.locator("#trip-list")).to_be_empty()
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    exercise()
