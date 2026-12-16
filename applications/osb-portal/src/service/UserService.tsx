import workspaceService from "./WorkspaceService";
import repositoryService from "./RepositoryService";
import groupsService from "./GroupsService"
import { UserInfo } from "../types/user";
import { Workspace } from "../types/workspace";
import { OSBRepository } from "../apiclient/workspaces";
import { Configuration, User } from "../apiclient/accounts";
import * as accountsApi from "../apiclient/accounts/apis";
import { getBaseDomain } from "@/utils";


const accountsApiUri = "/proxy/accounts-api/api";

// Tolerance (in seconds) applied to the token expiry check to absorb clock
// skew between the browser and the auth server. Without it a freshly issued
// token can be judged "expired" the instant it is minted, so a re-login
// silently fails to take. 30s matches the usual JWT clock-tolerance default.
const TOKEN_EXPIRY_LEEWAY_SECONDS = 30;

// Where to send the user back after an auth round-trip.
const LOGIN_REDIRECT_KEY = "osb-login-redirect";

// Keycloak's default SSO Session Idle: how long after the access token was issued
// the gatekeeper's refresh token (the opaque kc-state cookie) can still renew it.
const SESSION_IDLE_SECONDS = 30 * 60;

// The expired token a silent session refresh was last tried for, so a failed one can't loop.
const SESSION_REFRESH_KEY = "osb-session-refresh";

// The expired token the Keycloak session was last ended for, so a failed end can't loop.
const SESSION_END_KEY = "osb-session-end";

// The gatekeeper's id token cookie (enable-id-token-cookie in deploy/values.yaml).
const ID_TOKEN_COOKIE = "id_token";


let usersApi: accountsApi.UsersApi = new accountsApi.UsersApi(
  new Configuration({ basePath: accountsApiUri })
);

declare const window: any;



export const initApis = () => {
  const token = getToken();
  // Set (or clear) the token used by the jupyterhub cloudharness authenticator.
  // Never write the literal string "null": that leaks a bogus token to the
  // authenticator and looks like a logged-in-but-broken session.
  if (token) {
    document.cookie = `accessToken=${token};path=/;domain=${getBaseDomain()}`;
  } else {
    clearAuthCookies();
  }
  repositoryService.initApis(token);
  workspaceService.initApis(token);
  groupsService.initApis(token);
  usersApi = new accountsApi.UsersApi(
    new Configuration({ basePath: accountsApiUri, accessToken: token })
  );

};

function mapKeycloakUser(userInfo: any): UserInfo {
  return userInfo && {
    id: userInfo.sub,
    firstName: userInfo.given_name,
    lastName: userInfo.family_name,
    email: userInfo.email,
    isAdmin: userInfo.realm_access?.roles?.includes('administrator') || false,
    username: userInfo.preferred_username || userInfo.given_name,
  };
}



export async function getUser(userid: string): Promise<User> {
  // Note that the keycloak username is expected
  return usersApi.getUser({ userid });
}

export async function updateUser(user: User): Promise<User> {
  return usersApi.updateUser({ userid: user.id, requestBody: user });
}

function getCookie(name): string {
  const value = `; ${document.cookie}`;
  const parts = value.split(`; ${name}=`);
  if (parts.length === 2) {
    return parts.pop().split(";").shift();
  }
  return null;
}

function deleteCookie(name: string) {
  document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 UTC; path=/; domain=${getBaseDomain()}`;
}

// The gatekeeper's cookies are host-only, so deleting them must not set a domain either.
function deleteHostCookie(name: string) {
  document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 UTC; path=/`;
}

function isLocalhost(): boolean {
  return window.location.hostname.includes("localhost");
}

// Clears the auth cookies so the gatekeeper starts a clean OAuth flow. Skipped
// on localhost where auth is proxied and cookies are managed externally.
function clearAuthCookies() {
  if (isLocalhost()) {
    return;
  }
  deleteCookie("kc-access");
  deleteCookie("accessToken");
}

