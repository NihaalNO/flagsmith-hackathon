import type { FlagsmithSyncResult, Integration } from "./api";

/** The workspace's Flagsmith connection: the API's default one, else any (to show its state). */
export function flagsmithConnection(integrations: Integration[] | null | undefined): Integration | undefined {
  const flagsmith = (integrations ?? []).filter((i) => i.provider === "flagsmith");
  return flagsmith.find((i) => i.is_default) ?? flagsmith[0];
}

/** One line for a finished Flagsmith sync: "12 new, 3 updated" (or "no changes"). */
export function describeSync(r: FlagsmithSyncResult): string {
  const parts = [r.created && `${r.created} new`, r.updated && `${r.updated} updated`].filter(Boolean);
  const projects = r.projects.length ? `${r.projects.join(", ")}: ` : "";
  return `${projects}${parts.length ? parts.join(", ") : "no changes"}`;
}
