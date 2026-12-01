"use client";

import Link from "next/link";
import { ErrorText } from "@/components/seshat/page-parts";
import { StatusDot } from "@/components/seshat/status-dot";
import { useData } from "@/components/seshat/use-data";
import type { Experiment, Flag } from "@/lib/api";
import { EXPERIMENT_STATUS } from "@/lib/status";

/** The experiments that run on this flag, linking to each one on the Experiments page. */
export function FlagExperimentsSection({ flag }: { flag: Flag }) {
  const experiments = useData<Experiment[]>(`/api/flags/${flag.id}/experiments`);
  if (!experiments.error && !experiments.data?.length) return null;
  return (
    <section className="border-b border-border px-4 py-5" aria-labelledby="exp-h">
      <h3 id="exp-h" className="font-medium">Experiments</h3>
      <ErrorText error={experiments.error} className="mt-2" />
      <ul className="mt-2 space-y-1 text-sm">
        {experiments.data?.map((x) => (
          <li key={x.id} className="flex justify-between gap-2">
            <Link href={`/experiments#${x.id}`} className="truncate hover:underline">{x.name}</Link>
            <StatusDot status={EXPERIMENT_STATUS[x.status]} className="text-muted-foreground" />
          </li>
        ))}
      </ul>
    </section>
  );
}
