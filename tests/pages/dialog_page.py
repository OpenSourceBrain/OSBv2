# coding: utf-8
"""
Page object for the modal dialogs shared across the OSBv2 portal.

Several portal actions (adding a repository, editing or deleting a
workspace, editing the user profile) happen inside modal dialogs.  They
share the same chrome: a ``role="dialog"`` container with a title and a
Cancel button, closable with Cancel, the close icon or the Escape key.

The domain page objects do not expose these dialogs yet, so this object
provides the dialog chrome plus the small "open the dialog" shortcuts used
by the negative-path tests.  All selectors live in :mod:`css_selectors`, so
test modules never inline one.
"""

import logging
from typing import Optional

from selenium.webdriver import Keys
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from css_selectors import (
    ADD_REPOSITORY_BTN,
    CANCEL_BTN,
    DELETE_WORKSPACE_BTN,
    DIALOG,
    DIALOG_SUBMIT_BTN,
    DIALOG_TITLE,
    EDIT_PROFILE_BTN,
    EDIT_WORKSPACE_BTN,
    FORM_ERROR,
    PROFILE_INFO,
    REPOSITORY_LINK,
    REPOSITORY_URL_FIELD,
    USER_MENU_BTN,
    USER_MENU_LIST,
    USER_PROFILE_MENU_ITEM,
)
from pages.base_page import BasePage

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 15


