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
- **Phases 2-5 are directional summaries**: they list the decisions and workstreams, not
  step-by-step tasks. They get expanded when their phase starts.
- Progress lives in the single [Status](#status) table at the bottom. It is updated only in
  the dedicated backlog commits (phase completion) and in the closing verification run.
- Commit column format: short hash + conventional-commit subject, e.g.
  `abc1234 test: assert real UI state instead of vacuous checks`.

## Phase 0 — Honest, runnable baseline

Goal: the suite can be collected and run by CI, and no test passes for the wrong reason
(vacuous assertions, log-only checks, skip-masks, or fixed sleeps that hide flakiness).

- [x] **0.1 Register `smoke` / `slow` markers, deselect `slow` by default.** — done in `2894cf82`
  Add a suite-root `pytest.ini` with `markers = smoke: ...` and `slow: ...`, and
  `addopts = -m "not slow"` so a bare `pytest` runs the fast set. Verify with
  `pytest --collect-only -q` that collection still succeeds and marker warnings are gone.

- [x] **0.2 Add a CI workflow that runs the smoke selection.** — done in `b31ae6f7`
  Create `.github/workflows/tests.yml` at the git root with
  `defaults.run.working-directory: tests`, installing `requirements.txt` and running
  `pytest -m smoke`. Verify the workflow YAML parses (`yamllint` or a `python -c` YAML
  load) and that the command matches a local `pytest -m smoke --collect-only` run.

- [x] **0.3 Replace the vacuous `len(cards) >= 0` assertion.** — done in `5ebc6a2e`
  In `tests/test_workspaces.py`, assert a real property (expected card count from seeded
  data, or at least card identity/content) instead of a tautology. Verify by making the
  assertion fail intentionally once, then reverting.

- [x] **0.4 Convert log-only checks into real state assertions.** — done in `5ebc6a2e`
  Grid/list view toggle, file-tree, make-public/make-private and edit-profile tests
  currently log or print instead of asserting. Replace each with assertions on visible
  DOM state (class/style/`aria-*`, item presence, persisted value after reload).

- [x] **0.5 Replace fixed sleeps with explicit waits.** — done in `ffcf1556`, `743da277`, `417aec43`
  Swap `time.sleep(...)` in the test modules for `WebDriverWait` / existing
  `helpers/wait_conditions.py` or a `BasePage` wait method. Verify a full smoke run has no
  `time.sleep` left in the changed modules and no new flakiness.

- [x] **0.6 Convert skip-masks to strict `xfail` and remove the silent return.** — done in `743da277`, `417aec43`
  Tests currently skipped (or returning early) because of app limitations should be
  `@pytest.mark.xfail(strict=True, reason=...)`, which fails when the app is fixed. Delete
  the silent early `return` in `test_delete_workspace` so the test always asserts.

- [x] **0.7 Add self-contained create/delete data fixtures.** — done in `743da277`
  Add fixtures in `conftest.py` that create the workspace/repository they need and delete
  it in teardown, so tests no longer depend on pre-existing account state. Verify by
  running the affected tests twice in a row and on a clean account.

## Phase 1 — Cheap coverage gaps

Goal: cover the obvious paths a reviewer would immediately ask about, using the honest
assertions and fixtures from Phase 0. Each item lists the case and the expected outcome.

- [ ] **1.1 Invalid credentials.** Login with a wrong password and an unknown user;
  expect an error message and no authenticated navigation (still on the login page).

- [ ] **1.2 Empty and duplicate workspace name.** Submit the create form with a blank name
  and with a name that already exists; expect client/server validation, no new card.

- [ ] **1.3 Invalid repository URL.** Add a repository with a malformed URL; expect a
  validation error and no new repository entry.

- [ ] **1.4 Add / delete / edit dialog cancel-close.** Open each dialog and cancel (and
  press Escape); expect the dialog closed and data unchanged.

- [ ] **1.5 Private-vs-public listing outcome.** Toggle visibility and assert the item's
  listing outcome as the owning user and as an anonymous/other context where possible.

- [ ] **1.6 Direct deep link plus refresh.** Navigate straight to a workspace/repository
  URL and reload; expect the page to render the correct entity, not a 404 or empty shell.

- [ ] **1.7 Search / filter behaviour.** Search for an existing and a non-existent term;
  expect the result set to narrow to matches and to become empty respectively.

- [ ] **1.8 User private/repositories tabs and workspace actions.** Exercise the user page
  `Private` / `Repositories` tabs plus `My repositories` and add-to-existing-workspace;
  expect the correct lists and membership after the action.

- [ ] **1.9 Session expiry.** With an expired/invalidated session, hit a protected route;
  expect a redirect to login rather than an error page or a stale authenticated view.

## Phase 2 — Merge as smoke gate

- [ ] Make `pytest -m smoke` a required, blocking check on merges (branch protection).
- [ ] Keep runtime within an agreed budget; parallelise with `pytest-xdist` if needed.
- [ ] Publish results (JUnit XML / artifacts) and make failures triageable from CI alone.
- [ ] Define the stable smoke subset and the slower full suite as separate invocations.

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
| 1.1 Invalid credentials | todo |  |  |
| 1.2 Empty/duplicate workspace name | todo |  |  |
| 1.3 Invalid repository URL | todo |  |  |
| 1.4 Add/delete/edit dialog cancel-close | todo |  |  |
| 1.5 Private-vs-public listing outcome | todo |  |  |
| 1.6 Direct deep link plus refresh | todo |  |  |
| 1.7 Search/filter behaviour | todo |  |  |
| 1.8 User tabs and workspace membership actions | todo |  |  |
| 1.9 Session expiry redirect | todo |  |  |

### Phase 0 verification

Phase 0 was closed by the closing verification run with the following results:

- `pytest --collect-only -q` collected 32 of 35 tests, with 3 `slow` tests deselected by
  default, and no unregistered-marker warnings.
- `pytest -m smoke` ran 4 tests, all passed in 5.68s.
- No `time.sleep` or `pytest.skip` remains in the test modules.
- Skip-mask to strict `xfail` conversions: 3 / 4 / 2 / 1.
- There is no `.env` at the suite root, so the smoke run used the `config.py` defaults
  without Keycloak credentials.
- This backlog itself was added in `a77fd104`.
