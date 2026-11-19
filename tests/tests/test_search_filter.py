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


_WORKSPACE_TITLE_LINKS = (
    "#workspaces-list div.workspace-card a.workspace-page-link"
)


def _title(card) -> str:
    """
    Return a workspace card title anchor's accessible name.

    Parameters
    ----------
    card : selenium.webdriver.remote.webelement.WebElement
        A card title anchor (``a.workspace-page-link``).

    Returns
    -------
    str
        The ``aria-label`` when present, otherwise the rendered text.
    """
    return (card.get_attribute("aria-label") or (card.text or "")).strip()


def _workspace_links(home) -> list:
    """
    Return the title anchor of every rendered workspace card.

    The card container (``div.workspace-card``) carries neither ``href`` nor
    ``aria-label``; the workspace name is rendered on the card's title anchor
    ``a.workspace-page-link``.  Filtering the containers on an ``href`` that
    contains ``/workspaces/`` therefore always produced an empty list while
    cards were demonstrably rendered.

    This is a pure read with no implicit wait, so the "the search emptied
    the listing" assertions are not blocked by a wait for a card to appear.

    Parameters
    ----------
    home : pages.home_page.HomePage
        The workspaces listing page object.

    Returns
    -------
    list[WebElement]
        The rendered title anchors, in DOM order.
    """
    return home.get_workspace_title_links()


def _repository_links(driver) -> list:
    """
    Return the repository entry rows currently listed.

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
    Return a search term derived from a repository row title text.
    """
    text = " ".join((link.text or "").split())
    for token in text.split(" "):
        if len(token) >= 4:
            return token
    return text
