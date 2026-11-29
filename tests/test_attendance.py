"""Attendance reliability tests (piece 9, B-08).

Playwright is faked end to end — no real browser. The fakes model the
page behaviours that used to be indistinguishable: a login that
navigates, a login that completes via AJAX (no navigation), a failed
login that redisplays the form, unexpected redirects, and a missing
attendance element. Before the fix these all collapsed into a slow
locator timeout and a generic transport error; submitting the form
also raced the following goto(), which could abort the login.
"""

import asyncio

import pytest
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from bethy import attendance as browser_module
from bethy.attendance import AttendanceError, read_attendance
from bethy.config import Site


def _site(name: str = "college") -> Site:
    return Site(
        name=name,
        login_url="https://portal.example.edu/login",
        username_selector="#username",
        password_selector="#password",
        submit_selector="#submit",
        attendance_url="https://portal.example.edu/attendance",
        attendance_selector=".attendance",
    )


SITE = _site()


class FakeLocator:
    def __init__(self, page, selector):
        self._page = page
        self._selector = selector

    async def fill(self, value):
        self._page.filled[self._selector] = value

    async def click(self):
        self._page.clicked = True
        # Submitting applies the login outcome immediately (form state
        # after the POST settles); navigation, if any, happens in
        # expect_navigation's exit.
        self._page.visible = set(self._page.visible_after_login)

    async def is_visible(self):
        return self._selector in self._page.visible

    async def inner_text(self):
        if self._selector == self._page.fail_inner_text_selector:
            raise PlaywrightTimeoutError("locator timed out")
        return self._page.attendance_text


class _ExpectNavigation:
    def __init__(self, page):
        self._page = page

    async def __aenter__(self):
        return None

    async def __aexit__(self, *exc):
        if self._page.navigate_on_submit:
            self._page.url = self._page.post_login_url
            return False
        # AJAX login: no navigation happens, so Playwright times out.
        raise PlaywrightTimeoutError("navigation timed out")


class FakePage:
    def __init__(self):
        self.url = "about:blank"
        self.visible = {"#username", "#password", "#submit"}
        self.visible_after_login = set()
        self.filled = {}
        self.clicked = False
        self.visited = []
        self.timeout_ms = None
        self.navigate_on_submit = True
        self.post_login_url = "https://portal.example.edu/home"
        self.login_redirect_url = None
        self.attendance_redirect_url = None
        self.attendance_text = "  92% present  "
        self.fail_inner_text_selector = None

    def set_default_timeout(self, timeout):
        self.timeout_ms = timeout

    def locator(self, selector):
        return FakeLocator(self, selector)

    def expect_navigation(self, **kwargs):
        self.navigation_timeout = kwargs.get("timeout")
        return _ExpectNavigation(self)

    async def goto(self, url, **kwargs):
        self.visited.append(url)
        if url == SITE.login_url and self.login_redirect_url:
            self.url = self.login_redirect_url
        elif url == SITE.attendance_url and self.attendance_redirect_url:
            self.url = self.attendance_redirect_url
        else:
            self.url = url


class FakeContext:
    def __init__(self, page):
        self._page = page
        self.closed = False

    async def new_page(self):
        return self._page

    async def close(self):
        self.closed = True


class FakeBrowser:
    def __init__(self, page):
        self.context = FakeContext(page)
        self.closed = False

    async def new_context(self):
        return self.context

    async def close(self):
        self.closed = True


class _FakeAsyncPlaywright:
    def __init__(self, playwright):
        self._playwright = playwright

    async def __aenter__(self):
        return self._playwright

    async def __aexit__(self, *exc):
        return False


def _install_fake(monkeypatch):
    page = FakePage()
    browser = FakeBrowser(page)

    class FakeChromium:
        async def launch(self, headless=True):
            return browser

    class FakePlaywright:
        chromium = FakeChromium()

    monkeypatch.setattr(
        browser_module, "async_playwright", lambda: _FakeAsyncPlaywright(FakePlaywright())
    )
    return page, browser


