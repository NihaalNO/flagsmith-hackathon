"use client";

import { Button } from "@/components/ui/button";
import { ErrorText } from "@/components/seshat/page-parts";
import { useAction } from "@/components/seshat/use-action";
import { useData } from "@/components/seshat/use-data";
import { post, type Flag, type FlagAnalysis, type LLMUsage, type VerdictReason } from "@/lib/api";
import { percent, timeAgo } from "@/lib/format";
import { VerdictTags } from "./verdict";

function aiLine(llm: LLMUsage): string {
  const who = [llm.provider, llm.model].filter(Boolean).join(" · ");
  switch (llm.status) {
    case "used": return `Explanation written by ${who || "the configured AI model"} from the evidence below.`;
    case "rejected_invalid_output":
      return "The AI's explanation was rejected (it cited something not in the evidence), so a plain summary is shown.";
    case "unavailable": return `AI model unavailable${llm.error ? ` (${llm.error})` : ""}; showing a plain summary.`;
    default: return "No AI model configured; showing a plain summary. Labels come from the same evidence either way.";
  }
}

function Reasons({ title, reasons }: { title: string; reasons: VerdictReason[] }) {
  if (!reasons.length) return null;
  return (
    <div>
      <p className="text-xs font-medium text-muted-foreground">{title}</p>
      <ul className="mt-1 space-y-1 text-sm">
        {reasons.map((r, i) => (
          <li key={i} className="flex gap-2">
            <span className="mt-[7px] size-1.5 shrink-0 rounded-full bg-muted-foreground/60" aria-hidden />
            <span>{r.text}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Is this flag active, and is it still useful: the latest engine verdict, and a button to run it again. */
export function FlagAnalysisSection({ flag, onAnalyzed }: { flag: Flag; onAnalyzed: () => void }) {
  // null = never analyzed (a normal state, not an error)
  const latest = useData<FlagAnalysis | null>(`/api/flags/${flag.id}/analysis`);
  const { busy, run } = useAction();
  const running = busy !== null;

  async function analyze() {
    const r = await run("analyze", () => post<FlagAnalysis>(`/api/flags/${flag.id}/analysis`, {}), `Analyzed ${flag.name}`);
    if (r) {
      latest.setData(r);
      onAnalyzed();
    }
  }

  const a = latest.data;
  const v = a?.verdict;

  return (
    <section className="border-b border-border px-4 py-5" aria-labelledby="ai-h">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 id="ai-h" className="font-medium">AI analysis</h3>
          <p className="text-sm text-muted-foreground">
            {a ? `Analyzed ${timeAgo(a.created_at)}` : "Is this flag active, and is it still useful?"}
          </p>
        </div>
        <Button size="sm" variant={a ? "secondary" : "default"} onClick={analyze} disabled={running}>
          {running ? "Analyzing…" : a ? "Analyze again" : "Analyze"}
        </Button>
      </div>
      {running && (
        <p className="mt-2 text-xs text-muted-foreground">Reading the repository code and Flagsmith state; this takes a few seconds.</p>
      )}
      <ErrorText error={latest.error} className="mt-3" />

      {v && (
        <div className="mt-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <VerdictTags activity={v.activity} usefulness={v.usefulness} className="text-base font-medium" />
            <span className="text-xs text-muted-foreground">{percent(v.confidence, 0)} confidence</span>
          </div>
          <p className="text-sm leading-relaxed">{v.explanation}</p>
          <p className="rounded-md border border-border bg-muted/40 px-3 py-2 text-sm">
            <span className="font-medium">Recommended: </span>{v.recommendation}
          </p>
          <Reasons title="Why active or inactive" reasons={v.activity_reasons} />
          <Reasons title="Why useful or not" reasons={v.usefulness_reasons} />
          {(v.caveats.length > 0 || a.data_notes.length > 0) && (
            <div>
              <p className="text-xs font-medium text-muted-foreground">Limits of this analysis</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-5 text-xs text-muted-foreground">
                {[...a.data_notes, ...v.caveats].map((c) => <li key={c}>{c}</li>)}
              </ul>
            </div>
          )}
          <p className="text-xs text-muted-foreground">{aiLine(v.llm)}</p>
        </div>
      )}
      {a && !v && (
        <p className="mt-3 text-sm text-muted-foreground">This analysis predates verdicts. Analyze again to get one.</p>
      )}
    </section>
  );
}
