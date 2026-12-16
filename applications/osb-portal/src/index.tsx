import * as React from "react";
import * as ReactDOM from "react-dom";
import * as ReactDOMClient from "react-dom/client";

import { App } from "./components";
import store from "./store/store";
import { Provider } from "react-redux";
import { userLogin } from "./store/actions/user";
import { retrieveAllTags } from "./store/actions/tags";

import { CONFIGURATION } from "./config";
import { initErrorHandler } from "./service/ErrorHandleService";
import { endExpiredSession, initUser, refreshExpiredSession } from "./service/UserService";

import { UserInfo } from "./types/user";
import { init } from "@sentry/react/types/sdk";

const root = ReactDOMClient.createRoot(document.getElementById("main"));

const appName = CONFIGURATION.appName;

const timeout = (ms: number, promise: Promise<any>) => {
  return new Promise((resolve, reject) => {
    setTimeout(() => {
      reject(new Error("timeout"));
    }, ms);
    promise.then(resolve, reject);
  });
};

console.log(root, App);

// Set the APP_DOMAIN in the window object for backwards compatibility
(window as any).APP_DOMAIN = import.meta.env.VITE_APP_DOMAIN;

async function start() {
  // Nothing to render while an expired session is renewed through /login or ended in Keycloak
  if (refreshExpiredSession() || (await endExpiredSession())) {
    return;
  }
  const user = initUser();
  if(user) {
    store.dispatch(userLogin(user));
  }


  root.render(
    <Provider store={store}>
      <App />
    </Provider>
  );

  initErrorHandler(appName);

  store.dispatch(retrieveAllTags);
}

start();
