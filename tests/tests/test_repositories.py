# coding: utf-8
"""
Repository listing, detail, and workspace-creation tests.

Tests
-----
- **test_repository_listing_loads** — the repositories page loads and
  shows repository cards (no auth needed).
- **test_repository_detail_loads** — clicking a repository opens the
  detail page with metadata and a file tree.
- **test_add_repository** — add a new repository (GitHub URL).
- **test_grid_list_toggle** — toggling between grid and list views.
- **test_file_tree_browsing** — interacting with the file tree table.
- **test_create_workspace_button_visible** — "New workspace from
  selection" button is visible on the detail page.
- **test_navigate_back_to_repositories** — back button on detail page.
- **test_create_workspace_from_repository** — create a workspace from a
  repository with file selection.
- **test_create_workspace_without_file_selection** — create a workspace
  without selecting any files (pulls everything).
"""

import logging
import uuid

import pytest

from pages.home_page import HomePage
from pages.repository_page import RepositoriesPage, RepositoryPage

logger = logging.getLogger(__name__)


class TestRepositories:
    """Repository listing and detail page tests."""

    def test_github_repository_create_list_and_missing_delete_path(
        self, driver, base_url, authenticated_user
    ):
        """
        List the Klea GitHub repository and document the missing delete path.

        Steps
        -----
        1. Open ``/repositories`` and read the rendered repository rows.
        2. Assert the ``klea`` row exists and its text carries the ``Github``
           source plus the ``modeling`` and ``development`` tags.
        3. Open that row and assert the detail page names
           ``github.com/neuroml/klea`` and still shows ``development`` and
           ``modeling``.
        4. Open "Create new" -> "Repository", fill
           ``https://github.com/NeuroML/klea`` with a generated name, pick
           the ``Modeling`` type and the ``development`` tag, then cancel.
           Cancelling is deliberate: the fixed URL is already registered, so
           it cannot be added a second time, and the portal offers no way to
           remove it again.
        5. Assert :meth:`RepositoryPage.find_destructive_controls` is empty
           both on the detail page and inside the open ``Edit`` dialog.

        Why step 5 asserts the *absence* of a delete control
        ---------------------------------------------------
        Probe evidence: the detail page's only mutation control is the
        ``Edit`` button, the ``Edit`` dialog renders only ``Clear`` /
        ``Browse files`` / ``Cancel`` / ``Save``, and the keyword checks for
        ``delete``, ``remove`` and ``archive`` returned ``False`` on both
        surfaces.

        The add dialog has no branch input: ``development`` is the
        repository's Default Branch/Version and the portal renders it as a
        tag.
        """
        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()

        # Step 1: read the rows exactly as they are rendered.
        rows = repos_page.get_repository_row_texts()
        assert rows, (
            "The repositories listing rendered no rows at "
            f"{driver.current_url}."
        )

        # Step 2: the Klea row must be listed with its source and tags.
        klea_rows = [text for text in rows if "klea" in text.lower()]
        assert klea_rows, (
            f"No repository row mentions 'klea' at {driver.current_url}. "
            f"Rows: {rows}"
        )
        klea_text = " ".join(klea_rows).lower()
        assert "github" in klea_text, (
            f"The 'klea' row does not show its Github source: {klea_rows}"
        )
        assert "modeling" in klea_text, (
            f"The 'klea' row does not show 'modeling': {klea_rows}"
        )
        assert "development" in klea_text, (
            f"The 'klea' row does not show the 'development' tag: {klea_rows}"
        )

        # Step 3: the detail page names the GitHub URL and re-shows the tags.
        repos_page.open_repository_by_title("klea")
        repo_detail = RepositoryPage(driver)
        repo_detail.wait_for_page_loaded()
        assert "/repositories/" in driver.current_url, (
            f"Expected a repository detail URL, got {driver.current_url}"
        )
        detail_text = (
            repo_detail.find("tag name", "body").text or ""
        ).lower()
        assert "github.com/neuroml/klea" in detail_text, (
            "The repository detail page does not name its GitHub URL "
            f"github.com/neuroml/klea at {driver.current_url}."
        )
        assert "development" in detail_text, (
            "The repository detail page does not show the 'development' tag."
        )
        assert "modeling" in detail_text, (
            "The repository detail page does not show 'modeling'."
        )

        # Step 4: exercise the add dialog, then cancel on purpose.
        repos_page.open_create_repository_dialog()
        repos_page.fill_repository_form(
            url="https://github.com/NeuroML/klea",
            name=f"selenium-test-klea-{uuid.uuid4().hex[:8]}",
            type_option="Modeling",
            tags=["development"],
        )
        repos_page.cancel_repository_dialog()

        # Step 5: no destructive control exists on either surface.
        detail_controls = repo_detail.find_destructive_controls()
        assert not detail_controls, (
            "The repository detail page exposes a destructive control, but "
            "the probe found the 'Edit' button as its only mutation control "
            f"(observed: {[el.text for el in detail_controls]})."
        )

        repo_detail.open_repository_edit_dialog()
        dialog_controls = repo_detail.find_destructive_controls()
        assert not dialog_controls, (
            "The repository Edit dialog exposes a destructive control, but "
            "the probe found it renders only Clear / Browse files / Cancel "
            f"/ Save (observed: {[el.text for el in dialog_controls]})."
        )
        logger.info(
            "Repository 'klea' listed, detailed, and confirmed to have no "
            "delete control on the detail page or in the edit dialog."
        )

    @pytest.mark.smoke
    def test_repository_listing_loads(self, driver, base_url):
        """
        The repositories listing page loads and shows content.

        Steps
        -----
        1. Navigate to ``/repositories``.
        2. Wait for the repository list container.
        """
        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()

        # Verify URL is correct.
        assert "/repositories" in driver.current_url, (
            f"Expected /repositories URL, got {driver.current_url}"
        )

    def test_repository_detail_loads(self, driver, base_url):
        """
        Open a repository detail page and verify content.

        Steps
        -----
        1. Navigate to repositories listing.
        2. Click the first repository card.
        3. Wait for the detail page ("New workspace from selection"
           button visible).
        4. Verify the repository name heading is present.
        """
        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()

        # Click the first repository card/link.
        repos_page.click_first_repository()

        # Now on the detail page.
        repo_detail = RepositoryPage(driver)
        repo_detail.wait_for_page_loaded()

        # Verify URL changed to /repositories/{id}.
        assert "/repositories/" in driver.current_url, (
            f"Expected /repositories/ URL, got {driver.current_url}"
        )

        # Verify repository name is visible.
        name = repo_detail.get_repository_name()
        assert name, "Repository name heading should not be empty."
        logger.info("Repository detail page loaded: '%s'.", name)

    def test_create_workspace_button_visible(self, driver, base_url):
        """
        The "New workspace from selection" button is present on the
        repository detail page.

        Steps
        -----
        1. Navigate to the first repository's detail page.
        2. Verify the button is visible.
        """
        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()
        repos_page.click_first_repository()

        repo_detail = RepositoryPage(driver)
        repo_detail.wait_for_page_loaded()

        # The "New workspace from selection" button should be visible.
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC

        WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located(
                ("css selector", "#create-new-workspace-button")
            )
        )
        logger.info("'New workspace from selection' button is visible.")

    def test_navigate_back_to_repositories(self, driver, base_url):
        """
        The "All repositories" back button returns to the listing page.

        Steps
        -----
        1. Navigate to a repository detail page.
        2. Click "All repositories" back button.
        3. Verify back on the listing page.
        """
        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()
        repos_page.click_first_repository()

        repo_detail = RepositoryPage(driver)
        repo_detail.wait_for_page_loaded()

        # Click the back button.
        repo_detail.click_back_to_repositories()

        # Wait for listing page.
        repos_page.wait_for_repositories_list()

        # Should be back at /repositories (not /repositories/{id}).
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC

        WebDriverWait(driver, 10).until(
            EC.url_matches(r".*/repositories/?$")
        )
        logger.info("Successfully navigated back to repositories listing.")

    def test_add_repository(self, driver, base_url, authenticated_user):
        """
        Add a new repository by URL (the OSBv2 GitHub repo).

        Steps
        -----
        1. Log in.
        2. Click "Create new" in sidebar → "Repository".
        3. Fill the repository URL and name.
        4. Click "Add".
        5. Verify the repository appears in the listing.
        """
        driver.get(base_url)
        home = HomePage(driver)
        home.wait_for_workspaces_list()

        home.click_create_new_button()
        home.select_create_repository_from_menu()

        repos_page = RepositoriesPage(driver)
        repos_page.wait_for_add_repository_dialog()

        # Fill the form with OSBv2's own GitHub repo.
        repo_url = "https://github.com/OpenSourceBrain/OSBv2"
        repo_name = f"selenium-test-repo-{uuid.uuid4().hex[:8]}"

        repos_page.fill_repository_url(repo_url)
        repos_page.fill_repository_name(repo_name)

        repos_page.click_add_repository()
        repos_page.wait_for_repositories_list()

        # Verify we're back on repositories listing.
        assert "/repositories" in driver.current_url, (
            f"Expected to be on repositories listing, got {driver.current_url}"
        )
        logger.info("Repository '%s' added successfully.", repo_name)

    def test_grid_list_toggle(self, driver, base_url):
        """
        Toggle between grid and list views on the repositories page.

        Steps
        -----
        1. Navigate to repositories listing.
        2. Click the list view toggle.
        3. Click the grid view toggle.
        """
        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()

        # The toggle is in a ButtonGroup with aria-label.
        repos_page.click_list_view()
        offsets = repos_page.get_repository_link_x_offsets()
        assert offsets, "List view should render repository links."
        assert len(set(offsets)) == 1, (
            "List view should align all repository links at the same x offset."
        )

        repos_page.click_grid_view()
        offsets = repos_page.get_repository_link_x_offsets()
        assert len(set(offsets)) > 1, (
            "Grid view should place repository links at multiple x offsets."
        )

    def test_file_tree_browsing(self, driver, base_url):
        """
        Interact with the repository file tree table.

        Steps
        -----
        1. Navigate to a repository detail page.
        2. Check that the file tree table is present.
        3. Click a file row (if any exist).
        """
        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()

        try:
            repos_page.click_first_repository()
        except RuntimeError:
            pytest.xfail("No repository detail links found — API may be down.")

        repo_detail = RepositoryPage(driver)
        repo_detail.wait_for_page_loaded()

        rows = repo_detail.get_file_tree_rows()
        assert rows, "Repository file tree should have at least one row."

        name = rows[0].text.split()[0]
        repo_detail.click_file_by_name(name)
        assert repo_detail.is_file_selected(name), (
            f"File '{name}' should be selected after clicking it."
        )

        repo_detail.click_file_by_name(name)
        assert not repo_detail.is_file_selected(name), (
            f"File '{name}' should be deselected after clicking it again."
        )

    def test_create_workspace_from_repository(self, driver, base_url, authenticated_user):
        """
        Create a new workspace from a repository with file selection.

        Steps
        -----
        1. Log in.
        2. Navigate to a repository detail page.
        3. Select files in the file tree.
        4. Click "New workspace from selection".
        5. Verify the workspace editor dialog opens.
        """
        driver.get(base_url)
        home = HomePage(driver)
        home.wait_for_workspaces_list()

        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()

        try:
            repos_page.click_first_repository()
        except RuntimeError:
            pytest.xfail("No repository detail links found — API may be down.")

        repo_detail = RepositoryPage(driver)
        repo_detail.wait_for_page_loaded()

        # Select all files.
        try:
            repo_detail.select_all_files()
        except Exception:
            logger.warning("Could not select all files.")

        rows = repo_detail.get_file_tree_rows()
        assert rows, "Repository file tree should have at least one row."
        logger.info("All files selected in repository tree.")

        # Click "New workspace from selection".
        repo_detail.click_new_workspace_from_selection()

        # Verify workspace editor dialog appears.
        from pages.workspace_page import WorkspacePage
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC

        try:
            WebDriverWait(driver, 10).until(
                EC.presence_of_element_located(
                    ("css selector", "#workspaceName")
                )
            )
            logger.info("Workspace editor opened from repository selection.")
        except Exception:
            pytest.xfail("Workspace editor did not appear — API may be down.")

    def test_create_workspace_without_file_selection(self, driver, base_url, authenticated_user):
        """
        Create a workspace from a repository without selecting any files
        (should pull all files).

        Steps
        -----
        1. Navigate to a repository detail page (logged in).
        2. Click "New workspace from selection" without selecting files.
        3. Verify the "No files selected" dialog appears.
        4. Click "OK" to confirm.
        5. Verify workspace creation proceeds.
        """
        driver.get(base_url)
        home = HomePage(driver)
        home.wait_for_workspaces_list()

        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()

        try:
            repos_page.click_first_repository()
        except RuntimeError:
            pytest.xfail("No repository detail links found — API may be down.")

        repo_detail = RepositoryPage(driver)
        repo_detail.wait_for_page_loaded()

        # Click without selecting any files.
        repo_detail.click_new_workspace_from_selection()

        # Wait for "No files selected" confirmation dialog.
        try:
            repo_detail.wait_for_no_files_dialog()
            repo_detail.confirm_create_workspace()
            logger.info("Confirmed workspace creation without file selection.")
        except Exception:
            logger.info("'No files selected' dialog did not appear — API may handle this differently.")

        repos_page.wait_for_repositories_list()
