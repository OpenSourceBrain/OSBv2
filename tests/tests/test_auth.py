# coding: utf-8
"""
Authentication smoke tests: login, logout, and protected routes.

Tests
-----
- **test_home_page_loads** — the home page loads and the workspaces list is
  visible (no authentication needed).
- **test_login** — the Keycloak login flow (``AUTH_METHOD=ui``) works
  and the user menu appears after redirect.
- **test_logout** — the logout flow clears the session and the sign-in
  button reappears.
- **test_login_logout_round_trip** — a combined login → logout → login
  cycle.
- **test_protected_route_redirect** — unauthenticated users are redirected
  to Keycloak when accessing a protected route.
"""

import logging

import pytest

from helpers.auth import ensure_logged_in, login, logout

logger = logging.getLogger(__name__)


class TestAuth:
    """
    Login and logout flows.

    Notes
    -----
    These tests require valid credentials in the environment
    (``OSB_USERNAME`` / ``OSB_PASSWORD`` for UI login, or ``KC_ACCESS_TOKEN``
    for cookie auth).
    """

    @pytest.mark.smoke
    def test_home_page_loads(self, driver, base_url):
        """
        The home page loads and shows the workspace listing.

        This test works without authentication — any visitor can see
        featured / public workspaces.
        """
        logger.info("Navigating to %s", base_url)
        driver.get(base_url)

        # Wait for the workspaces list container to appear.
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC

        WebDriverWait(driver, 30).until(
            EC.presence_of_element_located(("css selector", "#workspaces-list"))
        )

        # Verify we landed on the portal (not the Keycloak page).
        current_url = driver.current_url
        assert "opensourcebrain.org" in current_url
        assert "accounts." not in current_url, (
            f"Expected portal URL, got accounts URL: {current_url}"
        )

    def test_login(self, driver, base_url):
        """
        Log in via the configured AUTH_METHOD and verify the user menu.

        Steps
        -----
        1. Navigate to the portal home page.
        2. Perform login (UI form or cookie).
        3. Assert the user menu button (``.user-menu-btn``) is visible.
        """
        logger.info("Navigating to %s for login test.", base_url)
        driver.get(base_url)

        login(driver)

        # After login, the user menu should be visible.
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC

        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located(("css selector", ".user-menu-btn"))
        )

        user_menu_btn = driver.find_element("css selector", ".user-menu-btn")
        username = user_menu_btn.text.strip()
        assert username, "User menu button should show a username."
        logger.info("Logged in as '%s'.", username)

    def test_logout(self, driver, base_url, authenticated_user):
        """
        Log out and verify the sign-in button reappears.

        Precondition: the user is already logged in (via the
        ``authenticated_user`` fixture).

        Steps
        -----
        1. Perform logout via the user menu.
        2. Assert the sign-in button is visible.
        """
        logger.info("Testing logout flow.")
        logout(driver)

        # After logout, the sign-in button should be visible.
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC

        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located(("css selector", ".sign-in"))
        )

        sign_in_btn = driver.find_element("css selector", ".sign-in")
        assert sign_in_btn.is_displayed(), (
            "Sign-in button should be visible after logout."
        )

    def test_login_logout_round_trip(self, driver, base_url, authenticated_user):
        """
        Perform a full login → logout → login cycle.

        Precondition: the user is already logged in (from the
        ``authenticated_user`` fixture).

        .. note::
           This test can be flaky on slow clusters where the OAuth
           logout -> re-login redirect chain takes too long.  The
           individual ``test_login`` and ``test_logout`` tests are
           more reliable for CI gate checks.

        Steps
        -----
        1. Navigate to the portal (ensures we are on the right page).
        2. Log out to clear the session.
        3. Log back in via the UI flow.
        4. Verify user menu visible.
        """
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC

        from config import OSB_USERNAME, OSB_PASSWORD

        logger.info("Round-trip: navigating to portal first.")
        driver.get(base_url)

        # The session-scoped driver may already be signed out because an
        # earlier test called ``logout()``; establish the precondition
        # here instead of trusting leaked fixture state.
        ensure_logged_in(driver)

        logger.info("Round-trip: logging out.")
        logout(driver)

        # Wait for the portal to settle back on the signed-out page.
        def _same_portal_host(driver):
            """True once the browser is back on the portal host.

            Tolerates the ``v2dev`` -> ``www.v2dev`` canonicalisation so the
            wait does not hang when the hostname gains a ``www.`` prefix.
            """
            from urllib.parse import urlparse

            def _strip_www(host):
                return host[4:] if host.startswith("www.") else host

            current_host = urlparse(driver.current_url).hostname or ""
            target_host = urlparse(base_url).hostname or ""
            return _strip_www(current_host) == _strip_www(target_host)

        WebDriverWait(driver, 30).until(_same_portal_host)

        # Navigate fresh to start the re-login flow.
        driver.get(base_url.rstrip("/") + "/login")

        # Should be on the Keycloak page now.
        try:
            WebDriverWait(driver, 30).until(
                EC.url_contains("accounts.")
            )
            WebDriverWait(driver, 30).until(
                EC.presence_of_element_located(("css selector", "#username"))
            )
        except Exception:
            pytest.fail(
                "Keycloak redirect did not complete: expected the "
                "login surface, but the browser is at "
                f"{driver.current_url!r}"
            )

        # Fill the form and submit.
        driver.execute_script(
            "document.querySelector('#username').value = arguments[0];"
            "document.querySelector('#password').value = arguments[1];"
            "document.querySelector('#username').dispatchEvent(new Event('input', {bubbles: true}));"
            "document.querySelector('#password').dispatchEvent(new Event('input', {bubbles: true}));",
            OSB_USERNAME, OSB_PASSWORD,
        )

        login_btn = WebDriverWait(driver, 30).until(
            EC.element_to_be_clickable(("css selector", "#kc-login"))
        )
        login_btn.click()

        # Wait for portal to reload.
        WebDriverWait(driver, 60).until(
            EC.presence_of_element_located(("css selector", ".user-menu-btn"))
        )
        logger.info("Round-trip re-login successful.")

    def test_protected_route_redirect(self, driver, base_url):
        """
        Accessing a protected route without authentication redirects
        to the Keycloak login page.

        The ``/workspaces/open/:id`` routes require authentication
        (they are wrapped in ``<ProtectedRoute>``).  Attempting to
        navigate there without an auth cookie should redirect to
        the accounts subdomain.

        Steps
        -----
        1. Navigate to a protected URL (e.g. ``/workspaces/open/1/jupyter``).
        2. Verify the browser is redirected to the Keycloak login page
           (URL contains ``accounts.``).
        """
        logger.info("Testing protected route redirect.")

        # Establish the signed-out precondition instead of trusting leaked
        # fixture state: the shared driver may still be signed in, and a live
        # Keycloak SSO cookie would silently sign the browser back in when the
        # protected route bounces through ``accounts.``.  ``logout()`` drives
        # the app's own sign-out, which clears the SPA tokens and ends the
        # Keycloak SSO session.
        driver.get(base_url)
        ensure_logged_in(driver)
        logout(driver)

        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC

        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located(("css selector", ".sign-in")),
            message=(
                "Expected a signed-out portal before visiting the protected "
                f"route, got {driver.current_url!r}"
            ),
        )

        driver.get(base_url.rstrip("/") + "/workspaces/open/1/jupyter")

        WebDriverWait(driver, 15).until(
            EC.url_contains("accounts."),
            message=(
                "Expected redirect to the accounts subdomain, got "
                f"{driver.current_url!r}"
            ),
        )
        logger.info("Redirected to Keycloak: %s", driver.current_url)

    def test_session_expiry_redirects_to_login(self, driver, base_url):
        """
        An invalidated session redirects a protected route to the login surface.

        Steps
        -----
        1. Navigate to the portal home page.
        2. Log in via the configured ``AUTH_METHOD`` and confirm the user
           menu is visible.
        3. Invalidate the session by dropping all cookies (this removes the
           ``kc-access`` token).
        4. Navigate to a protected URL
           (``/workspaces/open/1/jupyter``).
        5. Assert the browser is redirected to the Keycloak login surface
           (URL contains ``accounts.`` and ``#username`` is shown).
        """
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC

        logger.info(
            "Navigating to %s for the session-expiry test.", base_url
        )
        driver.get(base_url)

        ensure_logged_in(driver)

        # Confirm we really are logged in before invalidating the session.
        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located(("css selector", ".user-menu-btn"))
        )

        # Invalidate the session the way a real expiry does.  Dropping the
        # portal cookies alone is not enough: the Keycloak SSO session on the
        # ``accounts.`` host outlives them and silently signs the browser back
        # in, so sign out through the app first (that ends the SSO session too)
        # and then clear every cookie and both web storages.
        logout(driver)
        driver.delete_all_cookies()
        driver.execute_script(
            "window.localStorage.clear(); window.sessionStorage.clear();"
        )

        # Reload the portal and prove the session really is gone before touching
        # the protected route.
        driver.get(base_url)
        WebDriverWait(driver, 30).until(
            EC.presence_of_element_located(("css selector", ".sign-in")),
            message=(
                "Expected a signed-out portal after invalidating the session, "
                f"got {driver.current_url!r}"
            ),
        )

        remaining = {cookie["name"] for cookie in driver.get_cookies()}
        assert not remaining & {"kc-access", "accessToken"}, (
            "Session cookies survived sign-out: "
            f"{sorted(remaining)}"
        )

        stores = driver.execute_script(
            "return [Object.keys(window.localStorage), "
            "Object.keys(window.sessionStorage)];"
        )
        leaked = [
            key
            for store in stores
            for key in store
            if "token" in key.lower() or key.lower().startswith("kc")
        ]
        assert not leaked, f"Session tokens survived sign-out: {leaked}"

        driver.get(base_url.rstrip("/") + "/workspaces/open/1/jupyter")

        WebDriverWait(driver, 30).until(
            EC.url_contains("accounts."),
            message=(
                "Expected redirect to the Keycloak login surface after "
                "invalidating cookies and storage, got "
                f"{driver.current_url!r}"
            ),
        )
        assert "accounts." in driver.current_url, (
            "Expected redirect to the Keycloak login surface after session "
            f"expiry, got {driver.current_url}"
        )
        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located(("css selector", "#username"))
        )
        logger.info(
            "Session expiry redirected to login surface: %s",
            driver.current_url,
        )
