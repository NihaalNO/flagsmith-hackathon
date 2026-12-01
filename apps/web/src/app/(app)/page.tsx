"use client";

import Link from "next/link";
import { Plus, RefreshCw } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { AppFrame } from "@/components/seshat/app-frame";
import { ErrorText, PageHeader } from "@/components/seshat/page-parts";
import { useAction } from "@/components/seshat/use-action";
import { useData } from "@/components/seshat/use-data";
import { post, type Flag, type FlagsmithSyncResult, type FlagVerdictSummary, type Integration, type LifecycleStatus } from "@/lib/api";
import { plural, timeAgo } from "@/lib/format";
import { describeSync, flagsmithConnection } from "@/lib/integrations";
import { STAGES } from "@/lib/lifecycle";
import { FlagDrawer } from "./_board/flag-drawer";
import { NewFlagDialog } from "./_board/new-flag-dialog";
import { Strip } from "./_board/strip";

function BoardView() {
  const flags = useData<Flag[]>("/api/flags");
  const integrations = useData<Integration[]>("/api/integrations");
  const verdicts = useData<FlagVerdictSummary[]>("/api/flag-verdicts");
  const verdictOf = useMemo(() => new Map(verdicts.data?.map((v) => [v.flag_id, v]) ?? []), [verdicts.data]);
  const [openId, setOpenId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const { busy, run } = useAction();

  const flagsmith = flagsmithConnection(integrations.data);
  const byStage = useMemo(() => {
    const m = new Map<LifecycleStatus, Flag[]>(STAGES.map((s) => [s.id, []]));
    flags.data?.forEach((f) => m.get(f.lifecycle_status)?.push(f));
    return m;
  }, [flags.data]);
  const open = flags.data?.find((f) => f.id === openId) ?? null;

  async function sync() {
    if (!flagsmith) return;
    const r = await run("sync", () => post<FlagsmithSyncResult>(`/api/integrations/${flagsmith.id}/sync`),
      (r) => `Synced ${describeSync(r)}`);
    if (!r) return;
    if (r.missing_in_flagsmith.length) toast.warning(`Deleted in Flagsmith: ${r.missing_in_flagsmith.join(", ")}`);
    r.warnings.forEach((w) => toast.warning(w, { duration: 10000 }));  // long: a warning usually needs action
    flags.reload();
    integrations.reload();
  }

  return (
    <div className="flex h-dvh flex-col">
      <div className="px-6 pt-6 pb-5">
        <PageHeader
          title="Board"
          description={<>
            {flags.data ? plural(flags.data.length, "flag") : "Loading flags"}
            {flagsmith?.has_secret && `, synced with Flagsmith ${timeAgo(flagsmith.last_synced_at)}`}
          </>}
          actions={<>
            {flagsmith?.has_secret && (
              <Button variant="secondary" className="gap-2" onClick={sync} disabled={busy !== null}>
                <RefreshCw className={`size-4 ${busy ? "animate-spin" : ""}`} aria-hidden />
                {busy ? "Syncing…" : "Sync from Flagsmith"}
              </Button>
            )}
            <Button className="gap-2" onClick={() => setCreating(true)}>
              <Plus className="size-4" aria-hidden /> New flag
            </Button>
          </>}
        />
      </div>

      {integrations.data && !flagsmith?.has_secret && (
        <p className="mx-6 mb-4 rounded-md border border-[var(--tone-warn)]/50 px-4 py-3 text-sm">
          Flagsmith isn&apos;t connected for this workspace yet, so flags won&apos;t sync.{" "}
          <Link href="/connections" className="font-medium underline underline-offset-4">Connect Flagsmith</Link>
        </p>
      )}
      <ErrorText error={flags.error ?? integrations.error ?? verdicts.error} className="mx-6 mb-4" />

      <div className="flex min-h-0 flex-1 gap-3 overflow-x-auto px-6 pb-6" role="list" aria-label="Lifecycle stages">
        {STAGES.map((s) => {
          const items = byStage.get(s.id) ?? [];
          return (
            <section key={s.id} role="listitem" aria-label={`${s.label}, ${plural(items.length, "flag")}`}
              className="flex w-72 shrink-0 flex-col rounded-md border border-border bg-card">
              <header className="border-t-2 px-3 pt-2.5 pb-2" style={{ borderColor: s.band }}>
                <div className="flex items-baseline justify-between">
                  <h2 className="font-medium">{s.label}</h2>
                  <span className="tabular-nums text-muted-foreground">{items.length}</span>
                </div>
                <p className="text-xs text-muted-foreground">{s.hint}</p>
              </header>
              <div className="min-h-0 flex-1">
                {/* Gutter reserved on both edges: strips keep one width whether or not a column scrolls */}
                <div className="h-full space-y-2 overflow-y-auto px-1 pt-1 pb-3 [scrollbar-gutter:stable_both-edges]">
                  {flags.loading && !flags.data && <Skeleton className="h-16 w-full" />}
                  {items.map((f) => <Strip key={f.id} flag={f} verdict={verdictOf.get(f.id)} onOpen={() => setOpenId(f.id)} />)}
                </div>
              </div>
            </section>
          );
        })}
      </div>

      <FlagDrawer
        flag={open}
        onClose={() => setOpenId(null)}
        onChanged={(f) => flags.setData((all) => all?.map((x) => (x.id === f.id ? f : x)) ?? null)}
        onAnalyzed={verdicts.reload}
      />
      <NewFlagDialog open={creating} onOpenChange={setCreating}
        onCreated={(f) => flags.setData((all) => [f, ...(all ?? [])])} />
    </div>
  );
}

export default function BoardPage() {
  return <AppFrame><BoardView /></AppFrame>;
}
