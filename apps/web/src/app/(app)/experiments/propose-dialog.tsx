"use client";

import { FileCode2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { KeyReveal } from "./key-reveal";
import { useAction } from "@/components/seshat/use-action";
import { useData } from "@/components/seshat/use-data";
import {
  post, type ExperimentProposal, type ExperimentWithKey, type LaunchResult, type ProposalsResponse, type Repository,
} from "@/lib/api";
import { plural } from "@/lib/format";

function ProposalCard({ p, checked, onToggle }: { p: ExperimentProposal; checked: boolean; onToggle: () => void }) {
  return (
    <label className={`block cursor-pointer rounded-md border p-4 transition-colors hover:bg-muted/40 ${checked ? "border-primary/70 bg-muted/40" : "border-border"}`}>
      <div className="flex items-start gap-3">
        <input type="checkbox" className="mt-1 size-4 accent-primary" checked={checked} onChange={onToggle} />
        <div className="min-w-0 flex-1 space-y-2">
          <div>
            <p className="font-medium">{p.title}</p>
            <p className="font-mono text-xs text-muted-foreground">{p.flag_name} · counts {p.primary_metric}</p>
          </div>
          {p.hypothesis && <p className="text-sm">{p.hypothesis}</p>}
          <ul className="space-y-1 text-sm">
            <li><span className="text-muted-foreground">Control:</span> “{p.control.value}”</li>
            {p.variants.map((v) => (
              <li key={v.key}><span className="text-muted-foreground">Variant <span className="font-mono">{v.key}</span>:</span> “{v.value}”</li>
            ))}
          </ul>
          {p.files.length > 0 && (
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
              <FileCode2 className="size-3.5" aria-hidden />
              {p.files.map((f) => <span key={f} className="font-mono">{f}</span>)}
            </p>
          )}
          {p.rationale && <p className="text-xs text-muted-foreground">{p.rationale}</p>}
        </div>
      </div>
    </label>
  );
}

/** Pick a repository; the LLM suggests experiments from its code; launch the ones you tick. */
export function ProposeExperimentsDialog({ open, onOpenChange, onLaunched }: {
  open: boolean; onOpenChange: (o: boolean) => void; onLaunched: () => void;
}) {
  const repositories = useData<Repository[]>(open ? "/api/repositories" : null);
  const [repoId, setRepoId] = useState<string | null>(null);
  const [focus, setFocus] = useState("");
  const [proposals, setProposals] = useState<ProposalsResponse | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [launched, setLaunched] = useState<ExperimentWithKey[] | null>(null);
  const [start, setStart] = useState(true);
  const { busy, run } = useAction();

  const repos = repositories.data ?? [];
  const repo = repos.find((r) => r.id === repoId);

  function close() {
    onOpenChange(false);
    setProposals(null); setPicked(new Set()); setLaunched(null); setFocus("");
  }

  async function propose() {
    if (!repoId) return;
    const r = await run("propose", () => post<ProposalsResponse>(`/api/repositories/${repoId}/experiment-proposals`,
      { focus: focus || null }));
    if (r) {
      setProposals(r);
      setPicked(new Set(r.proposals.slice(0, 1).map((p) => p.flag_name)));  // the best one, preselected
    }
  }

  async function launch() {
    if (!repoId || !proposals) return;
    const chosen = proposals.proposals.filter((p) => picked.has(p.flag_name));
    const r = await run("launch", () => post<LaunchResult>(`/api/repositories/${repoId}/experiments/launch`,
      { proposals: chosen, start }));
    if (r) {
      r.errors.forEach((e) => toast.error(e));
      setLaunched(r.launched);
      onLaunched();
    }
  }

  return (
    <Dialog open={open} onOpenChange={(o) => !o && close()}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-2xl">
        {!proposals && (
          <>
            <DialogHeader>
              <DialogTitle>Experiment on a repository</DialogTitle>
              <DialogDescription>
                Seshat reads the code and suggests A/B tests. Nothing is created until you pick the ones to launch.
              </DialogDescription>
            </DialogHeader>
            <div className="space-y-1.5">
              <Label id="px-repo-label">Repository</Label>
              <Select value={repoId} onValueChange={(v) => setRepoId(v == null ? null : String(v))}>
                <SelectTrigger className="w-full" aria-labelledby="px-repo-label">
                  <SelectValue placeholder="Choose a repository">
                    {(v: string | null) => repos.find((r) => r.id === v)?.full_name ?? "Choose a repository"}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {repos.map((r) => <SelectItem key={r.id} value={r.id}>{r.full_name}</SelectItem>)}
                </SelectContent>
              </Select>
              {repositories.data?.length === 0 && (
                <p className="text-xs text-muted-foreground">
                  No repositories yet.{" "}
                  <Link href="/repositories" className="text-foreground underline underline-offset-4">Add one on the Repositories page</Link>.
                </p>
              )}
              {repo && repo.flagsmith_project_id == null && (
                <p className="text-xs text-muted-foreground">
                  This repository has no Flagsmith project yet. Seshat links or creates one when you launch.
                </p>
              )}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="px-focus">Focus (optional)</Label>
              <Input id="px-focus" value={focus} onChange={(e) => setFocus(e.target.value)}
                placeholder="signup flow, pricing page, onboarding…" />
            </div>
            <DialogFooter>
              <Button onClick={propose} disabled={busy !== null || !repoId}>
                {busy ? "Reading the code…" : "Suggest experiments"}
              </Button>
            </DialogFooter>
          </>
        )}

        {proposals && !launched && (
          <>
            <DialogHeader>
              <DialogTitle>Suggested for {proposals.repository}</DialogTitle>
              <DialogDescription>
                Launching creates each multivariate flag in Flagsmith with traffic split evenly across its values, and
                starts counting the events your app reports. From {proposals.llm} at {proposals.commit_sha.slice(0, 7)}.
              </DialogDescription>
            </DialogHeader>
            <div className="space-y-3">
              {proposals.proposals.map((p) => (
                <ProposalCard key={p.flag_name} p={p} checked={picked.has(p.flag_name)}
                  onToggle={() => setPicked((s) => {
                    const n = new Set(s);
                    if (n.has(p.flag_name)) n.delete(p.flag_name); else n.add(p.flag_name);
                    return n;
                  })} />
              ))}
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="size-4 accent-primary" checked={start} onChange={() => setStart(!start)} />
              Start collecting events right away
            </label>
            <DialogFooter className="gap-2">
              <Button variant="ghost" onClick={() => setProposals(null)} disabled={busy !== null}>Back</Button>
              <Button onClick={launch} disabled={busy !== null || picked.size === 0}>
                {busy ? "Creating flags…" : `Launch ${plural(picked.size, "experiment")}`}
              </Button>
            </DialogFooter>
          </>
        )}

        {launched && (
          <>
            <DialogHeader>
              <DialogTitle>Launched {plural(launched.length, "experiment")}</DialogTitle>
              <DialogDescription>
                The flags are live in Flagsmith. Each key below is shown once: send events from your server with it.
              </DialogDescription>
            </DialogHeader>
            <div className="space-y-5">
              {launched.map((x) => (
                <section key={x.id} className="space-y-2">
                  <p className="font-medium">{x.name} <span className="font-mono text-xs font-normal text-muted-foreground">{x.flag_name}</span></p>
                  <KeyReveal experiment={x} />
                </section>
              ))}
            </div>
            <DialogFooter><Button onClick={close}>Done</Button></DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
