# coding: utf-8
"""
Page objects for the OSBv2 repository listing and detail pages.

Repository listing
    URL: ``/repositories``
    Shows all discoverable repositories with tabs ("All repositories" /
    "My repositories"), a grid/list toggle, search, and filter.

Repository detail
    URL: ``/repositories/:repositoryId``
    Shows repository metadata, a Markdown description, and a file tree
    for browsing and selecting content.  Provides buttons to create a
    new workspace from selected files or add files to an existing
    workspace.
"""

import logging
import re
from typing import Optional

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from css_selectors import (
    CANCEL_BTN,
    CREATE_NEW_BTN,
    CREATE_NEW_REPOSITORY_MENU_ITEM,
    DIALOG,
    REPOSITORY_EDIT_BTN,
    REPOSITORY_DETAIL_LINK_XPATH,
    REPOSITORY_LINK,
    REPOSITORY_NAME_INPUT,
    REPOSITORY_TAGS_INPUT,
    REPOSITORY_TYPE_INPUT,
    REPOSITORY_URL_INPUT,
)
from pages.base_page import BasePage

logger = logging.getLogger(__name__)


class RepositoriesPage(BasePage):
    """
    Repository listing page.

    Attributes
    ----------
    PAGE_PATH : str
        ``/repositories``
    """

    PAGE_PATH = "/repositories"

    # ==========================================================================
    # Page readiness
    # ==========================================================================

    def wait_for_repositories_list(self, timeout: Optional[int] = None) -> None:
        """
        Wait for the repositories list container to appear.

        Selector: ``#repositories-list``
        """
        self.wait_for_visible(
            "css selector", "#repositories-list", timeout=timeout
        )
        # Rows are fetched asynchronously after the container paints, so
        # also wait for the first repository row before returning.
        self.wait_for_visible(
            "css selector", "#repositories-list tbody tr", timeout=timeout
        )

    # ==========================================================================
    # Tabs
    # ==========================================================================

    def click_all_repositories_tab(self) -> None:
        """
        Click the "All repositories" tab.

        This tab is always visible.  It shows every public repository.

        Uses XPath to match the button by its text content.
        """
        logger.info("Clicking 'All repositories' tab.")
        self.click("xpath", '//button[contains(., "All repositories")]')

    def click_my_repositories_tab(self) -> None:
        """
        Click the "My repositories" tab.

        This tab is only visible when a user is logged in.  It lists
        repositories owned by the current user.

        Uses XPath to match the button by its text content.
        """
        logger.info("Clicking 'My repositories' tab.")
        self.click("xpath", '//button[contains(., "My repositories")]')

    # ==========================================================================
    # Grid / List toggle
    # ==========================================================================

    def click_grid_view(self) -> None:
        """
        Switch to the grid (card) view of repositories.

        The toggle is a ``ButtonGroup`` with ``aria-label="Disabled elevation buttons"``
        containing two ``IconButton`` children.  The grid button is the
        first child (it shows the ``WindowIcon``).
        """
        logger.info("Switching to grid view.")
        self.click(
            "xpath",
            '(//div[@aria-label="Disabled elevation buttons"]//button)[1]',
        )

    def click_list_view(self) -> None:
        """
        Switch to the list (table) view of repositories.

        The toggle is a ``ButtonGroup`` with ``aria-label="Disabled elevation buttons"``
        containing two ``IconButton`` children.  The list button is the
        second child (it shows the ``ListIcon``).
        """
        logger.info("Switching to list view.")
        self.click(
            "xpath",
            '(//div[@aria-label="Disabled elevation buttons"]//button)[2]',
        )

    def get_repository_link_x_offsets(self) -> list[int]:
        """
        Return the horizontal offset of every visible repository link.

        Repository links are located with
        :data:`css_selectors.REPOSITORY_DETAIL_LINK_XPATH`.  The number of
        distinct offsets tells the layouts apart: a single distinct x means
        the list (table) layout, several mean the grid (card) layout.

        Returns
        -------
        list[int]
            One x coordinate per visible repository link.
        """
        return [
            link.location["x"]
            for link in self.find_all("xpath", REPOSITORY_DETAIL_LINK_XPATH)
            if link.is_displayed()
        ]

    # ==========================================================================
    # Add repository (EditRepoDialog)
    # ==========================================================================

    def wait_for_add_repository_dialog(self, timeout: Optional[int] = None) -> None:
        """
        Wait for the "Add repository" dialog (EditRepoDialog) to appear.

        The dialog has CSS class ``repository-edit-modal``.
        """
        logger.info("Waiting for Add repository dialog.")
        self.wait_for(
            "css selector", ".repository-edit-modal", timeout=timeout
        )

    def fill_repository_url(self, url: str) -> None:
        """
        Type a repository URL into the URL field.

        The URL input has class ``repository-url-input-element`` but is
        a MUI ``<div>`` wrapper, not a native ``<input>``.  We find the
        actual ``<input>`` inside it and set the value via JavaScript.
        """
        logger.info('Filling repository URL: "%s".', url)
        parent = self.find("css selector", ".repository-url-input-element")
        input_el = parent.find_element("css selector", "input")
        self.driver.execute_script("arguments[0].value = arguments[1]; arguments[0].dispatchEvent(new Event('input', {bubbles: true}));", input_el, url)

    def fill_repository_name(self, name: str) -> None:
        """
        Type a name into the ``#repo-name`` text field.

        Parameters
        ----------
        name : str
            The repository name (displayed in listings).
        """
        logger.info('Filling repository name: "%s".', name)
        self.type_text("css selector", "#repo-name", name)

    def click_add_repository(self) -> None:
        """
        Click the "Add" button to submit the repository.

        Selector: ``.repository-add-button``.
        """
        logger.info("Clicking 'Add' button.")
        self.click("css selector", ".repository-add-button")

    # ==========================================================================
    # Create-repository dialog
    # ==========================================================================

    def open_create_repository_dialog(
        self, timeout: Optional[int] = None
    ) -> None:
        """
        Open the "Create new" → "Repository" dialog.

        Clicks the sidebar "Create new" button, then the "Repository" menu
        entry, and waits until the dialog is displayed.

        Selectors: :data:`css_selectors.CREATE_NEW_BTN`,
        :data:`css_selectors.CREATE_NEW_REPOSITORY_MENU_ITEM`,
        :data:`css_selectors.DIALOG`.
        """
        logger.info("Opening the create-repository dialog.")
        self.click("xpath", CREATE_NEW_BTN)
        self.click("xpath", CREATE_NEW_REPOSITORY_MENU_ITEM)
        self.wait_for_visible("css selector", DIALOG, timeout=timeout)

    def fill_repository_form(
        self,
        url: str,
        name: str,
        type_option: Optional[str] = None,
        tags: Optional[list[str]] = None,
    ) -> None:
        """
        Fill the add-repository dialog.

        Parameters
        ----------
        url : str
            Repository URL typed into the URL input.
        name : str
            Repository name typed into the name input.
        type_option : str, optional
            Repository type selected in the type field (typed and confirmed
            with ``ENTER`` so no option-list selector is needed).
        tags : list[str], optional
            Tags, each committed with ``ENTER``.

        Selectors: :data:`css_selectors.REPOSITORY_URL_INPUT`,
        :data:`css_selectors.REPOSITORY_NAME_INPUT`,
        :data:`css_selectors.REPOSITORY_TYPE_INPUT`,
        :data:`css_selectors.REPOSITORY_TAGS_INPUT`.
        """
        logger.info('Filling repository form: url="%s", name="%s".', url, name)

        url_input = self.wait_for_visible("css selector", REPOSITORY_URL_INPUT)
        url_input.clear()
        url_input.send_keys(url)

        name_input = self.wait_for_visible("css selector", REPOSITORY_NAME_INPUT)
        name_input.clear()
        name_input.send_keys(name)

        if type_option:
            type_input = self.wait_for_visible(
                "css selector", REPOSITORY_TYPE_INPUT
            )
            type_input.click()
            type_input.send_keys(type_option)
            type_input.send_keys(Keys.ENTER)

        for tag in tags or []:
            tag_input = self.wait_for_visible(
                "css selector", REPOSITORY_TAGS_INPUT
            )
            tag_input.click()
            tag_input.send_keys(tag)
            tag_input.send_keys(Keys.ENTER)

    def cancel_repository_dialog(self, timeout: Optional[int] = None) -> None:
        """
        Cancel the open repository dialog and wait until it is gone.

        The dialog must be open first; the cancel button is then clicked and
        the call blocks until no dialog is visible.

        Selectors: :data:`css_selectors.DIALOG`,
        :data:`css_selectors.CANCEL_BTN`.
        """
        logger.info("Cancelling the repository dialog.")
        self.wait_for_visible("css selector", DIALOG, timeout=timeout)
        self.click("xpath", CANCEL_BTN)
        WebDriverWait(self.driver, timeout or 20).until(
            EC.invisibility_of_element_located((By.CSS_SELECTOR, DIALOG))
        )

    # ==========================================================================
    # Search and filter
    # ==========================================================================

    def type_search(self, query: str) -> None:
        """
        Type a search query into the repositories search field.

        Selector: ``#standard-start-adornment`` (same id as workspaces search).
        """
        logger.info('Searching repositories for "%s".', query)
        self.type_text("css selector", "#standard-start-adornment", query)

    def open_filter_popover(self) -> None:
        """
        Open the filter popover for repositories.

        Selector: ``button:has-text("Filter")``
        """
        logger.info("Opening repository filter popover.")
        self.click("xpath", '//button[contains(., "Filter")]')

    # ==========================================================================
    # Repository cards / rows
    # ==========================================================================

    def click_first_repository(self) -> None:
        """
        Open the first repository in the listing.

        Entries render as table rows inside ``#repositories-list`` whose
        title is a link element without an ``href`` (client-side routing),
        so the first row's title anchor is clicked.  If no rows render,
        raises ``RuntimeError`` reporting the real row count.
        """
        logger.info("Clicking first repository in the list.")
        self.wait_for_visible("css selector", "#repositories-list tbody tr")
        rows = self.find_all("css selector", "#repositories-list tbody tr")
        if not rows:
            raise RuntimeError(
                "No repository rows rendered in the repositories listing "
                f"(row count: {len(rows)}) — API may be down."
            )
        titles = rows[0].find_elements("xpath", ".//a")
        (titles[0] if titles else rows[0]).click()

    def click_repository_by_name(self, name: str) -> None:
        """
        Click a repository card with a specific name.

        For list/table view, the name is in a `<Typography>` heading
        inside a `<Link>`.
        """
        logger.info('Clicking repository with name "%s".', name)
        self.click("xpath", f'//a[contains(., "{name}")]')

    def get_repository_row_texts(self) -> list[str]:
        """
        Return the visible text of every repository row in the listing.

        Selector: :data:`css_selectors.REPOSITORY_LINK`.

        Returns
        -------
        list[str]
            One stripped text per displayed row.
        """
        return [
            (row.text or "").strip()
            for row in self.find_all("css selector", REPOSITORY_LINK)
            if row.is_displayed()
        ]

    def find_repository_row(self, fragment: str):
        """
        Return the first repository row whose text contains ``fragment``.

        Selector: :data:`css_selectors.REPOSITORY_LINK`.

        Parameters
        ----------
        fragment : str
            Case-insensitive substring of the row text.

        Returns
        -------
        WebElement
            The matching row.

        Raises
        ------
        RuntimeError
            When no row matches; the message quotes the observed row count
            and the current URL instead of returning an empty value.
        """
        rows = self.find_all("css selector", REPOSITORY_LINK)
        needle = fragment.strip().lower()
        for row in rows:
            if needle in (row.text or "").lower():
                return row
        raise RuntimeError(
            f"No repository row contains {fragment!r} — "
            f"row count: {len(rows)}, URL: {self.driver.current_url}"
        )

    def open_repository_by_title(self, fragment: str) -> None:
        """
        Open the repository whose title contains ``fragment``.

        The rendered title anchors carry no ``href`` attribute (client-side
        routing), so the anchor inside the matching row is clicked directly.

        Selector: :data:`css_selectors.REPOSITORY_LINK`.

        Parameters
        ----------
        fragment : str
            Case-insensitive substring of the row text.
        """
        logger.info('Opening repository matching title "%s".', fragment)
        row = self.find_repository_row(fragment)
        titles = row.find_elements("xpath", ".//a")
        if titles:
            titles[0].click()
            return
        rows = self.find_all("css selector", REPOSITORY_LINK)
        raise RuntimeError(
            f"Repository row for {fragment!r} has no title anchor — "
            f"row count: {len(rows)}, URL: {self.driver.current_url}"
        )


