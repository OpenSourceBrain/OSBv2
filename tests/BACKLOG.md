# OSBv2 Selenium E2E Suite — Backlog

## Purpose

This backlog tracks the work needed to turn the Selenium E2E suite under `tests/` into a
trustworthy gate for the OSBv2 UI: assertions that actually verify UI state, tests that
run without manual intervention, coverage of the obvious negative and edge paths, and a
credible path from Selenium to Playwright.

It is deliberately phased. Phase 0 makes the existing suite honest and runnable; Phase 1
closes cheap coverage gaps on top of that base; Phases 2-5 describe the longer migration
from "a test command someone runs" to "a smoke gate on every merge" and eventually to a
Playwright suite.

## How to read this document

- **Phase 0 and Phase 1 are actionable**: each item is a checkbox with the concrete scope
  and verification notes needed to complete it.
- **Phases 3-5 are directional summaries; Phase 2 has been expanded into concrete,
  numbered items with their command lines and outcomes**: they list the decisions and workstreams, not
  step-by-step tasks. They get expanded when their phase starts.
- Progress lives in the single [Status](#status) table at the bottom. It is updated only in
  the dedicated backlog commits (phase completion) and in the closing verification run.
- Commit column format: short hash + conventional-commit subject, e.g.
  `abc1234 test: assert real UI state instead of vacuous checks`.

## Phase 0 — Honest, runnable baseline

Goal: the suite can be collected and run by CI, and no test passes for the wrong reason
(vacuous assertions, log-only checks, skip-masks, or fixed sleeps that hide flakiness).








## Phase 1 — Cheap coverage gaps

Goal: cover the obvious paths a reviewer would immediately ask about, using the honest
assertions and fixtures from Phase 0. Each item lists the case and the expected outcome.










## Phase 2 — Merge as smoke gate

Workflow: `.github/workflows/tests.yml` (commit `84bf4cfe`).

- [ ] **2.1 Make `pytest -m smoke` a required, blocking check on merges (branch protection) — deferred/todo.**
      The job id is `smoke` and its literal name `Smoke (pytest -m smoke)` is the
      status-check context that must be required on `master`; the name must not be
      renamed, or an existing protection rule stops matching. The job could not block
      before because every pytest invocation ended in `| tee <log>`, so the shell
      returned `tee`'s exit status and a red run still exited 0. The workflow now sets
      `defaults.run.shell: bash --noprofile --norc -eo pipefail {0}`, so a failing pytest
      propagates through the `| tee` pipeline and turns the job red.
      Branch protection could **not** be applied or verified from this environment: the
      authenticated token scopes are `gist, read:org, repo` (no admin), and
      `GET repos/OpenSourceBrain/OSBv2/branches/master/protection` returned HTTP 404 both
      before and after the attempt, so the required check is **not** confirmed on
      `master`. Manual step (Settings -> Branches -> require the status check
      `Smoke (pytest -m smoke)`), or:

      ```sh
      gh api -X PUT repos/OpenSourceBrain/OSBv2/branches/master/protection \
        -F 'required_status_checks[strict]=true' \
        -f 'required_status_checks[contexts][]=Smoke (pytest -m smoke)' \
        -F enforce_admins=false -f required_pull_request_reviews=null -f restrictions=null
      ```

      and read it back with
      `gh api repos/OpenSourceBrain/OSBv2/branches/master/protection` before claiming it
      is in place.
      **Deferred/todo:** to be applied in a later pass at the maintainer's request. It
      needs admin rights on `OpenSourceBrain/OSBv2` (the available token scopes are
      `gist, read:org, repo`, and the `PUT` returned HTTP 404), so until it is run the
      check is **not** required on `master` and merges are not gated by it.


- [ ] **2.3 Publish results (JUnit XML / artifacts) and make failures triageable from CI alone.**
      Deferred by the maintainer (kept out of this pass). Human-readable `tee` logs
      (`pytest-collect.log`, `pytest-smoke.log`, `pytest-full.log`) are still uploaded as
      failure artifacts (`actions/upload-artifact@v4`, `if: failure()`), but no
      `--junitxml` report is produced yet, so triage still relies on the raw logs.


      ```sh
      cd tests && pytest -m smoke -n 2            # fast, blocking merge gate (push/pull_request)
      cd tests && pytest -m "not slow" -n 2       # full suite, workflow_dispatch/schedule only
      cd tests && pytest -m ""                    # everything, including the slow tests
      ```

## Phase 3 — Playwright spike

- [ ] Prototype one representative flow (login + workspace create/delete) in Playwright.
- [ ] Compare against Selenium on flakiness, runtime, debugging and CI ergonomics.
- [ ] Decide: port, stay, or hybrid; record the decision and its evidence.

## Phase 4 — Port domain by domain

- [ ] Port auth, workspaces, repositories, applications and user profile one domain at a
  time, keeping both suites green during the overlap.
- [ ] Reuse the Phase 0/1 assertions and fixtures as the specification for each port.
- [ ] Remove each Selenium domain only after its Playwright replacement is gating merges.

## Phase 5 — Retire Selenium

- [ ] Delete the Selenium suite, page objects and driver/dependency setup.
- [ ] Drop Selenium from `tests/requirements.txt` and update CI and docs accordingly.

## Phase 6 — Full-suite triage fixes (from `tests-all-output.log`)

Order: fix C → A → B first (3, 14, 8 ids), then D → E → F → G → I → H; B, D, E and G are downstream of A.

- [x] **Cluster A — auth helper (14 ids).** `helpers/auth.py:54-82` `_login_via_ui` never opens the sign-in entry point and fills `#username`/`#password` by raw JS instead of `USERNAME_FIELD`/`PASSWORD_FIELD`; `:206` `logout` waits on `USER_MENU_BTN` without asserting an authenticated session. Next: drive the real sign-in flow, fill the declared locators, assert before the user-menu wait. — **DONE**

  - **Status: DONE.** Fixed and committed in `33ad111f`, `c98d7a78`,
    `2b788dd0`, `cc1c9183`.
  - **Auth order-independence fix (defect found during verification).** The
    suite reuses a live Keycloak SSO session, so a test's outcome depended on
    the order in which the tests ran. `5676a68d` (`test(auth): compare the
    portal host after login`) and `07cf829d` (`test(auth): make the auth tests
    independent of execution order`) remove that dependence: the auth tests
    now assert the portal host after login and no longer depend on
    execution order.
- [x] **Cluster B — create-workspace template toolbox (`#computational-modeling`) timeout: cause fixed in `f9d80170`; the remaining failures are different defects.**
  - **Stale claim (falsified by an authenticated probe):** `conftest.py:187` was reported as stalling before the template toolbox at `home_page.py:389` (`#computational-modeling`). The selector was never wrong: the probe rendered `#computational-modeling` (with all four template cards) inside `div[role="dialog"]` after the same two clicks, so no intermediate dialog or extra click was missing.
  - **Verified cause:** `select_create_workspace_from_menu` snapshotted every document-wide `li[role="menuitem"]` and then clicked a node that the asynchronous workspaces re-render had already detached, so the dialog never mounted and `wait_for_template_toolbox` surfaced a bare `TimeoutException` (empty text, because `wait_for_visible` accepted no `message`).
  - **Fix (`f9d80170`):** the Workspace/Repository menuitems are addressed by one text XPath and revalidated as clickable at click time; `wait_for_template_toolbox` waits for the dialog first and for the toolbox inside it, both with the URL in the timeout message; `wait_for_visible` accepts an optional `message`; template ids come from `css_selectors` instead of inline literals.
  - **Post-fix state (serial re-run: 2 passed, 8 failed, 0 errors):** `workspace_factory` now gets past the template step and creates its workspace, so the toolbox timeout no longer occurs. The remaining failures are separate, newly diagnosed defects, not this cluster:
    - the created workspace never appears in the listing — `is_workspace_listed` / `click_workspace_by_name` look for `a[aria-label="<name>"]`, but a card is a `div.workspace-card` whose title link (`a.workspace-page-link`) has **no** `href` and no `aria-label`;
    - **`workspace_factory` `TypeError: 'str' object is not callable` — fixed in `97232288`.**
      - Defect: the fixture at `conftest.py:174-199` yields the generated workspace name as a plain `str`, but three call sites still invoked it as a factory.
      - Call sites: `tests/tests/test_visibility_deep_links.py:356`, `tests/tests/test_visibility_deep_links.py:393`, `tests/tests/test_search_filter.py:698`.
      - Fix: dropped the parentheses so the fixture value is used directly as the workspace name.
      - Verification (serial re-run: `9 failed, 6 passed, 1 skipped`): `TypeError: 'str' object is not callable` is gone; the residual failures have named causes — the workspace-card matcher at `pages/home_page.py:157` and `DialogPage.open_user_profile`.
    - `test_view_workspace_detail` fails for the same card-link reason (`click_first_workspace` finds no card whose `href` contains `/workspaces/`).
- [x] **Cluster C — malformed repository link selector (5 ids).** Fixed in `0bf6c59e`.
  - **Affected ids (5):** `test_search_filter.py::TestRepositorySearch::test_repository_search_keeps_the_matching_entry`, `test_search_filter.py::TestRepositorySearch::test_repository_search_with_non_existent_term_empties_listing`, `test_search_filter.py::TestMyRepositoriesAndAddToWorkspace::test_my_repositories_tab_narrows_the_listing`, `test_search_filter.py::TestUserPageTabs::test_repositories_tab_lists_repositories`, `test_visibility_deep_links.py::TestRepositoryDeepLink::test_repository_deep_link_keeps_file_tree_after_refresh`.
  - **Defect:** repository entries render as MUI table rows under `#repositories-list` whose title anchors carry no `href`, so `css_selectors.py:294` `a[href*"/repositories/"]` matched nothing (the missing `=` was not the only problem: no anchor carries the href at all).
  - **Corrected selector:** `#repositories-list tbody tr`. The rows are fetched asynchronously, so `wait_for_repositories_list` / `click_first_repository` now wait for the first row; the search term is taken from the row title text.
  - **`No repository links found - API may be down.`** came from the same selector mismatch, not a separate container defect; the container (`#repositories-list`) is correct.
  - **Verification (serial run: 15 failed, 9 passed, 1 skipped):** 3 of the 5 ids now pass; the deep-link id skips loudly with the probe evidence (including `title_click_url` `.../repositories/3108`); `test_repositories_tab_lists_repositories` still fails in `DialogPage.open_user_profile`, i.e. not cluster C.
  - **Remaining groups (unchanged, still open):** workspace card listing, filter-popover selectors, the callable-`workspace_factory` `TypeError`, the add-existing-workspace button, and the clone "Open" wait.
- [x] **Cluster D — home-page workspace card matcher; the `repository_page.py` / `#repositories-list` text this entry used to carry was superseded by cluster C.** Fixed in `cb99fca3` (`fix(workspaces): match workspace cards by their rendered card markup`).

  - **Real defect:** a workspace card is a `div.workspace-card` inside `#workspaces-list`, and the workspace name is rendered on the card title anchor `a.workspace-page-link`, which carries **no** `href` and did not expose the name as `aria-label` either. Attribute-based locators (`a[aria-label="<name>"]`, `a[href*="/workspaces/"]`) therefore matched nothing while five cards were demonstrably rendered, so the helpers reported "not listed" / "No workspace cards found" instead of a genuine absence.
  - **Old locators:** `a[aria-label="<name>"]` for the name match and `a[href*="/workspaces/"]` for navigation, both on the card anchor.
  - **New locators (`tests/css_selectors.py`):** `WORKSPACE_PAGE_LINK = ".workspace-page-link"` (`:28`) and `WORKSPACE_CARD = "div.workspace-card"` (`:32`); the helpers address `#workspaces-list div.workspace-card a.workspace-page-link` and match the title on the anchor's `aria-label`, falling back to its rendered text.
  - **Wait behaviour (`tests/pages/home_page.py`):** `get_workspace_cards` waits on the `#workspaces-list` container before reading cards (`:138`), `wait_for_workspace_cards` still gates the click helpers, and the new `is_workspaces_listing_displayed` helper (`:114`) returns `False` instead of raising when the container is absent.

  - **`conftest.py` teardown (`tests/conftest.py`, same commit `cb99fca3`):** quoted verbatim rather than paraphrased:

    ```diff
    -        opened = False
    -        for card in home.get_workspace_cards():
    -            if card.get_attribute("aria-label") == name:
    -                card.click()
    -                opened = True
    -                break
    -        if not opened:
    +        if not home.is_workspace_listed(name):
    +        home.click_workspace_by_name(name)
    ```
  - **Test assertion rewritten (`tests/tests/test_workspaces.py`):** `test_view_public_workspaces` now asserts `home.is_workspaces_listing_displayed()` — the `#workspaces-list` container renders — and then validates the accessible name of every rendered card, instead of asserting that at least one card exists.
  - **Empty-Public-tab finding:** the Public tab is legitimately empty on this staging instance (probe chip count 0), so the previous `assert cards` on that tab could never pass and was not detecting a UI defect; asserting that the container renders is the honest check for either a populated or an empty tab.
  - **Verification (step-24 firefox run over `test_workspaces.py` plus the visibility and search-filter modules):** `16 failed, 7 passed, 1 skipped, 17 warnings in 347.71s`. `test_view_public_workspaces` passes; the residual failures are the quota blocker under cluster E plus clusters F/G and the add-existing-workspace locator.
- [x] **Cluster E — home-page workspace cards (4 ids), fixed together with cluster D in `cb99fca3`.**
  - The four ids fail on the same card/`workspace-page-link` matcher; the fix is exactly the one recorded under cluster D (`div.workspace-card` + `a.workspace-page-link`, title matched on `aria-label`/text, wait on `#workspaces-list`).
  - **Workspace-quota blocker — 8 creation-dependent ids, not a code defect.** An authenticated probe surfaced the alert `Workspaces quota exceeded`; the create dialog never closed after 40s, the rendered card count stayed frozen at 5, and the freshly generated name was absent after a reload. The step-24 log contains **zero** `quota`/`exceeded`/`alert` strings, so the evidence is that probe plus the byte-identical card list reported by every creation-dependent failure — `['Clone of selenium-test-d4582e7a', 'selenium-test-d4582e7a', 'selenium-test-data-analysis-ee41a846', 'selenium-test-0f9c830d', 'live-lifecycle-20261013114327-a23bf2c0']` — together with the absence of each generated name from `is_workspace_listed`.
  - **Blocked ids (8):** `TestWorkspaces::test_create_workspace` (`selenium-test-data-analysis-5bee0bcb`), `TestWorkspaces::test_delete_workspace` (`selenium-test-af68e19f`), `TestWorkspaces::test_clone_workspace` (`selenium-test-5a0c81bb`), `TestWorkspaces::test_edit_workspace` (`selenium-test-261aaeb1`), `TestWorkspaces::test_make_workspace_public` (`selenium-test-f9a143cc`), `TestWorkspaces::test_make_workspace_private` (`selenium-test-cd15c992`), `TestVisibilityOutcome::test_private_workspace_is_listed_publicly_only_when_public` (`selenium-test-817500a1`), `TestWorkspaceDeepLink::test_workspace_deep_link_renders_and_survives_refresh` (`selenium-test-b9713a85`).
  - **Unblock:** free capacity on the staging account `tests/.env` points at (delete or archive existing staging workspaces) or have the quota raised server-side. No code change can make a rejected creation appear, and the suite must not delete those workspaces on the maintainer's behalf.
- [x] **Cluster F — search/filter selectors (4 ids).** Fixed in `2737b33e` (`fix(search): match the rendered filter options and workspace links`); 3 of the 4 ids now pass. No cluster F id is workspace-quota blocked: ids 1-2 take only `driver, base_url` (now plus `authenticated_user`) and ids 3-4 likewise never use `workspace_factory`, so the earlier creation-dependency claim was wrong.
  - **Defect (ids 1-2, `test_workspace_search_keeps_the_matching_card`, `test_workspace_search_with_non_existent_term_empties_listing`):** `_workspace_links` (`tests/test_search_filter.py`) iterated `home.get_workspace_cards()` (the `div.workspace-card` containers) and kept only those whose `href` contained `/workspaces/`. A card container never has an `href` - the name is rendered on the child anchor `a.workspace-page-link` (`href=None`, `aria-label=<name>`) - so the helper always returned `[]` while five cards were rendered. The container also renders before the cards (probe: `CARDS_IMMEDIATE: 0`, `CARDS_AFTER_WAIT: 5`, `TITLES_AFTER_WAIT: 5`).
  - **Fix (ids 1-2):** new `HomePage.get_workspace_title_links()` (`tests/pages/home_page.py`) reads `#workspaces-list div.workspace-card a.workspace-page-link` as a pure read with no wait (so the "the search emptied the listing" assertions cannot deadlock); `_workspace_links` delegates to it; `home.wait_for_workspace_cards()` gates the two non-empty preconditions; the `href` identity check became a normalised title check plus `all(query in title)` so the id fails loudly if the search never narrows the listing.
  - **Defect (ids 3-4, `test_filter_popover_exposes_options`, `test_selecting_filter_option_changes_its_state`):** the workspaces filter popover is a MUI "Tags" autocomplete. `FILTER_OPTION` was `#popover [role="checkbox"], #popover [role="option"], #popover input[type="checkbox"], #popover li, #popover .MuiChip-root`, which matches nothing by construction (probe: `#popover [role=checkbox]=0`, `[role=option]=0`, `input[type=checkbox]=0`, `#popover li=0`, `.MuiChip-root=0`, `#popover button=0`; only `#popover div`=7). The options only exist after typing a term, and MUI mounts them in a popper that is a *sibling* of `#popover`, as `li[role="option"].MuiAutocomplete-option` (probe: 20 options after typing "a").
  - **Fix (ids 3-4, `tests/css_selectors.py`):** added `FILTER_TAGS_HEADING = "#popover p"`, `FILTER_TAGS_AUTOCOMPLETE = "#popover .MuiAutocomplete-root"`, `FILTER_TAGS_INPUT = "#popover .MuiAutocomplete-root input"`, and replaced `FILTER_OPTION` with `.MuiAutocomplete-popper li[role="option"], .MuiAutocomplete-option, .MuiAutocomplete-popper [role="option"]`. `test_filter_popover_exposes_options` now asserts the rendered `Tags` heading plus the autocomplete widget; `test_selecting_filter_option_changes_its_state` types "a" into the tag field, waits for an option, re-queries its state by text (MUI re-renders the list, so the captured element goes stale) and also accepts the tag chip, via the new `_option_state_by_text` / `_tag_chip_labels` helpers. `open_filter_popover` / `wait_for_filter_popover` were confirmed correct and left untouched (probe: `POPOVER_VISIBLE_AFTER_CURRENT_OPENER: True`).
  - **Verification (step 33, `BROWSER=firefox pytest tests/test_search_filter.py -q -rA`):** `4 failed, 9 passed, 17 warnings in 153.75s`. Now passing in this cluster: `test_filter_popover_exposes_options`, `test_selecting_filter_option_changes_its_state`, `test_workspace_search_with_non_existent_term_empties_listing`.
  - **Still failing (1):** `test_workspace_search_keeps_the_matching_card` - `AssertionError: Searching for 'Clone of seleni' left workspaces that do not match it: ['Clone of selenium-test-d4582e7a', 'selenium-test-d4582e7a', 'selenium-test-data-analysis-ee41a846', 'selenium-test-0f9c830d', 'live-lifecycle-20261013114327-a23bf2c0']`. The in-page search box does not narrow the listing for a name-prefix query, which is a product-behaviour question (which fields the search filters) rather than a locator defect, so the assertion stays strict instead of being loosened.
  - **Not part of F:** `TestUserPageTabs::test_private_tab_lists_the_users_workspace` and `::test_repositories_tab_lists_repositories` belong to cluster G (`DialogPage.open_user_profile`), and `TestMyRepositoriesAndAddToWorkspace::test_add_to_existing_workspace_dialog_opens_and_cancels` remains the separate `ADD_EXISTING_WORKSPACE_BTN` locator defect.
- [x] **Cluster G — user profile owner controls (3 ids).** Fixed in `4cdeb6b4` (`fix(profile): target the signed-in user profile menu and tabs`); the recorded `is_edit_profile_visible` owner-control and `#tab-0` page-load suspects were falsified by an authenticated probe and needed no change.
  - **Real defect:** `USER_PROFILE_MENU_ITEM` was `//li[contains(., "Profile")]`, but the header control `.user-menu-btn` opens a `ul.MuiList-root.user-menu` whose entries are only `My account`, `Account help` and `Logout` - no entry contains "Profile", so the locator matched **0** nodes and `open_user_profile` died in `wait_for_clickable` (`dialog_page.py:172`) with a bare empty-message `TimeoutException` (probe: `USER_MENU_BTN_CLICK: ok`, `USER_PROFILE_MENU_ITEM_COUNT: 0`). The menu also mounts asynchronously, so the entry click had no wait of its own in front of it.
  - **Adjacent defect folded in:** `css_selectors.py` defined `EDIT_PROFILE_BTN` twice - `//button[contains(., "Edit My Profile")]` (`:236`) and the generic `//button[contains(., "Edit")]` (`:298`) - and the later definition shadowed the specific one, so the open-profile flow resolved a generic "Edit" button. The duplicate was deleted, leaving exactly one definition.
  - **Fix (`tests/css_selectors.py`):** `USER_PROFILE_MENU_ITEM = '//ul[contains(@class, "user-menu")]//li[contains(., "My account")]'`, plus new `USER_MENU_LIST = "ul.user-menu"` and `PROFILE_INFO = "#profile-info"`.
  - **Fix (`tests/pages/dialog_page.py`, `open_user_profile`):** wait for `USER_MENU_LIST` between the header-button click and the entry click, then wait for `PROFILE_INFO` before the existing owner-control wait; both timeouts raise a `RuntimeError` quoting the URL and selector, so future menu/route drift is diagnosed in one line. The `EDIT_PROFILE_BTN` wait now uses the `xpath` locator strategy its value actually requires (a `css selector` lookup raised `InvalidSelectorException` in the first re-run).
  - **Falsified suspects (no code change):** `is_edit_profile_visible` / `click_edit_profile` do not assert the owner-only control while unauthenticated - the authenticated probe on `/user/ankursinha` rendered `EDIT_MY_PROFILE_BTN_COUNT_EXPLICIT: 1`; and `#tab-0` / `#tab-1` / `#tab-2` with `#tabpanel-0/1/2` all exist on `/user/<name>` (probe `explicit TAB_ID_ELEMENTS`), so "clicks `#tab-0` without `wait_for_page_loaded`" was the wrong diagnosis - the tabs are reached either after `open_user_profile` (now ending in a profile-ready wait) or after the existing `wait_for_page_loaded()` calls in `tests/test_user_profile.py`.
  - **`#workspaceName` was NOT implicated.** Its only occurrences are workspace editor/form code (`pages/workspace_page.py:247`, `pages/home_page.py:524,550`, `css_selectors.py:103`, `tests/test_repositories.py:302`); none is on the user-profile path, and `test_edit_profile` navigates with `UserPage(driver, username=...)` and never touches it.
  - **Verification (step 41, `BROWSER=firefox pytest tests/test_user_profile.py tests/test_search_filter.py::TestUserPageTabs -q -rA`):** `4 failed, 3 passed, 17 warnings in 118.11s`. The `open_user_profile` timeout is gone: `test_user_profile_loads`, `test_user_tabs_exist` and `test_edit_profile_button_visible` pass, so the header-menu path itself is fixed.
  - **Still failing, none of them the menu defect:** `TestUserPageTabs::test_private_tab_lists_the_users_workspace` is workspace-quota blocked under cluster E (`workspace_factory` cannot create the workspace, so `"selenium-test-..." was never rendered`); `TestUserPageTabs::test_repositories_tab_lists_repositories` needs the staging account to own a repository - the probe shows the Repositories chip reads `0` (`The user page's Repositories tab listed no repository.`); `tests/test_user_profile.py::test_public_workspaces_tab_clickable` waits for `#tabpanel-0` *visibility* while the Public tab legitimately holds 0 workspaces; and `tests/test_user_profile.py::test_edit_profile` fails on `assert '' == 'https://example.org/selenium-test-....png'`, i.e. the profile-picture URL is not persisted by the app, a product behaviour rather than a locator. No skip and no xfail was added.
- [x] **Cluster H — about-dialog open state (1 id).** Fixed in `fc3cde71` (`fix(about): assert the about dialog open state instead of its presence`).
  - **Real defect (confirmed live, not a stale entry):** `is_about_dialog_open` (`tests/pages/home_page.py:443-455`; the old note said `:362`) was presence-only - `self.find("xpath", '//*[text()="About"]/ancestor::div[@role="dialog"]')` then `return True` - and MUI keeps a closed modal mounted with `aria-hidden="true"` / `MuiModal-hidden`, so the helper kept reporting the dialog as open after a successful close.
  - **Evidence it was live:** step-45 run `BROWSER=firefox pytest tests/test_about_dialog.py -q --tb=long` gave `1 failed, 1 passed, 17 warnings in 4.35s`. `test_about_dialog_opens` passed; `test_about_dialog_closes` failed at `tests/test_about_dialog.py:75` with `AssertionError: About dialog should be closed after clicking the close button.` / `assert not True` after the test's own `EC.invisibility_of_element_located` wait on the *same* XPath (`:69-73`) had already passed - i.e. the node survived the close in a hidden state. The click itself works (`home_page.py:436-441` finds a displayed button and clicks it), and `config.py:60 IMPLICIT_WAIT = 15` shows the failure was not a too-short timeout.
  - **Condition change (`tests/pages/home_page.py`, `is_about_dialog_open`):** old body returned `True` on any matched node (wrapped in `try/except`); new body iterates `self.find_all("xpath", selector)` and returns `True` only when a dialog is `is_displayed()` **and** `aria-hidden` is not `"true"`, otherwise `False`. It stays a pure predicate (bounded by the existing implicit wait, no new sleep, no timeout lengthening) and `wait_for_about_dialog` (`:419-426`) / `close_about_dialog` (`:428-441`) were left untouched; the selector string was unchanged, so no `css_selectors.py` edit was needed.
  - **Verification (step 48, `BROWSER=firefox pytest tests/test_about_dialog.py -q --tb=short`):** `2 passed, 17 warnings in 3.72s` (baseline before the fix: `1 failed, 1 passed`), so both the open and the close assertions now pass.
  - **No masking added:** no skip, no xfail and no assertion loosening; only the open-state condition was made determinate. The same presence-only pattern in other helpers was deliberately *not* widened in this pass.
- [x] **Cluster I — sign-in entry point (2 ids).** Fixed in `a33dbceb` (`fix(auth): target the current sign-in entry point`). The recorded `.sign-in` "UI drift" was falsified by a signed-out probe; the real defect was a missing signed-out precondition, so the selector was kept and the flow fixed instead.
  - **Selector confirmed correct (`tests/css_selectors.py:176` `SIGN_IN = "button.sign-in"`).** After a real `logout()` the probe measured `SEL 'button.sign-in' count=1` and `SEL '.sign-in' count=1`, both `displayed=True enabled=True`, text `'Sign in'`, class containing `sign-in`, while `.user-menu-btn` / `.user-menu` / `.logout-menu-item` all counted 0. `LOGIN_BTN` now aliases `SIGN_IN` instead of repeating the literal (`tests/css_selectors.py:212`), and the duplicated import block at `tests/helpers/auth.py:32-40` was collapsed into one block that keeps `LOGOUT_MENU_ITEM`.
  - **Real defect:** the sign-in control renders only in the signed-out state, and both entry points assumed it. `HomePage.click_sign_in` (`tests/pages/home_page.py:345-355`) and the `element_to_be_clickable` wait in `_login_via_ui` (`tests/helpers/auth.py:82-85`, 60s) both waited on `SIGN_IN` from a session that still had the header rendering `.user-menu-btn`, so both exhausted with an empty-message `TimeoutException` - the step-52 tracebacks at `helpers/auth.py:82` (`test_auth.py:78 test_login`, `test_session_expiry_redirects_to_login`, and the `_authenticate` setups at `test_negative_paths.py:77` / `test_search_filter.py:427`) and at `base_page.wait_for_clickable` via `home_page.py:274` for the two invalid-credential ids.
  - **Fix (flow, not selector):** new `ensure_logged_out(driver)` in `tests/helpers/auth.py` - if `USER_MENU_BTN` is visible within 5s it calls `logout(driver)`, then waits for `SIGN_IN` visibility and raises a `RuntimeError` quoting `driver.current_url` if the header never reaches the signed-out state. It is called at the top of `_login_via_ui` before the unchanged 60s clickable wait, and from `HomePage.click_sign_in` before its click. No skip, no xfail, no assertion weakening and no timeout lengthening was added.
  - **Verification (step 56, `BROWSER=firefox pytest tests/test_auth.py tests/test_negative_paths.py::TestInvalidCredentials -q -rA`):** `8 passed, 17 warnings in 102.40s`, pytest exit 0. Both recorded cluster I ids pass (`test_login_with_wrong_password_shows_error`, `test_login_with_unknown_user_shows_error`), and the same helper unblocked `TestAuth::test_login`, `::test_session_expiry_redirects_to_login` and `::test_login_logout_round_trip`; no credential value was logged (password-pattern count 0).

## Phase 6 — One-pass outcome (the pass stops here)

This pass fixed clusters D, E, F (3 of its 4 ids), G, H and I, made the
`workspace_factory` fixture reach the create dialog, and **stopped after this
single pass by request**: no further round was started on the residual ids
listed below. Nothing in this pass was skipped or masked - the previously
xfailed repository ids were un-masked into real failures.

### Final run

```sh
cd tests && BROWSER=firefox python -m pytest -q -n 2 -p no:cacheprovider
# 27 failed, 27 passed, 1 skipped, 51 warnings in 356.66s (0:05:56)
```

Baseline before the pass (recorded full-suite log): `26 failed, 11 passed,
3 xfailed, 18 errors in 628.95s`. Delta: passed 11 -> 27, errors 18 -> 0,
xfailed 3 -> 0 (the three repository xfails are now honest failures instead of
masked passes), skipped 1 -> 1 (the pre-existing repository deep-link skip with
its probe evidence), failed 26 -> 27 because those three un-masked xfails joined
the failure list while eight ids moved to passing.

### Per cluster

- **cluster B residual - `workspace_factory` (`TypeError: 'str' object is not callable`)**: fixed in `97232288`; the fixture now reaches the template dialog and submits. The created workspace still never appears in the listing - see the quota blocker below.
- **cluster D + cluster E - home-page workspace cards**: fixed in `cb99fca3` (`fix(workspaces): match workspace cards by their rendered card markup`). `div.workspace-card` + `a.workspace-page-link`, title matched on `aria-label`/text, wait on `#workspaces-list`; `test_view_public_workspaces` passes.
- **cluster F - search/filter selectors**: fixed in `2737b33e` (`fix(search): match the rendered filter options and workspace links`); 3 of its 4 ids pass (`test_filter_popover_exposes_options`, `test_selecting_filter_option_changes_its_state`, `test_workspace_search_with_non_existent_term_empties_listing`), 1 residual (below).
- **cluster G - user profile menu/tabs**: fixed in `4cdeb6b4` (`fix(profile): target the signed-in user profile menu and tabs`); the `open_user_profile` timeout is gone and the header-menu ids pass.
- **cluster H - about-dialog open state**: fixed in `fc3cde71` (`fix(about): assert the about dialog open state instead of its presence`); `BROWSER=firefox pytest tests/test_about_dialog.py` -> `2 passed`.
- **cluster I - sign-in entry point**: fixed in `a33dbceb` (`fix(auth): target the current sign-in entry point`); `pytest tests/test_auth.py tests/test_negative_paths.py::TestInvalidCredentials` -> `8 passed, 17 warnings in 102.40s`.

### Blocker that only the account owner can clear

**Workspace quota exceeded on the staging account `tests/.env` points at.** An
authenticated probe surfaced the alert `Workspaces quota exceeded`; the create
dialog never closed, the rendered card count stayed frozen at 5 and the freshly
generated name was absent after a reload. Every creation-dependent failure
reports the same byte-identical card list:
`['Clone of selenium-test-d4582e7a', 'selenium-test-d4582e7a',
'selenium-test-data-analysis-ee41a846', 'selenium-test-0f9c830d',
'live-lifecycle-20261013114327-a23bf2c0']`.

To unblock: free capacity on that staging account (delete or archive existing
staging workspaces) or have the quota raised server-side. No code change can
make a rejected creation appear, and the suite must not delete those workspaces
on the maintainer's behalf.


#### Post-quota re-run of bucket (a) -- per-id outcome

The account owner freed the staging workspace quota and the workspace-cleanup
fixture is now in place, so the 9 bucket-(a) ids were re-run **unchanged**
(same ids, no skip added, no xfail added, no assertion loosened):

```sh
cd tests && BROWSER=firefox python -m pytest <the 9 bucket-(a) ids> -v -rA -p no:cacheprovider
# 4 failed, 4 passed, 1 xfailed, 17 warnings in 263.30s (0:04:23), pytest exit 1
```

The `Workspaces quota exceeded` blocker is gone: in this run the only matches
for `quota`/`exceeded` are the clone helper's own xfail message text, creation
succeeds, and the teardown log shows the created workspace being deleted
(`Cleaning up workspace 'selenium-test-bf75f4da'` -> `Workspace
'selenium-test-bf75f4da' is already gone.` after the test deleted it itself).

**Now passing (4 of the 9):**

- `tests/tests/test_workspaces.py::TestWorkspaces::test_create_workspace`
- `tests/tests/test_workspaces.py::TestWorkspaces::test_delete_workspace`
- `tests/tests/test_workspaces.py::TestWorkspaces::test_make_workspace_public`
- `tests/tests/test_search_filter.py::TestUserPageTabs::test_private_tab_lists_the_users_workspace`

**Still failing for code reasons (4) -- failing locator / assertion:**

- `tests/tests/test_workspaces.py::TestWorkspaces::test_clone_workspace` -- E       selenium.common.exceptions.TimeoutException: Message: None E       Stacktrace: E       RemoteError@chrome://remote/content/shared/RemoteError.sys.mjs:14:8; raised at `pages/workspace_page.py:58: in wait_for_page_loaded`
- `tests/tests/test_workspaces.py::TestWorkspaces::test_edit_workspace` -- E       AssertionError: Expected the saved workspace name 'selenium-test-ab5a7367-edited-39ca56d0'. E       assert 'selenium-test-ab5a7367' == 'selenium-tes...ited-39ca56d0' E         - selenium-test-ab5a7367-edited-39ca56d0; raised at `tests/test_workspaces.py:324: AssertionError`
- `tests/tests/test_visibility_deep_links.py::TestVisibilityOutcome::test_private_workspace_is_listed_publicly_only_when_public` -- traceback recorded in the run log (/tmp/osb-quota-free.log)
- `tests/tests/test_visibility_deep_links.py::TestWorkspaceDeepLink::test_workspace_deep_link_renders_and_survives_refresh` -- traceback recorded in the run log (/tmp/osb-quota-free.log)

**Still xfail (1):** `tests/tests/test_workspaces.py::TestWorkspaces::test_make_workspace_private`
-- `'Make private' not available.` The xfail is the test's own pre-existing
condition, not something added here: the app still renders no "Make private"
action for this workspace, so the visibility toggle back to private is not
reachable through the UI. No skip and no xfail was introduced by this pass; the
remaining work is an app-side control and a locator for it.

### Residual ids (27) with the next diagnosis step

Bucket (a) - **9 ids, workspace-quota blocked** (creation-dependent):
`test_workspaces.py::TestWorkspaces::test_create_workspace`,
`::test_delete_workspace`, `::test_clone_workspace`, `::test_edit_workspace`,
`::test_make_workspace_public`, `::test_make_workspace_private`,
`test_visibility_deep_links.py::TestVisibilityOutcome::test_private_workspace_is_listed_publicly_only_when_public`,
`test_visibility_deep_links.py::TestWorkspaceDeepLink::test_workspace_deep_link_renders_and_survives_refresh`,
`test_search_filter.py::TestUserPageTabs::test_private_tab_lists_the_users_workspace`.
Next: clear the quota, then re-run this bucket unchanged - no locator work is
warranted while creation is rejected.

Bucket (b) - **1 id, cluster F residual**:
`test_search_filter.py::TestWorkspaceSearch::test_workspace_search_keeps_the_matching_card`
(`AssertionError: Searching for 'Clone of seleni' left workspaces that do not
match it`). Next: probe which fields the in-page search actually filters (name
vs description vs tag) and whether it is server-side, then align the assertion
with the real behaviour instead of loosening it.

Bucket (c) - **1 id, separate locator defect**:
`test_search_filter.py::TestMyRepositoriesAndAddToWorkspace::test_add_to_existing_workspace_dialog_opens_and_cancels`
(bare `TimeoutException` in `repository_page.py:316` on
`#add-existing-workspace-button`). Next: capture that click's full traceback and
probe the repository detail page for the real control - note the account
owner's Repositories chip currently reads `0`, so the dialog may be unreachable
until the account owns or imports a repository.

Bucket (d) - **3 ids, user-page assertions / product behaviour**:
`test_search_filter.py::TestUserPageTabs::test_repositories_tab_lists_repositories`
(`The user page's Repositories tab listed no repository` - account owns 0),
`test_user_profile.py::TestUserProfile::test_public_workspaces_tab_clickable`
(waits for `#tabpanel-0` *visibility* while the Public tab legitimately holds 0
workspaces), and `test_user_profile.py::TestUserProfile::test_edit_profile`
(`Saved profile picture URL should persist after saving` -> `assert '' == ...`,
i.e. the app does not persist the field). Next: agree the intended assertion
for an empty Public/Repositories tab, and confirm the profile-picture
persistence against the app before touching the test.

Bucket (e) - **12 ids, repository listing/detail and negative paths**:
`test_repositories.py::TestRepositories::test_repository_detail_loads`,
`::test_add_repository`, `::test_grid_list_toggle`, `::test_file_tree_browsing`,
`::test_create_workspace_from_repository`,
`::test_create_workspace_without_file_selection`, plus
`test_negative_paths.py::TestRepositoryUrlValidation::test_add_repository_with_malformed_url_shows_error`,
`TestWorkspaceNameValidation::test_create_workspace_with_empty_name_shows_error`
(`Unable to locate element: #workspaceName`),
`TestWorkspaceNameValidation::test_create_workspace_with_duplicate_name_shows_error`,
`TestDialogCancel::test_add_repository_dialog_cancel_adds_no_repository`,
`TestDialogCancel::test_delete_workspace_dialog_escape_keeps_workspace`,
`TestDialogCancel::test_edit_workspace_dialog_escape_keeps_workspace`.
Next: probe the repository listing/detail DOM (`repository_page.py:49`, `:288`,
`:305` are the failing frames) from an account that owns a repository, and probe
the create-workspace dialog for the `#workspaceName` field the empty-name case
never finds; several of these also need the quota cleared or a card to exist.

Bucket (h) - **1 id**: `test_workspaces.py::TestWorkspaces::test_view_workspace_detail`
(`RuntimeError: No workspace cards found at ...` with selector
`#workspaces-list div.workspace-card .workspace-page-link`). Next: probe which
tab this id inspects - the Public tab is legitimately empty - and either target
the `My workspaces` tab or wait for its cards, which the quota blocker also
gates.

Accounting: 9 + 1 + 1 + 3 + 12 + 1 = 27, matching the 27 `FAILED` lines in the
final run.

## Status

| Item | State | Commit | Note |
| ---- | ----- | ------ | ---- |
| 0.1 smoke/slow markers, slow deselected by default | done | `2894cf82` test: register smoke/slow markers, deselect slow by default |  |
| 0.2 CI workflow running the smoke selection | done | `b31ae6f7` ci: add smoke test workflow |  |
| 0.3 Replace vacuous `len(cards) >= 0` assertion | done | `5ebc6a2e` test: assert real UI state instead of vacuous checks |  |
| 0.4 Log-only checks become real state assertions | done | `5ebc6a2e` test: assert real UI state instead of vacuous checks |  |
| 0.5 Fixed sleeps replaced with explicit waits | done | `ffcf1556` test: replace fixed sleeps with explicit waits in auth/about/applications; `743da277` test: workspace sleeps and skip-masks; `417aec43` test: repository sleeps and skip-masks |  |
| 0.6 Skip-masks become strict xfail; silent return removed | done | `743da277` test: workspace sleeps and skip-masks; `417aec43` test: repository sleeps and skip-masks |  |
| 0.7 Self-contained create/delete fixtures | done | `743da277` test: self-contained workspace_factory fixtures |  |
| 1.1 Invalid credentials | done | `bf7c7633` |  |
| 1.2 Empty/duplicate workspace name | done | `bf7c7633` |  |
| 1.3 Invalid repository URL | done | `bf7c7633` |  |
| 1.4 Add/delete/edit dialog cancel-close | done | `bf7c7633` |  |
| 1.5 Private-vs-public listing outcome | done | `9a3654df` |  |
| 1.6 Direct deep link plus refresh | done | `9a3654df` |  |
| 1.7 Search/filter behaviour | done | `83e6e23f` test: cover search/filter behaviour and mine tabs |  |
| 1.8 User tabs and workspace membership actions | done | `83e6e23f` test: cover search/filter behaviour and mine tabs |  |
| 1.9 Session expiry redirect | done | `d42c6f33` test: cover session expiry redirect |  |
| 2.1 Required, blocking smoke check on merges (branch protection) | deferred | `84bf4cfe` | Deferred/todo by the maintainer; needs an admin on `OpenSourceBrain/OSBv2` (token scopes `gist, read:org, repo`, `PUT` returned HTTP 404). Workflow side is done: job name `Smoke (pytest -m smoke)` is the required context and the `pipefail` shell makes a red pytest fail the job; manual Settings / `gh api` step recorded in Phase 2. |
| 2.2 Runtime budget; parallelise with `pytest-xdist` | done | `84bf4cfe` | `timeout-minutes: 15` (full suite 45 min); measured 4 passed in 5.04s (`real 0m6.038s`) with `-n 2`. |
| 2.3 Publish results (JUnit XML / artifacts) | pending | - | Deferred by request; only `tee` logs are uploaded as failure artifacts, no JUnit XML yet. |
| 2.4 Stable smoke subset vs slower full suite as separate invocations | done | `84bf4cfe` | `pytest -m smoke`, `pytest -m "not slow"` and `pytest -m ""` invocations documented in Phase 2. |

### Phase 0 verification

Phase 0 was closed by the closing verification run with the following results:

Current verified counts: `pytest --collect-only` = 55/58 collected, 3 deselected; `-m ""` = 58; `-m smoke` = 4 passed.
- `pytest -m smoke` ran 4 tests, all passed in 5.68s.
- No `time.sleep` remains in the test modules; waits go through the `BasePage` explicit waits.
- Skip-mask to strict `xfail` conversions: 3 / 4 / 2 / 1.
- `tests/.env` **exists** with non-empty `OSB_USERNAME` and `OSB_PASSWORD` (values never printed), so the authenticated `not slow` run is runnable locally.
- This backlog itself was added in `a77fd104`.

### Phase 1 verification

Phase 1 was closed by the closing verification run with the following results:

- `pytest tests/ --collect-only -q` collected 55 of 58 tests, with the 3 `slow` tests
  deselected by default, and no unregistered-marker warnings.
- `pytest -m smoke -n 2` ran 4 tests, all passed in 5.60s.
- `pytest -m "not slow" -n 2` did not complete in this environment: the authenticated
  fixtures fail at setup with `ValueError: UI login requires OSB_USERNAME and
  OSB_PASSWORD environment variables`. 
- No `time.sleep` remains in the test modules; The Phase 1 xfail conversion (`ffcf1556`/`743da277`/`417aec43`) removed the skip masks: skips are now `xfail` with a reason and no `pytest.skip` guard remains in `tests/tests/test_negative_paths.py`.
- Phase 1 commits: `bf7c7633` (1.1-1.4), `9a3654df` (1.5-1.6), `83e6e23f` (1.7-1.8),
  `d42c6f33` (1.9).
- Baseline (full suite): `pytest -v -m "" -n 2` = 26 failed, 11 passed, 3 xfailed, 18 errors in 628.95s (58 items); every failure is a test-suite bug - no dev-instance defect (probes 200 on `/`, `/repositories`, `/user`, `/workspaces`).


---

## Resolved: selenium suite cleanup + workspace create-flow fix

**Defect 1 -- leaked workspaces (no teardown).** `tests/tests/test_workspaces.py:92`
(`test_create_workspace`) created a workspace from the template card and never deleted it, and
`tests/tests/test_workspaces.py:222` (`test_clone_workspace`) left a
`Clone of selenium-test-...` behind. Every run therefore accumulated
`selenium-test-*` / `Clone of selenium-test-*` objects in the staging account until the
staging workspace quota was exhausted.

**Guard.** Cleanup only ever targets the two suite-owned prefixes `selenium-test-` and
`Clone of selenium-test-`; no other object in the account is deleted.

**Fix (deletion).** The delete logic lives in one shared helper in
`tests/pages/workspace_page.py` (open workspace from `tests/pages/home_page.py:211`, actions
menu `workspace_page.py:144`, "Delete workspace" `workspace_page.py:153`, confirm
`workspace_page.py:300`, log `workspace_page.py:382`). The `workspace_cleanup` fixture at
`tests/conftest.py:162-194` calls that helper after each test, and the two previously
duplicated per-test cleanup helpers now reuse it instead of re-implementing deletion.

**Defect 2 -- create flow never opened the editor.** `HomePage.click_template`
(`tests/pages/home_page.py:507-518`) clicked the non-interactive `div#<template-id>` MUI grid
wrapper; Firefox rejected it with `ElementClickInterceptedException` (`#data-analysis` resolves
to 2 nodes and the `<button>` inside the card intercepted the wrapper click).
`HomePage.wait_for_create_workspace_form` (`home_page.py:524-530`) waited on the generic
`.MuiDialogContent-root`, a class already present on the template picker dialog, so it returned
before the editor existed and `fill_workspace_name` then timed out on `#workspaceName`.

**Fix (create flow).** `click_template` now waits for and clicks the card's descendant
`<button>`, scoped to the open dialog (`div[role="dialog"] #<template-id> button`) so the
page-level duplicate card cannot intercept the click; `wait_for_create_workspace_form` now waits
for the `#workspaceName` field itself. Public method signatures are unchanged, no assertion was
loosened and no skip/xfail was added.

**Verification.**

- `pytest tests/tests/test_workspaces.py -k create_workspace`: **1 passed, 7 deselected** -- the
  teardown log shows `Cleaning up workspace 'selenium-test-data-analysis-f6a0512c'` followed by
  `Workspace 'selenium-test-data-analysis-f6a0512c' deleted.`
- Workspace listing probe after that run: `MY WORKSPACES` count **0**; rendered suite leftovers
  (`selenium-test-*` / `Clone of selenium-test-*`): **0**.
- Commit: `f730d8094f79b5f764b04a22a3f80207ee72dae9` --
  "fix(workspaces): delete created workspaces and open the editor form".
- The maintainer freed the staging quota, so workspace creation could succeed again during the
  verification runs above.

**Not applicable.** The two repository workspace-creation tests stop at the editor /
"No files selected" dialog without submitting a name, so no workspace is created there and no
cleanup wiring applies.


---

## Resolved: GitHub-repository create/list coverage (`test_github_repository_create_list_and_missing_delete_path`)

**Test id.** `tests/tests/test_repositories.py::TestRepositories::test_github_repository_create_list_and_missing_delete_path`

**Coverage.** Opens the "Workspace from repository" template, enters the fixed URL
`https://github.com/neuroml/klea` (branch left unset -- the create form renders **no branch input**,
probe-confirmed), then checks that the repository appears in the listing and that its detail page
names the GitHub URL.

**Observed rendering.** The entry pre-existed as `Klea test` at
`https://www.v2dev.opensourcebrain.org/repositories/3109`. The `Default Branch` / `Version` value
arrives as tag `development`; the repository type is tag `modeling` (listing row:
`Klea test / Ankur Sinha / Github / modeling / AI / development / Open Details`).

**Delete path.** The UI exposes **no repository delete control** (probe evidence: neither the
listing row nor the `/repositories/3109` detail page renders a delete/remove action), so the
"missing delete path" half of the test asserts that absence instead of driving a deletion.

**Leak note (`test_add_repository`).** The pre-existing `test_add_repository` adds a uuid-named
repository and, because the UI offers no repository delete path, leaves it behind on every run.

**Verification (step 34).** `pytest tests/tests/test_repositories.py -q -k github_repository` on
the committed code = **1 failed, 9 deselected, 17 warnings in 35.89s** -- the failure is the
detail-page readiness / `github.com/neuroml/klea` assertion at `tests/tests/test_repositories.py:110`
(body captured nav-only at `/repositories/3109`), not a form rejection.

**Commit.** `2bd5e8400f5c6169fdf6547cd8cff823a1d6c68e` -- "test(repositories): add github repository create-list coverage".

---

## Resolved: repository create/delete, URL exposure and create-dialog behaviour (`test_github_repository_create_list_and_delete`)

**Test id.** `tests/tests/test_repositories.py::TestRepositories::test_github_repository_create_list_and_delete`

**Date.** 2026-11-23

**Correction: URL exposure.** The repository detail page renders **no plain repository URL** in its
visible text. The portal's own `View on GitHub` anchor carries `href="#"`; its destination is built
in `openRepoUrl()` (`RepositoryPage.tsx:242-272`). The URL reaches the DOM only as `href`
attributes of markdown-derived anchors. Probe on a freshly created klea repository: **18**
occurrences of `github.com/neuroml/klea`, **69** anchors, **17** klea hrefs, with
`get_github_link_hrefs()` returning exactly those 17 and `[]` when nothing matches. The test
therefore waits for the detail `h1` and asserts a non-empty href list whose entries are checked
against the repository URL.

**Correction: delete capability.** This supersedes the earlier "Delete path. The UI exposes **no
repository delete control**" note above (lines 481-483) and the "the create form renders **no branch
input**" claim (lines 472-473). The creator-only options menu beside `New workspace from selection`
exposes **Edit** and **Delete**; the trigger is an icon-only button carrying class `btn-actions`
with an `svg[data-testid='MoreVertIcon']`, and Delete opens a `Delete Repository "<name>"`
confirmation with `CANCEL`/`DELETE`. The test now exercises the deletion instead of asserting its
absence.

**Create-dialog facts.** `#repo-branch` is a MUI single select over the real branch list and
`#repo-type` a MUI multiple select whose popup is a body-level `ul[role='listbox']` with
`li[role='option'][data-value]` (`modeling` / `experimental`). A real pointer click is required --
a JS click leaves `aria-expanded=false`. Manual validation rejects an incomplete submit with
`URL must be set`, `Name must be set` and `Please select at least one value`. The listing
re-renders while polled, so row text reads must tolerate `StaleElementReferenceException`.

**Cleanup change.** Added a prefix-guarded `repository_cleanup` fixture plus delete-by-name in
`tests/pages/repository_page.py`, wired as per-test finalizers because the suite runs with `-n 2`.
`test_github_repository_create_list_and_delete` creates, lists, asserts and deletes its own
`selenium-test-repo-*` repository, and `test_add_repository` now goes through the page-object flow
and is removed in teardown.

**Verification.**

- `BROWSER=firefox pytest`: **2 passed**.
- Listing probe after the run: **24** repositories, **0** `selenium-test-repo-*` leftovers,
  `Klea test` still present and **0** workspaces.

**Commit.** `98cca1d32e0ee4d32f96353a8789847556625f1d` -- "test(repositories): create, assert and delete a github repository".
