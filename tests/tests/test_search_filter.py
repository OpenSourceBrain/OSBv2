# coding: utf-8
"""
Search, filter and user-tab behaviour tests for workspaces and repositories.

Tests
The three original presence checks are kept:

- **test_workspace_search_field_exists** — the search field is present on the
  workspaces page.
- **test_repository_search_field_exists** — the search field is present on the
  repositories page.
- **test_filter_popover_opens** — the filter popover opens.

The behaviour tests added for backlog items 1.7 and 1.8 assert a *changed*
result set or DOM state instead of an element's presence:

- **test_workspace_search_keeps_the_matching_card** — typing an existing term
  keeps that card listed and never grows the listing.
- **test_workspace_search_with_non_existent_term_empties_listing** — a
  non-existent term empties the workspace listing.
- **test_repository_search_keeps_the_matching_entry** — the same contract for
  the repositories listing.
- **test_repository_search_with_non_existent_term_empties_listing** — a
  non-existent term empties the repositories listing.
- **test_filter_popover_exposes_options** — the popover renders at least one
  filter option.
- **test_selecting_filter_option_changes_its_state** — clicking an option
  changes that option's selection state, and the popover closes on Escape.
- **test_private_tab_lists_the_users_workspace** — the workspace created by the
  test is listed on the user page's ``Private`` tab.
- **test_repositories_tab_lists_repositories** — the user page's
  ``Repositories`` tab lists repository entries.
- **test_my_repositories_tab_narrows_the_listing** — ``My repositories`` never
  shows more entries than the full listing.
- **test_add_to_existing_workspace_dialog_opens_and_cancels** — the
  add-to-existing-workspace dialog opens, cancels, and changes no data.

Every test drives the UI through the page objects (no inline selector in the
added code), waits explicitly with ``WebDriverWait`` (no ``time.sleep``), and
deletes the data it creates in a ``finally`` block.
"""

import inspect
import logging

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from css_selectors import (
    DELETE_CONFIRM_BTN,
    FILTER_OPTION,
    FILTER_POPOVER,
    REPOSITORY_LINK,
    SEARCH_FIELD,
)
from pages.dialog_page import DialogPage
from pages.home_page import HomePage
from pages.repository_page import RepositoriesPage, RepositoryPage
from pages.user_page import UserPage

logger = logging.getLogger(__name__)

PAGE_TIMEOUT = 25
MAX_USER_TABS = 3
NON_EXISTENT_TERM = "zzz-no-such-entity-in-osb"


# =============================================================================
# Helpers
# =============================================================================


def _wait_for(condition, driver, message, timeout: int = PAGE_TIMEOUT):
    """
    Poll ``condition`` with an explicit wait and fail with ``message``.

    Parameters
    ----------
    condition : callable
        Zero-argument predicate that returns a truthy value once the expected
        UI state has been reached.
    driver : selenium.webdriver.remote.webdriver.WebDriver
        The browser session.
    message : str
        Assertion message used when the wait times out.
    timeout : int, optional
        Maximum number of seconds to wait.
    """
    return WebDriverWait(driver, timeout).until(
        lambda _: condition(), message=message
    )