class RepositoryPage(BasePage):
    """
    Repository detail page.

    Attributes
    ----------
    PAGE_PATH : str
        ``/repositories/`` – the full path includes the repository id.
    repository_id : str or None
    """

    PAGE_PATH = "/repositories/"

    def __init__(self, driver, repository_id: Optional[str] = None):
        super().__init__(driver)
        self.repository_id = repository_id
        if repository_id:
            self.PAGE_PATH = f"/repositories/{repository_id}"

    # ==========================================================================
    # Page readiness
    # ==========================================================================

    def wait_for_page_loaded(self, timeout: Optional[int] = None) -> None:
        """
        Wait for the repository detail page content to load.

        We wait for the "New workspace from selection" button, which is
        always rendered on this page.
        """
        self.wait_for_visible(
            "css selector", "#create-new-workspace-button", timeout=timeout
        )

    # ==========================================================================
    # Repository metadata
    # ==========================================================================

    def get_repository_name(self) -> str:
        """
        Return the repository name (the h1 heading).

        The name is in the repository banner section inside a
        ``<Typography variant="h1">``.
        """
        el = self.wait_for_visible("css selector", "h1")
        return el.text or ""

    # ==========================================================================
    # Edit dialog and dialog introspection
    # ==========================================================================

    # A control is destructive when its text or ``aria-label`` says so.
    _DESTRUCTIVE_LABEL_RE = re.compile(r"delete|remove|archive", re.IGNORECASE)

    def open_repository_edit_dialog(self, timeout: Optional[int] = None) -> None:
        """
        Click the repository "Edit" button and wait for its dialog.

        Selectors: :data:`css_selectors.REPOSITORY_EDIT_BTN`,
        :data:`css_selectors.DIALOG`.
        """
        logger.info("Opening the repository edit dialog.")
        self.click("xpath", REPOSITORY_EDIT_BTN)
        self.wait_for_visible("css selector", DIALOG, timeout=timeout)

    def get_open_dialog_text(self) -> str:
        """
        Return the combined text of every visible dialog.

        Selector: :data:`css_selectors.DIALOG`.

        Returns
        -------
        str
            The dialogs' visible text, one dialog per line.

        Raises
        ------
        RuntimeError
            When no dialog is open; the message quotes the current URL.
        """
        dialogs = [
            dialog
            for dialog in self.find_all("css selector", DIALOG)
            if dialog.is_displayed()
        ]
        if not dialogs:
            raise RuntimeError(
                f"No dialog is open — URL: {self.driver.current_url}"
            )
        return "\n".join((dialog.text or "").strip() for dialog in dialogs)

    def find_destructive_controls(self):
        """
        Return visible controls that would destroy data.

        Scoped to the open dialog when one is displayed, otherwise to the
        detail page body.  A control qualifies when its visible text or
        ``aria-label`` matches ``delete|remove|archive`` (case-insensitive).

        Selector: :data:`css_selectors.DIALOG`.

        Returns
        -------
        list[WebElement]
            The matching controls (possibly empty).
        """
        dialog_scope = [
            dialog
            for dialog in self.find_all("css selector", DIALOG)
            if dialog.is_displayed()
        ]
        scopes = dialog_scope or [self.find("tag name", "body")]
        controls = []
        for scope in scopes:
            candidates = scope.find_elements(
                "xpath", './/button | .//*[@role="button"] | .//a'
            )
            for element in candidates:
                label = " ".join(
                    part
                    for part in (
                        element.get_attribute("aria-label") or "",
                        element.text or "",
                    )
                    if part.strip()
                )
                if not element.is_displayed():
                    continue
                if self._DESTRUCTIVE_LABEL_RE.search(label):
                    controls.append(element)
        return controls

    # ==========================================================================
    # Selection and workspace creation
    # ==========================================================================

    def click_new_workspace_from_selection(self) -> None:
        """
        Click the "New workspace from selection" button.

        This opens the WorkspaceEditor dialog pre-filled with the
        repository selection.

        Selector: ``#create-new-workspace-button``
        """
        logger.info("Clicking 'New workspace from selection'.")
        self.click("css selector", "#create-new-workspace-button")

    def click_add_to_existing_workspace(self) -> None:
        """
        Click the "Add selection to existing workspace" button.

        This opens a dialog to choose an existing workspace.

        Selector: ``#add-existing-workspace-button``
        """
        logger.info("Clicking 'Add selection to existing workspace'.")
        self.click("css selector", "#add-existing-workspace-button")

    # ==========================================================================
    # File tree
    # ==========================================================================

    def get_file_tree_rows(self):
        """
        Return all rows in the repository file tree table.

        The table has ``aria-label="repository resources"``.

        Returns
        -------
        list[WebElement]
        """
        return self.find_all(
            "css selector",
            'table[aria-label="repository resources"] tbody tr',
        )

    def select_all_files(self) -> None:
        """
        Click the "select all" checkbox in the file tree table header.

        Selector: ``input[aria-label="select all files"]``
        """
        logger.info("Selecting all files in repository tree.")
        self.click("css selector", 'input[aria-label="select all files"]')

    def click_file_by_name(self, filename: str) -> None:
        """
        Click a file or folder checkbox row by its filename inside the tree.

        The file tree is a ``<table aria-label="repository resources">``.
        Each row contains a ``<Typography>`` with the filename.  This method
        locates the row containing the filename and clicks the row (which
        toggles the checkbox).

        Parameters
        ----------
        filename : str
            The name of the file or folder to click.
        """
        logger.info('Clicking file: "%s" in repository tree.', filename)
        self.click(
            "xpath",
            f'//table[@aria-label="repository resources"]//tr[contains(., "{filename}")]',
        )

    def is_file_selected(self, filename: str) -> bool:
        """
        Check whether a specific file is selected in the file tree.

        Parameters
        ----------
        filename : str
            The file name to check.

        Returns
        -------
        bool
        """
        try:
            row = self.find(
                "xpath",
                f'//table[@aria-label="repository resources"]//tr[contains(., "{filename}")]',
            )
            checkbox = row.find_element("css selector", 'input[type="checkbox"]')
            return checkbox.is_selected()
        except Exception:
            return False

    # ==========================================================================
    # Create workspace from repository (dialogs)
    # ==========================================================================

    def wait_for_no_files_dialog(self, timeout: Optional[int] = None) -> None:
        """
        Wait for the "No files selected" confirmation dialog.

        This dialog appears when "New workspace from selection" is clicked
        without selecting any files.  It offers "Cancel" and "OK" buttons.
        """
        logger.info("Waiting for 'No files selected' dialog.")
        self.wait_for(
            "xpath",
            '//h2[contains(., "No files selected")]',
            timeout=timeout,
        )

    def confirm_create_workspace(self) -> None:
        """
        Click "OK" on the "No files selected" confirmation dialog.

        When no files are selected, the system creates a workspace with
        all repository files.
        """
        logger.info("Confirming workspace creation (OK button).")
        self.click(
            "xpath",
            '//button[contains(., "OK")]',
        )

    def wait_for_workspace_created(self, timeout: Optional[int] = None) -> None:
        """
        Wait for a success message after workspace creation.

        The portal shows a success Snackbar or navigates to the new
        workspace page.  Here we wait for the URL to contain
        ``/workspaces/`` (the new workspace detail page).
        """
        logger.info("Waiting for workspace creation to complete.")
        self.wait_for_url_contains("/workspaces/", timeout=timeout)

    # ==========================================================================
    # Navigation
    # ==========================================================================

    def click_back_to_repositories(self) -> None:
        """
        Click the "All repositories" back button to return to the listing.

        The back button text is "All repositories".
        """
        logger.info("Clicking 'All repositories' back button.")
        self.click("xpath", '//button[contains(., "All repositories")]')
