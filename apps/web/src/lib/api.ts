import type { components } from "./api-schema";
import { supabase } from "./supabase";

const API_URL = process.env.NEXT_PUBLIC_API_URL!;
const WORKSPACE_KEY = "seshat.workspace";

// Every type mirrors the API's OpenAPI schema: api-schema.ts is generated from it
// (apps/api: python scripts/export_openapi.py, then apps/web: npm run api:types).
type Schemas = components["schemas"];

export type LifecycleStatus = Schemas["LifecycleStatus"];
export type Flag = Schemas["FlagResponse"];
export type Repository = Schemas["RepositoryResponse"];
export type Integration = Schemas["IntegrationResponse"];
export type IntegrationStatus = Schemas["IntegrationStatus"];
export type ConnectionTestResult = Schemas["ConnectionTestResult"];
export type AuditEntry = Schemas["AuditLogResponse"];
export type Reference = Schemas["FlagReferenceResponse"];
export type Workspace = Schemas["WorkspaceOut"];
export type WorkspaceList = Schemas["WorkspaceList"];
export type ScanResult = Schemas["ScanResponse"];
export type GitHubSyncResult = Schemas["GitHubSyncResult"];
export type FlagsmithSyncResult = Schemas["SyncResult"];
export type FlagsmithProject = Schemas["FlagsmithProject"];
export type RepositoryProjectLinkResult = Schemas["RepositoryProjectLinkResult"];
export type LifecycleTransitions = Record<LifecycleStatus, Schemas["LifecycleMove"][]>;
export type AuditAction = Schemas["AuditAction"];

export type Activity = Schemas["Activity"];
export type Usefulness = Schemas["Usefulness"];
export type VerdictReason = Schemas["VerdictReason"];
export type LLMUsage = Schemas["LLMUsage"];
export type FlagAnalysis = Schemas["FlagAnalysisResponse"];
export type FlagVerdictSummary = Schemas["FlagVerdictSummary"];
export type StaleStatus = Schemas["StaleStatus"];

export type Experiment = Schemas["ExperimentResponse"];
export type ExperimentWithKey = Schemas["ExperimentWithKey"];
export type ExperimentResults = Schemas["ExperimentAnalysis"];
export type ExperimentAction = Experiment["actions"][number];
export type Decision = Schemas["Decision"];
// A proposal as the API returns it (the launch request sends these back unchanged).
export type ExperimentProposal = Schemas["ExperimentProposal-Output"];
export type ProposalsResponse = Schemas["ProposalsResponse"];
export type LaunchResult = Schemas["LaunchResult"];

export function getWorkspaceId(): string | null {
  return typeof window === "undefined" ? null : localStorage.getItem(WORKSPACE_KEY);
}
export function setWorkspaceId(id: string | null) {
  if (id) localStorage.setItem(WORKSPACE_KEY, id);
  else localStorage.removeItem(WORKSPACE_KEY);
}

function describeError(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown })?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => `${(d.loc ?? []).slice(1).join(".")}: ${d.msg}`).join("; ");
  }
  return `Request failed (${status})`;
}

/** Call the API with the signed-in user's token and the chosen workspace. */
export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const ws = getWorkspaceId();
  if (ws) headers.set("X-Workspace-Id", ws);

  const res = await fetch(`${API_URL}${path}`, { ...init, headers });
  if (res.status === 204) return null as T;
  const body = parseJson(await res.text());
  if (!res.ok) throw new Error(describeError(body, res.status));
  return body as T;
}

/** A gateway or proxy may answer with an HTML error page; that body is reported as missing. */
function parseJson(text: string): unknown {
  try {
    return text ? JSON.parse(text) : null;
  } catch {
    return null;
  }
}

const send = (method: string) => <T,>(path: string, body?: unknown) =>
  api<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) });

export const post = send("POST");
export const patch = send("PATCH");
export const put = send("PUT");
export const del = send("DELETE");
