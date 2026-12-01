import type { StatusLabel, Tone } from "@/lib/status";

const TONE: Record<Tone, string> = {
  ok: "var(--tone-ok)", warn: "var(--tone-warn)", bad: "var(--tone-bad)", neutral: "var(--tone-neutral)",
};

/** A coloured dot and its label, for any status in lib/status.ts. */
export function StatusDot({ status, className = "" }: { status: StatusLabel; className?: string }) {
  return (
    <span className={`flex items-center gap-1.5 ${className}`}>
      <span className="size-2 shrink-0 rounded-full" style={{ background: TONE[status.tone] }} aria-hidden />
      {status.label}
    </span>
  );
}