def _read():
    return asyncio.run(read_attendance(SITE, "mukul", "s3cret"))


def test_successful_login_and_read(monkeypatch):
    page, browser = _install_fake(monkeypatch)
    assert _read() == "92% present"
    assert page.filled == {"#username": "mukul", "#password": "s3cret"}
    assert page.clicked is True
    assert page.visited == [SITE.login_url, SITE.attendance_url]
    assert browser.context.closed is True
    assert browser.closed is True


def test_ajax_login_without_navigation_still_succeeds(monkeypatch):
    page, _browser = _install_fake(monkeypatch)
    page.navigate_on_submit = False
    assert _read() == "92% present"


def test_failed_login_is_reported_immediately(monkeypatch):
    page, browser = _install_fake(monkeypatch)
    page.visible_after_login = {"#password"}  # form redisplayed with an error
    with pytest.raises(AttendanceError, match="Login failed"):
        _read()
    # No attendance navigation was attempted, and cleanup still ran.
    assert page.visited == [SITE.login_url]
    assert browser.context.closed is True
    assert browser.closed is True


def test_login_redirect_to_another_host_is_refused(monkeypatch):
    page, _browser = _install_fake(monkeypatch)
    page.login_redirect_url = "https://evil.example.net/login"
    with pytest.raises(AttendanceError, match="unexpected site"):
        _read()
    assert page.filled == {}  # credentials never entered on the wrong host


def test_attendance_redirect_to_another_host_is_refused(monkeypatch):
    page, _browser = _install_fake(monkeypatch)
    page.attendance_redirect_url = "https://evil.example.net/attendance"
    with pytest.raises(AttendanceError, match="unexpected site"):
        _read()


def test_missing_attendance_element_reports_a_timeout(monkeypatch):
    page, _browser = _install_fake(monkeypatch)
    page.fail_inner_text_selector = SITE.attendance_selector
    with pytest.raises(AttendanceError, match="timed out"):
        _read()


def test_result_is_capped(monkeypatch):
    page, _browser = _install_fake(monkeypatch)
    page.attendance_text = "x" * 3000
    assert len(_read()) == 2000


def test_attendance_errors_do_not_contain_the_password(monkeypatch):
    page, _browser = _install_fake(monkeypatch)
    page.visible_after_login = {"#password"}
    with pytest.raises(AttendanceError) as caught:
        _read()
    assert "s3cret" not in str(caught.value)
    assert "mukul" not in str(caught.value)


# -- dispatch surface ---------------------------------------------------


def test_dispatch_surfaces_the_attendance_error_message(monkeypatch, store):
    from bethy import dispatch

    class FakePolicyClient:
        async def route(self, text, sites):
            return {"action": "attendance.check", "argument": "college", "decision": "ALLOW"}

    async def broken_read_attendance(site, username, password):
        raise AttendanceError("Login failed for college: still showing the login form.")

    monkeypatch.setattr(dispatch, "policy_client", FakePolicyClient())
    monkeypatch.setattr(dispatch, "get_login", lambda store_, name: ("mukul", "s3cret"))
    monkeypatch.setattr(dispatch, "read_attendance", broken_read_attendance)
    reply = asyncio.run(
        dispatch.handle("check attendance college", {"college": SITE}, store)
    )
    assert reply == "Login failed for college: still showing the login form."


def test_dispatch_rejects_an_unknown_site_before_using_a_login(monkeypatch, store):
    from bethy import dispatch

    class FakePolicyClient:
        async def route(self, text, sites):
            return {"action": "attendance.check", "argument": "hogwarts", "decision": "ALLOW"}

    def forbidden_get_login(store_, name):
        raise AssertionError("get_login must not be called for an unknown site")

    monkeypatch.setattr(dispatch, "policy_client", FakePolicyClient())
    monkeypatch.setattr(dispatch, "get_login", forbidden_get_login)
    reply = asyncio.run(dispatch.handle("check attendance hogwarts", {}, store))
    assert reply.startswith("No site profile named hogwarts.")
