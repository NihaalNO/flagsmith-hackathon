"use client";

import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { AppFrame } from "@/components/seshat/app-frame";
import { EmptyState, ErrorText, PageHeader } from "@/components/seshat/page-parts";
import { Spinner } from "@/components/seshat/spinner";
import { useData } from "@/components/seshat/use-data";
import type { AuditEntry } from "@/lib/api";
import { describeAudit } from "@/lib/audit";
import { timeAgo } from "@/lib/format";

function ActivityView() {
  const log = useData<AuditEntry[]>("/api/audit-logs?limit=200");
  return (
    <div className="max-w-5xl px-6 py-6">
      <PageHeader title="Activity" description="Everything that changed in this workspace, and who changed it." />
      <ErrorText error={log.error} />
      {log.loading && !log.data && (
        <p className="mt-6 flex items-center gap-2 text-sm text-muted-foreground" role="status">
          <Spinner className="size-3.5" /> Reading the activity log
        </p>
      )}
      {log.data?.length === 0 && (
        <EmptyState title="Nothing has happened yet">Connect Flagsmith or import repositories to get started.</EmptyState>
      )}
      {!!log.data?.length && <Table className="mt-6">
        <TableHeader>
          <TableRow>
            <TableHead className="w-32">When</TableHead>
            <TableHead>What</TableHead>
            <TableHead>Details</TableHead>
            <TableHead>Who</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {log.data?.map((e) => {
            const { title, detail } = describeAudit(e);
            return (
              <TableRow key={e.id}>
                <TableCell className="text-muted-foreground" title={new Date(e.created_at).toLocaleString()}>
                  {timeAgo(e.created_at)}
                </TableCell>
                <TableCell>{title}</TableCell>
                <TableCell className="max-w-[40ch] truncate text-muted-foreground">{detail}</TableCell>
                <TableCell className="text-muted-foreground">{e.actor ?? "System"}</TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>}
    </div>
  );
}

export default function ActivityPage() {
  return <AppFrame><ActivityView /></AppFrame>;
}