// True when the decoded token is missing, has no expiry, or expired more than
// the leeway ago. The leeway keeps a just-issued token valid despite clock skew.
function isTokenExpired(decoded: any): boolean {
  if (!decoded || !decoded.exp) {
    return true;
  }
  // exp is in seconds, Date.now() is in milliseconds.
  const currentTime = Math.floor(Date.now() / 1000);
  return decoded.exp + TOKEN_EXPIRY_LEEWAY_SECONDS < currentTime;
}

function parseJwt(token: string) {
  if (!token) {
    return null;
  }
  const base64Url: string = token.split(".")[1];
  const base64 = base64Url.replace(/-/g, "+").replace(/_/g, "/");
  const jsonPayload = decodeURIComponent(
    window
      .atob(base64)
      .split("")
      .map((c) => {
        return "%" + ("00" + c.charCodeAt(0).toString(16)).slice(-2);
      })
      .join("")
  );

  return JSON.parse(jsonPayload);
}

export function getToken(): string {
  const token = getCookie("kc-access");

  if (!token) {
    return null;
  }

  let decoded: any = null;
  try {
    decoded = parseJwt(token);
  } catch {
    // Malformed token: treat as expired so the stale cookie gets cleared below.
    decoded = null;
  }

  if (isTokenExpired(decoded)) {
    clearAuthCookies();
    return null;
  }

  return token;
}

export function initUser(): UserInfo {
  const token = getToken();

  return mapKeycloakUser(parseJwt(token));
}

export async function login() {
  // Drop any stale/expired auth cookies first so the gatekeeper always begins
  // a fresh OAuth flow instead of trying to reuse an expired token — reusing a
  // stale token is what makes re-login after expiry unreliable.
  clearAuthCookies();

  // Remember where the user was so we can return them there after auth instead
  // of always dropping them on the home page.
  try {
    const returnTo = window.location.pathname + window.location.search;
    // Only same-origin absolute paths; guard against protocol-relative ("//")
    // to avoid an open-redirect, and don't loop back to /login.
    if (
      returnTo.startsWith("/") &&
      !returnTo.startsWith("//") &&
      returnTo !== "/login"
    ) {
      sessionStorage.setItem(LOGIN_REDIRECT_KEY, returnTo);
    }
  } catch {
    // sessionStorage may be unavailable (e.g. private mode); ignore.
  }

  window.location.href = "/login";
}

// Consumes the path stored before an auth redirect, defaulting to home. Safe to
// call once from the /login route to send the user back where they started.
export function popLoginRedirect(): string {
  try {
    const target = sessionStorage.getItem(LOGIN_REDIRECT_KEY);
    sessionStorage.removeItem(LOGIN_REDIRECT_KEY);
    if (target && target.startsWith("/") && !target.startsWith("//")) {
      return target;
    }
  } catch {
    // ignore
  }
  return "/";
}

// The portal pages are white-listed in the gatekeeper, so nothing renews kc-access while
// browsing them: once it expires (5 min) the user would look logged out. While the refresh
// token is still likely valid, go through the protected /login instead: the gatekeeper
// renews the token silently and LoginRedirect brings the user back. True when redirecting.
// Relies on nginx.conf's no-cache for .html: a cached /login would never reach the gatekeeper.
export function refreshExpiredSession(): boolean {
  if (isLocalhost() || window.location.pathname === "/login" || !getCookie("kc-state")) {
    return false;
  }
  let decoded: any = null;
  try {
    decoded = parseJwt(getCookie("kc-access"));
  } catch {
    return false;
  }
  const currentTime = Math.floor(Date.now() / 1000);
  // Raw expiry, no leeway: the APIs reject the token as soon as it expires
  if (
    !decoded?.exp ||
    !decoded?.iat ||
    decoded.exp > currentTime ||
    currentTime > decoded.iat + SESSION_IDLE_SECONDS
  ) {
    return false;
  }
  try {
    const attempt = String(decoded.jti ?? decoded.iat);
    if (sessionStorage.getItem(SESSION_REFRESH_KEY) === attempt) {
      return false;
    }
    sessionStorage.setItem(SESSION_REFRESH_KEY, attempt);
  } catch {
    // Without sessionStorage a failed refresh could loop: don't try.
    return false;
  }
  login();
  return true;
}

