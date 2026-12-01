import type { Activity, Decision, Experiment, IntegrationStatus, StaleStatus, Usefulness } from "./api";

/** What a status means for the reader; each tone is one colour (globals.css --tone-*). */
export type Tone = "ok" | "warn" | "bad" | "neutral";
export type StatusLabel = { label: string; tone: Tone };

export const INTEGRATION_STATUS: Record<IntegrationStatus, StatusLabel> = {
  connected: { label: "Connected", tone: "ok" },
  pending: { label: "Not tested yet", tone: "warn" },
  error: { label: "Needs attention", tone: "bad" },
};

export const DECISION: Record<Decision, StatusLabel> = {
  keep_running: { label: "Keep running", tone: "warn" },
  trending: { label: "Trending, keep running", tone: "warn" },
  winner: { label: "Winner", tone: "ok" },
  control_better: { label: "Control is better", tone: "ok" },
  no_significant_difference: { label: "No significant difference", tone: "neutral" },
  invalid: { label: "Results not trustworthy", tone: "bad" },
};

export const ACTIVITY: Record<Activity, StatusLabel> = {
  active: { label: "Active", tone: "ok" },
  inactive: { label: "Inactive", tone: "neutral" },
  unknown: { label: "Activity unknown", tone: "warn" },
};

export const EXPERIMENT_STATUS: Record<Experiment["status"], StatusLabel> = {
  draft: { label: "Draft", tone: "neutral" },
  running: { label: "Running", tone: "ok" },
  stopped: { label: "Stopped", tone: "warn" },
  concluded: { label: "Concluded", tone: "neutral" },
};

/** The stale assessment's verdict, as words (FlagAnalysis.stale_status). */
export const STALE_STATUS: Record<StaleStatus, string> = {
  not_stale: "Not stale",
  insufficient_evidence: "Not enough evidence",
  potentially_stale: "Possibly stale",
  ready_for_cleanup: "Ready for cleanup",
  safe_to_retire: "Safe to retire",
};

export const USEFULNESS: Record<Usefulness, StatusLabel> = {
  useful: { label: "Useful", tone: "ok" },
  not_useful: { label: "Not useful", tone: "bad" },
  uncertain: { label: "Usefulness unclear", tone: "warn" },
};
