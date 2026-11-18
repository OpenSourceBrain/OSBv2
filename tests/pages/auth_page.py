# coding: utf-8
"""
Page object for the Keycloak authentication pages (login form).

The OSB portal delegates authentication to a Keycloak server running on a
separate subdomain (``accounts.{domain}``).  When the user clicks "Sign in"
on the portal header, the browser is redirected to a Keycloak login page.
After successful authentication, the user is sent back to the portal.

This page object models the Keycloak login form only.  The header-level
sign-in / user-menu interactions are in :class:`HomePage`.
"""

import logging
from typing import Optional

from css_selectors import AUTH_ERROR
from pages.base_page import BasePage

logger = logging.getLogger(__name__)


class AuthPage(BasePage):
    """
    Keycloak login form page.

    Notes
    -----
    This page is on a different subdomain than the portal (e.g.
    ``accounts.v2dev.opensourcebrain.org``), so Selenium's same-origin
    restrictions don't matter — the WebDriver operates at the browser level
    and can interact with any page.
    """

    # -- login form ------------------------------------------------------------

    def fill_username(self, username: str) -> None:
        """
        Type into the Keycloak ``#username`` field.

        Parameters
        ----------
        username : str
            The Keycloak username (not email address).
        """
        logger.info("Filling username field.")
        self.type_text("css selector", "#username", username)

    def fill_password(self, password: str) -> None:
        """
        Type into the Keycloak ``#password`` field.

        Parameters
        ----------
        password : str
            The Keycloak password.
        """
        logger.info("Filling password field.")
        self.type_text("css selector", "#password", password)

    def click_login(self) -> None:
        """
        Click the ``#kc-login`` submit button.

        After this click the browser redirects back to the OSB portal.
        The caller should wait for the portal to reload and the user menu
        to appear (use :func:`helpers.auth.login` which handles this end-to-end).
        """
        logger.info("Clicking Keycloak login button.")
        self.click("css selector", "#kc-login")

    def wait_until_loaded(self) -> None:
        """
        Wait until the Keycloak login form fields are present.

        Useful after clicking "Sign in" on the portal to confirm the
        redirect has completed.
        """
        logger.info("Waiting for Keycloak login form to load.")
        self.wait_for("css selector", "#username")
        self.wait_for("css selector", "#password")

    # -- error feedback --------------------------------------------------------

    def wait_for_error(self, timeout: Optional[int] = None) -> None:
        """
        Wait for the Keycloak error feedback to become visible.

        Selector: :data:`css_selectors.AUTH_ERROR`
        """
        logger.info("Waiting for the Keycloak error message.")
        self.wait_for_visible("css selector", AUTH_ERROR, timeout=timeout)

    def get_error_message(self) -> str:
        """
        Return the visible Keycloak error text, or an empty string.

        Returns
        -------
        str
            The first non-empty error message, or ``""`` when the login
            form shows no error.
        """
        for element in self.find_all("css selector", AUTH_ERROR):
            text = (element.text or "").strip()
            if text:
                return text
        return ""

    def is_error_displayed(self) -> bool:
        """
        Return ``True`` when the login form shows an error message.

        Returns
        -------
        bool
        """
        return bool(self.get_error_message())
