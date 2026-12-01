import type { AuditAction, AuditEntry, LifecycleStatus, StaleStatus } from "./api";
import { plural } from "./format";
import { stage } from "./lifecycle";
import { STALE_STATUS } from "./status";

type Details = Record<string, unknown>;
type Describe = (d: Details) => string;

const keys = (x: unknown) => Object.keys((x as object) ?? {}).join(", ");
const str = (x: unknown) => (typeof x === "string" ? x : "");

/** Every action the API records (its AuditAction enum; a new one fails the typecheck until it's
 *  described here): a title, and a detail line from its details. */
const ACTIONS: Record<AuditAction, { title: string; detail?: Describe }> = {
  "flag.created": { title: "Flag created", detail: (d) => str(d.name) },
  "flag.updated": { title: "Flag edited", detail: (d) => keys(d.changes) },
  "flag.deleted": { title: "Flag deleted", detail: (d) => str(d.name) },
  "flag.lifecycle_changed": {
    title: "Stage changed",
    detail: (d) => `${stage(d.from as LifecycleStatus).label} to ${stage(d.to as LifecycleStatus).label}` +
      (d.reason ? `: “${d.reason}”` : ""),
  },
  "flag.imported": { title: "Imported from Flagsmith", detail: (d) => str(d.project) },
  "flag.synced": { title: "Updated from Flagsmith", detail: (d) => keys(d.changes) },
  "flag.linked_to_flagsmith": { title: "Linked to Flagsmith" },
  "flag.analyzed": { title: "Analyzed", detail: (d) => STALE_STATUS[d.stale_status as StaleStatus] ?? str(d.stale_status) },
  "integration.created": { title: "Connection added", detail: (d) => str(d.name) || str(d.account) },
  "integration.updated": { title: "Connection changed", detail: (d) => (d.fields as string[] | undefined)?.join(", ") ?? "" },
  "integration.deleted": { title: "Connection removed", detail: (d) => str(d.provider) },
  "integration.connected": { title: "Connection verified" },
  "integration.synced": {
    title: "Flagsmith sync",
    detail: (d) => `${d.created ?? 0} new, ${d.updated ?? 0} updated`,
  },
  "integration.error": { title: "Connection error", detail: (d) => str(d.error) },
  "github.synced": { title: "GitHub import", detail: (d) => `${d.added ?? 0} new, ${d.updated ?? 0} updated` },
  "repository.created": { title: "Repository added", detail: (d) => str(d.full_name) },
  "repository.deleted": { title: "Repository removed", detail: (d) => str(d.full_name) },
  "repository.scanned": {
    title: "Repository scanned",
    detail: (d) => `${plural(Number(d.files_scanned ?? 0), "file")} at ${str(d.commit_sha).slice(0, 7)}`,
  },
  "repository.flagsmith_project_linked": { title: "Flagsmith project linked", detail: (d) => str(d.project) },
  "flagsmith.project_created": { title: "Flagsmith project created", detail: (d) => str(d.name) },
  "experiment.created": { title: "Experiment created", detail: (d) => str(d.name) },
  "experiment.updated": { title: "Experiment edited", detail: (d) => (d.fields as string[] | undefined)?.join(", ") ?? "" },
  "experiment.started": { title: "Experiment started" },
  "experiment.stopped": { title: "Experiment stopped" },
  "experiment.concluded": { title: "Experiment concluded", detail: (d) => (d.winner ? `winner: ${d.winner}` : "no winner") },
  "experiment.key_rotated": { title: "Event key replaced" },
  "experiment.deleted": { title: "Experiment deleted", detail: (d) => str(d.name) },
  "experiment.proposed": { title: "Experiments suggested", detail: (d) => (d.flags as string[] | undefined)?.join(", ") ?? "" },
};

/** What an audit entry says, in words: a title and an optional detail line. */
export function describeAudit(e: AuditEntry): { title: string; detail: string } {
  const known = ACTIONS[e.action as AuditAction] as (typeof ACTIONS)[AuditAction] | undefined;
  return { title: known?.title ?? e.action, detail: known?.detail?.(e.details as Details) ?? "" };
}