// Keycloak end-session URL built from the portal's /keycloak.json; null if unavailable.
// Without an id token hint Keycloak asks the user to confirm before ending a live session.
async function getKeycloakLogoutUrl(idTokenHint: string | null, returnTo = "/"): Promise<string | null> {
  try {
    const response = await fetch("/keycloak.json");
    const config = await response.json();
    const base = `${config["auth-server-url"]}/realms/${config.realm}`;
    const params = new URLSearchParams({
      post_logout_redirect_uri: `${window.location.origin}${returnTo}`,
    });
    if (idTokenHint) {
      params.set("id_token_hint", idTokenHint);
    } else {
      params.set("client_id", config.resource);
    }
    return `${base}/protocol/openid-connect/logout?${params}`;
  } catch {
    return null;
  }
}

// Once kc-access has expired for good the portal shows the user as logged out, but the Keycloak
// SSO session can outlive www's refresh token: every gatekeeper of the deployment (argo, admin...)
// shares it and keeps it alive. Sign in would then get in without asking for credentials (#1076),
// so end the Keycloak session too; Keycloak sends the user back to this page. True when redirecting.
export async function endExpiredSession(): Promise<boolean> {
  if (isLocalhost() || window.location.pathname === "/login") {
    return false;
  }
  let decoded: any = null;
  try {
    decoded = parseJwt(getCookie("kc-access"));
  } catch {
    return false;
  }
  // Only once getToken() treats the user as logged out too
  if (!decoded?.exp || !isTokenExpired(decoded)) {
    return false;
  }
  // Without it Keycloak would show its logout confirmation page out of the blue (sessions from
  // before enable-id-token-cookie): leave those as they were.
  const idToken = getCookie(ID_TOKEN_COOKIE);
  if (!idToken) {
    return false;
  }
  try {
    const attempt = String(decoded.jti ?? decoded.iat);
    if (sessionStorage.getItem(SESSION_END_KEY) === attempt) {
      return false;
    }
    sessionStorage.setItem(SESSION_END_KEY, attempt);
  } catch {
    // Without sessionStorage a failed end could loop: don't try.
    return false;
  }
  const keycloakLogoutUrl = await getKeycloakLogoutUrl(
    idToken,
    window.location.pathname + window.location.search
  );
  // These can't renew anything any more: drop them so that other tabs don't end the session again.
  ["kc-access", "kc-state", ID_TOKEN_COOKIE].forEach(deleteHostCookie);
  clearAuthCookies();
  if (!keycloakLogoutUrl) {
    return false;
  }
  window.location.href = keycloakLogoutUrl;
  return true;
}

export async function logout() {
  // Read it first: the gatekeeper's logout clears its cookies.
  const idToken = getCookie(ID_TOKEN_COOKIE);
  // Call the gatekeeper before clearing cookies: it needs them to revoke the session.
  try {
    await fetch("/oauth/logout", {
      credentials: "same-origin",
      redirect: "manual",
    });
  } catch {
    // ignore network errors and carry on logging out
  }
  clearAuthCookies();

  // Once www's refresh token has expired the gatekeeper can't revoke the Keycloak SSO session,
  // so the next sign-in would skip the login form. Only a top-level navigation sends Keycloak its cookie.
  const keycloakLogoutUrl = await getKeycloakLogoutUrl(idToken);
  window.location.href = keycloakLogoutUrl || "/";
}

export function canEditWorkspace(user: UserInfo, workspace: Workspace) {
  return Boolean(user && (user.isAdmin || workspace?.userId === user.id));
}

export function canEditRepository(user: UserInfo, repository: OSBRepository) {
  return user && (user.isAdmin || repository?.userId === user.id);
}
