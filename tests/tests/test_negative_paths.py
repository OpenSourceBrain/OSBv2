# coding: utf-8
"""
Negative-path, validation and dialog-cancel tests (backlog items 1.1-1.4).

Every test asserts an observable error message or an unchanged listing/page
state — never the mere presence of an element — drives the UI through the
page objects, so no selector is inlined, and relies on the ``BasePage``
explicit waits instead of ``time.sleep``.

Tests
-----
- **test_login_with_wrong_password_shows_error** — 1.1, an existing username
  with the wrong password keeps the browser on the login form and shows an
  error message.
- **test_login_with_unknown_user_shows_error** — 1.1, an unknown username is
  rejected the same way.
- **test_create_workspace_with_empty_name_shows_error** — 1.2, a blank name is
  rejected and no card is added.
- **test_create_workspace_with_duplicate_name_shows_error** — 1.2, re-using an
  existing name is rejected and no card is added.
- **test_add_repository_with_malformed_url_shows_error** — 1.3, a malformed URL
  is rejected and no repository entry appears.
- **test_add_repository_dialog_cancel_adds_no_repository** — 1.4, cancelling
  the add-repository dialog leaves the listing unchanged.
- **test_delete_workspace_dialog_escape_keeps_workspace** — 1.4, Escape closes
  the delete dialog and the workspace still exists.
- **test_edit_workspace_dialog_cancel_keeps_workspace** — 1.4, cancelling the
  edit-workspace dialog leaves the workspace unchanged.
- **test_edit_profile_dialog_cancel_keeps_profile** — 1.4, cancelling the
  edit-profile dialog leaves the profile unchanged.
"""

import inspect
import logging

import pytest

from pages.auth_page import AuthPage
from pages.dialog_page import DialogPage
from pages.home_page import HomePage
from pages.repository_page import RepositoriesPage

logger = logging.getLogger(__name__)


