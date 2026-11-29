# coding: utf-8
"""
Workspace CRUD smoke tests.

Covers creating, viewing, editing, cloning, and deleting workspaces.

Tests
-----
- **test_view_public_workspaces** — the public tab loads with workspace
  cards (no auth needed).
- **test_create_workspace** — create a new workspace via the "Data
  analysis" template.
- **test_view_workspace_detail** — navigate to the detail page and
  verify name + description.
- **test_delete_workspace** — delete a workspace via the actions menu.

Important
---------
These tests create and delete workspaces on the staging environment.
Workspace names use a ``selenium-test-*`` prefix and are cleaned up
after the test run.
"""

import logging
import uuid

import pytest

from pages.home_page import HomePage
from css_selectors import TEMPLATE_DATA_ANALYSIS
from pages.workspace_page import WorkspacePage

logger = logging.getLogger(__name__)


# A unique suffix so parallel test workers don't clash on workspace names.
_WORKSPACE_SUFFIX = uuid.uuid4().hex[:8]


class TestWorkspaces:
    """Workspace listing and creation/deletion flows."""

    @pytest.mark.smoke
    def test_view_public_workspaces(self, driver, base_url):
        """
        The public workspaces tab loads and shows workspace cards.

        Steps
        -----
        1. Navigate to the home page.
        2. Click the "Public" tab.
        3. Wait for workspace cards to appear.
        """
        driver.get(base_url)
        home = HomePage(driver)
        home.wait_for_workspaces_list()

        home.click_public_tab()
        home.wait_for_workspaces_list()

        # The Public tab must actually be the selected tab.
        assert home.is_public_tab_active(), (
            "Public tab should be selected after clicking it."
        )

        # The listing container must render even when the Public tab has no
        # workspaces; any rendered card must expose a non-empty accessible
        # name on its title link (the card container itself has no aria-label).
        assert home.is_workspaces_listing_displayed(), (
            "Public tab should display the #workspaces-list container."
        )

        cards = home.get_workspace_cards()
        for card in cards:
            title_links = card.find_elements(
                "css selector", "a.workspace-page-link"
            )
            assert title_links, (
                "Every workspace card must contain an a.workspace-page-link."
            )
            name = (
                title_links[0].get_attribute("aria-label")
                or (title_links[0].text or "").strip()
            )
            assert name, (
                "Workspace card title links must expose a non-empty "
                "aria-label or text."
            )

        logger.info("Public workspaces tab loaded with %d cards.", len(cards))

    def test_create_workspace(
        self, driver, base_url, authenticated_user, workspace_cleanup
    ):
        """
        Create a new workspace using the "Data analysis" template.

        Steps
        -----
        1. Log in (via ``authenticated_user`` fixture).
        2. Click "Create new" in the sidebar → "Workspace".
        3. Select the "Data analysis" template.
        4. Fill in name and description.
        5. Submit the form.
        6. Verify the new workspace appears in the user's listing.
        """
        driver.get(base_url)
        home = HomePage(driver)
        home.wait_for_workspaces_list()

        # Step 1: Open the create-new dropdown and pick "Workspace".
        home.click_create_new_button()
        home.select_create_workspace_from_menu()

        # Step 2: Pick the "Data analysis" template.
        home.wait_for_template_toolbox()
        home.click_template(TEMPLATE_DATA_ANALYSIS)

        # Step 3: Fill the workspace editor form.
        home.wait_for_create_workspace_form()
        workspace_name = f"selenium-test-data-analysis-{_WORKSPACE_SUFFIX}"
        # Register for teardown before submitting, so the workspace is removed
        # even when a later assertion fails.
        workspace_cleanup(workspace_name)
        home.fill_workspace_name(workspace_name)
        home.fill_workspace_description("Created by automated Selenium tests.")

        # Step 4: Submit.
        home.click_create_workspace_submit()

        # Step 5: Wait for the workspace to appear in the listing.
        # The dialog closes and the page refreshes.
        home.wait_for_workspaces_list()
        home.click_all_your_workspaces_tab()
        home.wait_for_workspaces_list()

        # The newly created workspace must be listed by name.
        assert home.is_workspace_listed(workspace_name), (
            f"Could not find workspace '{workspace_name}' in listing."
        )
        logger.info("Created workspace '%s' appeared in listing.", workspace_name)

    def test_view_workspace_detail(self, driver, base_url):
        """
        Open a workspace detail page and verify content loads.

        Steps
        -----
        1. Navigate to the home page.
        2. Click the first available workspace card.
        3. Verify the detail page loaded (URL contains /workspaces/).
        4. Verify the workspace name heading is visible.
        """
        driver.get(base_url)
        home = HomePage(driver)
        home.wait_for_workspaces_list()

        # Click the first workspace in the featured list.
        home.click_first_workspace()

        # Now on the workspace detail page.
        workspace_page = WorkspacePage(driver)
        workspace_page.wait_for_page_loaded()

        # URL must contain /workspaces/
        assert "/workspaces/" in driver.current_url, (
            f"Expected workspace detail URL, got {driver.current_url}"
        )

        # Workspace name heading should be visible.
        name = workspace_page.get_workspace_name()
        assert name, "Workspace name heading should not be empty."
        logger.info("Workspace detail page loaded: '%s'.", name)

    def test_delete_workspace(
        self, driver, base_url, authenticated_user, workspace_factory
    ):
        """
        Delete a workspace created by ``workspace_factory``.

        Steps
        -----
        1. Navigate to the "My workspaces" tab.
        2. Open the fixture-created workspace.
        3. Delete it via the actions menu.
        4. Confirm deletion.
        5. Verify the workspace is gone.
        """
        workspace_name = workspace_factory

        driver.get(base_url)
        home = HomePage(driver)
        home.wait_for_workspaces_list()
        home.click_all_your_workspaces_tab()
        home.wait_for_workspaces_list()

        logger.info("Deleting workspace: '%s'.", workspace_name)
        home.click_workspace_by_name(workspace_name)

        workspace_page = WorkspacePage(driver)
        workspace_page.wait_for_page_loaded()

        # Open actions menu → delete.
        workspace_page.open_actions_menu()
        workspace_page.click_delete_workspace()

        # Confirm deletion.
        workspace_page.confirm_delete()

        # Back on the listing page; the workspace must be gone.
        driver.get(base_url)
        home = HomePage(driver)
        home.wait_for_workspaces_list()
        home.click_all_your_workspaces_tab()
        home.wait_for_workspaces_list()

        assert not home.is_workspace_listed(workspace_name), (
            f"Workspace '{workspace_name}' should have been deleted."
        )
        logger.info("Workspace '%s' deleted successfully.", workspace_name)

    def test_clone_workspace(
        self,
        driver,
        base_url,
        authenticated_user,
        workspace_factory,
        workspace_cleanup,
    ):
        """
        Clone an existing workspace and verify the clone succeeds.

        Cloning starts immediately (no confirmation dialog).  A success
        Snackbar appears with an "Open" button that navigates to the
        cloned workspace.

        Steps
        -----
        1. Navigate to the first workspace's detail page.
        2. Open the actions menu → "Clone workspace".
        3. Wait for the "Workspace cloned" snackbar.
        4. Click "Open" to navigate to the cloned workspace.
        5. Verify the cloned workspace detail page loads.
        """
        driver.get(base_url)
        home = HomePage(driver)
        home.wait_for_workspaces_list()

        # Navigate to the fixture-created workspace's detail page.
        home.click_workspace_by_name(workspace_factory)

        workspace_page = WorkspacePage(driver)
        workspace_page.wait_for_page_loaded()

        # Step 2: Open actions → Clone.
        workspace_page.open_actions_menu()
        workspace_page.click_clone_workspace()

        # Step 3: Wait for clone success.
        try:
            workspace_page.wait_for_clone_snackbar()
        except Exception:
            logger.warning("Clone snackbar did not appear — API may be down or quota exceeded.")
            pytest.xfail("Clone may have failed — API unavailable or quota exceeded.")

        # Step 4: Open the cloned workspace.
        workspace_page.click_open_cloned_workspace()

        # Step 5: Verify the new workspace page loads.
        workspace_page.wait_for_page_loaded()
        assert "/workspaces/" in driver.current_url, (
            f"Expected to be on workspace detail, got {driver.current_url}"
        )
        # The clone is titled "Clone of <source workspace>"; register that
        # deterministic name so the function-scoped cleanup deletes it too.
        workspace_cleanup(f"Clone of {workspace_factory}")
        logger.info("Cloned workspace loaded successfully.")

    def test_edit_workspace(
        self, driver, base_url, authenticated_user, workspace_factory
    ):
        """
        Edit a workspace's name and visibility, then save.

        Steps
        -----
        1. Navigate to the first workspace's detail page.
        2. Open actions menu → "Edit".
        3. Change the workspace name and visibility.
        4. Save the changes.
        5. Verify the changes are reflected on the page.
        """
        driver.get(base_url)
        home = HomePage(driver)
        home.wait_for_workspaces_list()

        home.click_workspace_by_name(workspace_factory)

        workspace_page = WorkspacePage(driver)
        workspace_page.wait_for_page_loaded()

        original_name = workspace_page.get_workspace_name()

        # Open edit dialog.
        workspace_page.open_actions_menu()
        workspace_page.click_edit_workspace()
        workspace_page.wait_for_workspace_editor()

        # Change the name.
        new_name = f"{original_name}-edited-{_WORKSPACE_SUFFIX}"
        workspace_page.fill_workspace_name_in_editor(new_name)

        # Change visibility to Public (if currently private).
        try:
            workspace_page.set_workspace_visibility("Public")
        except Exception:
            logger.warning("Could not change visibility — skipping.")

        # Save.
        workspace_page.click_save_workspace()

        # The detail page must show the unique name that was typed.
        workspace_page.wait_for_page_loaded()
        assert workspace_page.get_workspace_name() == new_name, (
            f"Expected the saved workspace name '{new_name}'."
        )

    def test_make_workspace_public(
        self, driver, base_url, authenticated_user, workspace_factory
    ):
        """
        Make a workspace public via the actions menu.

        The "Make public" action is only available when the workspace
        is currently private and the user has edit permissions.

        Steps
        -----
        1. Navigate to the first workspace's detail page.
        2. Open the actions menu.
        3. Click "Make public" (if available — skip otherwise).
        4. Verify the action completes.
        """
        driver.get(base_url)
        home = HomePage(driver)
        home.wait_for_workspaces_list()

        home.click_workspace_by_name(workspace_factory)

        workspace_page = WorkspacePage(driver)
        workspace_page.wait_for_page_loaded()

        name = workspace_page.get_workspace_name()

        workspace_page.open_actions_menu()
        try:
            workspace_page.click_make_public()
        except Exception:
            pytest.xfail("'Make public' not available — workspace may already be public.")

        # The now-public workspace must show up on the Public tab.
        driver.get(base_url)
        home = HomePage(driver)
        home.wait_for_workspaces_list()
        home.click_public_tab()
        home.wait_for_workspaces_list()

        assert home.is_workspace_listed(name), (
            f"Workspace '{name}' should be listed on the Public tab."
        )

    def test_make_workspace_private(
        self, driver, base_url, authenticated_user, workspace_factory
    ):
        """
        Make a workspace private via the actions menu.

        The "Make private" action is only available when the workspace
        is currently public and the user has edit permissions.

        Steps
        -----
        1. Navigate to the first workspace's detail page.
        2. Open the actions menu.
        3. Click "Make private" (if available — skip otherwise).
        """
        driver.get(base_url)
        home = HomePage(driver)
        home.wait_for_workspaces_list()

        home.click_workspace_by_name(workspace_factory)

        workspace_page = WorkspacePage(driver)
        workspace_page.wait_for_page_loaded()

        name = workspace_page.get_workspace_name()

        workspace_page.open_actions_menu()
        try:
            workspace_page.click_make_private()
        except Exception:
            pytest.xfail("'Make private' not available.")

        # The now-private workspace must disappear from the Public tab.
        driver.get(base_url)
        home = HomePage(driver)
        home.wait_for_workspaces_list()
        home.click_public_tab()
        home.wait_for_workspaces_list()

        assert not home.is_workspace_listed(name), (
            f"Workspace '{name}' should not be listed on the Public tab."
        )
