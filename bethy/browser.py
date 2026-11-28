"""Read attendance from an explicitly configured HTTPS site."""

from urllib.parse import urlparse

from playwright.async_api import async_playwright

from bethy.config import Site


async def read_attendance(site: Site, username: str, password: str) -> str:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            context = await browser.new_context()
            page = await context.new_page()
            page.set_default_timeout(15000)
            await page.goto(site.login_url, wait_until="domcontentloaded")
            if urlparse(page.url).hostname != urlparse(site.login_url).hostname:
                raise ValueError("Login redirected to an unexpected site")
            await page.locator(site.username_selector).fill(username)
            await page.locator(site.password_selector).fill(password)
            await page.locator(site.submit_selector).click()
            await page.goto(site.attendance_url, wait_until="domcontentloaded")
            result = await page.locator(site.attendance_selector).inner_text()
            return result.strip()[:2000]
        finally:
            await browser.close()