class DialogPage(BasePage):
    """Generic modal-dialog interactions for the OSBv2 portal."""

    PAGE_PATH = "/"

    # ==========================================================================
    # Dialog chrome
    # ==========================================================================

    def wait_for_dialog(self, timeout: Optional[int] = None) -> None:
        """
        Wait for a modal dialog to be visible.

        Selector: :data:`css_selectors.DIALOG`
        """
        logger.info("Waiting for a modal dialog.")
        self.wait_for_visible("css selector", DIALOG, timeout=timeout)

    def is_dialog_open(self) -> bool:
        """
        Return ``True`` when at least one modal dialog is present.

        Returns
        -------
        bool
        """
        return bool(self.find_all("css selector", DIALOG))

    def wait_for_dialog_closed(self, timeout: int = DEFAULT_TIMEOUT) -> None:
        """
        Wait until no modal dialog is visible any more.

        Used by the cancel / Escape tests so they prove the dialog really
        closed instead of relying on a fixed sleep.
        """
        logger.info("Waiting for the modal dialog to close.")
        WebDriverWait(self.driver, timeout).until(
            EC.invisibility_of_element_located((By.CSS_SELECTOR, DIALOG))
        )

    def get_dialog_title(self) -> str:
        """
        Return the title text of the first dialog, or an empty string.

        Selector: :data:`css_selectors.DIALOG_TITLE`

        Returns
        -------
        str
        """
        try:
            return (self.find("css selector", DIALOG_TITLE).text or "").strip()
        except Exception:
            return ""

    def click_cancel(self) -> None:
        """
        Click the Cancel button of the open dialog.

        Selector: :data:`css_selectors.CANCEL_BTN`
        """
        logger.info("Clicking Cancel in the dialog.")
        self.click("xpath", CANCEL_BTN)

    def press_escape(self) -> None:
        """
        Close the open dialog with the Escape key.

        The key is sent to the ``body`` so the dialog, and not a focused
        text field, receives it.
        """
        logger.info("Pressing Escape to close the dialog.")
        self.driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)

    def submit(self) -> None:
        """
        Click the primary (submit) button of the open dialog.

        Selector: :data:`css_selectors.DIALOG_SUBMIT_BTN`
        """
        logger.info("Submitting the dialog form.")
        self.click("xpath", DIALOG_SUBMIT_BTN)

    def get_form_error_message(self) -> str:
        """
        Return the first visible validation message, or an empty string.

        Selector: :data:`css_selectors.FORM_ERROR`

        Returns
        -------
        str
        """
        for element in self.find_all("css selector", FORM_ERROR):
            text = (element.text or "").strip()
            if text:
                return text
        return ""

    def wait_for_form_error(self, timeout: Optional[int] = None) -> None:
        """
        Wait for a validation message to become visible.

        Selector: :data:`css_selectors.FORM_ERROR`
        """
        logger.info("Waiting for a form validation message.")
        self.wait_for_visible("css selector", FORM_ERROR, timeout=timeout)

    # ==========================================================================
    # Navigation shortcuts
    # ==========================================================================

    def wait_for_workspace_page(self, timeout: int = DEFAULT_TIMEOUT) -> None:
        """Wait until the browser is on a workspace detail page."""
        logger.info("Waiting for the workspace detail page.")
        WebDriverWait(self.driver, timeout).until(EC.url_contains("/workspaces/"))

    def open_user_profile(self, timeout: Optional[int] = None) -> None:
        """
        Open the profile page of the logged-in user from the header menu.

        The header menu mounts asynchronously, so the menu list is awaited
        before its entry is clicked; the profile page is then awaited before
        the owner-only control is checked.

        Selectors: :data:`css_selectors.USER_MENU_BTN`,
        :data:`css_selectors.USER_MENU_LIST`,
        :data:`css_selectors.USER_PROFILE_MENU_ITEM`,
        :data:`css_selectors.PROFILE_INFO`,
        :data:`css_selectors.EDIT_PROFILE_BTN`
        """
        logger.info("Opening the user profile page from the header menu.")
        self.click("css selector", USER_MENU_BTN)
        try:
            self.wait_for_visible("css selector", USER_MENU_LIST, timeout=timeout)
        except Exception as exc:
            raise RuntimeError(
                "The header user menu did not open at "
                f"{self.driver.current_url} (selector: '{USER_MENU_LIST}')."
            ) from exc
        self.click("xpath", USER_PROFILE_MENU_ITEM)
        try:
            self.wait_for_visible("css selector", PROFILE_INFO, timeout=timeout)
        except Exception as exc:
            raise RuntimeError(
                "The user profile page did not render at "
                f"{self.driver.current_url} (selector: '{PROFILE_INFO}')."
            ) from exc
        self.wait_for_visible("xpath", EDIT_PROFILE_BTN, timeout=timeout)

    # ==========================================================================
    # Dialog shortcuts
    # ==========================================================================

    def open_add_repository_dialog(self) -> None:
        """Open the add-repository dialog from the repositories page."""
        logger.info("Opening the add-repository dialog.")
        self.click("xpath", ADD_REPOSITORY_BTN)
        self.wait_for_dialog()

    def open_edit_workspace_dialog(self) -> None:
        """Open the edit-workspace dialog from a workspace detail page."""
        logger.info("Opening the edit-workspace dialog.")
        self.click("xpath", EDIT_WORKSPACE_BTN)
        self.wait_for_dialog()

    def open_delete_workspace_dialog(self) -> None:
        """Open the delete-workspace confirmation dialog."""
        logger.info("Opening the delete-workspace dialog.")
        self.click("xpath", DELETE_WORKSPACE_BTN)
        self.wait_for_dialog()

    def open_edit_profile_dialog(self) -> None:
        """Open the edit-profile dialog from the user profile page."""
        logger.info("Opening the edit-profile dialog.")
        self.click("xpath", EDIT_PROFILE_BTN)
        self.wait_for_dialog()

    # ==========================================================================
    # Repository dialog fields and listing
    # ==========================================================================

    def fill_repository_url(self, url: str) -> None:
        """
        Type a repository URL into the add-repository dialog.

        Parameters
        ----------
        url : str
            The repository URL to type (possibly malformed).

        Selector: :data:`css_selectors.REPOSITORY_URL_FIELD`
        """
        logger.info('Filling repository URL: "%s".', url)
        self.type_text("css selector", REPOSITORY_URL_FIELD, url)

    def count_repositories(self) -> int:
        """
        Return the number of repository entries currently listed.

        Selector: :data:`css_selectors.REPOSITORY_LINK`

        Returns
        -------
        int
        """
        return len(self.find_all("css selector", REPOSITORY_LINK))
