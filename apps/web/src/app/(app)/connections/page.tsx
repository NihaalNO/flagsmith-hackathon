"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { AppFrame } from "@/components/seshat/app-frame";
import { InstallAppButton } from "@/components/seshat/install-app-button";
import { ErrorText, PageHeader } from "@/components/seshat/page-parts";
import { useSession } from "@/components/seshat/session";
import { StatusDot } from "@/components/seshat/status-dot";
import { useAction } from "@/components/seshat/use-action";
import { useData } from "@/components/seshat/use-data";
import { patch, post, type ConnectionTestResult, type Integration } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { flagsmithConnection } from "@/lib/integrations";
import { INTEGRATION_STATUS } from "@/lib/status";

function reportTest(r: ConnectionTestResult, success: string) {
  if (r.ok) toast.success(success);
  else toast.error(r.detail);
}

function KeyForm({ existing, onSaved }: { existing?: Integration; onSaved: () => void }) {
  const [key, setKey] = useState("");
  const { busy, run } = useAction();

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const integ = await run("save", () => existing
      ? patch<Integration>(`/api/integrations/${existing.id}`, { api_token: key })
      : post<Integration>("/api/integrations", { provider: "flagsmith", name: "Flagsmith", api_token: key }));
    if (!integ) return;
    setKey("");
    onSaved();  // saved, whatever the test says: the page must show this connection
    const test = await run("test", () => post<ConnectionTestResult>(`/api/integrations/${integ.id}/test`));
    if (test) reportTest(test, existing ? "Key replaced and working" : "Flagsmith connected");
    onSaved();
  }

  return (
    <form onSubmit={save} className="mt-4 max-w-md space-y-2">
      <Label htmlFor="fs-key">{existing ? "Replace API key" : "Organisation API key"}</Label>
      <div className="flex gap-2">
        <Input id="fs-key" type="password" required value={key} onChange={(e) => setKey(e.target.value)}
          autoComplete="off" placeholder="Paste key" />
        <Button type="submit" disabled={busy !== null || !key}>{busy ? "Checking…" : existing ? "Replace" : "Connect"}</Button>
      </div>
      <p className="text-xs text-muted-foreground">
        In Flagsmith: Organisation Settings, API Access, Create API Key, with Admin turned on so Seshat can
        create a project per repository. Stored encrypted; never shown again.
      </p>
    </form>
  );
}

function ConnectionsView() {
  const { workspace } = useSession();
  const integrations = useData<Integration[]>("/api/integrations");
  const flagsmith = flagsmithConnection(integrations.data);
  const { busy, run } = useAction();

  async function test() {
    if (!flagsmith) return;
    const r = await run("test", () => post<ConnectionTestResult>(`/api/integrations/${flagsmith.id}/test`));
    if (r) reportTest(r, `Connected to ${r.organisations.join(", ")}`);
    integrations.reload();
  }

  return (
    <div className="max-w-3xl px-6 py-6">
      <PageHeader title="Connections" description="Services this workspace uses. Each workspace connects its own." />
      <ErrorText error={integrations.error} />

      <section className="mt-8 border-t border-border pt-6" aria-labelledby="fs-h">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 id="fs-h" className="text-xl font-medium">Flagsmith</h2>
            <p className="text-muted-foreground">Source of truth for flag names, descriptions and on/off state.</p>
          </div>
          {flagsmith && <StatusDot status={INTEGRATION_STATUS[flagsmith.status]} className="text-sm" />}
        </div>
        {flagsmith ? (
          <>
            <dl className="mt-4 grid max-w-md grid-cols-2 gap-y-1 text-sm">
              <dt className="text-muted-foreground">Last sync</dt><dd>{timeAgo(flagsmith.last_synced_at)}</dd>
              {flagsmith.status_detail && (<><dt className="text-muted-foreground">Problem</dt>
                <dd className="text-[var(--tone-bad)]">{flagsmith.status_detail}</dd></>)}
            </dl>
            <Button variant="secondary" className="mt-4" onClick={test} disabled={busy !== null}>
              {busy ? "Testing…" : "Test connection"}
            </Button>
            <KeyForm existing={flagsmith} onSaved={integrations.reload} />
          </>
        ) : integrations.data ? (
          <KeyForm onSaved={integrations.reload} />
        ) : null}
      </section>

      <section className="mt-10 border-t border-border pt-6" aria-labelledby="gh-h">
        <h2 id="gh-h" className="text-xl font-medium">GitHub</h2>
        <p className="text-muted-foreground">
          The Seshat GitHub App is installed on <strong className="text-foreground">{workspace?.github_account_login}</strong>
          {workspace?.github_account_type === "Organization" ? ", shared with its members." : "."}
        </p>
        <InstallAppButton variant="secondary" className="mt-4">Change repository access on GitHub</InstallAppButton>
      </section>
    </div>
  );
}

export default function ConnectionsPage() {
  return <AppFrame><ConnectionsView /></AppFrame>;
}
