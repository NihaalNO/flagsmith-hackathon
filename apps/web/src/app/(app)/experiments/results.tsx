import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { StatusDot } from "@/components/seshat/status-dot";
import type { ExperimentResults } from "@/lib/api";
import { pValue, percent, points } from "@/lib/format";
import { DECISION } from "@/lib/status";

/** The engine's statistics for an experiment: the decision, progress and one row per variant. */
export function Results({ r }: { r: ExperimentResults }) {
  return (
    <div className="mt-4 space-y-3">
      <p className="flex flex-wrap items-center gap-2 text-sm">
        <StatusDot status={DECISION[r.decision]} className="font-medium" />
        <span className="text-muted-foreground">{r.summary}</span>
      </p>
      <div>
        <div className="flex justify-between text-xs text-muted-foreground">
          <span>{r.total_exposures.toLocaleString()} users, {r.total_conversions.toLocaleString()} conversions</span>
          <span>{percent(r.progress, 0)} of planned sample</span>
        </div>
        <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-muted" role="progressbar"
          aria-valuenow={Math.round(r.progress * 100)} aria-valuemin={0} aria-valuemax={100} aria-label="Planned sample collected">
          <div className="h-full bg-foreground/70" style={{ width: `${r.progress * 100}%` }} />
        </div>
      </div>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Variant</TableHead>
            <TableHead className="text-right">Users</TableHead>
            <TableHead className="text-right">Conversion</TableHead>
            <TableHead className="text-right">Lift vs control</TableHead>
            <TableHead className="text-right">p (adj.)</TableHead>
            <TableHead className="text-right">Chance to beat control</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {r.variants.map((v) => (
            <TableRow key={v.key}>
              <TableCell className="font-mono text-xs">
                {v.key}{v.is_control && <span className="ml-2 font-sans text-muted-foreground">control</span>}
              </TableCell>
              <TableCell className="text-right tabular-nums">{v.exposures.toLocaleString()}</TableCell>
              <TableCell className="text-right tabular-nums">
                {percent(v.conversion_rate)}
                {v.rate_ci_low != null && (
                  <span className="block text-xs text-muted-foreground">{percent(v.rate_ci_low)} – {percent(v.rate_ci_high)}</span>
                )}
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {v.is_control ? "—" : points(v.absolute_lift)}
                {!v.is_control && v.lift_ci_low != null && (
                  <span className="block text-xs text-muted-foreground">{points(v.lift_ci_low)} to {points(v.lift_ci_high)}</span>
                )}
              </TableCell>
              <TableCell className={`text-right tabular-nums ${v.significant ? "font-medium" : ""}`}>
                {v.is_control ? "—" : pValue(v.p_value_adjusted)}
              </TableCell>
              <TableCell className="text-right tabular-nums">{v.is_control ? "—" : percent(v.probability_to_beat_control, 0)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {r.sample_ratio.mismatch && <p className="text-sm text-destructive">{r.sample_ratio.detail}</p>}
      {r.warnings.length > 0 && (
        <ul className="list-disc space-y-0.5 pl-5 text-xs text-muted-foreground">
          {r.warnings.map((w) => <li key={w}>{w}</li>)}
        </ul>
      )}
    </div>
  );
}
