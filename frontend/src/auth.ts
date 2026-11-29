/* Who is using the tool, as the browser sees it.

   One module, like the server's: the rest of the app asks for the context and
   never for the mode. MSAL is imported only when the server says Entra is the
   mode, so a demo visitor and a developer never download it. */

import { ApiError } from "./api";

const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? "";

export interface EntraConfig {
  configured: boolean;
  instance: string;
  tenant_id: string | null;
  client_id: string | null;
  audience: string | null;
  scope: string | null;
}

export interface DemoRole {
  role: string;
  name: string;
  label: string;
  description: string;
}

export interface AccessState {
  mode: "demo" | "entra" | "dev" | string;
  code_required: boolean;
  notice: string | null;
  entra?: EntraConfig;
  demo?: { roles: DemoRole[]; switching: boolean };
}

export interface AuthContext {
  mode: string;
  notice: string | null;
  code_required: boolean;
  switching: boolean;
  signed_in: boolean;
  error?: string;
  message?: string;
  name?: string;
  email?: string;
  demo_identity?: boolean;
  roles?: string[];
  role_labels?: string[];
  /** Hints for what to offer. Every endpoint checks again. */
  can?: {
    courses: boolean;
    questions: boolean;
    marking: boolean;
    reports: boolean;
    metrics: boolean;
  };
}

/** The access token for the current request, when Entra is the mode. */
let bearer: string | null = null;
export const setBearer = (token: string | null) => { bearer = token; };
export const getBearer = () => bearer;

async function json<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (bearer) headers.Authorization = `Bearer ${bearer}`;
  const res = await fetch(BASE + path, {
    method, headers, credentials: "include",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const d = data?.detail;
    const message = typeof d === "string" ? d : d?.message ?? `Request failed (${res.status})`;
    throw new ApiError(res.status, message, undefined, typeof d === "object" && d ? d : undefined);
  }
  return data as T;
}

/** Anonymous: what a visitor needs before anything else will answer. */
export async function accessState(): Promise<AccessState> {
  return json<AccessState>("GET", "/api/auth/access");
}

export async function enterCode(code: string): Promise<void> {
  await json("POST", "/api/auth/access", { code });
}

export async function context(): Promise<AuthContext> {
  return json<AuthContext>("GET", "/api/auth/context");
}

export async function pickRole(role: string): Promise<void> {
  await json("POST", "/api/auth/demo-identity", { role });
}

export async function signOut(): Promise<void> {
  await fetch(`${BASE}/api/auth/sign-out`, { method: "POST", credentials: "include" });
}

/* ---- Entra, loaded only when that is the mode --------------------------- */

type EntraModule = typeof import("./entra");
let entraModule: Promise<EntraModule> | null = null;

function entra(): Promise<EntraModule> {
  entraModule ??= import("./entra");
  return entraModule;
}

export async function startEntra(config: EntraConfig): Promise<void> {
  (await entra()).initialise(config);
}

export async function signInWithEntra(config: EntraConfig): Promise<void> {
  await (await entra()).signIn(config);
}

export async function signOutOfEntra(): Promise<void> {
  await (await entra()).signOutRedirect();
}

/** A token for the API, refreshed quietly where possible. */
export async function refreshBearer(config: EntraConfig): Promise<string | null> {
  const token = await (await entra()).acquireToken(config);
  setBearer(token);
  return token;
}
