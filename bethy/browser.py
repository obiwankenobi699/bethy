"""Read attendance from an explicitly configured HTTPS site.

This performs a credentialled login (form fill + submit, which creates
a session on the site) and then reads the attendance page. Failures
are reported as AttendanceError with a diagnosable, secret-free
message — login failed, attendance not found, unexpected redirect, or
timeout — instead of every problem collapsing into a generic
transport error after a long locator timeout (B-08).
"""

from urllib.parse import urlparse

from playwright.async_api import (
    Error as PlaywrightError,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

from bethy.config import Site

#: One timeout for page loads, navigation and locators, so a slow or
#: changed site fails in a named, consistent time.
DEFAULT_TIMEOUT_MS = 15_000

#: Attendance text returned to the owner is capped, as before.
RESULT_MAX_CHARS = 2_000


class AttendanceError(Exception):
    """An attendance lookup failed in a way the owner can act on.

    The message never contains the username or password; it says which
    stage failed (login, navigation, reading) and what to check.
    """


def _hostname(url: str) -> str | None:
    return urlparse(url).hostname


async def _submit_login(page, site: Site) -> None:
    """Submit the login form and wait for the resulting navigation.

    click() alone returns when the click is dispatched, not when the
    login POST/redirect completes; navigating away immediately could
    abort the submission before the session was created (B-08). Some
    sites log in without a navigation (AJAX), so a navigation timeout
    is not itself a failure — the post-login check decides.
    """
    try:
        async with page.expect_navigation(
            wait_until="domcontentloaded", timeout=DEFAULT_TIMEOUT_MS
        ):
            await page.locator(site.submit_selector).click()
    except PlaywrightTimeoutError:
        pass


async def _check_login_succeeded(page, site: Site) -> None:
    """Fail fast if the site is still showing the login form."""
    if await page.locator(site.password_selector).is_visible():
        raise AttendanceError(
            f"Login failed for {site.name}: the site is still showing "
            "the login form. Check the saved login locally with: "
            f"bethy-credentials set {site.name}"
        )


async def read_attendance(site: Site, username: str, password: str) -> str:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            context = await browser.new_context()
            try:
                page = await context.new_page()
                page.set_default_timeout(DEFAULT_TIMEOUT_MS)
                try:
                    await page.goto(
                        site.login_url,
                        wait_until="domcontentloaded",
                        timeout=DEFAULT_TIMEOUT_MS,
                    )
                    if _hostname(page.url) != _hostname(site.login_url):
                        raise AttendanceError(
                            f"Login for {site.name} redirected to an unexpected site."
                        )
                    await page.locator(site.username_selector).fill(username)
                    await page.locator(site.password_selector).fill(password)
                    await _submit_login(page, site)
                    await _check_login_succeeded(page, site)
                    await page.goto(
                        site.attendance_url,
                        wait_until="domcontentloaded",
                        timeout=DEFAULT_TIMEOUT_MS,
                    )
                    if _hostname(page.url) != _hostname(site.attendance_url):
                        raise AttendanceError(
                            f"Attendance page for {site.name} redirected to an unexpected site."
                        )
                    await _check_login_succeeded(page, site)
                    result = await page.locator(site.attendance_selector).inner_text()
                except AttendanceError:
                    raise
                except PlaywrightTimeoutError:
                    raise AttendanceError(
                        f"Attendance lookup for {site.name} timed out after "
                        f"{DEFAULT_TIMEOUT_MS // 1000} seconds. The site may "
                        "be slow or its pages may have changed; check the "
                        "site profile selectors."
                    ) from None
                except PlaywrightError:
                    raise AttendanceError(
                        f"Attendance lookup for {site.name} failed: the "
                        "browser could not load the site. Check the site "
                        "profile URLs and the connection."
                    ) from None
                return result.strip()[:RESULT_MAX_CHARS]
            finally:
                await context.close()
        finally:
            await browser.close()