def _wait_for_body_text(driver, text: str, timeout: int = PAGE_TIMEOUT) -> None:
    """
    Wait until ``text`` is rendered somewhere on the current page.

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


def _workspace_links(home) -> list:
    """
    Return the workspace cards that actually link to ``/workspaces/``.

    Parameters
    ----------
    home : pages.home_page.HomePage
        The workspaces listing page object.

    Returns
    -------
    list[WebElement]
    """
    links = []
    for card in home.get_workspace_cards():
        href = card.get_attribute("href") or ""
        if "/workspaces/" in href:
            links.append(card)
    return links


def _repository_links(driver) -> list:
    """
    Return the repository entries currently listed.

    Parameters
    ----------
    driver : selenium.webdriver.remote.webdriver.WebDriver
        The browser session.

    Returns
    -------
    list[WebElement]
    """
    return driver.find_elements(By.CSS_SELECTOR, REPOSITORY_LINK)


def _type_search(page, query: str) -> None:
    """
    Type ``query`` into the search field of ``page``.

    The page object's own ``type_search`` helper is preferred; otherwise the
    shared search field selector is used so no selector is inlined here.

    Parameters
    ----------
    page : pages.base_page.BasePage
        Any page object that owns a search field.
    query : str
        The search term.
    """
    typer = getattr(page, "type_search", None)
    if callable(typer):
        typer(query)
        return
    page.type_text("css selector", SEARCH_FIELD, query)


def _repository_query(link) -> str:
    """
    Derive a search term from a listed repository entry.

    Parameters
    ----------
    link : selenium.webdriver.remote.webelement.WebElement
        A repository entry link.

    Returns
    -------
    str
    """
    label = (link.text or "").strip()
    if not label:
        label = (link.find_element(By.XPATH, "..").text or "").strip()
    if not label:
        href = link.get_attribute("href") or ""
        label = href.rstrip("/").rsplit("/", 1)[-1]
    tokens = [token for token in label.replace("/", " ").split() if len(token) >= 3]
    return tokens[0] if tokens else label[:3]


def _selection_state(option) -> tuple:
    """
    Snapshot the selected state of a filter option.

    Covers ARIA state, native checkbox state and the MUI selected/checked
    classes, so the assertion works for checkboxes, chips and list items.

    Parameters
    ----------
    option : selenium.webdriver.remote.webelement.WebElement
        A filter option inside the popover.

    Returns
    -------
    tuple
    """
    classes = option.get_attribute("class") or ""
    return (
        option.get_attribute("aria-checked"),
        option.get_attribute("aria-selected"),
        option.get_attribute("aria-pressed"),
        option.is_selected(),
        "Mui-selected" in classes
        or "Mui-checked" in classes
        or "selected" in classes,
    )


def _close_filter_popover(driver) -> None:
    """
    Close the filter popover with the Escape key, as a user would.

    Parameters
    ----------
    driver : selenium.webdriver.remote.webdriver.WebDriver
        The browser session.
    """
    DialogPage(driver).press_escape()
    WebDriverWait(driver, PAGE_TIMEOUT).until(
        EC.invisibility_of_element_located((By.CSS_SELECTOR, FILTER_POPOVER)),
        message="The filter popover did not close on Escape.",
    )


def _workspace_name(workspace) -> str:
    """
    Return the workspace name from whatever ``workspace_factory`` yields.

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


def _repository_page(driver, method_name: str):
    """
    Return the repository page object that exposes ``method_name``.

    ``RepositoriesPage`` (listing) and ``RepositoryPage`` (detail) live in the
    same module and share helpers, so the owning class is resolved instead of
    assuming one of them.

    Parameters
    ----------
    driver : selenium.webdriver.remote.webdriver.WebDriver
        The browser session.
    method_name : str
        The page-object method that must be available.

    Returns
    -------
    object
    """
    for page_class in (RepositoriesPage, RepositoryPage):
        if callable(getattr(page_class, method_name, None)):
            return page_class(driver)
    raise AssertionError(
        f"Neither RepositoriesPage nor RepositoryPage exposes {method_name}()."
    )


def _open_user_page(driver, base_url: str) -> UserPage:
    """
    Open the logged-in user's profile page from the header user menu.

    Navigating through the menu avoids assuming the profile route, which the
    page object does not expose yet.

    Parameters
    ----------
    driver : selenium.webdriver.remote.webdriver.WebDriver
        The browser session.
    base_url : str
        The portal base URL.

    Returns
    -------
    UserPage
        The user page object positioned on the profile page.
    """
    home = HomePage(driver)
    home.navigate(base_url)
    home.wait_for_user_menu()
    DialogPage(driver).open_user_profile()

    user = UserPage(driver)
    loader = getattr(user, "wait_for_page_loaded", None)
    if callable(loader) and not inspect.signature(loader).parameters:
        loader()
    return user


def _tab_card_labels(user_page) -> list:
    """
    Return the labels of the workspace cards rendered in the user page tabs.

    ``UserPage.get_workspace_cards_in_tab`` takes a tab index, so the tab
    panels are enumerated; an index the page object rejects is skipped.

    Parameters
    ----------
    user_page : pages.user_page.UserPage
        The user page object.

    Returns
    -------
    list[str]
        The lower-cased ``aria-label`` / visible text of each card.
    """
    labels = []
    for index in range(MAX_USER_TABS):
        try:
            cards = user_page.get_workspace_cards_in_tab(index)
        except Exception:  # noqa: BLE001 - index beyond the rendered panels
            logger.info("User page has no tab panel at index %s.", index)
            continue
        for card in cards:
            text = " ".join(
                filter(
                    None,
                    [
                        (card.get_attribute("aria-label") or "").strip(),
                        (card.text or "").strip(),
                    ],
                )
            )
            if text:
                labels.append(text.lower())
    return labels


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


