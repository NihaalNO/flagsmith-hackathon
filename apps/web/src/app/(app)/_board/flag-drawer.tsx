"use client";

import { ExternalLink } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Textarea } from "@/components/ui/textarea";
import { ErrorText } from "@/components/seshat/page-parts";
import { Spinner } from "@/components/seshat/spinner";
import { useAction } from "@/components/seshat/use-action";
import { useData } from "@/components/seshat/use-data";
import { post, type AuditEntry, type Flag, type LifecycleStatus, type LifecycleTransitions, type Reference } from "@/lib/api";
import { describeAudit } from "@/lib/audit";
import { duration, plural, timeAgo } from "@/lib/format";
import { stage } from "@/lib/lifecycle";
import { FlagAnalysisSection } from "./flag-analysis";
import { FlagExperimentsSection } from "./flag-experiments";

function MoveSection({ flag, onMoved }: { flag: Flag; onMoved: (f: Flag) => void }) {
  const transitions = useData<LifecycleTransitions>("/api/flags/lifecycle/transitions");
  const [reason, setReason] = useState("");
  const { busy, run } = useAction();

  async function move(to: LifecycleStatus) {
    const updated = await run(to, () => post<Flag>(`/api/flags/${flag.id}/lifecycle`, { status: to, reason: reason || null }),
      `${flag.name} moved to ${stage(to).label}`);
    if (updated) {
      setReason("");
      onMoved(updated);
    }
  }

  const next = transitions.data?.[flag.lifecycle_status];
  return (
    <section className="border-b border-border px-4 py-5" aria-labelledby="move-h">
      <h3 id="move-h" className="font-medium">Move this flag</h3>
      <ErrorText error={transitions.error} className="mt-2" />
      {next && next.length === 0 && (
        <p className="mt-2 text-sm text-muted-foreground">{stage(flag.lifecycle_status).label} flags don&apos;t move any further.</p>
      )}
      {next && next.length > 0 && (
        <>
          <Textarea className="mt-3" placeholder="Reason (saved in the history)" value={reason}
            onChange={(e) => setReason(e.target.value)} rows={2} />
          <div className="mt-3 flex flex-wrap gap-2">
            {next.filter((m) => m.forward).map(({ to }) => (
              <Button key={to} disabled={busy !== null} onClick={() => move(to)}>
                {busy === to ? "Moving…" : stage(to).label}
              </Button>
            ))}
            {next.filter((m) => !m.forward).map(({ to }) => (
              <Button key={to} variant="secondary" disabled={busy !== null} onClick={() => move(to)}>
                Back to {stage(to).label.toLowerCase()}
              </Button>
            ))}
          </div>
        </>
      )}
    </section>
  );
}

function CodeSection({ flag }: { flag: Flag }) {
  const refs = useData<Reference[]>(`/api/flags/${flag.id}/references`);
  const byFile = new Map<string, Reference[]>();
  refs.data?.forEach((r) => {
    const k = `${r.repository}/${r.path}`;
    byFile.set(k, [...(byFile.get(k) ?? []), r]);
  });
  return (
    <section className="border-b border-border px-4 py-5" aria-labelledby="code-h">
      <h3 id="code-h" className="font-medium">
        In code{refs.data?.length ? `: ${plural(refs.data.length, "place")}` : ""}
      </h3>
      {refs.loading && (
        <p className="mt-2 flex items-center gap-2 text-sm text-muted-foreground" role="status">
          <Spinner className="size-3.5" /> Finding this flag in your code
        </p>
      )}
      <ErrorText error={refs.error} className="mt-2" />
      {refs.data?.length === 0 && (
        <p className="mt-2 text-sm text-muted-foreground">
          Not found in any scanned repository. Scan a repository on the Repositories page to check.
        </p>
      )}
      <div className="mt-3 space-y-4">
        {[...byFile.entries()].map(([file, rows]) => (
          <div key={file}>
            <p className="truncate font-mono text-xs text-muted-foreground">{file}</p>
            <ul className="mt-1 overflow-hidden rounded-md border border-border">
              {rows.map((r) => (
                <li key={r.id} className="flex items-start gap-3 border-b border-border px-3 py-2 last:border-b-0">
                  <span className="w-8 shrink-0 text-right font-mono text-xs text-muted-foreground">{r.line}</span>
                  <code className="min-w-0 flex-1 truncate font-mono text-xs">{r.snippet}</code>
                  {r.url && (
                    <a href={r.url} target="_blank" rel="noreferrer" aria-label="Open on GitHub"
                      className="text-muted-foreground hover:text-foreground">
                      <ExternalLink className="size-3.5" />
                    </a>
                  )}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}

function HistorySection({ flag }: { flag: Flag }) {
  const history = useData<AuditEntry[]>(`/api/audit-logs?resource_type=flag&resource_id=${flag.id}&limit=50`);
  return (
    <section className="px-4 py-5" aria-labelledby="hist-h">
      <h3 id="hist-h" className="font-medium">History</h3>
      <ErrorText error={history.error} className="mt-2" />
      <ol className="mt-3 space-y-3 border-l border-border pl-4">
        {history.data?.map((e) => {
          const { title, detail } = describeAudit(e);
          return (
            <li key={e.id} className="text-sm">
              <p>{detail ? `${title}: ${detail}` : title}</p>
              <p className="text-xs text-muted-foreground">{timeAgo(e.created_at)}{e.actor ? ` by ${e.actor}` : ""}</p>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

/** Everything about one flag: its analysis, where it's used, moving it, and its history. */
export function FlagDrawer({ flag, onClose, onChanged, onAnalyzed }: {
  flag: Flag | null; onClose: () => void; onChanged: (f: Flag) => void; onAnalyzed: () => void;
}) {
  // Moving or analyzing the flag adds a history entry: bump to reload the history.
  const [historyVersion, setHistoryVersion] = useState(0);
  return (
    <Sheet open={Boolean(flag)} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full gap-0 overflow-y-auto sm:max-w-xl">
        {flag && (
          <div key={flag.id}>
            <SheetHeader className="border-b border-border pb-5">
              <span className="flex items-center gap-2 text-sm text-muted-foreground">
                <span className="h-3 w-3 rounded-sm" style={{ background: stage(flag.lifecycle_status).band }} />
                {stage(flag.lifecycle_status).label} for {duration(flag.lifecycle_changed_at)}
              </span>
              <SheetTitle className="font-mono text-xl break-all">{flag.name}</SheetTitle>
              <SheetDescription>{flag.description ?? "No description in Flagsmith."}</SheetDescription>
              <dl className="mt-3 grid grid-cols-3 gap-px overflow-hidden rounded-md border border-border bg-border text-sm">
                {[
                  ["Owner", flag.owner ?? "—"],
                  ["Project", flag.project_name ?? "Local only"],
                  [flag.environment ?? "Environment", flag.enabled ? "On" : "Off"],
                ].map(([k, v]) => (
                  <div key={k} className="bg-card px-3 py-2">
                    <dt className="text-xs text-muted-foreground">{k}</dt>
                    <dd className="truncate font-medium">{v}</dd>
                  </div>
                ))}
              </dl>
            </SheetHeader>
            <FlagAnalysisSection flag={flag} onAnalyzed={() => { onAnalyzed(); setHistoryVersion((v) => v + 1); }} />
            <FlagExperimentsSection flag={flag} />
            <MoveSection flag={flag} onMoved={(f) => { onChanged(f); setHistoryVersion((v) => v + 1); }} />
            <CodeSection flag={flag} />
            <HistorySection key={historyVersion} flag={flag} />
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}
