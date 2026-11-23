# coding: utf-8
"""
CSS selectors for the OSBv2 portal.

Ported from ``applications/osb-portal/test/e2e/selectors.ts`` and extended
with additional selectors found by inspecting the React component tree.

Prefer element ``id`` attributes over CSS class names wherever possible;
MUI generates unstable class names at build time.
"""


# ============================================================================
# Home / Workspaces listing page
# ============================================================================

# Outer container of the workspaces list view.
WORKSPACES = "#workspaces-list"

# Tabs on the workspaces page.
PUBLIC_WORKSPACES_TAB = "#public-tab"
PUBLIC_WORKSPACES_TAB_SELECTED = '#public-tab[aria-selected="true"]'
FEATURED_WORKSPACES_TAB = "#featured-tab"
ALL_YOUR_WORKSPACES_TAB = "#your-all-workspaces-tab"
ALL_YOUR_WORKSPACES_TAB_SELECTED = '#your-all-workspaces-tab[aria-selected="true"]'

# Individual workspace card link – anchors on the listing page.
WORKSPACE_PAGE_LINK = ".workspace-page-link"

# Workspace card container (a div; the workspace name lives on the
# title anchor, `WORKSPACE_PAGE_LINK`, inside it).
WORKSPACE_CARD = "div.workspace-card"


# ============================================================================
# Workspace detail page
# ============================================================================

# Outer container div for the workspace detail view.
WORKSPACE_DETAILS = "#workspace-details"

# Sections of the workspace detail page.
WORKSPACE_DETAIL_CONTAINER = "#workspace-detail-container"
WORKSPACE_DETAIL_TOP = "#workspace-detail-top"
WORKSPACE_DETAIL_SIDEBAR = "#workspace-detail-sidebar"
WORKSPACE_DETAIL_CONTENT = "#workspace-detail-content"

# Workspace name heading (h1.workspace-name).
WORKSPACE_NAME_HEADING = ".workspace-name"

# Three-dot actions menu trigger.
WORKSPACE_OPTIONS_BTN = ".btn-actions"

# The actions dropdown menu itself.
WORKSPACE_OPTIONS_LIST = 'ul[class*="MuiMenu-list"]'

# Open-with split button (the left/main part).
SELECT_APPLICATION = ".split-button-control"

# Opens the application (the main button, not the dropdown arrow).
OPEN_WITH_APPLICATION = ".open-workspace"

# Application selection dropdown menu.
SPLIT_BUTTON_MENU = "#split-button-menu"

# Delete action in the actions menu.
DELETE_WORKSPACE = ".delete-workspace"

# Clone workspace action in the actions menu.
CLONE_WORKSPACE = ".clone-workspace"

# Edit workspace action in the actions menu.
EDIT_WORKSPACE = ".edit-workspace"

# Make-public / make-private actions.
MAKE_PUBLIC_WORKSPACE = ".make-public-workspace"
MAKE_PRIVATE_WORKSPACE = ".make-private-workspace"


# ============================================================================
# Workspace open page (application iframe)
# ============================================================================

# The iframe that hosts the Jupyter-based application.
APPLICATION_FRAME = "#workspace-frame"

# NetPyNE application — once loaded inside the iframe.
NETPYNE_MAIN_CONTAINER = "#mainContainer"
NETPYNE_CELL_BUTTON = "#selectCellButton"

# NWB Explorer — once loaded inside the iframe.
NWB_APP = "#main-container-inner"

# JupyterLab — once loaded inside the iframe.
JUPYTER_CONTENT = "#jp-main-dock-panel"


# ============================================================================
# Workspace creation form (WorkspaceEditor dialog)
# ============================================================================

# Text field for the workspace name.
WORKSPACE_NAME = "#workspaceName"

# The dialog box that contains the workspace creation form.
WORKSPACE_CREATION_BOX = ".MuiDialogContent-root"

# Workspace description textarea.
WORKSPACE_DESCRIPTION = 'textarea[class*="section-container input"]'

# Tags input inside the workspace editor.
WORKSPACE_TAGS = (
    'input[class*="MuiInputBase-input"]'
    '[class*="MuiFilledInput-input"]'
    '[class*="MuiAutocomplete-input"]'
)

