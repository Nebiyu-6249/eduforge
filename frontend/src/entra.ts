/* Microsoft Entra ID sign-in in the browser.

   The authorization-code flow with PKCE, so the page holds no secret, and the
   token cache in sessionStorage, so a shared lab machine does not keep
   somebody signed in after the browser closes.

   This module is imported only when the server reports Entra as the mode, so
   demo visitors and developers never download MSAL.

   It is written and unproven: no app registration exists yet. IT described
   their setup with "Entity Identifier" and "Reply URL", which is SAML
   wording; docs/entra-registration.md asks them the question directly. If the
   answer is SAML, this file and backend/app/auth/ are what change. */

import { InteractionRequiredAuthError, PublicClientApplication } from "@azure/msal-browser";
import type { AccountInfo, Configuration } from "@azure/msal-browser";
import type { EntraConfig } from "./auth";

let app: PublicClientApplication | null = null;
let ready: Promise<void> | null = null;

function configurationFor(config: EntraConfig): Configuration {
  if (!config.client_id || !config.tenant_id) {
    throw new Error("Sign-in is not set up: the server reported no tenant or client id.");
  }
  return {
    auth: {
      clientId: config.client_id,
      authority: `${config.instance.replace(/\/$/, "")}/${config.tenant_id}`,
      redirectUri: window.location.origin,
      postLogoutRedirectUri: window.location.origin,
    },
    cache: { cacheLocation: "sessionStorage" },
  };
}

export function initialise(config: EntraConfig): Promise<void> {
  ready ??= (async () => {
    app = new PublicClientApplication(configurationFor(config));
    await app.initialize();
    await app.handleRedirectPromise();
    const accounts = app.getAllAccounts();
    if (accounts.length > 0) app.setActiveAccount(accounts[0]);
  })();
  return ready;
}

export async function signIn(config: EntraConfig): Promise<void> {
  await initialise(config);
  await app!.loginRedirect({ scopes: [config.scope!] });
}

export async function signOutRedirect(): Promise<void> {
  if (app) await app.logoutRedirect();
}

/** A token for the API scope. An expired session becomes a sign-in again,
    not an error the page has to explain. */
export async function acquireToken(config: EntraConfig): Promise<string | null> {
  await initialise(config);
  const account: AccountInfo | null = app!.getActiveAccount() ?? app!.getAllAccounts()[0] ?? null;
  if (!account) return null;
  try {
    const result = await app!.acquireTokenSilent({ scopes: [config.scope!], account });
    return result.accessToken;
  } catch (cause) {
    if (cause instanceof InteractionRequiredAuthError) {
      await app!.acquireTokenRedirect({ scopes: [config.scope!], account });
      return null;
    }
    throw cause;
  }
}
