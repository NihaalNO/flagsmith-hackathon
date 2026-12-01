import type { LifecycleStatus } from "./api";

/** How each lifecycle stage is shown, in lifecycle order (the API's LifecycleStatus order). */
export const STAGES: { id: LifecycleStatus; label: string; band: string; hint: string }[] = [
  { id: "created", label: "Created", band: "var(--stage-dev)", hint: "Exists, no work started" },
  { id: "in_development", label: "In development", band: "var(--stage-dev)", hint: "Code being written behind the flag" },
  { id: "testing", label: "Testing", band: "var(--stage-dev)", hint: "Verified in test environments" },
  { id: "rolling_out", label: "Rolling out", band: "var(--stage-rollout)", hint: "Partially enabled in production" },
  { id: "fully_released", label: "Fully released", band: "var(--stage-released)", hint: "On for everyone" },
  { id: "ready_for_cleanup", label: "Ready for cleanup", band: "var(--stage-cleanup)", hint: "Flag code can be removed" },
  { id: "cleanup_in_progress", label: "Cleanup in progress", band: "var(--stage-cleanup)", hint: "Removal under way" },
  { id: "retired", label: "Retired", band: "var(--stage-retired)", hint: "Gone from code and Flagsmith" },
];

export const stage = (id: LifecycleStatus) => STAGES.find((s) => s.id === id) ?? STAGES[0];