# Submit / "Create A New Workspace" button.
CREATE_NEW_WORKSPACE = "#create-a-new-workspace-button"


# ============================================================================
# Workspace templates (NewWorkspaceToolBox)
# ============================================================================

# Each template card in the "Create new workspace" dialog.
TEMPLATE_COMPUTATIONAL_MODELING = "#computational-modeling"
TEMPLATE_DATA_ANALYSIS = "#data-analysis"
TEMPLATE_INTERACTIVE_DEVELOPMENT = "#interactive-development"
TEMPLATE_WORKSPACE_FROM_REPOSITORY = "#workspace-from-repository"


# ============================================================================
# Sidebar / MainDrawer
# ============================================================================

# "Create new" button in the left sidebar.
CREATE_NEW_WORKSPACE_REPOSITORY = "#create-new-workspace-repository"

# Dropdown menu that appears after clicking "Create new".
CREATE_NEW_MENU = "#create-new-workspace-repository-menu"

# Menuitems of that dropdown.  Matched by visible text via XPath so the click
# targets a single, re-located node instead of a stale snapshot of every
# document-wide ``li[role="menuitem"]``.
CREATE_NEW_MENU_ITEM_WORKSPACE = (
    '//li[@role="menuitem"][contains(normalize-space(.), "Workspace")]'
)
CREATE_NEW_MENU_ITEM_REPOSITORY = (
    '//li[@role="menuitem"][contains(normalize-space(.), "Repository")]'
)


# ============================================================================
# Repository pages
# ============================================================================

# Outer container for the repository listing.
REPOSITORIES_LIST = "#repositories-list"

# Link to a repository detail page (XPath; href contains the repository id).
REPOSITORY_DETAIL_LINK_XPATH = '//a[contains(@href, "/repositories/")]'

# "Add selection to existing workspace" button on repository detail.
ADD_EXISTING_WORKSPACE_BTN = "#add-existing-workspace-button"

# "New workspace from selection" button on repository detail.
CREATE_NEW_WORKSPACE_BTN = "#create-new-workspace-button"


# ============================================================================
# Header / AppBar
# ============================================================================

# Sign-in button (visible when logged out).
SIGN_IN = "button.sign-in"

# User menu button (visible when logged in – shows username).
USER_MENU_BTN = ".user-menu-btn"

# The user menu dropdown list.
USER_MENU = ".user-menu"

# "My account" menu item.
MY_ACCOUNT_MENU_ITEM = ".my-account-menu-item"

# "Logout" menu item.
LOGOUT_MENU_ITEM = ".logout-menu-item"

# OSB logo / home link.
OSB_LOGO = (
    'a[class*="MuiTypography-root"]'
    '[class*="MuiLink-root"]'
    '[class*="MuiLink-underlineAlways"]'
)


# ============================================================================
# Keycloak login form
# ============================================================================

# Username field.
USERNAME_FIELD = "#username"

# Password field.
PASSWORD_FIELD = "#password"

# Submit / "Sign In" button on the Keycloak login page.
LOGIN_BUTTON = "#kc-login"

# Sign-in button on the portal header.  This is the same control as
# :data:`SIGN_IN` above, so it aliases it instead of duplicating the literal.
LOGIN_BTN = SIGN_IN


# ============================================================================
# Smoke-test workspace (used by pre-existing Puppeteer suite)
# ============================================================================

SMOKE_TEST_WORKSPACE = 'a[aria-label="Smoke Test Workspace"]'


# ============================================================================
# User profile page
# ============================================================================

# Profile info sidebar on the user page.
PROFILE_INFO = "#profile-info"

# User name heading on profile.
PROFILE_NAME = ".name"

# Profile picture URL field on the profile edit form.
PROFILE_PICTURE_URL = "#profilePictureURL"

# "Edit My Profile" button. Use with XPath: //button[contains(., "Edit My Profile")]
EDIT_PROFILE_BTN = '//button[contains(., "Edit My Profile")]'

# Group chips.
GROUP_CHIP = ".first-chip"