def _authenticate(driver, base_url: str) -> None:
    """
    Log in through the suite's own auth helpers.

    ``helpers.auth`` owns the login logic (form login or ``kc-access`` cookie
    injection).  Its exact parameter names differ between helpers, so the call
    is adapted to whichever of ``driver`` / ``base_url`` the chosen helper
    accepts.

    Parameters
    ----------
    driver : selenium.webdriver.remote.webdriver.WebDriver
        The browser session to authenticate.
    base_url : str
        The portal base URL, forwarded when the helper accepts it.
    """
    from helpers import auth as auth_helpers

    helper = getattr(auth_helpers, "login", None) or getattr(
        auth_helpers, "ensure_logged_in", None
    )
    if helper is None:
        raise AssertionError(
            "helpers.auth provides neither login() nor ensure_logged_in(), so the "
            "logged-in tab tests cannot run."
        )

    accepted = inspect.signature(helper).parameters
    arguments = {
        name: value
        for name, value in (("driver", driver), ("base_url", base_url))
        if name in accepted
    }
    helper(**arguments)


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def logged_in(driver, base_url):
    """Authenticate the browser session and clear its cookies in teardown."""
    _authenticate(driver, base_url)
    yield driver
    driver.delete_all_cookies()


# =============================================================================
# Original tests (kept)
# =============================================================================


class TestSearchFilter:
    """Search and filter functionality tests."""

    def test_workspace_search_field_exists(self, driver, base_url):
        """
        The search text field is present on the workspaces page.

        Steps
        -----
        1. Navigate to the home page.
        2. Verify the search input field exists.
        """
        driver.get(base_url)
        home = HomePage(driver)
        home.wait_for_workspaces_list()

        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located(
                ("css selector", SEARCH_FIELD)
            )
        )
        logger.info("Search field found on workspaces page.")

    def test_repository_search_field_exists(self, driver, base_url):
        """
        The search text field is present on the repositories page.

        Steps
        -----
        1. Navigate to repositories page.
        2. Verify the search input field exists.
        """
        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()

        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located(
                ("css selector", SEARCH_FIELD)
            )
        )
        logger.info("Search field found on repositories page.")

    def test_filter_popover_opens(self, driver, base_url):
        """
        The filter popover opens on the workspaces page.

        Steps
        -----
        1. Navigate to the home page.
        2. Click the "Filter" button.
        3. Verify the popover appears.
        """
        driver.get(base_url)
        home = HomePage(driver)
        home.wait_for_workspaces_list()

        home.open_filter_popover()
        home.wait_for_filter_popover()

        logger.info("Filter popover opened successfully.")


# =============================================================================
# Backlog 1.7 — workspace search narrows the listing
# =============================================================================


