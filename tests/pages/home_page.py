# coding: utf-8
"""
Page object for the OSBv2 home / workspaces listing page.

URL: ``/`` (redirects to ``/workspaces``)

This is the landing page shown to all users (authenticated or not).
It displays workspace cards in tabs:

- **Featured** — curated workspaces highlighted by admins.
- **Public** — all publicly visible workspaces.
- **All / My workspaces** — private workspaces belonging to the
  currently logged-in user (visible only when authenticated).

The left MainDrawer sidebar provides navigation to workspaces and
repositories, a "Create new" button, and info/support links.

The header (AppBar) shows either a "Sign in" button or, when
authenticated, the username with a dropdown user menu.
"""

import logging
from typing import Optional

from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from css_selectors import (
    CREATE_NEW_MENU,
    CREATE_NEW_MENU_ITEM_REPOSITORY,
    CREATE_NEW_MENU_ITEM_WORKSPACE,
    DIALOG,
    PUBLIC_WORKSPACES_TAB_SELECTED,
    TEMPLATE_COMPUTATIONAL_MODELING,
)
from pages.base_page import BasePage

logger = logging.getLogger(__name__)


class HomePage(BasePage):
    """
    The OSBv2 home page (workspaces listing).

    Attributes
    ----------
    PAGE_PATH : str
        Root path (``/``) – the portal redirects to ``/workspaces``.
    """

    PAGE_PATH = "/"

    # ==========================================================================
    # Workspace listing tabs
    # ==========================================================================

    def click_featured_tab(self) -> None:
        """
        Click the "Featured" workspaces tab.

        Selector: ``#featured-tab``
        """
        logger.info("Clicking 'Featured' tab.")
        self.click("css selector", "#featured-tab")

    def click_public_tab(self) -> None:
        """
        Click the "Public" workspaces tab.

        Selector: ``#public-tab``
        """
        logger.info("Clicking 'Public' tab.")
        self.click("css selector", "#public-tab")

    def click_all_your_workspaces_tab(self) -> None:
        """
        Click the "All / My workspaces" tab.

        Selector: ``#your-all-workspaces-tab``
        """
        logger.info("Clicking 'All / My workspaces' tab.")
        self.click("css selector", "#your-all-workspaces-tab")

    def is_public_tab_active(self) -> bool:
        """
        Check whether the "Public" workspaces tab is currently selected.

        Returns
        -------
        bool
            ``True`` if the selected Public tab element is present,
            ``False`` otherwise.  Never raises when the element is
            absent.
        """
        try:
            self.find("css selector", PUBLIC_WORKSPACES_TAB_SELECTED)
            return True
        except Exception:
            return False

    # ==========================================================================
    # Workspace listing content
    # ==========================================================================

    def wait_for_workspaces_list(self, timeout: Optional[int] = None) -> None:
        """
        Wait for the workspace listing container to be present.

        Selector: ``#workspaces-list``
        """
        self.wait_for("css selector", "#workspaces-list", timeout=timeout)

    def is_workspaces_listing_displayed(self) -> bool:
        """Return ``True`` when the ``#workspaces-list`` container is visible."""
        try:
            self.wait_for_visible("css selector", "#workspaces-list")
            return True
        except Exception:
            return False

    def get_workspace_cards(self) -> list[WebElement]:
        """
        Return all workspace card containers currently visible.

        A card is a ``div.workspace-card`` inside the ``#workspaces-list``
        container.  The container carries neither ``href`` nor
        ``aria-label``; the workspace name lives on the card's title anchor
        (``a.workspace-page-link``), so callers address that anchor.

        Returns
        -------
        list[WebElement]
            The rendered card containers.  The asynchronous render is waited
            for first, so an empty list means the listing is genuinely empty.
        """
        self.wait_for_visible("css selector", "#workspaces-list")
        return self.find_all("css selector", "#workspaces-list div.workspace-card")

    def get_workspace_title_links(self) -> list[WebElement]:
        """
        Return the title anchor of every rendered workspace card.

        A card is a ``div.workspace-card``; the workspace name is rendered on
        the card's title anchor ``a.workspace-page-link`` (its ``aria-label``,
        falling back to its text).  The card container itself carries neither
        ``href`` nor ``aria-label``, so the name is read from this anchor.

        This is a pure read: it deliberately does **not** wait, so a caller
        that asserts an *empty* listing is not blocked by a wait.  Callers
        that need at least one card call ``wait_for_workspace_cards()`` first.

        Returns
        -------
        list[WebElement]
            The rendered title anchors, in DOM order.
        """
        return self.find_all(
            "css selector",
            "#workspaces-list div.workspace-card a.workspace-page-link",
        )

    def wait_for_workspace_cards(self, timeout: Optional[int] = None) -> None:
        """
        Wait for at least one workspace card to render inside the listing.

        A freshly created workspace renders its card before it becomes
        actionable (the card text starts with "Cloning workspace. Please
        wait."), so every card-consuming helper waits here instead of
        reading the DOM immediately.
        """
        self.wait_for(
            "css selector",
            "#workspaces-list div.workspace-card",
            timeout=timeout,
        )

    def click_first_workspace(self) -> None:
        """
        Click the title link of the first workspace card on the page.

        The card container has no ``href``; the navigable element is the
        title anchor ``a.workspace-page-link`` inside the card, which the
        probe confirmed navigates from ``/`` to ``/workspaces/<id>``.
        Raises ``RuntimeError`` with the URL, selector and card count when
        no card is rendered.
        """
        logger.info("Clicking the first workspace card.")
        selector = "#workspaces-list div.workspace-card .workspace-page-link"
        cards = self.get_workspace_cards()
        if not cards:
            raise RuntimeError(
                "No workspace cards found at "
                f"{self.driver.current_url} (selector: '{selector}')."
            )
        self.click("css selector", selector)

    def click_workspace_by_name(self, name: str) -> None:
        """
        Click the title link of the workspace card with the given name.

        The match is on the card's title anchor (``a.workspace-page-link``),
        which is where the workspace name is rendered; the card container
        itself carries neither ``href`` nor ``aria-label``.

        Parameters
        ----------
        name : str
            The workspace name to search for (exact match on aria-label).
        """
        logger.info('Clicking workspace with name "%s".', name)
        selector = (
            "#workspaces-list div.workspace-card "
            f'a.workspace-page-link[aria-label="{name}"]'
        )
        self.wait_for_workspace_cards()
        if not self.is_workspace_listed(name):
            titles = [
                link.get_attribute("aria-label")
                for link in self.find_all(
                    "css selector",
                    "#workspaces-list div.workspace-card a.workspace-page-link",
                )
            ]
            raise RuntimeError(
                f"Workspace '{name}' is not listed at "
                f"{self.driver.current_url} (selector: '{selector}'; "
                f"rendered cards: {titles})."
            )
        self.click("css selector", selector)

    def is_workspace_listed(self, name: str) -> bool:
        """
        Check whether a workspace card with the given name is present.

        Waits (bounded) for the asynchronous listing to render the card,
        then matches the card's title anchor ``aria-label``, which is where
        the workspace name is rendered.

        Parameters
        ----------
        name : str
            The workspace name (exact match on aria-label).

        Returns
        -------
        bool
            ``True`` if the card is present, ``False`` otherwise.  Never
            raises when the element is absent.
        """
        selector = (
            "#workspaces-list div.workspace-card "
            f'a.workspace-page-link[aria-label="{name}"]'
        )
        try:
            self.wait_for("css selector", selector, timeout=10)
            return True
        except Exception:
            return False

    # ==========================================================================
    # Sidebar / MainDrawer
    # ==========================================================================

    def click_create_new_button(self) -> None:
        """
        Click the "Create new" button in the left sidebar.

        Selector: ``#create-new-workspace-repository``
        """
        logger.info("Clicking 'Create new' button in sidebar.")
        self.click("css selector", "#create-new-workspace-repository")

    def select_create_workspace_from_menu(self) -> None:
        """
        From the "Create new" dropdown menu, select "Workspace".

        The menu appears after clicking "Create new".  The menuitem is
        addressed by its text through one XPath and only clicked once it is
        clickable, so clickability is re-evaluated at the moment of the
        click instead of relying on a snapshot taken before the listing
        finished re-rendering.
        """
        logger.info("Selecting 'Workspace' from the create-new menu.")

        # Wait for the menu to open.
        self.wait_for("css selector", CREATE_NEW_MENU)

        self.wait_for_clickable("xpath", CREATE_NEW_MENU_ITEM_WORKSPACE)
        self.click("xpath", CREATE_NEW_MENU_ITEM_WORKSPACE)
        logger.info("Clicked workspace menuitem.")

    def select_create_repository_from_menu(self) -> None:
        """
        From the "Create new" dropdown menu, select "Repository".

        The menu appears after clicking "Create new".  This clicks the
        menuitem whose text contains "Repository", which opens the
        ``EditRepoDialog`` (Add repository form).  As with the workspace
        entry, the node is addressed by one XPath and revalidated as
        clickable at the moment of the click.
        """
        logger.info("Selecting 'Repository' from the create-new menu.")

        self.wait_for("css selector", CREATE_NEW_MENU)

        self.wait_for_clickable("xpath", CREATE_NEW_MENU_ITEM_REPOSITORY)
        self.click("xpath", CREATE_NEW_MENU_ITEM_REPOSITORY)
        logger.info("Clicked repository menuitem.")

    # ==========================================================================
    # Header / AppBar
    # ==========================================================================

    def is_logged_in(self) -> bool:
        """
        Check whether the user menu button (``.user-menu-btn``) is visible,
        indicating the user is authenticated.
        """
        try:
            WebDriverWait(self.driver, 3).until(
                EC.presence_of_element_located(
                    ("css selector", ".user-menu-btn")
                )
            )
            return True
        except Exception:
            return False

    def get_logged_in_username(self) -> str:
        """
        Return the username displayed in the header user menu button.

        Returns
        -------
        str
            The username text, or an empty string if not logged in.
        """
        try:
            el = self.find("css selector", ".user-menu-btn")
            return el.text or ""
        except Exception:
            return ""

    def click_sign_in(self) -> None:
        """
        Click the "Sign in" button in the header.

        The header renders the sign-in control only in the signed-out state,
        so that precondition is established first; with a live session the
        signed-in header renders the user menu instead and this click would
        wait on a control that never appears.

        Selector: ``.sign-in`` (precondition via
        :func:`helpers.auth.ensure_logged_out`)

        This redirects the browser to the Keycloak login page on the
        accounts subdomain.
        """
        from helpers.auth import ensure_logged_out

        logger.info("Clicking 'Sign in' button.")
        ensure_logged_out(self.driver)
        self.click("css selector", ".sign-in")

    def open_user_menu(self) -> None:
        """
        Open the user dropdown menu by clicking the username button.

        Precondition: user must be logged in (``.user-menu-btn`` visible).
        """
        logger.info("Opening user menu.")
        self.click("css selector", ".user-menu-btn")

    def click_logout_from_menu(self) -> None:
        """
        Click the "Logout" item in the user dropdown menu.

        Precondition: the user menu must already be open.
        """
        logger.info("Clicking 'Logout' menu item.")
        self.click("css selector", ".logout-menu-item")

    def wait_for_user_menu(self, timeout: Optional[int] = None) -> None:
        """
        Wait for the user menu button to appear (user is logged in).

        Selector: ``.user-menu-btn``
        """
        self.wait_for_visible("css selector", ".user-menu-btn", timeout=timeout)

    # ==========================================================================
    # Sidebar navigation
    # ==========================================================================

    def click_about_in_sidebar(self) -> None:
        """
        Click the "About" link in the sidebar to open the About dialog.

        The "About" item is under the "Info & Support" section in the
        left MainDrawer sidebar.  It is a ``<span>`` with text "About".
        """
        logger.info("Clicking 'About' in sidebar.")
        self.click("xpath", '//span[text()="About"]')

    def click_workspaces_in_sidebar(self) -> None:
        """
        Click the "Workspaces" navigation item in the sidebar.

        Selector: sidebar ListItemButton with text "Workspaces".
        """
        logger.info("Clicking 'Workspaces' in sidebar.")
        self.click("xpath", '//*[text()="Workspaces"]')

    def click_repositories_in_sidebar(self) -> None:
        """
        Click the "Repositories" navigation item in the sidebar.

        Selector: sidebar ListItemButton with text "Repositories".
        """
        logger.info("Clicking 'Repositories' in sidebar.")
        self.click("xpath", '//*[text()="Repositories"]')

    # ==========================================================================
    # About dialog
    # ==========================================================================

    def wait_for_about_dialog(self, timeout: Optional[int] = None) -> None:
        """
        Wait for the About dialog to appear.

        The dialog is a MUI Dialog element with the title "About".
        """
        logger.info("Waiting for About dialog.")
        self.wait_for("xpath", '//*[text()="About"]/ancestor::div[@role="dialog"]', timeout=timeout)

    def close_about_dialog(self) -> None:
        """
        Close the About dialog by clicking its close IconButton.

        The close button is an ``<IconButton>`` containing a ``<CloseIcon>``
        inside the dialog title.
        """
        logger.info("Closing About dialog.")
        close_btns = self.find_all("xpath", '//div[@role="dialog"]//button')
        for btn in close_btns:
            # The close button is typically the only button in the dialog header.
            if btn.is_displayed():
                btn.click()
                return

    def is_about_dialog_open(self) -> bool:
        """
        Check whether the About dialog is currently open and visible.

        MUI keeps a closed modal mounted with ``aria-hidden="true"`` (and the
        ``MuiModal-hidden`` class), so a presence-only check keeps reporting
        the dialog as open after it has been closed.  The dialog counts as
        open only when it is both displayed and not ``aria-hidden``.

        Selector: ``//*[text()="About"]/ancestor::div[@role="dialog"]``

        Returns
        -------
        bool
        """
        selector = '//*[text()="About"]/ancestor::div[@role="dialog"]'
        for dialog in self.find_all("xpath", selector):
            displayed = dialog.is_displayed()
            aria_hidden = dialog.get_attribute("aria-hidden") == "true"
            if displayed and not aria_hidden:
                return True
        return False

    # ==========================================================================
    # Workspace toolbar / creation from templates
    # ==========================================================================

    def wait_for_template_toolbox(self) -> None:
        """
        Wait for the workspace template toolbox to appear.

        The toolbox is shown inside the "Create new workspace" dialog
        and also on the "My workspaces" tab when the user has 0 workspaces.

        Selector: ``#computational-modeling`` (the grid container), which is
        mounted inside the dialog -- so the dialog is waited for first, then
        the toolbox inside it.  Both waits report the URL they gave up on.
        """
        self.wait_for_visible(
            "css selector",
            DIALOG,
            message=(
                "The create-workspace dialog never opened; the 'Workspace' "
                "menuitem click did not open it (url=%s)." % self.driver.current_url
            ),
        )
        self.wait_for_visible(
            "css selector",
            TEMPLATE_COMPUTATIONAL_MODELING,
            message=(
                "The create-workspace template toolbox never appeared inside "
                "the dialog (url=%s)." % self.driver.current_url
            ),
        )

    def click_template(self, template_id: str) -> None:
        """
        Click a workspace template card.

        Parameters
        ----------
        template_id : str
            One of ``#data-analysis``, ``#interactive-development``,
            ``#computational-modeling``, or ``#workspace-from-repository``.
        """
        logger.info("Clicking template: %s", template_id)
        # ``#<template-id>`` is a non-interactive MUI grid wrapper; the real
        # click target is the <button> it contains.  Scope the lookup to the
        # open dialog so the identical card rendered on the page behind the
        # modal cannot intercept the click.
        card_button = 'div[role="dialog"] %s button' % template_id
        self.wait_for_clickable("css selector", card_button)
        self.click("css selector", card_button)

    # ==========================================================================
    # Workspace creation form (WorkspaceEditor)
    # ==========================================================================

    def wait_for_create_workspace_form(self) -> None:
        """
        Wait for the workspace editor dialog to open.

        Selector: ``#workspaceName`` (the "Workspace name" field of the
        WorkspaceEditor).  ``.MuiDialogContent-root`` is deliberately *not*
        used: that generic MUI class is already present on the template
        picker dialog, so waiting on it returned before the editor existed.
        """
        self.wait_for_visible("css selector", "#workspaceName")

    def fill_workspace_name(self, name: str) -> None:
        """
        Type into the ``#workspaceName`` text field.

        Parameters
        ----------
        name : str
            The workspace name.
        """
        logger.info('Filling workspace name: "%s".', name)
        self.type_text("css selector", "#workspaceName", name)

    def fill_workspace_description(self, description: str) -> None:
        """
        Type into the workspace description textarea.

        Parameters
        ----------
        description : str
            The description text (supports Markdown).
        """
        logger.info("Filling workspace description.")
        self.type_text(
            "css selector",
            'textarea[class*="section-container input"]',
            description,
        )

    def clear_workspace_name(self) -> None:
        """
        Clear the ``#workspaceName`` text field.

        Used by the validation tests to submit the create-workspace form
        with a genuinely blank name.
        """
        logger.info("Clearing the workspace name field.")
        self.find("css selector", "#workspaceName").clear()

    def click_create_workspace_submit(self) -> None:
        """
        Click the ``#create-a-new-workspace-button`` submit button.

        This creates the workspace and closes the dialog.
        """
        logger.info("Clicking 'Create A New Workspace' button.")
        self.click("css selector", "#create-a-new-workspace-button")

    # ==========================================================================
    # Search and filter (workspaces page)
    # ==========================================================================

    def type_search(self, query: str) -> None:
        """
        Type a search query into the search text field.

        Selector: ``#standard-start-adornment``
        """
        logger.info('Searching workspaces for "%s".', query)
        self.type_text("css selector", "#standard-start-adornment", query)

    def open_filter_popover(self) -> None:
        """
        Click the "Filter" button to open the filter popover.

        The filter button contains a ``Badge`` with a ``FilterListIcon``.
        We target the button by its text using XPath.
        """
        logger.info("Opening filter popover.")
        self.click("xpath", '//button[contains(., "Filter")]')

    def wait_for_filter_popover(self) -> None:
        """
        Wait for the filter popover to appear.

        Selector: ``#popover``
        """
        self.wait_for_visible("css selector", "#popover")