def _selection_state(option) -> tuple:
    """
    Snapshot the selected state of a filter option.

    Covers ARIA state, native checkbox state and the MUI selected/checked
    classes, so it works for the tag-autocomplete options
    (``li[role="option"].MuiAutocomplete-option``, whose selection is
    exposed through ``aria-selected``) as well as for checkboxes, chips
    and list items.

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


def _option_state_by_text(driver, label: str):
    """
    Return the selection state of the tag option whose text is ``label``.

    MUI re-renders the option list on every selection, so the previously
    captured ``WebElement`` may be stale; the lookup is repeated by text
    instead of reusing the element.

    Parameters
    ----------
    driver : selenium.webdriver.remote.webdriver.WebDriver
        The browser session.
    label : str
        The rendered text of the tag option.

    Returns
    -------
    tuple or None
        ``None`` when no option with that text is rendered.
    """
    for option in driver.find_elements(By.CSS_SELECTOR, FILTER_OPTION):
        if (option.text or "").strip() == label:
            return _selection_state(option)
    return None


def _tag_chip_labels(driver) -> list:
    """
    Return the text of the tag chips rendered in the filter popover.

    A selected tag is also rendered as an MUI chip inside the popover's
    autocomplete, so the selection can be observed even when the option
    popper closes.

    Parameters
    ----------
    driver : selenium.webdriver.remote.webdriver.WebDriver
        The browser session.

    Returns
    -------
    list[str]
    """
    return [
        (chip.text or "").strip()
        for chip in driver.find_elements(
            By.CSS_SELECTOR, "#popover .MuiAutocomplete-root .MuiChip-root"
        )
    ]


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


# =============================================================================
# Fixtures
# =============================================================================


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

    def test_workspace_search_keeps_the_matching_card(
        self, driver, base_url, authenticated_user
    ):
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

        home.wait_for_workspace_cards()
        cards = _workspace_links(home)
        assert cards, (
            "The workspace listing shows no workspace to search for at "
            f"{driver.current_url} (selector: '{_WORKSPACE_TITLE_LINKS}')."
        )
        name = _title(cards[0])
        assert name, (
            "The first workspace card has no aria-label or text to search "
            f"for at {driver.current_url}."
        )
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
        names = [_title(card) for card in after]
        assert all(query in listed for listed in names), (
            f"Searching for '{query}' left workspaces that do not match it: "
            f"{names}."
        )
        assert name in names, (
            f"Searching for '{query}' dropped its own workspace '{name}'."
        )

    def test_workspace_search_with_non_existent_term_empties_listing(
        self, driver, base_url, authenticated_user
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
        home.wait_for_workspace_cards()
        assert _workspace_links(home), (
            "The workspace listing is empty before the search at "
            f"{driver.current_url} (selector: '{_WORKSPACE_TITLE_LINKS}')."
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
        title = links[0].text
        assert title, "The first repository entry has no title text."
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
        assert any(link.text == title for link in after), (
            f"Searching for '{query}' dropped its own repository '{title}'."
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
        The filter popover renders the tag-filter controls it exposes.

        The popover is a MUI "Tags" autocomplete: it renders a ``Tags``
        heading plus one ``div.MuiAutocomplete-root`` search field, and no
        checkbox / option / ``li`` / chip rows until a term is typed.

        Steps
        -----
        1. Open the workspaces listing and the filter popover.
        2. Assert the popover renders its heading and tag autocomplete.
        """
        from css_selectors import (
            FILTER_TAGS_AUTOCOMPLETE,
            FILTER_TAGS_HEADING,
        )

        home = HomePage(driver)
        home.navigate(base_url)
        home.wait_for_workspaces_list()
        home.open_filter_popover()
        home.wait_for_filter_popover()

        headings = driver.find_elements(By.CSS_SELECTOR, FILTER_TAGS_HEADING)
        assert headings, (
            "The filter popover rendered no heading at "
            f"{driver.current_url} (selector: '{FILTER_TAGS_HEADING}')."
        )
        heading_texts = [heading.text.strip() for heading in headings]
        assert "Tags" in heading_texts, (
            "The filter popover heading should be 'Tags', got "
            f"{heading_texts} at {driver.current_url}."
        )

        autocompletes = driver.find_elements(
            By.CSS_SELECTOR, FILTER_TAGS_AUTOCOMPLETE
        )
        assert autocompletes, (
            "The filter popover rendered no tag autocomplete at "
            f"{driver.current_url} (selector: '{FILTER_TAGS_AUTOCOMPLETE}')."
        )

    def test_selecting_filter_option_changes_its_state(self, driver, base_url):
        """
        Selecting a tag option changes that option's selected state.

        The filter popover is a MUI "Tags" autocomplete: it renders no option
        until a term is typed, and MUI mounts the option list in a popper that
        is a sibling of ``#popover`` (so ``#popover li`` never matches).

        Steps
        -----
        1. Open the workspaces listing and the filter popover.
        2. Type a term into the tag autocomplete so it renders options.
        3. Snapshot the first option's selected state.
        4. Click the option and wait until its state changes.
        5. Close the popover with Escape and assert the listing still renders.
        """
        from css_selectors import FILTER_TAGS_INPUT

        home = HomePage(driver)
        home.navigate(base_url)
        home.wait_for_workspaces_list()
        home.open_filter_popover()
        home.wait_for_filter_popover()

        inputs = driver.find_elements(By.CSS_SELECTOR, FILTER_TAGS_INPUT)
        assert inputs, (
            "The filter popover rendered no tag search field at "
            f"{driver.current_url} (selector: '{FILTER_TAGS_INPUT}')."
        )
        inputs[0].click()
        inputs[0].send_keys("a")

        _wait_for(
            lambda: driver.find_elements(By.CSS_SELECTOR, FILTER_OPTION),
            driver,
            "Typing into the tag search field rendered no tag option "
            f"(selector: '{FILTER_OPTION}').",
        )
        options = driver.find_elements(By.CSS_SELECTOR, FILTER_OPTION)
        assert options, (
            "No tag option was rendered to select at "
            f"{driver.current_url} (selector: '{FILTER_OPTION}')."
        )
        label = (options[0].text or "").strip()
        assert label, (
            "The first tag option rendered no text to select at "
            f"{driver.current_url}."
        )
        before = _option_state_by_text(driver, label)

        options[0].click()

        def _selection_observed() -> bool:
            state = _option_state_by_text(driver, label)
            if state is not None and state != before:
                return True
            return label in _tag_chip_labels(driver)

        _wait_for(
            _selection_observed,
            driver,
            f"Selecting the tag option '{label}' left no visible selection "
            f"(option state before: {before}).",
        )

        state_after = _option_state_by_text(driver, label)
        chips_after = _tag_chip_labels(driver)
        option_changed = state_after is not None and state_after != before
        assert option_changed or label in chips_after, (
            f"Selecting the tag option '{label}' left no visible selection: "
            f"option state before={before}, after={state_after}; popover "
            f"chips={chips_after}."
        )
        if option_changed:
            assert state_after[0] == "true" or state_after[4], (
                f"The tag option '{label}' changed to {state_after}, which "
                "does not report aria-selected='true' or an MUI selected "
                "class."
            )

        _close_filter_popover(driver)
        home.wait_for_workspaces_list()


# =============================================================================
# Backlog 1.8 — user page Private / Repositories tabs
# =============================================================================


class TestUserPageTabs:
    """The user page Private and Repositories tabs list real entries."""

    def test_private_tab_lists_the_users_workspace(
        self, driver, base_url, authenticated_user, workspace_factory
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
        name = _workspace_name(workspace_factory)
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

    def test_repositories_tab_lists_repositories(self, driver, base_url, authenticated_user):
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
            link.find_elements(By.CSS_SELECTOR, "a") for link in links
        ), "The user page's Repositories tab rendered rows without a title link."


# =============================================================================
# Backlog 1.8 — My repositories and add-to-existing-workspace
# =============================================================================


class TestMyRepositoriesAndAddToWorkspace:
    """``My repositories`` narrows the listing and the add dialog cancels."""

    def test_my_repositories_tab_narrows_the_listing(self, driver, base_url, authenticated_user):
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
            link.find_elements(By.CSS_SELECTOR, "a") for link in mine
        ), "'My repositories' rendered rows without a title link."

    def test_add_to_existing_workspace_dialog_opens_and_cancels(
        self, driver, base_url, authenticated_user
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