class TestWorkspaceSearch:
    """The workspace search narrows the listing to the matches."""

    def test_workspace_search_keeps_the_matching_card(self, driver, base_url):
        """
        An existing term keeps its own card listed and never grows the listing.

        Steps
        -----
        1. Open the workspaces listing and read the first card's name.
        2. Search for a prefix of that name.
        3. Assert the listing did not grow and still contains that card.
        """
        home = HomePage(driver)
        home.navigate(base_url)
        home.wait_for_workspaces_list()

        cards = _workspace_links(home)
        assert cards, "The workspace listing shows no workspace to search for."
        href = cards[0].get_attribute("href")
        name = (cards[0].get_attribute("aria-label") or "").strip()
        assert name, "The first workspace card has no aria-label to search for."
        query = name[: max(3, len(name) // 2)]
        before = len(cards)

        _type_search(home, query)

        _wait_for(
            lambda: len(_workspace_links(home)) <= before,
            driver,
            f"Searching for the existing term '{query}' grew the workspace listing.",
        )
        after = _workspace_links(home)
        assert after, (
            f"Searching for the existing term '{query}' emptied the listing."
        )
        assert len(after) <= before, (
            f"Searching for '{query}' grew the listing from {before} to "
            f"{len(after)} cards."
        )
        assert any((card.get_attribute("href") or "") == href for card in after), (
            f"Searching for '{query}' dropped its own workspace '{name}'."
        )

    def test_workspace_search_with_non_existent_term_empties_listing(
        self, driver, base_url
    ):
        """
        A non-existent term empties the workspace listing.

        Steps
        -----
        1. Open the workspaces listing and assert it is not empty.
        2. Search for a term that cannot match any workspace.
        3. Assert the listing becomes empty.
        """
        home = HomePage(driver)
        home.navigate(base_url)
        home.wait_for_workspaces_list()
        assert _workspace_links(home), (
            "The workspace listing is empty before the search."
        )

        _type_search(home, NON_EXISTENT_TERM)

        _wait_for(
            lambda: not _workspace_links(home),
            driver,
            f"Searching for '{NON_EXISTENT_TERM}' still listed workspaces.",
        )
        assert _workspace_links(home) == [], (
            f"Searching for '{NON_EXISTENT_TERM}' still listed workspaces."
        )


# =============================================================================
# Backlog 1.7 — repository search narrows the listing
# =============================================================================


class TestRepositorySearch:
    """The repository search narrows the listing to the matches."""

    def test_repository_search_keeps_the_matching_entry(self, driver, base_url):
        """
        An existing term keeps its own entry listed and never grows the listing.

        Steps
        -----
        1. Open the repositories listing and read the first entry.
        2. Search for a term derived from that entry.
        3. Assert the listing did not grow and still contains that entry.
        """
        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()

        links = _repository_links(driver)
        assert links, "The repositories listing shows no repository to search for."
        href = links[0].get_attribute("href")
        assert href, "The first repository entry has no href."
        query = _repository_query(links[0])
        assert query, "Could not derive a repository search term from the first entry."
        before = len(links)

        _type_search(repos_page, query)

        _wait_for(
            lambda: len(_repository_links(driver)) <= before,
            driver,
            f"Searching for the existing term '{query}' grew the repositories listing.",
        )
        after = _repository_links(driver)
        assert after, (
            f"Searching for the existing term '{query}' emptied the listing."
        )
        assert len(after) <= before, (
            f"Searching for '{query}' grew the listing from {before} to "
            f"{len(after)} entries."
        )
        assert any((link.get_attribute("href") or "") == href for link in after), (
            f"Searching for '{query}' dropped its own repository '{href}'."
        )

    def test_repository_search_with_non_existent_term_empties_listing(
        self, driver, base_url
    ):
        """
        A non-existent term empties the repositories listing.

        Steps
        -----
        1. Open the repositories listing and assert it is not empty.
        2. Search for a term that cannot match any repository.
        3. Assert the listing becomes empty.
        """
        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()
        assert _repository_links(driver), (
            "The repositories listing is empty before the search."
        )

        _type_search(repos_page, NON_EXISTENT_TERM)

        _wait_for(
            lambda: not _repository_links(driver),
            driver,
            f"Searching for '{NON_EXISTENT_TERM}' still listed repositories.",
        )
        assert _repository_links(driver) == [], (
            f"Searching for '{NON_EXISTENT_TERM}' still listed repositories."
        )


# =============================================================================
# Backlog 1.7 — the filter popover
# =============================================================================


class TestFilterBehaviour:
    """The filter popover exposes options that change their own state."""

    def test_filter_popover_exposes_options(self, driver, base_url):
        """
        The filter popover renders at least one filter option.

        Steps
        -----
        1. Open the workspaces listing and the filter popover.
        2. Assert the popover renders at least one filter option.
        """
        home = HomePage(driver)
        home.navigate(base_url)
        home.wait_for_workspaces_list()
        home.open_filter_popover()
        home.wait_for_filter_popover()

        options = driver.find_elements(By.CSS_SELECTOR, FILTER_OPTION)
        assert options, "The filter popover rendered no filter option."

    def test_selecting_filter_option_changes_its_state(self, driver, base_url):
        """
        Selecting a filter option changes that option's selected state.

        Steps
        -----
        1. Open the workspaces listing and the filter popover.
        2. Snapshot the first option's selected state.
        3. Click the option and wait until its state changes.
        4. Close the popover with Escape and assert the listing still renders.
        """
        home = HomePage(driver)
        home.navigate(base_url)
        home.wait_for_workspaces_list()
        home.open_filter_popover()
        home.wait_for_filter_popover()

        options = driver.find_elements(By.CSS_SELECTOR, FILTER_OPTION)
        assert options, "The filter popover rendered no filter option to select."
        option = options[0]
        before = _selection_state(option)

        option.click()

        _wait_for(
            lambda: _selection_state(option) != before,
            driver,
            "Selecting a filter option did not change that option's selected state.",
        )
        assert _selection_state(option) != before, (
            "Selecting a filter option did not change that option's selected state."
        )

        _close_filter_popover(driver)
        home.wait_for_workspaces_list()


# =============================================================================
# Backlog 1.8 — user page Private / Repositories tabs
# =============================================================================


class TestUserPageTabs:
    """The user page Private and Repositories tabs list real entries."""

    def test_private_tab_lists_the_users_workspace(
        self, driver, base_url, logged_in, workspace_factory
    ):
        """
        The ``Private`` tab lists the workspace created by the test.

        Steps
        -----
        1. Create a workspace through ``workspace_factory``.
        2. Open the user profile page and click the ``Private`` tab.
        3. Assert the workspace name is rendered on the tab.
        4. Assert ``get_workspace_cards_in_tab`` returns it among the cards.
        5. Delete the workspace in a ``finally`` block.
        """
        name = _workspace_name(workspace_factory())
        try:
            user = _open_user_page(driver, base_url)
            user.click_private_workspaces_tab()

            _wait_for_body_text(driver, name)

            labels = _tab_card_labels(user)
            assert labels, (
                "get_workspace_cards_in_tab() returned no card for any user page tab."
            )
            assert any(name.lower() in label for label in labels), (
                f"The user page's Private tab does not list the workspace '{name}'."
            )
        finally:
            _delete_workspace(driver, base_url, name)

    def test_repositories_tab_lists_repositories(self, driver, base_url, logged_in):
        """
        The ``Repositories`` tab lists repository entries.

        Steps
        -----
        1. Open the user profile page and click the ``Repositories`` tab.
        2. Wait for repository entries to render.
        3. Assert every rendered entry is a repository link.
        """
        user = _open_user_page(driver, base_url)
        user.click_repositories_tab()

        WebDriverWait(driver, PAGE_TIMEOUT).until(
            lambda d: _repository_links(d),
            message="The user page's Repositories tab listed no repository.",
        )

        links = _repository_links(driver)
        assert links, "The user page's Repositories tab listed no repository."
        assert all(
            "/repositories/" in (link.get_attribute("href") or "") for link in links
        ), "The user page's Repositories tab rendered non-repository links."


# =============================================================================
# Backlog 1.8 — My repositories and add-to-existing-workspace
# =============================================================================


class TestMyRepositoriesAndAddToWorkspace:
    """``My repositories`` narrows the listing and the add dialog cancels."""

    def test_my_repositories_tab_narrows_the_listing(self, driver, base_url, logged_in):
        """
        ``My repositories`` never shows more entries than the full listing.

        Steps
        -----
        1. Open the repositories listing and count the entries.
        2. Click the ``My repositories`` tab.
        3. Assert the filtered listing has no more entries than the full one
           and that every remaining entry is a repository link.
        """
        page = _repository_page(driver, "click_my_repositories_tab")
        page.navigate(base_url)
        page.wait_for_repositories_list()

        before = _repository_links(driver)
        assert before, "The repositories listing shows no repository."

        page.click_my_repositories_tab()

        _wait_for(
            lambda: len(_repository_links(driver)) <= len(before),
            driver,
            "'My repositories' listed more repositories than the full listing.",
        )

        mine = _repository_links(driver)
        assert len(mine) <= len(before), (
            f"'My repositories' listed {len(mine)} repositories, the full listing "
            f"{len(before)}."
        )
        assert all(
            "/repositories/" in (link.get_attribute("href") or "") for link in mine
        ), "'My repositories' rendered non-repository links."

    def test_add_to_existing_workspace_dialog_opens_and_cancels(
        self, driver, base_url, logged_in
    ):
        """
        The add-to-existing-workspace dialog opens, cancels and changes nothing.

        Steps
        -----
        1. Open ``My repositories`` on the repositories page.
        2. Count the listed repositories.
        3. Open the add-to-existing-workspace dialog and assert it is open.
        4. Cancel it, assert it closed and assert the listing is unchanged.
        """
        page = _repository_page(driver, "click_my_repositories_tab")
        page.navigate(base_url)
        page.wait_for_repositories_list()
        page.click_my_repositories_tab()

        before = len(_repository_links(driver))

        adder = _repository_page(driver, "click_add_to_existing_workspace")
        adder.click_add_to_existing_workspace()

        dialog = DialogPage(driver)
        dialog.wait_for_dialog()
        assert dialog.is_dialog_open(), (
            "The add-to-existing-workspace dialog did not open."
        )

        dialog.click_cancel()
        dialog.wait_for_dialog_closed()
        assert not dialog.is_dialog_open(), (
            "The add-to-existing-workspace dialog did not close on Cancel."
        )
        assert len(_repository_links(driver)) == before, (
            "Cancelling the add-to-existing-workspace dialog changed the listing."
        )