def _authenticate(driver, base_url):
    """
    Log in through the suite's own auth helpers.

    ``helpers.auth`` owns the login logic (form login or ``kc-access``
    cookie injection).  Its exact parameter names differ between helpers, so
    the call is adapted to whichever of ``driver`` / ``base_url`` the chosen
    helper accepts.  When the suite exposes no auth helper at all the test is
    skipped rather than silently running unauthenticated.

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
        pytest.skip("helpers.auth provides neither login() nor ensure_logged_in()")

    accepted = inspect.signature(helper).parameters
    arguments = {
        name: value
        for name, value in (("driver", driver), ("base_url", base_url))
        if name in accepted
    }
    helper(**arguments)


@pytest.fixture
def logged_in(driver, base_url):
    """
    Authenticate the browser session for tests that need a real account.

    The cookies are cleared again in teardown so the session does not leak
    into the unauthenticated tests that run afterwards.
    """
    _authenticate(driver, base_url)
    yield driver
    driver.delete_all_cookies()


class TestInvalidCredentials:
    """Backlog 1.1 — invalid credentials must not authenticate."""

    def test_login_with_wrong_password_shows_error(self, driver, base_url):
        """
        A wrong password keeps the browser on the login form with an error.

        Steps
        -----
        1. Open the portal home page and click "Sign in".
        2. Wait for the Keycloak login form to load.
        3. Submit a valid-looking username with a deliberately wrong password.
        4. Assert the login form is still rendered (no authenticated
           navigation happened).
        5. Assert a visible error message, not just an element.
        """
        home = HomePage(driver)
        home.navigate(base_url)
        home.click_sign_in()

        auth_page = AuthPage(driver)
        auth_page.wait_until_loaded()
        auth_page.fill_username("selenium-existing-user")
        auth_page.fill_password("definitely-the-wrong-password")
        auth_page.click_login()

        # Still on the login form: ``wait_until_loaded`` times out otherwise.
        auth_page.wait_until_loaded()
        auth_page.wait_for_error()

        assert auth_page.get_error_message(), (
            "Keycloak rejected the credentials but showed no error message."
        )

    def test_login_with_unknown_user_shows_error(self, driver, base_url):
        """
        An unknown username is rejected with a visible error message.

        Steps
        -----
        1. Open the portal home page and click "Sign in".
        2. Wait for the Keycloak login form to load.
        3. Submit a username that does not exist.
        4. Assert the login form is still rendered.
        5. Assert a visible error message.
        """
        home = HomePage(driver)
        home.navigate(base_url)
        home.click_sign_in()

        auth_page = AuthPage(driver)
        auth_page.wait_until_loaded()
        auth_page.fill_username("selenium-user-that-does-not-exist")
        auth_page.fill_password("irrelevant-password")
        auth_page.click_login()

        auth_page.wait_until_loaded()
        auth_page.wait_for_error()

        assert auth_page.get_error_message(), (
            "Keycloak did not report the unknown user as an error."
        )


class TestWorkspaceNameValidation:
    """Backlog 1.2 — empty and duplicate workspace names are rejected."""

    def test_create_workspace_with_empty_name_shows_error(self, driver, base_url, logged_in):
        """
        Submitting the create-workspace form with a blank name is rejected.

        Steps
        -----
        1. Open the home page as a logged-in user and count the cards.
        2. Open "Create new" -> "Workspace" and wait for the editor dialog.
        3. Clear the workspace name field so the form is submitted blank.
        4. Submit the form.
        5. Assert a validation message is visible and the dialog stays open.
        6. Cancel the dialog and assert the listing gained no card.
        """
        home = HomePage(driver)
        home.navigate(base_url)
        home.wait_for_workspaces_list()
        cards_before = len(home.get_workspace_cards())

        home.click_create_new_button()
        home.select_create_workspace_from_menu()
        home.wait_for_create_workspace_form()

        dialog = DialogPage(driver)
        home.clear_workspace_name()
        home.click_create_workspace_submit()

        dialog.wait_for_form_error()
        assert dialog.get_form_error_message(), (
            "A blank workspace name produced no validation message."
        )
        assert dialog.is_dialog_open(), (
            "The workspace editor closed although the name was blank."
        )

        dialog.click_cancel()
        dialog.wait_for_dialog_closed()

        home.wait_for_workspaces_list()
        assert len(home.get_workspace_cards()) == cards_before, (
            "A workspace card was added although the name was blank."
        )

    def test_create_workspace_with_duplicate_name_shows_error(self, driver, base_url, logged_in):
        """
        Re-using an existing workspace name is rejected.

        Steps
        -----
        1. Open the home page as a logged-in user and wait for the listing.
        2. Read the name of an existing card and count the cards.
        3. Open "Create new" -> "Workspace" and type the existing name.
        4. Submit the form.
        5. Assert a validation message is visible and the dialog stays open.
        6. Cancel the dialog and assert the listing gained no card, so neither
           the existing workspace nor the listing changed.
        """
        home = HomePage(driver)
        home.navigate(base_url)
        home.wait_for_workspaces_list()

        cards = home.get_workspace_cards()
        assert cards, "No workspace cards available to use as a duplicate name."
        duplicate_name = cards[0].get_attribute("aria-label")
        cards_before = len(cards)

        home.click_create_new_button()
        home.select_create_workspace_from_menu()
        home.wait_for_create_workspace_form()

        home.clear_workspace_name()
        home.fill_workspace_name(duplicate_name)
        home.fill_workspace_description(
            f"Duplicate-name validation for {duplicate_name}."
        )

        dialog = DialogPage(driver)
        home.click_create_workspace_submit()

        dialog.wait_for_form_error()
        assert dialog.get_form_error_message(), (
            f"Re-using the workspace name '{duplicate_name}' produced no error."
        )
        assert dialog.is_dialog_open(), (
            "The workspace editor closed although the name already exists."
        )

        dialog.click_cancel()
        dialog.wait_for_dialog_closed()

        home.wait_for_workspaces_list()
        assert len(home.get_workspace_cards()) == cards_before, (
            "A workspace card was added although the name already exists."
        )


class TestRepositoryUrlValidation:
    """Backlog 1.3 — a malformed repository URL is rejected."""

    def test_add_repository_with_malformed_url_shows_error(self, driver, base_url, logged_in):
        """
        The add-repository dialog rejects a malformed URL.

        Steps
        -----
        1. Open the repositories page as a logged-in user and count entries.
        2. Open the add-repository dialog.
        3. Type a malformed repository URL and submit the form.
        4. Assert a validation message is visible and the dialog stays open.
        5. Cancel the dialog and assert no repository entry was added.
        """
        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()

        dialog = DialogPage(driver)
        repos_before = dialog.count_repositories()

        dialog.open_add_repository_dialog()
        dialog.fill_repository_url("this-is-not-a-valid-repository-url")
        dialog.submit()

        dialog.wait_for_form_error()
        assert dialog.get_form_error_message(), (
            "A malformed repository URL produced no validation message."
        )
        assert dialog.is_dialog_open(), (
            "The add-repository dialog closed although the URL was malformed."
        )

        dialog.click_cancel()
        dialog.wait_for_dialog_closed()

        repos_page.wait_for_repositories_list()
        assert dialog.count_repositories() == repos_before, (
            "A repository entry was added although the URL was malformed."
        )


class TestDialogCancel:
    """Backlog 1.4 — cancelling a dialog leaves the data unchanged."""

    def test_add_repository_dialog_cancel_adds_no_repository(self, driver, base_url, logged_in):
        """
        Cancelling the add-repository dialog adds nothing.

        Steps
        -----
        1. Open the repositories page as a logged-in user and count entries.
        2. Open the add-repository dialog and fill in a URL.
        3. Cancel the dialog and assert it closes.
        4. Assert the repository entry count is unchanged.
        """
        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()

        dialog = DialogPage(driver)
        repos_before = dialog.count_repositories()

        dialog.open_add_repository_dialog()
        dialog.fill_repository_url("https://github.com/OpenSourceBrain/OSBv2")

        dialog.click_cancel()
        dialog.wait_for_dialog_closed()

        repos_page.wait_for_repositories_list()
        assert dialog.count_repositories() == repos_before, (
            "Cancelling the add-repository dialog still added an entry."
        )

    def test_delete_workspace_dialog_escape_keeps_workspace(self, driver, base_url, logged_in):
        """
        Pressing Escape in the delete dialog deletes nothing.

        Steps
        -----
        1. Open the home page as a logged-in user and wait for the listing.
        2. Note the name of an existing workspace and open it.
        3. Wait for the workspace detail page and open the delete dialog.
        4. Press Escape and assert the dialog closes.
        5. Return to the listing and assert the workspace is still present.
        """
        home = HomePage(driver)
        home.navigate(base_url)
        home.wait_for_workspaces_list()

        cards = home.get_workspace_cards()
        assert cards, "No workspace card available for the delete-cancel check."
        name = cards[0].get_attribute("aria-label")

        home.click_workspace_by_name(name)

        dialog = DialogPage(driver)
        dialog.wait_for_workspace_page()
        dialog.open_delete_workspace_dialog()

        assert dialog.get_dialog_title(), "The delete dialog shows no title."

        dialog.press_escape()
        dialog.wait_for_dialog_closed()

        home.navigate(base_url)
        home.wait_for_workspaces_list()
        assert home.is_workspace_listed(name), (
            f"Workspace '{name}' disappeared after pressing Escape in the delete dialog."
        )

    def test_edit_workspace_dialog_cancel_keeps_workspace(self, driver, base_url, logged_in):
        """
        Cancelling the edit-workspace dialog changes nothing.

        Steps
        -----
        1. Open the home page as a logged-in user and wait for the listing.
        2. Note the name of an existing workspace and open it.
        3. Wait for the workspace detail page and open the edit dialog.
        4. Cancel the dialog and assert it closes.
        5. Return to the listing and assert the workspace name is unchanged.
        """
        home = HomePage(driver)
        home.navigate(base_url)
        home.wait_for_workspaces_list()

        cards = home.get_workspace_cards()
        assert cards, "No workspace card available for the edit-cancel check."
        name = cards[0].get_attribute("aria-label")

        home.click_workspace_by_name(name)

        dialog = DialogPage(driver)
        dialog.wait_for_workspace_page()
        dialog.open_edit_workspace_dialog()

        assert dialog.get_dialog_title(), "The edit dialog shows no title."

        dialog.click_cancel()
        dialog.wait_for_dialog_closed()

        home.navigate(base_url)
        home.wait_for_workspaces_list()
        assert home.is_workspace_listed(name), (
            f"Workspace '{name}' changed after cancelling the edit dialog."
        )

    def test_edit_profile_dialog_cancel_keeps_profile(self, driver, base_url, logged_in):
        """
        Cancelling the edit-profile dialog changes nothing.

        Steps
        -----
        1. Open the home page as a logged-in user and note the header username.
        2. Open the profile page from the user menu and open the edit dialog.
        3. Cancel the dialog and assert it closes.
        4. Return to the home page and assert the header username is unchanged.
        """
        home = HomePage(driver)
        home.navigate(base_url)
        home.wait_for_user_menu()
        username_before = home.get_logged_in_username()
        assert username_before, "The header shows no username for a logged-in user."

        dialog = DialogPage(driver)
        dialog.open_user_profile()
        dialog.open_edit_profile_dialog()

        assert dialog.get_dialog_title(), "The edit-profile dialog shows no title."

        dialog.click_cancel()
        dialog.wait_for_dialog_closed()

        home.navigate(base_url)
        home.wait_for_user_menu()
        assert home.get_logged_in_username() == username_before, (
            "The profile changed after cancelling the edit-profile dialog."
        )
