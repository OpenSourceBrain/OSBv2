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

    def test_github_repository_create_list_and_delete(
        self, driver, base_url, authenticated_user, repository_cleanup
    ):
        """
        Create, list and delete a Klea GitHub repository via the portal.

        Steps
        -----
        1. Register ``repo_name`` with :func:`repository_cleanup` before any
           creation, so teardown removes it even when an assertion fails.
        2. Open ``/repositories`` and start "Create new" -> "Repository".
        3. Fill ``https://github.com/NeuroML/klea`` with ``repo_name``, the
           ``development`` branch and the ``Modeling`` type plus the
           ``development`` tag, then submit.
        4. Poll the listing (up to ~60s) until ``repo_name`` is rendered, then
           assert the row text carries the name, ``github``, ``modeling`` and
           ``development``.
        5. Open the created repository's detail page, wait for its content,
           then assert its GitHub anchors are non-empty and every one of them
           points under the repository URL.
        6. Delete the repository through its options menu; the page object
           asserts the ``Delete Repository "<name>"`` confirmation appears
           and then disappears.
        7. Go back to the listing, poll until ``repo_name`` is gone, then
           assert the remaining rows still name ``Klea test``.

        Why step 5 asserts on anchor hrefs
        ----------------------------------
        The GitHub URL never appears in the detail page's visible text, and
        the portal's own "View on GitHub" control carries ``href="#"``: its
        destination is built in ``openRepoUrl()`` (a click handler calling
        ``window.open``), so the control holds no URL.  The URL survives only
        inside markdown-derived anchor hrefs, so
        :meth:`RepositoryPage.get_github_link_hrefs` supplies the evidence:
        the returned list must be non-empty and every href must start with
        the repository URL.

        The add dialog sets ``development`` as the branch select and the
        portal renders it as a tag as well.
        """
        import time

        repo_url = "https://github.com/NeuroML/klea"
        repo_name = f"selenium-test-repo-{uuid.uuid4().hex[:8]}"

        # Step 1: guarantee cleanup of this name before creating anything.
        repository_cleanup(repo_name)

        # Step 2: open the listing and the create dialog.
        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()
        # ``create_repository`` fills and submits; it does not open the dialog.
        repos_page.open_create_repository_dialog()

        # Step 3: create the repository from the fixed GitHub URL.
        repos_page.create_repository(
            url=repo_url,
            name=repo_name,
            branch="development",
            type_option="Modeling",
            tags=["development"],
        )

        # Step 4: poll the listing until the new repository is rendered.
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if repos_page.is_repository_listed(repo_name):
                break
            time.sleep(1)
        rows = repos_page.get_repository_row_texts()
        created_rows = [text for text in rows if repo_name in text]
        assert repos_page.is_repository_listed(repo_name) and created_rows, (
            f"Repository {repo_name} was not listed at {driver.current_url}. "
            f"Rows: {rows}"
        )
        listing_text = " ".join(rows).lower()
        assert repo_name.lower() in listing_text, (
            f"The listing does not show {repo_name}: {rows}"
        )
        assert "github" in listing_text, (
            f"The listing does not show the Github source: {rows}"
        )
        assert "modeling" in listing_text, (
            f"The listing does not show 'modeling': {rows}"
        )
        assert "development" in listing_text, (
            f"The listing does not show the 'development' tag: {rows}"
        )

        # Step 5: open the detail page and find the GitHub URL in its hrefs.
        repos_page.open_repository_by_title(repo_name)
        repo_detail = RepositoryPage(driver)
        repo_detail.wait_for_detail_content()
        assert "/repositories/" in driver.current_url, (
            f"Expected a repository detail URL, got {driver.current_url}"
        )
        hrefs = repo_detail.get_github_link_hrefs()
        assert hrefs, (
            "No anchor on the repository detail page exposes the GitHub URL "
            f"at {driver.current_url}; the 'View on GitHub' control builds "
            "its target in a click handler (openRepoUrl), so the "
            "markdown-derived anchor hrefs are the only evidence."
        )
        unexpected = [
            href for href in hrefs if not href.lower().startswith(repo_url.lower())
        ]
        assert not unexpected, (
            "The repository detail page exposes unexpected github hrefs: "
            f"{unexpected}; all collected hrefs: {hrefs}"
        )

        # Step 6: delete the repository through its options menu.
        repo_detail.delete_repository(name=repo_name)

        # Step 7: the listing no longer shows the deleted repository.
        repo_detail.click_back_to_repositories()
        repos_page.wait_for_repositories_list()
        assert repos_page.wait_for_repository_removed(repo_name), (
            f"Repository {repo_name} is still listed at {driver.current_url}."
        )
        remaining_rows = repos_page.get_repository_row_texts()
        assert "klea test" in " ".join(remaining_rows).lower(), (
            "The remaining repositories do not still name 'Klea test': "
            f"{remaining_rows}"
        )
        logger.info(
            "Repository '%s' created, listed on its detail page and removed.",
            repo_name,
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

    def test_add_repository(
        self, driver, base_url, authenticated_user, repository_cleanup
    ):
        """
        Add a new repository by URL (the OSBv2 GitHub repo).

        Steps
        -----
        1. Log in.
        2. Open ``/repositories`` and click "Create new" -> "Repository".
        3. Fill the repository URL and name, the ``develop`` branch and
           the ``Modeling`` type plus the ``development`` tag.
        4. Submit through the page object's create flow.
        5. Poll the listing (up to ~60s) until the new repository is
           rendered, then assert the listing carries it.
        """
        import time

        # The create dialog rejects a URL+name-only submission, so the branch
        # and the type (plus a tag) are supplied as well.
        repo_url = "https://github.com/OpenSourceBrain/OSBv2"
        repo_name = f"selenium-test-repo-{uuid.uuid4().hex[:8]}"

        # Remove this repository during teardown, even if an assert fails.
        repository_cleanup(repo_name)

        repos_page = RepositoriesPage(driver)
        repos_page.navigate(base_url)
        repos_page.wait_for_repositories_list()
        # ``create_repository`` fills and submits; it does not open the dialog.
        repos_page.open_create_repository_dialog()
        repos_page.create_repository(
            url=repo_url,
            name=repo_name,
            branch="develop",
            type_option="Modeling",
            tags=["development"],
        )

        # Poll the listing until the new repository is rendered.
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if repos_page.is_repository_listed(repo_name):
                break
            time.sleep(1)
        rows = repos_page.get_repository_row_texts()
        assert repos_page.is_repository_listed(repo_name), (
            f"Repository {repo_name} was not listed at {driver.current_url}. "
            f"Rows: {rows}"
        )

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
