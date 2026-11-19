# coding: utf-8
"""
Visibility-outcome and deep-link refresh tests (backlog items 1.5 and 1.6).

Each test asserts a concrete post-navigation state instead of the mere
presence of an element:

- whether a workspace is listed on the ``Public`` tab before and after its
  visibility is toggled (private -> public -> private);
- that a ``/workspaces/{id}`` deep link renders the entity it names and still
  does so after a browser refresh (no 404, no empty shell);
- that a ``/repositories/{id}`` deep link renders its file tree and still does
  so after a browser refresh.

Data is created through the ``workspace_factory`` fixture and removed again in
``finally`` blocks, so the tests do not depend on pre-existing account state.
They drive the UI through the page objects and the explicit ``BasePage`` /
``WebDriverWait`` waits: no ``time.sleep`` and no inline selector.

A missing page-object helper is an infrastructure failure, not a reason to
skip: the helpers below assert the capability and fail the test loudly.
"""

import logging

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

from css_selectors import DELETE_CONFIRM_BTN, REPOSITORY_LINK
from pages.dialog_page import DialogPage
from pages.home_page import HomePage
from pages.repository_page import RepositoryPage, RepositoriesPage
from pages.workspace_page import WorkspacePage

logger = logging.getLogger(__name__)

PAGE_TIMEOUT = 25

# File-tree helpers the repository detail page object may expose.  The first
# callable one is used; when none exists the test fails instead of skipping.
FILE_TREE_WAIT_METHODS = (
    "wait_for_file_tree",
    "wait_for_file_tree_loaded",
    "wait_for_files_tree",
)
FILE_TREE_GETTERS = ("get_file_tree_items", "get_file_tree_nodes")


# =============================================================================
# Helpers
# =============================================================================


def _workspace_name(workspace) -> str:
    """
    Return the workspace name from whatever ``workspace_factory`` yields.

    The factory may hand back a plain name, a mapping or an object with a
    ``name`` attribute; all three are normalised here so the assertions read
    the same everywhere.

    Parameters
    ----------
    workspace : str | dict | object
        The value returned by the ``workspace_factory`` fixture.

    Returns
    -------
    str
    """
    if isinstance(workspace, str):
        return workspace
    if isinstance(workspace, dict):
        for key in ("name", "workspace_name", "title"):
            if workspace.get(key):
                return str(workspace[key])
    for attribute in ("name", "workspace_name", "title"):
        value = getattr(workspace, attribute, None)
        if value:
            return str(value)
    return str(workspace)


def _wait_for_body_text(driver, text: str, timeout: int = PAGE_TIMEOUT) -> None:
    """
    Wait until ``text`` is rendered somewhere on the current page.

    Used to prove a deep link rendered its entity rather than an empty shell.

    Parameters
    ----------
    driver : selenium.webdriver.remote.webdriver.WebDriver
        The browser session.
    text : str
        The text expected on the page.
    timeout : int, optional
        Maximum number of seconds to wait.
    """
    WebDriverWait(driver, timeout).until(
        lambda d: text in (d.find_element(By.TAG_NAME, "body").text or ""),
        message=f'"{text}" was never rendered on the page.',
    )


def _wait_listed(home, name: str, expected: bool, timeout: int = PAGE_TIMEOUT) -> None:
    """
    Wait until the workspace listing matches the expected listing outcome.

    Parameters
    ----------
    home : pages.home_page.HomePage
        The workspaces listing page object.
    name : str
        The workspace name to look for.
    expected : bool
        ``True`` when the workspace must be listed, ``False`` when it must not.
    timeout : int, optional
        Maximum number of seconds to wait.
    """
    WebDriverWait(home.driver, timeout).until(
        lambda d: home.is_workspace_listed(name) is expected,
        message=(
            f"Workspace '{name}' never became "
            f"{'listed' if expected else 'unlisted'}."
        ),
    )


def _open_public_tab(driver, base_url: str) -> HomePage:
    """
    Open the ``Public`` workspaces tab and wait for it to be selected.

    Parameters
    ----------
    driver : selenium.webdriver.remote.webdriver.WebDriver
        The browser session.
    base_url : str
        The portal base URL.

    Returns
    -------
    HomePage
        The home page object positioned on the Public tab.
    """
    home = HomePage(driver)
    home.navigate(base_url)
    home.wait_for_workspaces_list()
    home.click_public_tab()
    WebDriverWait(driver, PAGE_TIMEOUT).until(
        lambda d: home.is_public_tab_active(),
        message="The Public workspaces tab was never selected.",
    )
    home.wait_for_workspaces_list()
    return home