# Tab panels on user page.
TAB_PANEL_0 = "#tabpanel-0"      # Public Workspaces
TAB_PANEL_1 = "#tabpanel-1"      # Private Workspaces
TAB_PANEL_2 = "#tabpanel-2"      # Repositories

# Tab buttons.
TAB_0 = "#tab-0"
TAB_1 = "#tab-1"
TAB_2 = "#tab-2"


# ============================================================================
# Search / filter widget
# ============================================================================

# Search text field (id reused across pages).
SEARCH_FIELD = "#standard-start-adornment"

# Filter popover.
FILTER_POPOVER = "#popover"


# ============================================================================
# Shared / generic
# ============================================================================

# MUI dialog root.
DIALOG = 'div[role="dialog"]'

# MUI dialog title.
DIALOG_TITLE = "h2.MuiDialogTitle-root"

# Cancel button (XPath for generality).
CANCEL_BTN = '//button[contains(., "Cancel")]'

# ---------------------------------------------------------------------------
# Negative-path and dialog helpers (backlog Phase 1)
# ---------------------------------------------------------------------------

# Authentication error surfaces: Keycloak renders its feedback as
# ``#input-error`` (older themes use ``.alert-error`` / ``.kc-feedback-text``).
AUTH_ERROR = "#input-error, .alert-error, .kc-feedback-text"

# Generic form validation surface used inside MUI dialogs: an explicit alert,
# error-state helper text, or an error-state field.
FORM_ERROR = '[role="alert"], .MuiFormHelperText-root.Mui-error, .Mui-error'

# Add-repository dialog URL field.
REPOSITORY_URL_FIELD = "#repositoryURL, #repositoryUrl"

# Primary (submit) button of a modal dialog.
DIALOG_SUBMIT_BTN = '//div[@role="dialog"]//button[@type="submit"]'

# Buttons that open the dialogs exercised by the negative-path tests.
# EDIT_PROFILE_BTN is deliberately not redefined here: the generic
#
#   EDIT_PROFILE_BTN = '//button[contains(., "Edit")]'
#
# used to shadow the specific value declared above it, so the profile flow
# resolved a generic "Edit" button instead of the "Edit My Profile" one.
ADD_REPOSITORY_BTN = '//button[contains(., "Add repository")]'
EDIT_WORKSPACE_BTN = '//button[contains(., "Edit")]'
DELETE_WORKSPACE_BTN = '//button[contains(., "Delete")]'

# Header user menu and its account entry.  Clicking the header control opens
# a ``ul.MuiList-root.user-menu`` whose entries are "My account", "Account
# help" and "Logout"; no entry contains the word "Profile", so the old value
# below never resolved.
#
# Old value (WRONG - matched 0 nodes):
#   USER_PROFILE_MENU_ITEM = '//li[contains(., "Profile")]'
USER_MENU_BTN = ".user-menu-btn"
USER_MENU_LIST = "ul.user-menu"
USER_PROFILE_MENU_ITEM = '//ul[contains(@class, "user-menu")]//li[contains(., "My account")]'

# Profile-page readiness marker (sidebar rendered on ``/user/<name>``).
PROFILE_INFO = "#profile-info"

# A repository entry row in the repositories listing table.  The rendered
# title anchors carry no ``href`` attribute (client-side routing), so the row
# element inside the list container is the only stable entry handle.
REPOSITORY_LINK = '#repositories-list tbody tr'

# Delete confirmation button.
DELETE_CONFIRM_BTN = '//button[contains(., "DELETE")]'

# The workspaces filter popover is a MUI "Tags" autocomplete, not a
# checkbox / chip list: the opened ``#popover`` contains a ``<p>Tags</p>``
# heading plus a single ``div.MuiAutocomplete-root`` and has *zero*
# checkbox, option, ``li`` or ``.MuiChip-root`` descendants, so the old
# option selector below could never match anything.
#
# Old value (WRONG - matched 0 nodes):
#   FILTER_OPTION = (
#       '#popover [role="checkbox"], #popover [role="option"], '
#       '#popover input[type="checkbox"], #popover li, #popover .MuiChip-root'
#   )
FILTER_TAGS_HEADING = "#popover p"
FILTER_TAGS_AUTOCOMPLETE = "#popover .MuiAutocomplete-root"
FILTER_TAGS_INPUT = "#popover .MuiAutocomplete-root input"

