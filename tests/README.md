# OSBv2 Selenium Test Suite

End-to-end browser tests for the [Open Source Brain v2](https://www.v2dev.opensourcebrain.org/) web portal, built with **Python**, **Selenium 4**, **pytest**, and **Chrome**.

These tests port and expand upon the existing Puppeteer e2e suite in `applications/osb-portal/test/e2e/`. The architecture follows the Page Object Model pattern for readability and maintainability.

---

## Quick Start

Run every command below from inside the `tests/` suite directory — that is the
directory pytest treats as its root (`pytest.ini` sets `testpaths = tests`), and
it is the `working-directory` used in CI. From the repository root, prefix each
command with `cd tests &&`.

```bash
# 1. Create and activate a virtual environment
uv venv .venv --python 3.12
source .venv/bin/activate

# 2. Install test dependencies
uv pip install -r requirements.txt

# 3. Set credentials
cp .env.example .env
# Edit .env with your Keycloak username (OSB_USERNAME) and password (OSB_PASSWORD).

# 4. Run a single smoke test (no auth needed)
pytest tests/test_auth.py::TestAuth::test_home_page_loads

# 5. Run all smoke tests
pytest -m smoke -n 2

# 6. Run everything, including slow application-open tests
#    (an empty -m overrides the pytest.ini default of -m "not slow")
pytest -m "" -n 2
```

---

## Configuration

All settings come from environment variables. Create a `tests/.env` file for local development (this file is gitignored).

| Variable | Default | Description |
|---|---|---|
| `APP_URL` | `https://www.v2dev.opensourcebrain.org/` | Instance under test. Must include the trailing slash. |
| `OSB_USERNAME` | (empty) | Keycloak username for UI login. |
| `OSB_PASSWORD` | (empty) | Keycloak password for UI login. |
| `AUTH_METHOD` | `ui` | `ui` to drive the login form, `cookie` to bypass it. |
| `KC_ACCESS_TOKEN` | (empty) | Pre-obtained JWT token for `AUTH_METHOD=cookie`. |
| `BROWSER` | `chrome` | Browser to drive (`chrome`/`chromium`); defaults to `chrome`, matching CI. |
| `PUPPETEER_DISPLAY` | (unset) | Legacy name kept from the Puppeteer suite: set to any value to show the browser window (not headless). |
| `CAPTURE_SCREENSHOTS` | `0` | Set to `1` to save screenshots of failures under `tests/screenshots/`. |

Parallelism is provided by `pytest-xdist`: pass `-n 2` on the command line
(`PARALLEL_WORKERS` is **not** read by pytest — an earlier draft listed it, but
it is not wired into `pytest.ini` or `conftest.py`).

### Pytest configuration

`pytest.ini` sets `testpaths = tests`, `addopts = -ra --strict-markers -m "not slow"`,
and declares the `smoke` and `slow` markers. Because `--strict-markers` is on,
using an undeclared marker is an error, so register any new marker in `pytest.ini`
before relying on it.

---

## Directory Layout

```
tests/
├── README.md                     # This file
├── BACKLOG.md                    # Outstanding work / known gaps for the suite
├── requirements.txt              # Python dependencies
├── pytest.ini                    # pytest config: testpaths, addopts, markers
├── .env.example                  # Template for credentials (copy to .env)
├── .gitignore                   # Ignores .env, caches, screenshots
├── config.py                     # Configuration loader (env vars → Python)
├── css_selectors.py              # CSS selectors (ported from Puppeteer suite + new ones)
├── conftest.py                   # Pytest fixtures: driver, base_url, authenticated_user
├── pages/                        # Page Object Model
│   ├── base_page.py              # BasePage: WebDriverWait, click, type, iframe helpers
│   ├── auth_page.py              # Keycloak login form
│   ├── home_page.py              # Workspaces listing, sidebar, create-workspace dialog
│   ├── workspace_page.py         # Workspace detail, open-with, actions menu
│   ├── workspace_open_page.py    # Workspace-open page (application iframe)
│   ├── repository_page.py        # RepositoriesPage + RepositoryPage (listing & detail)
│   ├── dialog_page.py            # Generic modal/dialog helpers (about dialog, etc.)
│   └── user_page.py              # User profile, tabs, groups
├── helpers/                      # Utility modules
│   ├── auth.py                   # login(), logout(), ensure_logged_in()
│   └── wait_conditions.py        # Re-exports Selenium EC for convenience
└── tests/                        # Test cases (one file per feature area)
    ├── test_auth.py              # Home page, login, logout, round-trip
    ├── test_workspaces.py        # Create, view, delete workspaces
    ├── test_applications.py      # Open workspace with NetPyNE/NWB/JupyterLab (slow)
    ├── test_repositories.py      # Repository listing, detail, navigation
    ├── test_user_profile.py      # Profile page, tabs, edit button
    ├── test_search_filter.py     # Search fields, filter popover
    ├── test_about_dialog.py      # About dialog open/close
    ├── test_negative_paths.py    # Error/empty-state handling
    └── test_visibility_deep_links.py  # Public/private visibility & deep links
```

The GitHub Actions workflow is at the **repository root**, not in this tree:
`.github/workflows/tests.yml` (it runs with `working-directory: tests` — see
[Continuous Integration](#continuous-integration)).

---

## Test Selection

Commands run from inside `tests/`.

```bash
# Run all fast tests (pytest.ini already applies -m "not slow"), 2 parallel workers
pytest -n 2

# Run everything, including slow application-open tests
pytest -m "" -n 2

# Run only the slow application-open tests
pytest -m slow -n 2

# Run a specific file
pytest tests/test_auth.py

# Run a specific test class
pytest tests/test_auth.py::TestAuth

# Run a specific test function
pytest tests/test_auth.py::TestAuth::test_login

# Run smoke-only tests (fast, header-level checks)
pytest -m smoke

# Skip slow tests explicitly (same as the pytest.ini default)
pytest -m "not slow"

# Extra verbose output
pytest -v -s

# See the browser while it runs (PUPPETEER_DISPLAY is a legacy name)
PUPPETEER_DISPLAY=1 pytest tests/test_auth.py
```

---

## Continuous Integration

The workflow lives at the **repository root** in `.github/workflows/tests.yml`
and runs with `working-directory: tests`, so every command in it is relative to
this directory. There are two jobs:

| Job | Command | When | Budget |
|---|---|---|---|
| `Smoke (pytest -m smoke)` | `pytest -m smoke -n 2 -v` | every push and pull request | 15 min |
| `Full suite (pytest -m "not slow")` | `pytest -m "not slow" -n 2 -v` | `workflow_dispatch` or the nightly `0 3 * * *` schedule only | 45 min |

Notes:

- Both jobs run under `bash --noprofile --norc -eo pipefail`. The `pipefail` is
  required: without it the `pytest | tee` pipeline would return `tee`'s status
  and a failing suite would still exit 0, so it could not block a merge.
- Each job collects first (`pytest --collect-only -q`) and uploads the pytest
  logs as artifacts when it fails.
- CI pins Python 3.11 (the local Quick Start above uses 3.12) and defaults
  `APP_URL=https://v2dev.opensourcebrain.org/` and `BROWSER=chrome`; credentials
  come from the `OSB_USERNAME` / `OSB_PASSWORD` secrets.
- Branch protection on `master` requiring the `Smoke (pytest -m smoke)` status
  check is still **todo / deferred**. The job name above is that literal status
  context, so renaming the job would invalidate the protection rule.

---

## Authentication Modes

### UI Login (`AUTH_METHOD=ui`, default)

The test clicks "Sign in" on the portal header, fills the Keycloak `#username` and `#password` fields, and submits. This is the most realistic option.

```bash
OSB_USERNAME=myuser OSB_PASSWORD=mypass AUTH_METHOD=ui pytest
```

### Cookie Login (`AUTH_METHOD=cookie`)

Bypasses the login form entirely. Faster for iterative development, but requires a valid JWT token. Obtain one from Keycloak or your browser's DevTools (Application → Cookies → `kc-access`).

```bash
KC_ACCESS_TOKEN=eyJhbGci... AUTH_METHOD=cookie pytest
```

---

## Page Object Model

Every page in the portal has a corresponding page object class. They all inherit from `BasePage`, which provides:

| Method | What it does |
|---|---|
| `wait_for(by, value)` | Wait for element to be present in the DOM |
| `wait_for_visible(by, value)` | Wait for element to be visible |
| `wait_for_clickable(by, value)` | Wait for element to be clickable |
| `click(by, value)` | Wait for clickable, then click |
| `type_text(by, value, text)` | Wait for element, optionally clear, then type |
| `switch_to_app_frame()` | Enter the `#workspace-frame` iframe |
| `switch_to_main()` | Return from iframe to main page context |

### Example: Adding a new test

```python
import pytest
from pages.home_page import HomePage

def test_my_new_feature(self, driver, base_url, authenticated_user):
    """Descriptive docstring that explains the flow in steps."""
    # Navigate to home
    driver.get(base_url)
    home = HomePage(driver)
    home.wait_for_workspaces_list()

    # Interact with the page through the page object
    home.click_featured_tab()
    cards = home.get_workspace_cards()
    assert len(cards) >= 1, "Expected at least one workspace card"

    # Page object methods document themselves
    # Use selectors.py constants instead of hardcoded strings
    from css_selectors import WORKSPACES
    assert home.find("css selector", WORKSPACES) is not None
```

---

## Pre-existing Test Data

The test suite assumes certain data already exists on the staging instance:

- **Smoke Test Workspace**: A workspace with `aria-label="Smoke Test Workspace"` on the "Featured" tab, used by the application-open tests.
- **Test user account**: A Keycloak user with at least one workspace. The existing Puppeteer suite uses `simao-osb`.

If these don't exist, the tests may skip or fail. Ask a team member for credentials to the staging test account.

---

## Troubleshooting

### Tests fail with `TimeoutException` on element waits

- Make sure `APP_URL` is correct and the instance is reachable.
- Check that your test user has the expected workspaces/repositories.
- The staging instance may be restarting or under load — retry.
- Increase the timeout value in `config.py` if needed.

### `webdriver-manager` can't find Chrome

Install Chrome or Chromium on your system. If you're running in CI (GitHub Actions, etc.), use the `setup-chrome` action or equivalent.

### "No workspace cards found"

The home page loads differently for authenticated vs. anonymous users. Make sure the `authenticated_user` fixture runs if your test needs private workspaces.

### Application-open tests timeout (10+ minutes)

JupyterHub server spawning is slow. This is expected. Check that the user has no stale servers running by visiting the JupyterHub control panel (`/hub/home`) before running tests.

### Stale servers blocking new sessions

If the user has the maximum number of notebook servers already running, the application-open tests will fail. Visit the JupyterHub hub page and stop/delete old servers manually.

---

## Writing New Tests

1. **Add selectors** to `css_selectors.py` (the one selectors module in this
   suite — do not to add a second `selectors.py`) rather than hardcoding CSS
   strings in test files.
2. **Use page objects** — add new methods to existing page classes, or create new page classes under `pages/`.
3. **Document flows** — every test function should have a docstring listing its step-by-step flow. Comment non-obvious Selenium interactions.
4. **Mark slow tests** with `@pytest.mark.slow` so they can be filtered out for fast smoke runs.
5. **Be tolerant of missing data** — use `pytest.skip()` rather than
   hard-failing when optional data (the pre-existing staging workspace, a
   populated repository list, …) isn't present. For flows that are *known* to be
   broken by an upstream defect, prefer `@pytest.mark.xfail` (or
   `pytest.xfail()`) so the test keeps running and the failure stays visible in
   the report instead of silently disappearing as a skip.
6. **Use unique names** for test-created workspaces (e.g. `selenium-test-{uuid}`) so parallel workers don't collide.
7. **Clean up** — test workspace creation tests should also delete created workspaces.