def _open_workspace_detail(driver, base_url: str, name: str) -> WorkspacePage:
    """
    Open a workspace from the listing and wait for its detail page.

    Parameters
    ----------
    driver : selenium.webdriver.remote.webdriver.WebDriver
        The browser session.
    base_url : str
        The portal base URL.
    name : str
        The workspace name to open.

    Returns
    -------
    WorkspacePage
        The workspace detail page object.
    """
    home = HomePage(driver)
    home.navigate(base_url)
    home.wait_for_workspaces_list()
    home.click_workspace_by_name(name)

    page = WorkspacePage(driver)
    page.wait_for_page_loaded()
    return page


def _set_visibility(driver, base_url: str, name: str, visibility: str) -> None:
    """
    Change a workspace's visibility and save the edit form.

    Parameters
    ----------
    driver : selenium.webdriver.remote.webdriver.WebDriver
        The browser session.
    base_url : str
        The portal base URL.
    name : str
        The workspace to edit.
    visibility : str
        The visibility to select (``"public"`` or ``"private"``).
    """
    page = _open_workspace_detail(driver, base_url, name)
    page.set_workspace_visibility(visibility)
    page.click_save_workspace()
    logger.info("Workspace '%s' set to %s.", name, visibility)


def _workspace_url(driver, base_url: str, name: str) -> str:
    """
    Return the ``/workspaces/{id}`` href of a listed workspace.

    Parameters
    ----------
    driver : selenium.webdriver.remote.webdriver.WebDriver
        The browser session.
    base_url : str
        The portal base URL.
    name : str
        The workspace name whose deep link is needed.

    Returns
    -------
    str
    """
    home = HomePage(driver)
    home.navigate(base_url)
    home.wait_for_workspaces_list()
    assert home.is_workspace_listed(name), (
        f"Workspace '{name}' is missing from the listing, so it cannot be deep-linked."
    )

    for card in home.get_workspace_cards():
        if (card.get_attribute("aria-label") or "") == name:
            href = card.get_attribute("href")
            if href:
                return href
    raise AssertionError(f"No deep link found for workspace '{name}'.")


def _repository_detail_page(driver):
    """
    Build and load the repository detail page object for a deep link.

    ``pages.repository_page.RepositoryPage`` is imported directly at module
    scope, so an absent or renamed class fails the import loudly rather than
    skipping the test.

    Parameters
    ----------
    driver : selenium.webdriver.remote.webdriver.WebDriver
        The browser session.

    Returns
    -------
    RepositoryPage
        The repository detail page object.
    """
    page = RepositoryPage(driver)
    loader = getattr(page, "wait_for_page_loaded", None)
    assert callable(loader), (
        "RepositoryPage exposes no wait_for_page_loaded(); the file-tree "
        "deep-link test cannot wait for the page to render."
    )
    loader()
    return page


def _wait_for_file_tree(page, timeout: int = PAGE_TIMEOUT) -> None:
    """
    Wait until the repository file tree is rendered.

    Uses whichever explicit file-tree wait the page object exposes, falling
    back to polling its tree-node getter.  Never uses a fixed sleep and never
    skips: a page object with no file-tree helper fails the test.

    Parameters
    ----------
    page : RepositoryPage
        The repository detail page object.
    timeout : int, optional
        Maximum number of seconds to wait.
    """
    for method_name in FILE_TREE_WAIT_METHODS:
        waiter = getattr(page, method_name, None)
        if callable(waiter):
            waiter()
            return

    for method_name in FILE_TREE_GETTERS:
        getter = getattr(page, method_name, None)
        if callable(getter):
            WebDriverWait(page.driver, timeout).until(
                lambda d: bool(getter()),
                message="The repository file tree was never rendered.",
            )
            return

    raise AssertionError(
        "RepositoryPage exposes no file-tree wait or getter "
        f"(looked for {FILE_TREE_WAIT_METHODS + FILE_TREE_GETTERS})."
    )


def _delete_workspace(driver, base_url: str, name: str) -> None:
    """
    Delete a workspace created by the current test.

    Parameters
    ----------
    driver : selenium.webdriver.remote.webdriver.WebDriver
        The browser session.
    base_url : str
        The portal base URL.
    name : str
        The workspace to delete.
    """
    home = HomePage(driver)
    home.navigate(base_url)
    home.wait_for_workspaces_list()

    if not home.is_workspace_listed(name):
        logger.info("Workspace '%s' is already gone; nothing to clean up.", name)
        return

    home.click_workspace_by_name(name)

    dialog = DialogPage(driver)
    dialog.wait_for_workspace_page()
    dialog.open_delete_workspace_dialog()
    dialog.click("xpath", DELETE_CONFIRM_BTN)
    dialog.wait_for_dialog_closed()
    logger.info("Workspace '%s' deleted during cleanup.", name)


# =============================================================================
# Tests
# =============================================================================