# Selectable tag options.  MUI mounts the option list in a popper that is a
# sibling of ``#popover``, so both scopes are listed.
FILTER_OPTION = (
    '.MuiAutocomplete-popper li[role="option"], '
    '.MuiAutocomplete-option, '
    '.MuiAutocomplete-popper [role="option"]'
)


# ============================================================================
# Add-repository dialog (RepositoryEditor) and its entry points
# ============================================================================

# "Create new" sidebar button and its "Repository" menu entry.  Both are
# matched by their visible text so the clicks do not depend on generated ids.
CREATE_NEW_BTN = '//button[normalize-space(.)="Create new"]'
CREATE_NEW_REPOSITORY_MENU_ITEM = '//li[normalize-space(.)="Repository"]'

# Source selector (e.g. GitHub) in the add-repository dialog.  The MUI wrapper
# is a ``<div>``, so the element carrying ``role="combobox"`` is the clickable
# node.
REPOSITORY_SOURCE_COMBOBOX = 'div.repository-source-input-element [role="combobox"]'

# Repository URL field: the wrapper is a ``<div>``, this targets the real
# ``<input>`` inside it.
REPOSITORY_URL_INPUT = 'input[placeholder="Repository URL"]'

# Repository name and type fields.
REPOSITORY_NAME_INPUT = "#repo-name"
REPOSITORY_TYPE_INPUT = "#repo-type"

# Repository tags input.
REPOSITORY_TAGS_INPUT = "#repository-tags-input-element"

# "Edit" button of the repository edit flow.
REPOSITORY_EDIT_BTN = '//button[normalize-space(.)="Edit"]'

# Deliberately not redefined here - reuse the existing constants instead:
#   REPOSITORY_DIALOG        -> DIALOG ('div[role="dialog"]')
#   REPOSITORY_DIALOG_CANCEL -> CANCEL_BTN
#   REPOSITORY_LINK          -> '#repositories-list tbody tr'


# ============================================================================
# Repository detail page: readiness, GitHub link, options menu and delete
# ============================================================================

# Readiness marker for the repository detail page.  The name heading only
# paints once the async metadata / README fetch has landed, so waiting for
# ``#create-new-workspace-button`` alone leaves the body navigation-only.
REPOSITORY_DETAIL_HEADING = "h1"

# Anchors whose ``href`` points into the klea GitHub repository.  The URL does
# not appear in the page's visible text (the source shows only a "GitHub" chip
# and a "View on GitHub" link whose ``href`` is ``#``); it survives only inside
# the markdown-derived anchor ``href`` attributes, so match the attribute with a
# lower-cased comparison instead of reading element text.
REPOSITORY_GITHUB_LINK_XPATH = (
    '//a[contains(translate(@href, '
    '"ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz"), '
    '"github.com/neuroml/klea")]'
)

# Options-menu trigger on the repository detail page: an icon-only ``MoreVert``
# button.  It carries no id and no aria-label, so it is matched through the
# ``MoreVertIcon`` svg it renders; the previous anchor to
# ``#create-new-workspace-button``'s ``MuiStack-root`` matched nothing on the
# rendered detail page.
REPOSITORY_OPTIONS_BTN_XPATH = (
    "//button[.//*[@data-testid='MoreVertIcon']]"
)

# "Delete" entry inside the opened options menu.
REPOSITORY_DELETE_MENU_ITEM_XPATH = (
    '//li[@role="menuitem"][normalize-space(.)="Delete"]'
)

# "DELETE" confirmation button of the delete-repository dialog, reached through
# the already-declared generic DELETE_CONFIRM_BTN (same button, same text).
REPOSITORY_DELETE_CONFIRM_BTN = DELETE_CONFIRM_BTN

# MUI selects (the branch input #repo-branch and the type select #repo-type) must
# be driven by clicking the option element: probe evidence showed send_keys+ENTER
# selects nothing and leaves the menu open, intercepting later clicks.
REPOSITORY_BRANCH_INPUT = "#repo-branch"
REPOSITORY_SELECT_OPTION = 'li[role="option"]'
