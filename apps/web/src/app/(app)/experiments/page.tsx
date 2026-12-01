"use client";

import { FlaskConical, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { AppFrame } from "@/components/seshat/app-frame";
import { ConfirmDialog } from "@/components/seshat/confirm-dialog";
import { EmptyState, ErrorText, PageHeader } from "@/components/seshat/page-parts";
import { useAction } from "@/components/seshat/use-action";
import { useData } from "@/components/seshat/use-data";
import { del, post, type Experiment, type ExperimentAction, type ExperimentWithKey } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { EXPERIMENT_STATUS } from "@/lib/status";
import { ConcludeDialog, KeyDialog, NewExperimentDialog } from "./dialogs";
import { ProposeExperimentsDialog } from "./propose-dialog";
import { Results } from "./results";

type Confirm = { exp: Experiment; action: Extract<ExperimentAction, "delete" | "rotate-key"> };

function ExperimentsView() {
  const experiments = useData<Experiment[]>("/api/experiments");
  const [creating, setCreating] = useState(false);
  const [proposing, setProposing] = useState(false);
  const [shownKey, setShownKey] = useState<ExperimentWithKey | null>(null);
  const [concluding, setConcluding] = useState<Experiment | null>(null);
  const [confirming, setConfirming] = useState<Confirm | null>(null);
  const { busy, run } = useAction();

  // A link like /experiments#<id> (from a flag's drawer) points at an experiment rendered after loading.
  const loaded = experiments.data !== null;
  useEffect(() => {
    if (loaded && window.location.hash) document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
  }, [loaded]);

  async function act(exp: Experiment, action: Exclude<ExperimentAction, "conclude">) {
    setConfirming(null);
    if (action === "delete") {
      await run(exp.id, () => del(`/api/experiments/${exp.id}`), `Deleted ${exp.name}`);
    } else if (action === "rotate-key") {
      const r = await run(exp.id, () => post<ExperimentWithKey>(`/api/experiments/${exp.id}/rotate-key`));
      if (r) setShownKey(r);
    } else {
      await run(exp.id, () => post<Experiment>(`/api/experiments/${exp.id}/${action}`),
        action === "start" ? `${exp.name} is collecting events` : `${exp.name} stopped`);
    }
    experiments.reload();
  }

  const can = (x: Experiment, a: ExperimentAction) => x.actions.includes(a);

  return (
    <div className="max-w-5xl px-6 py-6">
      <PageHeader
        title="Experiments"
        description="A/B tests on multivariate flags. Pick a repository and Seshat suggests tests from its code and creates the
          flags in Flagsmith, or run one on a flag you already have. Your app reports exposures and conversions;
          Seshat tells you when a result is real."
        actions={<>
          <Button variant="secondary" onClick={() => setCreating(true)}>Use an existing flag</Button>
          <Button onClick={() => setProposing(true)}>Suggest experiments</Button>
        </>}
      />

      <ErrorText error={experiments.error} />
      {experiments.data?.length === 0 && (
        <EmptyState icon={FlaskConical} title="No experiments yet"
          action={<Button onClick={() => setProposing(true)}>Suggest experiments</Button>}>
          Pick a repository and Seshat suggests what to test, then creates the flags.
        </EmptyState>
      )}

      <div className="mt-6 space-y-6">
        {experiments.data?.map((x) => (
          <article key={x.id} id={x.id} className="rounded-md border border-border p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <h2 className="text-lg font-medium">{x.name}</h2>
                <p className="text-sm text-muted-foreground">
                  <span className="font-mono">{x.flag_name}</span> · conversion: <span className="font-mono">{x.primary_metric}</span>
                  {x.environment_name ? ` · ${x.environment_name}` : ""} · {EXPERIMENT_STATUS[x.status].label.toLowerCase()}
                  {x.started_at ? `, started ${timeAgo(x.started_at)}` : ""}
                </p>
                {x.hypothesis && <p className="mt-1 text-sm">{x.hypothesis}</p>}
              </div>
              <div className="flex flex-wrap gap-2">
                {can(x, "start") && (
                  <Button size="sm" disabled={busy === x.id} onClick={() => act(x, "start")}>
                    {x.started_at ? "Resume" : "Start"}
                  </Button>
                )}
                {can(x, "stop") && (
                  <Button size="sm" variant="secondary" disabled={busy === x.id} onClick={() => act(x, "stop")}>Stop</Button>
                )}
                {can(x, "conclude") && (
                  <Button size="sm" variant="secondary" onClick={() => setConcluding(x)}>Conclude</Button>
                )}
                {can(x, "rotate-key") && (
                  <Button size="sm" variant="ghost" disabled={busy === x.id}
                    onClick={() => setConfirming({ exp: x, action: "rotate-key" })}>New key</Button>
                )}
                {can(x, "delete") && (
                  <Button size="sm" variant="ghost" aria-label={`Delete ${x.name}`} disabled={busy === x.id}
                    onClick={() => setConfirming({ exp: x, action: "delete" })}><Trash2 className="size-4" /></Button>
                )}
              </div>
            </div>
            {x.status === "concluded" && (
              <p className="mt-3 text-sm">
                <span className="font-medium">Decision:</span> {x.winner ? `roll out “${x.winner}”` : "no winner"}
                {x.conclusion_note ? `. ${x.conclusion_note}` : ""}
              </p>
            )}
            {x.results && <Results r={x.results} />}
          </article>
        ))}
      </div>

      <NewExperimentDialog open={creating} onOpenChange={setCreating}
        onCreated={(e) => { setShownKey(e); experiments.reload(); }} />
      <ProposeExperimentsDialog open={proposing} onOpenChange={setProposing} onLaunched={experiments.reload} />
      <KeyDialog exp={shownKey} onClose={() => setShownKey(null)} />
      {concluding && (
        <ConcludeDialog key={concluding.id} exp={concluding} onClose={() => setConcluding(null)} onDone={experiments.reload} />
      )}
      <ConfirmDialog
        open={confirming !== null}
        title={confirming?.action === "delete" ? `Delete ${confirming.exp.name}?` : "Replace the event key?"}
        description={confirming?.action === "delete"
          ? "The experiment and all its recorded events are deleted. This can't be undone."
          : "The current key stops working immediately; your app must send the new one."}
        confirmLabel={confirming?.action === "delete" ? "Delete" : "Replace key"}
        destructive={confirming?.action === "delete"}
        onConfirm={() => confirming && act(confirming.exp, confirming.action)}
        onCancel={() => setConfirming(null)}
      />
    </div>
  );
}

export default function ExperimentsPage() {
  return <AppFrame><ExperimentsView /></AppFrame>;
}