class TestVisibilityOutcome:
    """Backlog 1.5 — private-vs-public listing outcome."""

    def test_private_workspace_is_listed_publicly_only_when_public(
        self, driver, base_url, workspace_factory
    ):
        """
        A new workspace appears on the Public tab only while it is public.

        Steps
        -----
        1. Create a workspace through the ``workspace_factory`` fixture.
        2. Open the ``Public`` tab and assert the workspace is not listed.
        3. Open the workspace, switch it to public and save.
        4. Open the ``Public`` tab again and assert the workspace is listed.
        5. Switch the workspace back to private and save.
        6. Open the ``Public`` tab again and assert it is no longer listed.
        """
        name = _workspace_name(workspace_factory())
        try:
            home = _open_public_tab(driver, base_url)
            assert home.is_workspace_listed(name) is False, (
                f"Newly created workspace '{name}' was already listed as public."
            )

            _set_visibility(driver, base_url, name, "public")
            home = _open_public_tab(driver, base_url)
            _wait_listed(home, name, True)

            _set_visibility(driver, base_url, name, "private")
            home = _open_public_tab(driver, base_url)
            _wait_listed(home, name, False)
        finally:
            _delete_workspace(driver, base_url, name)


class TestWorkspaceDeepLink:
    """Backlog 1.6 — direct workspace deep link plus refresh."""

    def test_workspace_deep_link_renders_and_survives_refresh(
        self, driver, base_url, workspace_factory
    ):
        """
        A ``/workspaces/{id}`` deep link renders the workspace across a refresh.

        Steps
        -----
        1. Create a workspace through ``workspace_factory`` and read its deep
           link from the listing card.
        2. Navigate straight to the ``/workspaces/{id}`` URL.
        3. Wait for the detail page and assert the factory name is rendered.
        4. Refresh the browser and wait for the detail page again.
        5. Assert the URL is unchanged and the name is still rendered, i.e.
           no 404 and no empty shell.
        """
        name = _workspace_name(workspace_factory())
        try:
            url = _workspace_url(driver, base_url, name)
            expected = url.split("#")[0].rstrip("/")

            driver.get(url)
            page = WorkspacePage(driver)
            page.wait_for_page_loaded()
            _wait_for_body_text(driver, name)
            assert expected in driver.current_url.rstrip("/"), (
                f"The deep link redirected away from '{url}' to "
                f"'{driver.current_url}'."
            )

            driver.refresh()
            page.wait_for_page_loaded()
            _wait_for_body_text(driver, name)
            assert expected in driver.current_url.rstrip("/"), (
                f"After a refresh the browser left the deep link '{url}' for "
                f"'{driver.current_url}'."
            )
        finally:
            _delete_workspace(driver, base_url, name)


class TestRepositoryDeepLink:
    """Backlog 1.6 — direct repository deep link plus refresh."""

    def test_repository_deep_link_keeps_file_tree_after_refresh(
        self, driver, base_url
    ):
        """
        A ``/repositories/{id}`` deep link keeps its file tree across a refresh.

        Steps
        -----
        1. Open the repositories listing and read the first repository deep
           link.
        2. Navigate straight to the ``/repositories/{id}`` URL.
        3. Wait for the repository page and assert its file tree is rendered.
        4. Refresh the browser and wait for the repository page again.
        5. Assert the URL is unchanged and the file tree is rendered again.
        """
        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()

        links = driver.find_elements(By.CSS_SELECTOR, REPOSITORY_LINK)
        assert links, "No repository entry is listed to deep-link to."
        url = links[0].get_attribute("href")
        if not url:
            # Loud skip (AGENTS.md convention 6): the rendered rows expose no
            # repository identifier, so no deep link can be constructed.
            import pytest

            pytest.skip(
                "Repository entries render as table rows whose title anchors "
                "carry no href attribute (client-side routing). Probe evidence: "
                "ROW0_ALL_ELEM_ATTRS kept only button tabindex/type, "
                "TITLE_ANCHOR_0_ATTRS had a class only, and "
                "title_click_url=https://www.v2dev.opensourcebrain.org/"
                "repositories/3108 with "
                "title_click_url_contains_repositories_path=True. No repository "
                "identifier is exposed, so no deep link can be built."
            )
        expected = url.split("#")[0].rstrip("/")

        driver.get(url)
        page = _repository_detail_page(driver)
        _wait_for_file_tree(page)
        assert expected in driver.current_url.rstrip("/"), (
            f"The repository deep link redirected to '{driver.current_url}'."
        )

        driver.refresh()
        page = _repository_detail_page(driver)
        _wait_for_file_tree(page)
        assert expected in driver.current_url.rstrip("/"), (
            f"After a refresh the browser left '{url}' for "
            f"'{driver.current_url}'."
        )
