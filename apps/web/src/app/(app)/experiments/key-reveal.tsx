"use client";

import { Copy } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import type { ExperimentWithKey } from "@/lib/api";

/** An experiment's event key (shown once) and the API's example of how to use it. */
export function KeyReveal({ experiment }: { experiment: ExperimentWithKey }) {
  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        <code className="min-w-0 flex-1 truncate rounded-md border border-border bg-muted/40 px-3 py-2 font-mono text-xs">
          {experiment.ingest_key}
        </code>
        <Button variant="secondary" size="icon" aria-label={`Copy the event key for ${experiment.name}`}
          onClick={() => navigator.clipboard.writeText(experiment.ingest_key).then(() => toast.success("Key copied"))}>
          <Copy className="size-4" />
        </Button>
      </div>
      <pre className="overflow-x-auto rounded-md border border-border bg-muted/40 p-3 font-mono text-xs">
        {experiment.ingest_example}
      </pre>
    </div>
  );
}
