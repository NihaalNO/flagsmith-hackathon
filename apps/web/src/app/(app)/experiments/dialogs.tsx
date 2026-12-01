"use client";

import { Trash2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { KeyReveal } from "./key-reveal";
import { useAction } from "@/components/seshat/use-action";
import { useData } from "@/components/seshat/use-data";
import { post, type Experiment, type ExperimentWithKey, type Flag } from "@/lib/api";

const MDE = [0.05, 0.1, 0.2, 0.5];

type Row = { key: string; share: string };
const DEFAULT_ROWS: Row[] = [{ key: "control", share: "50" }, { key: "variant", share: "50" }];

/** A new experiment on a flag that already exists (its split stays in Flagsmith). */
export function NewExperimentDialog({ open, onOpenChange, onCreated }: {
  open: boolean; onOpenChange: (o: boolean) => void; onCreated: (e: ExperimentWithKey) => void;
}) {
  const flags = useData<Flag[]>(open ? "/api/flags" : null);
  const [flagId, setFlagId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [metric, setMetric] = useState("");
  const [hypothesis, setHypothesis] = useState("");
  const [mde, setMde] = useState(0.1);
  const [custom, setCustom] = useState(false);
  const [rows, setRows] = useState<Row[]>(DEFAULT_ROWS);
  const { busy, run } = useAction();

  function reset() {
    setFlagId(null); setName(""); setMetric(""); setHypothesis(""); setMde(0.1); setCustom(false); setRows(DEFAULT_ROWS);
  }

  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (!flagId) return;
    const variants = custom
      ? rows.map((r, i) => ({ key: r.key.trim(), is_control: i === 0, expected_share: r.share ? Number(r.share) : null }))
      : undefined;
    const exp = await run("create", () => post<ExperimentWithKey>(`/api/flags/${flagId}/experiments`, {
      name, primary_metric: metric, hypothesis: hypothesis || null, minimum_detectable_effect: mde, variants,
    }));
    if (exp) {
      onCreated(exp);
      onOpenChange(false);
      reset();
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto">
        <form onSubmit={create} className="space-y-4">
          <DialogHeader>
            <DialogTitle>Experiment on an existing flag</DialogTitle>
            <DialogDescription>
              Set up the multivariate flag and its split in Flagsmith. Seshat only reads it; your app reports who saw
              which variant and who converted.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-1.5">
            <Label id="ex-flag">Flag</Label>
            <Select value={flagId} onValueChange={(v) => setFlagId(v == null ? null : String(v))}>
              <SelectTrigger className="w-full" aria-labelledby="ex-flag">
                <SelectValue placeholder="Choose a flag">
                  {(v: string | null) => flags.data?.find((f) => f.id === v)?.name ?? "Choose a flag"}
                </SelectValue>
              </SelectTrigger>
              <SelectContent>
                {flags.data?.map((f) => <SelectItem key={f.id} value={f.id}>{f.name}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="ex-name">Name</Label>
            <Input id="ex-name" required value={name} onChange={(e) => setName(e.target.value)} placeholder="One-page checkout" />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="ex-metric">Conversion event</Label>
            <Input id="ex-metric" required value={metric} onChange={(e) => setMetric(e.target.value)}
              placeholder="checkout_completed" className="font-mono" />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="ex-hyp">Hypothesis</Label>
            <Textarea id="ex-hyp" rows={2} value={hypothesis} onChange={(e) => setHypothesis(e.target.value)}
              placeholder="Fewer steps means more people finish checkout" />
          </div>
          <div className="space-y-1.5">
            <Label id="ex-mde">Smallest lift worth detecting</Label>
            <Select value={mde} onValueChange={(v) => setMde(Number(v))}>
              <SelectTrigger className="w-full" aria-labelledby="ex-mde">
                <SelectValue>{(v: number) => `+${Math.round(v * 100)}% relative`}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                {MDE.map((m) => <SelectItem key={m} value={m}>+{Math.round(m * 100)}% relative</SelectItem>)}
              </SelectContent>
            </Select>
            <p className="text-xs text-muted-foreground">Smaller lifts need more users before a result counts.</p>
          </div>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">Variants</legend>
            <label className="flex items-center gap-2 text-sm">
              <input type="radio" checked={!custom} onChange={() => setCustom(false)} /> Use the flag&apos;s variants from Flagsmith
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input type="radio" checked={custom} onChange={() => setCustom(true)} /> Enter them (first row is the control)
            </label>
            {custom && (
              <div className="space-y-2">
                {rows.map((r, i) => (
                  <div key={i} className="flex gap-2">
                    <Input aria-label={`Variant ${i + 1} key`} value={r.key} className="font-mono"
                      onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, key: e.target.value } : x)))} />
                    <Input aria-label={`Variant ${i + 1} share %`} value={r.share} inputMode="decimal" className="w-24"
                      onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, share: e.target.value } : x)))} />
                    {rows.length > 2 && (
                      <Button type="button" variant="ghost" size="icon" aria-label={`Remove variant ${i + 1}`}
                        onClick={() => setRows(rows.filter((_, j) => j !== i))}><Trash2 className="size-4" /></Button>
                    )}
                  </div>
                ))}
                <Button type="button" variant="secondary" size="sm" onClick={() => setRows([...rows, { key: "", share: "" }])}>
                  Add variant
                </Button>
                <p className="text-xs text-muted-foreground">Keys are what your app reports; shares are the planned split in %.</p>
              </div>
            )}
          </fieldset>
          <DialogFooter>
            <Button type="submit" disabled={busy !== null || !flagId || !name || !metric}>
              {busy ? "Creating…" : "Create experiment"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** The event key of a new experiment, or a rotated one: shown once. */
export function KeyDialog({ exp, onClose }: { exp: ExperimentWithKey | null; onClose: () => void }) {
  return (
    <Dialog open={Boolean(exp)} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Event key for {exp?.name}</DialogTitle>
          <DialogDescription>
            Shown once. Send events from your server (not the browser) with this key. If it leaks, rotate it.
          </DialogDescription>
        </DialogHeader>
        {exp && <KeyReveal experiment={exp} />}
        <p className="text-xs text-muted-foreground">
          Report an exposure when a user is shown a variant (once is enough) and a conversion when they complete
          the goal. Only a hash of each user id is stored.
        </p>
        <DialogFooter><Button onClick={onClose}>Done</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

const NO_WINNER = "none"; // the Select's value for "no winner"

/** Record the decision on a stopped experiment. Mount one per experiment (key it by id). */
export function ConcludeDialog({ exp, onClose, onDone }: { exp: Experiment; onClose: () => void; onDone: () => void }) {
  const [winner, setWinner] = useState(exp.results?.winner ?? NO_WINNER);
  const [note, setNote] = useState("");
  const { busy, run } = useAction();

  async function conclude() {
    const concluded = await run("conclude", () => post<Experiment>(`/api/experiments/${exp.id}/conclude`,
      { winner: winner === NO_WINNER ? null : winner, note: note || null }), `Concluded ${exp.name}`);
    if (concluded) {
      onDone();
      onClose();
    }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Conclude {exp.name}</DialogTitle>
          <DialogDescription>
            Records the decision. Rolling the winner out (and cleaning up the flag) is done in Flagsmith and your code.
          </DialogDescription>
        </DialogHeader>
        {exp.results && <p className="text-sm">Statistics say: {exp.results.summary}</p>}
        <div className="space-y-1.5">
          <Label id="cc-winner">Winner</Label>
          <Select value={winner} onValueChange={(v) => setWinner(String(v))}>
            <SelectTrigger className="w-full" aria-labelledby="cc-winner">
              <SelectValue>{(v: string) => (v === NO_WINNER ? "No winner" : v)}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={NO_WINNER}>No winner</SelectItem>
              {exp.variants.map((v) => <SelectItem key={v.key} value={v.key}>{v.key}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
        <Textarea rows={2} aria-label="Why" placeholder="Why (saved with the experiment)" value={note}
          onChange={(e) => setNote(e.target.value)} />
        <DialogFooter><Button onClick={conclude} disabled={busy !== null}>{busy ? "Saving…" : "Conclude"}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
