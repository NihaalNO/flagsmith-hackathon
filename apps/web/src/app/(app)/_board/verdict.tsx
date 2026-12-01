import { StatusDot } from "@/components/seshat/status-dot";
import type { Activity, Usefulness } from "@/lib/api";
import { ACTIVITY, USEFULNESS } from "@/lib/status";

/** A flag's verdict: is it active, and is it useful. Nothing for analyses without one. */
export function VerdictTags({ activity, usefulness, className = "" }: {
  activity: Activity | null; usefulness: Usefulness | null; className?: string;
}) {
  if (!activity || !usefulness) return null;
  return (
    <span className={`flex flex-wrap items-center gap-x-3 gap-y-1 ${className}`}>
      <StatusDot status={ACTIVITY[activity]} />
      <StatusDot status={USEFULNESS[usefulness]} />
    </span>
  );
}

/** The verdict in words, for screen readers ("Active, Useful"). */
export const verdictText = (activity: Activity | null, usefulness: Usefulness | null) =>
  activity && usefulness ? `${ACTIVITY[activity].label}, ${USEFULNESS[usefulness].label}` : "";
